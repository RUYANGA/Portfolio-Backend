"""Routes under /api/admin/assistant/ (staff token required)."""

from django.urls import path

from .admin_views import ConversationDetailView, ConversationListView, SummaryView

urlpatterns = [
    path("summary/", SummaryView.as_view(), name="admin-assistant-summary"),
    path("conversations/", ConversationListView.as_view(), name="admin-assistant-conversations"),
    path(
        "conversations/<str:key>/",
        ConversationDetailView.as_view(),
        name="admin-assistant-conversation",
    ),
]
