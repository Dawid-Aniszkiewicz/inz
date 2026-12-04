from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Comment, Event, Reply


class PublicViewsTests(TestCase):
    def setUp(self):
        start = timezone.now() + timedelta(days=7)
        self.published = Event.objects.create(
            title="Juwenalia", status=Event.Status.PUBLISHED, start_at=start
        )
        self.draft = Event.objects.create(title="Szkic wydarzenia", start_at=start)

    def test_lista_pokazuje_tylko_opublikowane(self):
        response = self.client.get(reverse("event_list"))
        self.assertContains(response, "Juwenalia")
        self.assertNotContains(response, "Szkic wydarzenia")

    def test_szkic_niedostepny_w_szczegolach(self):
        response = self.client.get(reverse("event_detail", args=[self.draft.pk]))
        self.assertEqual(response.status_code, 404)

    def test_szczegoly_pokazuja_tylko_widoczne_komentarze_i_opublikowane_odpowiedzi(self):
        visible = Comment.objects.create(
            event=self.published, author_nick="Ola", content="Super koncert", status=Comment.Status.VISIBLE
        )
        Comment.objects.create(event=self.published, author_nick="Anon", content="Komentarz oczekujacy")
        Reply.objects.create(comment=visible, content="Dziekujemy!", status=Reply.Status.PUBLISHED)
        Reply.objects.create(comment=visible, content="Szkic odpowiedzi")

        response = self.client.get(reverse("event_detail", args=[self.published.pk]))
        self.assertContains(response, "Super koncert")
        self.assertNotContains(response, "Komentarz oczekujacy")
        self.assertContains(response, "Dziekujemy!")
        self.assertNotContains(response, "Szkic odpowiedzi")