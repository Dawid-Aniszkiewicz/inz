from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render

from .models import Comment, Event, Reply

def event_list(request):
    """(WF-01)."""
    events = Event.objects.filter(status=Event.Status.PUBLISHED).order_by("start_at")
    return render(request, "events/event_list.html", {"events": events})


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
    return render(request, "events/event_detail.html", {"event": event, "comments": comments})