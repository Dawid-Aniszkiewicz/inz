from django.contrib.auth.decorators import login_required
from django.db.models import Case, IntegerField, Prefetch, Q, Value, When
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseRedirect
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST
import logging
from .classifier import MODEL_NAME, classify
from .llm import suggest_reply
from django.conf import settings

from .forms import CommentForm, ReplyForm
from .models import Comment, Event, Reply, Classification, Sentiment, LLMSuggestion , PromptTemplate
from django.core.cache import cache

logger = logging.getLogger(__name__)
UNCERTAIN_CONFIDENCE = COMMENT_RATE_LIMIT = 5
def event_list(request):
    """(WF-01)."""
    query = request.GET.get("q", "").strip()
    events = Event.objects.filter(status=Event.Status.PUBLISHED).order_by("start_at")
    if query:
        events = events.filter(Q(title__icontains=query) | Q(location__icontains=query))
    context = {"events": events, "query": query}
    if request.headers.get("HX-Request"):
        return render(request, "events/event_results.html", context)
    return render(request, "events/event_list.html", context)

def event_detail(request, pk):
    """(WF-02, WF-03)."""
    event = get_object_or_404(Event, pk=pk, status=Event.Status.PUBLISHED)
    published_replies = Prefetch(
        "replies",
        queryset=Reply.objects.filter(status=Reply.Status.PUBLISHED).order_by("published_at"),
        to_attr="published_replies",
    )
    comments = (
        event.comments.filter(status=Comment.Status.VISIBLE)
        .order_by("created_at")
        .prefetch_related(published_replies)
    )
    return render(request, "events/event_detail.html", {"event": event, "comments": comments, "form": CommentForm()})


@require_POST
def add_comment(request, pk):
    event = get_object_or_404(Event, pk=pk, status=Event.Status.PUBLISHED)
    ip = request.META.get("REMOTE_ADDR","")
    key = f"comment_rate_{ip}"
    cache.add(key, 0,timeout=60)
    count = cache.incr(key)
    if count > COMMENT_RATE_LIMIT:
        return render(request, "events/comment_form.html", {
            "event": event, "form": CommentForm(request.POST), "rate_error": True,
        })
    form = CommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.event = event
        comment.save()
        try:
            label, confidence = classify(comment.content)
            Classification.objects.create(
                comment=comment,
                ml_label=label,
                ml_confidence=confidence,
                model_version=MODEL_NAME,
            )
        except Exception:
            logger.exception("Nie udało się sklasyfikować komentarza %s", comment.pk)
        return render(request, "events/comment_form.html", {
            "event": event, "form": CommentForm(), "success": True,
        })
    return render(request, "events/comment_form.html", {"event": event, "form": form})


@login_required
def moderation_queue(request):
    status = request.GET.get("status", Comment.Status.PENDING)
    drafts = Prefetch(
        "replies",
        queryset=Reply.objects.filter(status=Reply.Status.DRAFT).order_by("created_at"),
        to_attr="drafts",
    )
    comments = (
        Comment.objects.filter(status=status)
        .select_related("event", "classification")
        .prefetch_related(drafts)
    )
    comments = comments.annotate(
        effective_label=Coalesce("classification__final_label", "classification__ml_label"),
        priority=Case(
            When(effective_label="negative", then=Value(0)),
            When(classification__isnull=True, then=Value(1)),
            When(classification__final_label__isnull=True,
                 classification__ml_confidence__lt=UNCERTAIN_CONFIDENCE, then=Value(1)),
            default=Value(2),
            output_field=IntegerField(),
        ),
    ).order_by("priority", "classification__ml_confidence", "created_at")
    sentiment = request.GET.get("sentiment", "")
    if sentiment:
        comments = comments.filter(
            Q(classification__final_label=sentiment)
            | Q(classification__final_label__isnull=True, classification__ml_label=sentiment)
        )
    event_id = request.GET.get("event", "")
    if event_id:
        comments = comments.filter(event_id=event_id)
    return render(request, "events/moderation_queue.html", {
        "comments": comments,
        "status": status,
        "statuses": Comment.Status.choices,
        "sentiment": sentiment,
        "sentiments": Sentiment.choices,
        "form": ReplyForm(),
        "event_id": event_id,
        "events": Event.objects.order_by("-start_at"),
    })

@login_required
@require_POST
def moderate_comment(request, pk, action):
    comment = get_object_or_404(Comment, pk=pk)
    if action == "publish":
        comment.status = Comment.Status.VISIBLE
    elif action == "hide":
        comment.status = Comment.Status.HIDDEN
    else:
        return HttpResponseBadRequest("Nieznana akcja")
    comment.moderated_by = request.user
    comment.moderated_at = timezone.now()
    comment.save()
    return HttpResponse("")

@login_required
@require_POST
def verify_label(request , pk):
    classification = get_object_or_404(Classification, comment__pk= pk)
    label =request.POST.get("label")
    if label not in Sentiment.values:
        return HttpResponseBadRequest("Nieznana etykieta")
    classification.final_label =label
    classification.verified_by = request.user
    classification.verified_at =timezone.now()
    classification.save()
    return render(request, "events/sentiment_label.html", {
        "comment": classification.comment,
        "sentiments": Sentiment.choices,
    })

@login_required
@require_POST
def create_reply(request, pk):
    comment = get_object_or_404(Comment, pk=pk)
    form = ReplyForm(request.POST)
    if form.is_valid():
        reply = form.save(commit=False)
        reply.comment = comment
        reply.author = request.user
        reply.save()
        return render(request, "events/reply_form.html", {
            "comment": comment,"reply":reply,"form": form, "success": True,
        })
    return render(request,"events/reply_form.html",{"comment": comment, "form": form})

@login_required
@require_POST
def publish_reply(request, pk):
    reply = get_object_or_404(Reply, pk=pk)
    reply.status = Reply.Status.PUBLISHED
    reply.published_at = timezone.now()
    reply.save()
    return render(request,"events/reply_form.html",{"comment": reply.comment, "reply": reply})



@login_required
@require_POST
def suggest_ai_reply(request, pk):
    reply = get_object_or_404(Reply, pk=pk)
    template = PromptTemplate.objects.filter(name = "ton" ,is_active = True,).order_by("-version").first()
    suggestion = None
    error= None
    try:
        suggested = suggest_reply(reply.content, template.template_text)
        suggestion = LLMSuggestion.objects.create(
            template = template,
            reply=reply,
            moderator=request.user,
            original_text=reply.content,
            suggested_text=suggested,
            model_name=settings.GEMINI_MODEL_NAME,
        )
    except Exception:
        logger.exception(reply.pk)
        error = "Asystent AI jest chwilowo niedostępny."

    return render(request, "events/ai_suggestion.html", {"reply": reply, "suggestion": suggestion, "error": error})


@login_required
@require_POST
def accept_suggestion(request, pk):
    suggestion = get_object_or_404(LLMSuggestion, pk=pk)
    reply = suggestion.reply
    reply.content = suggestion.suggested_text
    suggestion.accepted = True
    suggestion.save()
    reply.save()
    return (render(request,"events/reply_form.html",{"comment": reply.comment, "reply": reply}))

@login_required
@require_POST
def reject_suggestion(request, pk):
    suggestion = get_object_or_404(LLMSuggestion, pk=pk)
    suggestion.accepted = False
    suggestion.save()
    return HttpResponse("")




