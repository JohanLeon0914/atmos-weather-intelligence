import hashlib
import json
import logging
from contextlib import suppress
from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from agents.llm import configuration_status
from agents.models import AgentRun, Conversation, Message, ToolCall
from agents.services import AgentService, sanitize_message

logger = logging.getLogger(__name__)


def _json_error(status: int, code: str, message: str, details=None):
    return JsonResponse(
        {"error": {"code": code, "message": message, "details": details or {}}}, status=status
    )


def _body(request) -> dict:
    if len(request.body) > settings.AGENT_MAX_REQUEST_BYTES:
        raise ValueError("request_too_large")
    payload = json.loads(request.body or b"{}")
    if not isinstance(payload, dict):
        raise ValueError("invalid_json")
    return payload


def _session_digest(request) -> str:
    if not request.session.session_key:
        request.session.create()
    return salted_hmac("agents.anonymous_session", request.session.session_key).hexdigest()


def _owned_conversation(conversation_id, digest):
    return Conversation.objects.filter(pk=conversation_id, session_digest=digest).first()


def _page_params(request):
    try:
        page = int(request.GET.get("page", "1"))
        page_size = int(request.GET.get("page_size", "50"))
    except ValueError:
        return None
    if page < 1 or not 1 <= page_size <= settings.AGENT_MAX_PAGE_SIZE:
        return None
    return page, page_size


def _tool_call_dict(tool: ToolCall) -> dict:
    return {
        "id": str(tool.id),
        "name": tool.tool_name,
        "status": tool.status,
        "arguments": tool.validated_arguments,
        "result": tool.sanitized_result,
        "duration_ms": tool.duration_ms,
        "error_code": tool.error_code or None,
    }


def _run_dict(run: AgentRun) -> dict:
    return {
        "id": str(run.id),
        "status": run.status,
        "model": run.model_identifier,
        "iterations": run.iterations,
        "duration_ms": run.duration_ms,
        "error_code": run.error_code or None,
        "token_usage": run.token_usage,
        "tools": [_tool_call_dict(tool) for tool in run.tool_calls.all()],
    }


def _message_dict(message: Message) -> dict:
    result = {
        "id": str(message.id),
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at.isoformat(),
    }
    with suppress(AgentRun.DoesNotExist):
        result["run"] = _run_dict(message.run)
    return result


def _conversation_dict(conversation: Conversation) -> dict:
    return {
        "id": str(conversation.id),
        "title": conversation.title,
        "created_at": conversation.created_at.isoformat(),
        "updated_at": conversation.updated_at.isoformat(),
    }


def _message_rate_limit(digest: str):
    key = "agents:message-rate:v1:" + hashlib.sha256(digest.encode()).hexdigest()
    try:
        cache.add(key, 0, timeout=60)
        count = cache.incr(key)
    except Exception:
        raise RuntimeError("rate_limit_unavailable") from None
    if count > settings.AGENT_REQUESTS_PER_MINUTE:
        raise OverflowError("rate_limited")


@ensure_csrf_cookie
@csrf_protect
@require_http_methods(["GET", "POST"])
def conversations(request):
    digest = _session_digest(request)
    if request.method == "GET":
        params = _page_params(request)
        if params is None:
            return _json_error(400, "invalid_pagination", "Pagination parameters are invalid.")
        page, page_size = params
        query = Conversation.objects.filter(session_digest=digest)
        count = query.count()
        rows = query[(page - 1) * page_size : page * page_size]
        return JsonResponse(
            {
                "count": count,
                "next": page + 1 if page * page_size < count else None,
                "previous": page - 1 if page > 1 and (page - 1) * page_size < count else None,
                "results": [_conversation_dict(row) for row in rows],
                "agent": {"status": configuration_status(), "model": settings.LLM_MODEL},
                "csrf_token": get_token(request),
            }
        )
    try:
        payload = _body(request)
    except (ValueError, json.JSONDecodeError):
        return _json_error(400, "invalid_request", "The request body is invalid or too large.")
    if set(payload) - {"title"}:
        return _json_error(400, "invalid_request", "Unknown request fields are not accepted.")
    title = payload.get("title", "Weather conversation")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
        return _json_error(400, "invalid_title", "Title must contain 1 to 120 characters.")
    conversation = Conversation.objects.create(
        session_digest=digest, title=sanitize_message(title.strip())
    )
    response = JsonResponse(_conversation_dict(conversation), status=201)
    response["X-CSRFToken"] = get_token(request)
    return response


