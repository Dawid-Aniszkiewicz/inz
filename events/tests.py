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

    def test_tylko_opublikowane(self):
        response = self.client.get(reverse("event_list"))
        self.assertContains(response, "Juwenalia")
        self.assertNotContains(response, "Szkic wydarzenia")

    def test_szkic_szczegoly(self):
        response = self.client.get(reverse("event_detail", args=[self.draft.pk]))
        self.assertEqual(response.status_code, 404)

    def test_tylko_widoczne_i_opublikowane_odpowiedzi(self):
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

    def test_dodanie_komentarza_trafia_do_moderacji(self):
        url = reverse("add_comment", args=[self.published.pk])
        response = self.client.post(url, {"author_nick": "Kasia", "content": "Kiedy start?"})
        self.assertContains(response, "Dziękujemy")
        comment = Comment.objects.get(author_nick="Kasia")
        self.assertEqual(comment.status, Comment.Status.PENDING)
        self.assertEqual(comment.event, self.published)

    def test_pusty_komentarz_nie_zapisuje_sie(self):
        url = reverse("add_comment", args=[self.published.pk])
        response = self.client.post(url, {"author_nick": "", "content": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Comment.objects.count(), 0)

    def test_nie_mozna_komentowac_szkicu(self):
        url = reverse("add_comment", args=[self.draft.pk])
        response = self.client.post(url, {"author_nick": "Kasia", "content": "Test"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Comment.objects.count(), 0)

    def test_formularz_nie_przyjmuje_zwyklego_wejscia(self):
        url = reverse("add_comment", args=[self.published.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 405)

    def test_wyszukiwanie_po_tytule_i_miejscu(self):
        Event.objects.create(
            title="Koncert jesienny", location="Aula Kortowo",
            status=Event.Status.PUBLISHED, start_at=timezone.now() + timedelta(days=3),
        )
        response = self.client.get(reverse("event_list"), {"q": "juwen"})
        self.assertContains(response, "Juwenalia")
        self.assertNotContains(response, "Koncert jesienny")

        response = self.client.get(reverse("event_list"), {"q": "kortowo"})
        self.assertContains(response, "Koncert jesienny")
        self.assertNotContains(response, "Juwenalia")

    def test_wyszukiwanie_nie_pokazuje_szkicow(self):
        response = self.client.get(reverse("event_list"), {"q": "szkic"})
        self.assertNotContains(response, "Szkic wydarzenia")

    def test_htmx_dostaje_sam_fragment_listy(self):
        response = self.client.get(reverse("event_list"), {"q": "juwen"}, headers={"HX-Request": "true"})
        self.assertContains(response, "Juwenalia")
        self.assertNotContains(response, "<html")