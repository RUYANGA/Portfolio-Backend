from django.db import models


class ChatLog(models.Model):
    """
    One question asked to the site's AI assistant and the answer it gave, so the owner can see
    what visitors want to know. No IP address or other visitor data is stored.
    """

    class Outcome(models.TextChoices):
        ANSWERED = "answered", "Answered"
        TRUNCATED = "truncated", "Cut off (output limit)"
        DECLINED = "declined", "Declined by the model"
        ERROR = "error", "Error"

    session_id = models.CharField(
        max_length=64, blank=True, db_index=True, help_text="Random ID from the visitor's browser tab."
    )
    question = models.TextField()
    answer = models.TextField(blank=True)
    outcome = models.CharField(max_length=12, choices=Outcome.choices, default=Outcome.ANSWERED)
    model = models.CharField(max_length=80, blank=True)
    input_tokens = models.PositiveIntegerField(null=True, blank=True)
    output_tokens = models.PositiveIntegerField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.question[:80]
