from django.urls import path

from agents.views import conversation_messages, conversations

urlpatterns = [
    path("", conversations, name="agent-conversations"),
    path("<uuid:conversation_id>/messages/", conversation_messages, name="agent-messages"),
]
