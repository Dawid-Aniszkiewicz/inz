from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch, Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST
import logging
from .classifier import MODEL_NAME, classify


from .forms import CommentForm, ReplyForm
from .models import Comment, Event, Reply , Classification , Sentiment

logger = logging.getLogger(__name__)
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
        .order_by("created_at")
        .prefetch_related(drafts)
    )
    sentiment = request.GET.get("sentiment", "")
    if sentiment:
        comments = comments.filter(
            Q(classification__final_label=sentiment)
            | Q(classification__final_label__isnull=True, classification__ml_label=sentiment)
        )
    return render(request, "events/moderation_queue.html", {
        "comments": comments,
        "status": status,
        "statuses": Comment.Status.choices,
        "sentiment": sentiment,
        "sentiments": Sentiment.choices,
        "form": ReplyForm(),
    })

@login_required
@require_POST
def moderate_comment(request, pk, action):
    comment = get_object_or_404(Comment, pk=pk)
    if action == "publish":
        comment.status = Comment.Status.VISIBLE
    elif action == "hide":
        comment.status = "hidden"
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

