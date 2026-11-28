import json
import uuid

import pytest
from django.core.cache import cache
from django.test import Client, override_settings

from agents.llm import FakeLLMGateway, LLMReply
from agents.models import AgentRun, Conversation, Message
from agents.services import AgentService


def csrf_client():
    client = Client(enforce_csrf_checks=True)
    response = client.get("/api/v1/conversations/")
    assert response.status_code == 200
    return client, response.json()["csrf_token"]


def post_json(client, path, token, body):
    return client.post(
        path,
        data=json.dumps(body),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )


@pytest.mark.django_db
@override_settings(
    LLM_MODEL="gemini/gemini-2.5-flash", GEMINI_API_KEY="", AGENT_REQUESTS_PER_MINUTE=8
)
def test_agent_api_persists_messages_and_idempotently_replays_submission(monkeypatch):
    client, token = csrf_client()
    monkeypatch.setattr(
        "agents.views.AgentService", lambda: AgentService(gateway=FakeLLMGateway([LLMReply()]))
    )
    created = post_json(client, "/api/v1/conversations/", token, {"title": "Weather questions"})
    assert created.status_code == 201
    conversation_id = created.json()["id"]
    client_message_id = str(uuid.uuid4())
    body = {"content": "What happened in Bogotá?", "client_message_id": client_message_id}
    first = post_json(client, f"/api/v1/conversations/{conversation_id}/messages/", token, body)
    assert first.status_code == 201
    assert first.json()["run"]["status"] == "completed"
    assert "specify a city" in first.json()["assistant_message"]["content"]
    replay = post_json(client, f"/api/v1/conversations/{conversation_id}/messages/", token, body)
    assert replay.status_code == 200
    assert replay.json()["replayed"] is True
    assert (
        Message.objects.filter(conversation_id=conversation_id, role=Message.Role.USER).count() == 1
    )
    assert AgentRun.objects.filter(conversation_id=conversation_id).count() == 1
    messages = client.get(f"/api/v1/conversations/{conversation_id}/messages/")
    assert messages.status_code == 200
    assert messages.json()["count"] == 2


@pytest.mark.django_db
def test_conversations_are_isolated_by_session():
    first, token = csrf_client()
    created = post_json(first, "/api/v1/conversations/", token, {})
    second = Client()
    response = second.get(f"/api/v1/conversations/{created.json()['id']}/messages/")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.django_db
def test_conversation_mutation_requires_csrf():
    client, _ = csrf_client()
    response = client.post("/api/v1/conversations/", data="{}", content_type="application/json")
    assert response.status_code == 403


@pytest.mark.django_db
@override_settings(LLM_MODEL="gemini/gemini-2.5-flash", GEMINI_API_KEY="")
def test_missing_llm_key_is_persisted_as_explicit_failed_run():
    client, token = csrf_client()
    conversation_id = post_json(client, "/api/v1/conversations/", token, {}).json()["id"]
    response = post_json(
        client,
        f"/api/v1/conversations/{conversation_id}/messages/",
        token,
        {
            "content": "Dame el promedio de Bogotá",
            "client_message_id": str(uuid.uuid4()),
        },
    )
    assert response.status_code == 503
    assert response.json()["run"]["status"] == "failed"
    assert response.json()["run"]["error_code"] == "llm_not_configured"
    assert "configurado" in response.json()["assistant_message"]["content"]


@pytest.mark.django_db
def test_active_run_prevents_overlapping_messages():
    client, token = csrf_client()
    conversation_id = post_json(client, "/api/v1/conversations/", token, {}).json()["id"]
    conversation = Conversation.objects.get(pk=conversation_id)
    message = Message.objects.create(conversation=conversation, role="user", content="first")
    AgentRun.objects.create(
        conversation=conversation, input_message=message, model_identifier="test"
    )
    response = post_json(
        client,
        f"/api/v1/conversations/{conversation_id}/messages/",
        token,
        {
            "content": "second",
            "client_message_id": str(uuid.uuid4()),
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "run_in_progress"


@pytest.mark.django_db
def test_conversation_api_rejects_bad_pagination_payload_and_message():
    client, token = csrf_client()
    assert client.get("/api/v1/conversations/?page=0").status_code == 400
    assert client.get("/api/v1/conversations/?page_size=999").status_code == 400
    conversation_id = post_json(client, "/api/v1/conversations/", token, {}).json()["id"]
    path = f"/api/v1/conversations/{conversation_id}/messages/"
    assert client.get(f"{path}?page=abc").status_code == 400
    assert (
        post_json(client, "/api/v1/conversations/", token, {"unexpected": True}).status_code == 400
    )
    assert post_json(client, path, token, {"content": "hello"}).status_code == 400
    assert (
        post_json(client, path, token, {"content": "hello", "client_message_id": "bad"}).status_code
        == 400
    )
    assert (
        post_json(
            client, path, token, {"content": "  ", "client_message_id": str(uuid.uuid4())}
        ).status_code
        == 400
    )
    invalid_json = client.post(
        path, data="not json", content_type="application/json", HTTP_X_CSRFTOKEN=token
    )
    assert invalid_json.status_code == 400


@pytest.mark.django_db
@override_settings(AGENT_REQUESTS_PER_MINUTE=1)
def test_agent_message_rate_limit_is_enforced(monkeypatch):
    client, token = csrf_client()
    conversation_id = post_json(client, "/api/v1/conversations/", token, {}).json()["id"]
    monkeypatch.setattr(
        "agents.views.AgentService", lambda: AgentService(gateway=FakeLLMGateway([LLMReply()]))
    )
    path = f"/api/v1/conversations/{conversation_id}/messages/"
    first = post_json(
        client, path, token, {"content": "one", "client_message_id": str(uuid.uuid4())}
    )
    second = post_json(
        client, path, token, {"content": "two", "client_message_id": str(uuid.uuid4())}
    )
    assert first.status_code == 201
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "rate_limited"


@pytest.mark.django_db
def test_agent_execution_fails_closed_when_rate_limit_cache_unavailable(monkeypatch):
    client, token = csrf_client()
    conversation_id = post_json(client, "/api/v1/conversations/", token, {}).json()["id"]

    def unavailable(*args, **kwargs):
        raise OSError("cache unreachable")

    monkeypatch.setattr(cache, "add", unavailable)
    response = post_json(
        client,
        f"/api/v1/conversations/{conversation_id}/messages/",
        token,
        {"content": "weather", "client_message_id": str(uuid.uuid4())},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"