@ensure_csrf_cookie
@csrf_protect
@require_http_methods(["GET", "POST"])
def conversation_messages(request, conversation_id: UUID):
    digest = _session_digest(request)
    conversation = _owned_conversation(conversation_id, digest)
    if not conversation:
        return _json_error(404, "not_found", "Conversation not found.")
    if request.method == "GET":
        params = _page_params(request)
        if params is None:
            return _json_error(400, "invalid_pagination", "Pagination parameters are invalid.")
        page, page_size = params
        query = conversation.messages.all()
        recent_first = request.GET.get("order") == "recent"
        if recent_first:
            query = query.reverse()
        count = query.count()
        rows = list(
            query.select_related("run").prefetch_related("run__tool_calls")[
                (page - 1) * page_size : page * page_size
            ]
        )
        if recent_first:
            rows.reverse()
        return JsonResponse(
            {
                "count": count,
                "next": page + 1 if page * page_size < count else None,
                "previous": page - 1 if page > 1 and (page - 1) * page_size < count else None,
                "results": [_message_dict(row) for row in rows],
            }
        )

    try:
        payload = _body(request)
    except (ValueError, json.JSONDecodeError):
        return _json_error(400, "invalid_request", "The request body is invalid or too large.")
    if set(payload) != {"content", "client_message_id"}:
        return _json_error(400, "invalid_request", "Content and client_message_id are required.")
    content = payload["content"]
    try:
        client_id = UUID(str(payload["client_message_id"]))
    except (ValueError, TypeError, AttributeError):
        return _json_error(400, "invalid_client_message_id", "client_message_id must be a UUID.")
    if (
        not isinstance(content, str)
        or not content.strip()
        or len(content) > settings.AGENT_MAX_INPUT_CHARS
    ):
        return _json_error(
            400, "invalid_message", "Message must contain 1 to the configured maximum characters."
        )
    safe_content = sanitize_message(content.strip())
    try:
        _message_rate_limit(digest)
    except OverflowError:
        return _json_error(
            429, "rate_limited", "Too many assistant requests. Wait before trying again."
        )
    except RuntimeError:
        return _json_error(
            503, "dependency_unavailable", "The assistant is temporarily unavailable."
        )

    with transaction.atomic():
        locked = (
            Conversation.objects.select_for_update()
            .filter(pk=conversation.id, session_digest=digest)
            .first()
        )
        if not locked:
            return _json_error(404, "not_found", "Conversation not found.")
        previous = locked.messages.filter(
            client_message_id=client_id, role=Message.Role.USER
        ).first()
        if previous:
            try:
                prior_run = previous.run
            except AgentRun.DoesNotExist:
                return _json_error(
                    409, "run_in_progress", "This message is already being processed."
                )
            if prior_run.status == AgentRun.Status.RUNNING:
                return _json_error(
                    409, "run_in_progress", "This message is already being processed."
                )
            assistant = locked.messages.filter(
                role=Message.Role.ASSISTANT, created_at__gte=prior_run.created_at
            ).first()
            return JsonResponse(
                {
                    "user_message": _message_dict(previous),
                    "assistant_message": _message_dict(assistant) if assistant else None,
                    "run": _run_dict(prior_run),
                    "replayed": True,
                },
                status=200,
            )
        active = locked.runs.filter(status=AgentRun.Status.RUNNING).first()
        if active:
            expired_before = timezone.now() - timedelta(seconds=settings.AGENT_TIMEOUT_SECONDS + 30)
            if active.created_at >= expired_before:
                return _json_error(
                    409, "run_in_progress", "Another message is already being processed."
                )
            active.status = AgentRun.Status.FAILED
            active.error_code = "agent_run_abandoned"
            active.completed_at = timezone.now()
            active.save(update_fields=["status", "error_code", "completed_at"])
        message = Message.objects.create(
            conversation=locked,
            role=Message.Role.USER,
            content=safe_content,
            client_message_id=client_id,
        )
        run = AgentRun.objects.create(
            conversation=locked,
            input_message=message,
            model_identifier=settings.LLM_MODEL[:160],
        )

    result = AgentService().execute(locked, message, run)
    result_run: AgentRun = result["run"]
    response_data = {
        "user_message": _message_dict(result["user_message"]),
        "assistant_message": _message_dict(result["assistant_message"]),
        "run": _run_dict(result_run),
        "replayed": False,
    }
    status = 201 if result_run.status == AgentRun.Status.COMPLETED else 503
    return JsonResponse(response_data, status=status)
