from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Sentiment(models.TextChoices):
    POSITIVE = "positive", "Pozytywny"
    NEUTRAL = "neutral", "Neutralny"
    NEGATIVE = "negative", "Negatywny"


class Event(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Szkic"
        PUBLISHED = "published", "Opublikowane"
        ARCHIVED = "archived", "Zarchiwizowane"

    title = models.CharField(max_length=200)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=200, blank=True)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title
    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(end_at__isnull=True) | Q(end_at__gte=F("start_at")),
                name="event_end_after_start",
            )
        ]


class Comment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Oczekujący"
        VISIBLE = "visible", "Widoczny"
        HIDDEN = "hidden", "Ukryty"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="comments")
    author_nick = models.CharField(max_length=50)
    content = models.TextField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    moderated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    moderated_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.author_nick}: {self.content[:30]}"


class Classification(models.Model):
    comment = models.OneToOneField(Comment, on_delete=models.CASCADE, related_name="classification")
    ml_label = models.CharField(max_length=25, choices=Sentiment.choices)
    ml_confidence = models.DecimalField(max_digits=4, decimal_places=3)
    model_version = models.CharField(max_length=50)
    classified_at = models.DateTimeField(auto_now_add=True)
    final_label = models.CharField(max_length=25, choices=Sentiment.choices, null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(ml_confidence__gte=0, ml_confidence__lte=1),
                name="confidence_between_0_and_1",
            )
        ]

    def __str__(self):
        return f"{self.comment.author_nick}: {self.comment.content[:30]}"

class Reply(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Szkic"
        PUBLISHED = "published", "Opublikowane"

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    comment = models.ForeignKey(Comment, on_delete=models.CASCADE, related_name="replies")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.content[:30]


class PromptTemplate(models.Model):
    name = models.CharField(max_length=100)
    purpose = models.CharField(max_length=200, blank=True)
    template_text = models.TextField()
    version = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["name", "version"], name="unique_template_version")
        ]

    def __str__(self):
        return f"{self.name} v{self.version}"


class LLMSuggestion(models.Model):
    template = models.ForeignKey(PromptTemplate, on_delete=models.PROTECT, related_name="suggestions")
    reply = models.ForeignKey(Reply, on_delete=models.CASCADE, related_name="suggestions")
    moderator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    original_text = models.TextField()
    suggested_text = models.TextField()
    model_name = models.CharField(max_length=50)
    accepted = models.BooleanField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.suggested_text[:30]