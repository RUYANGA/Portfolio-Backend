from django.db import models


class ChatLog(models.Model):
    """
    One question asked to the site's AI assistant and the answer it gave, so the owner can see
    what visitors want to know. No IP address is stored; the location is the approximate city and
    country the site's host derives from the connection, as sent by the chat widget.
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
    country_code = models.CharField(max_length=2, blank=True, help_text="ISO 3166-1 alpha-2 code.")
    country = models.CharField(max_length=60, blank=True)
    city = models.CharField(max_length=60, blank=True)
    model = models.CharField(max_length=80, blank=True)
    input_tokens = models.PositiveIntegerField(null=True, blank=True)
    output_tokens = models.PositiveIntegerField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.question[:80]
