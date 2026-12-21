from django.contrib import admin
from django.http import HttpRequest

from .models import ChatLog


@admin.register(ChatLog)
class ChatLogAdmin(admin.ModelAdmin):
    """Read-only list of what visitors asked the assistant."""

    list_display = ("created_at", "question_preview", "outcome", "country", "city", "output_tokens", "duration_ms")
    list_filter = ("outcome", "created_at")
    search_fields = ("question", "answer", "session_id")
    date_hierarchy = "created_at"
    readonly_fields = [f.name for f in ChatLog._meta.fields]

    @admin.display(description="Question")
    def question_preview(self, obj: ChatLog) -> str:
        return obj.question[:100]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: ChatLog | None = None) -> bool:
        return False
