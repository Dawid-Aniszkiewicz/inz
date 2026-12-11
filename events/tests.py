from datetime import timedelta
import re
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth import get_user_model
from .models import Comment, Event, Reply, Classification, LLMSuggestion , PromptTemplate
from unittest.mock import patch

class PublicViewsTests(TestCase):
    def setUp(self):
        patcher = patch("events.views.classify", return_value=("neutral", 0.9))
        patcher.start()
        self.addCleanup(patcher.stop)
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



class AuthTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="moderator", password="TajneHaslo123!")

    def test_strona_logowania_sie_wyswietla(self):
        response = self.client.get(reverse("login"))
        self.assertContains(response, "Logowanie moderatora")

    def test_zle_haslo_pokazuje_blad(self):
        response = self.client.post(reverse("login"), {"username": "moderator", "password": "zle"})
        self.assertContains(response, "Nieprawidłowy login lub hasło")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_poprawne_logowanie_przekierowuje_i_pokazuje_login(self):
        response = self.client.post(
            reverse("login"), {"username": "moderator", "password": "TajneHaslo123!"}, follow=True
        )
        self.assertContains(response, "Wyloguj")
        self.assertContains(response, "moderator")

    def test_haslo_jest_hashowane(self):
        self.assertNotEqual(self.user.password, "TajneHaslo123!")
        self.assertTrue(self.user.password.startswith("pbkdf2_sha256$"))

    def test_wylogowanie_wymaga_post(self):
        self.client.login(username="moderator", password="TajneHaslo123!")
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.client.post(reverse("logout"))
        self.assertNotIn("_auth_user_id", self.client.session)

class ModerationTests(TestCase):
    def setUp(self):
        self.moderator = get_user_model().objects.create_user(username="moderator", password="TajneHaslo123!")
        self.event = Event.objects.create(
            title="Juwenalia", status=Event.Status.PUBLISHED, start_at=timezone.now() + timedelta(days=7)
        )
        self.pending = Comment.objects.create(event=self.event, author_nick="Ola", content="Kiedy start?")
        self.visible = Comment.objects.create(
            event=self.event, author_nick="Adam", content="Super!", status=Comment.Status.VISIBLE
        )

    def login(self):
        self.client.login(username="moderator", password="TajneHaslo123!")

    def test_panel_wymaga_logowania(self):
        response = self.client.get(reverse("moderation_queue"))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('moderation_queue')}")

    def test_panel_domyslnie_pokazuje_oczekujace(self):
        self.login()
        response = self.client.get(reverse("moderation_queue"))
        self.assertContains(response, "Kiedy start?")
        self.assertNotContains(response, "Super!")

    def test_filtr_statusu(self):
        self.login()
        response = self.client.get(reverse("moderation_queue"), {"status": Comment.Status.VISIBLE})
        self.assertContains(response, "Super!")
        self.assertNotContains(response, "Kiedy start?")

    def test_publikacja_zapisuje_moderatora_i_czas(self):
        self.login()
        response = self.client.post(reverse("moderate_comment", args=[self.pending.pk, "publish"]))
        self.assertEqual(response.status_code, 200)
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Comment.Status.VISIBLE)
        self.assertEqual(self.pending.moderated_by, self.moderator)
        self.assertIsNotNone(self.pending.moderated_at)
        page = self.client.get(reverse("event_detail", args=[self.event.pk]))
        self.assertContains(page, "Kiedy start?")

    def test_ukrycie_komentarza(self):
        self.login()
        self.client.post(reverse("moderate_comment", args=[self.visible.pk, "hide"]))
        self.visible.refresh_from_db()
        self.assertEqual(self.visible.status, Comment.Status.HIDDEN)
        page = self.client.get(reverse("event_detail", args=[self.event.pk]))
        self.assertNotContains(page, "Super!")

    def test_nieznana_akcja(self):
        self.login()
        response = self.client.post(reverse("moderate_comment", args=[self.pending.pk, "usun"]))
        self.assertEqual(response.status_code, 400)
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Comment.Status.PENDING)

    def test_niezalogowany_nie_moze_moderowac(self):
        self.client.post(reverse("moderate_comment", args=[self.pending.pk, "publish"]))
        self.pending.refresh_from_db()
        self.assertEqual(self.pending.status, Comment.Status.PENDING)

    def test_moderacja_wymaga_post(self):
        self.login()
        response = self.client.get(reverse("moderate_comment", args=[self.pending.pk, "publish"]))
        self.assertEqual(response.status_code, 405)

    def test_strona_ma_prawdziwy_token_csrf_dla_htmx(self):
        self.login()
        html = self.client.get(reverse("moderation_queue")).content.decode()
        self.assertRegex(html, r'"X-CSRFToken": "[A-Za-z0-9]{32,}"')


class CommentFormFeedbackTests(TestCase):
    def setUp(self):
        patcher = patch("events.views.classify", return_value=("neutral", 0.9))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.event = Event.objects.create(
            title="Juwenalia", status=Event.Status.PUBLISHED, start_at=timezone.now() + timedelta(days=7)
        )
        self.url = reverse("add_comment", args=[self.event.pk])

    def test_bledny_formularz_pokazuje_komunikat_i_zachowuje_tekst(self):
        response = self.client.post(self.url, {"author_nick": "", "content": "Moja treść"})
        self.assertContains(response, "To pole jest wymagane")
        self.assertContains(response, "Moja treść")

    def test_po_sukcesie_formularz_jest_pusty(self):
        response = self.client.post(self.url, {"author_nick": "Kasia", "content": "Kiedy start?"})
        self.assertContains(response, "Dziękujemy")
        self.assertNotContains(response, "Kiedy start?")

class ClassificationTests(TestCase):
    def setUp(self):
        self.event = Event.objects.create(
            title="Juwenalia", status=Event.Status.PUBLISHED, start_at=timezone.now() + timedelta(days=7)
        )
        self.url = reverse("add_comment", args=[self.event.pk])

    @patch("events.views.classify", return_value=("negative", 0.961))
    def test_nowy_komentarz_dostaje_klasyfikacje(self, mock_classify):
        self.client.post(self.url, {"author_nick": "Ola", "content": "Kolejka była tragiczna"})
        mock_classify.assert_called_once_with("Kolejka była tragiczna")
        classification = Classification.objects.get(comment__author_nick="Ola")
        self.assertEqual(classification.ml_label, "negative")
        self.assertEqual(float(classification.ml_confidence), 0.961)
        self.assertEqual(classification.model_version, "Voicelab/herbert-base-cased-sentiment")
        self.assertIsNone(classification.final_label)

    @patch("events.views.classify", side_effect=RuntimeError("model niedostępny"))
    def test_awaria_klasyfikatora_nie_blokuje_komentarza(self, mock_classify):
        with self.assertLogs("events.views", level="ERROR"):
            response = self.client.post(self.url, {"author_nick": "Ola", "content": "Test"})
        self.assertContains(response, "Dziękujemy")
        self.assertTrue(Comment.objects.filter(author_nick="Ola").exists())
        self.assertFalse(Classification.objects.exists())


class LabelTests(TestCase):
    def setUp(self):
        self.moderator = get_user_model().objects.create_user(username="moderator", password="TajneHaslo123!")
        self.event = Event.objects.create(
            title="Juwenalia", status=Event.Status.PUBLISHED, start_at=timezone.now() + timedelta(days=7)
        )
        self.negative = Comment.objects.create(event=self.event, author_nick="Ola", content="Tragedia")
        self.positive = Comment.objects.create(event=self.event, author_nick="Adam", content="Super")
        self.unclassified = Comment.objects.create(event=self.event, author_nick="Ewa", content="Pytanie")
        self.c_neg = Classification.objects.create(
            comment=self.negative, ml_label="negative", ml_confidence="0.961", model_version="test"
        )
        Classification.objects.create(comment=self.positive, ml_label="positive", ml_confidence="0.990", model_version="test")
        self.client.login(username="moderator", password="TajneHaslo123!")

    def test_panel_pokazuje_etykiete_i_pewnosc(self):
        response = self.client.get(reverse("moderation_queue"))
        self.assertContains(response, "Negatywny · pewność 0,96")
        self.assertContains(response, "Brak klasyfikacji")

    def test_filtr_wydzwieku(self):
        response = self.client.get(reverse("moderation_queue"), {"sentiment": "negative"})
        self.assertContains(response, "Tragedia")
        self.assertNotContains(response, "Super")
        self.assertNotContains(response, "Pytanie")

    def test_korekta_etykiety_zapisuje_moderatora(self):
        response = self.client.post(reverse("verify_label", args=[self.negative.pk]), {"label": "neutral"})
        self.assertContains(response, "zweryfikowano")
        self.c_neg.refresh_from_db()
        self.assertEqual(self.c_neg.final_label, "neutral")
        self.assertEqual(self.c_neg.ml_label, "negative")
        self.assertEqual(self.c_neg.verified_by, self.moderator)
        self.assertIsNotNone(self.c_neg.verified_at)

    def test_filtr_uwzglednia_korekte(self):
        self.client.post(reverse("verify_label", args=[self.negative.pk]), {"label": "neutral"})
        response = self.client.get(reverse("moderation_queue"), {"sentiment": "neutral"})
        self.assertContains(response, "Tragedia")
        response = self.client.get(reverse("moderation_queue"), {"sentiment": "negative"})
        self.assertNotContains(response, "Tragedia")

    def test_nieznana_etykieta(self):
        response = self.client.post(reverse("verify_label", args=[self.negative.pk]), {"label": "zla"})
        self.assertEqual(response.status_code, 400)

    def test_korekta_wymaga_logowania(self):
        self.client.logout()
        self.client.post(reverse("verify_label", args=[self.negative.pk]), {"label": "neutral"})
        self.c_neg.refresh_from_db()
        self.assertIsNone(self.c_neg.final_label)

class ReplyTests(TestCase):
    def setUp(self):
        self.moderator = get_user_model().objects.create_user(username="moderator", password="TajneHaslo123!")
        self.event = Event.objects.create(
            title="Juwenalia", status=Event.Status.PUBLISHED, start_at=timezone.now() + timedelta(days=7)
        )
        self.comment = Comment.objects.create(
            event=self.event, author_nick="Ola", content="Kiedy start?", status=Comment.Status.VISIBLE
        )
        self.client.login(username="moderator", password="TajneHaslo123!")

    def test_utworzenie_szkicu(self):
        response = self.client.post(reverse("create_reply", args=[self.comment.pk]), {"content": "O 18:00."})
        self.assertContains(response, "Szkic")
        self.assertContains(response, f'id="reply-{self.comment.pk}"')
        reply = Reply.objects.get(comment=self.comment)
        self.assertEqual(reply.status, Reply.Status.DRAFT)
        self.assertEqual(reply.author, self.moderator)
        self.assertEqual(reply.content, "O 18:00.")

    def test_szkic_niewidoczny_publicznie(self):
        Reply.objects.create(comment=self.comment, author=self.moderator, content="Tajny szkic")
        page = self.client.get(reverse("event_detail", args=[self.event.pk]))
        self.assertNotContains(page, "Tajny szkic")

    def test_publikacja_odpowiedzi(self):
        reply = Reply.objects.create(comment=self.comment, author=self.moderator, content="O 18:00.")
        response = self.client.post(reverse("publish_reply", args=[reply.pk]))
        self.assertContains(response, "Opublikowana")
        reply.refresh_from_db()
        self.assertEqual(reply.status, Reply.Status.PUBLISHED)
        self.assertIsNotNone(reply.published_at)
        page = self.client.get(reverse("event_detail", args=[self.event.pk]))
        self.assertContains(page, "O 18:00.")

    def test_pusta_odpowiedz_nie_zapisuje_sie(self):
        response = self.client.post(reverse("create_reply", args=[self.comment.pk]), {"content": ""})
        self.assertContains(response, "To pole jest wymagane")
        self.assertFalse(Reply.objects.exists())

    def test_panel_pokazuje_szkic_i_formularz(self):
        other = Comment.objects.create(event=self.event, author_nick="Adam", content="Bez odpowiedzi")
        Reply.objects.create(comment=self.comment, author=self.moderator, content="Mój szkic")
        response = self.client.get(reverse("moderation_queue"), {"status": Comment.Status.VISIBLE})
        self.assertContains(response, "Mój szkic")
        response = self.client.get(reverse("moderation_queue"))
        self.assertContains(response, f'id="reply-{other.pk}"')
        self.assertContains(response, "Zapisz szkic")

    def test_niezalogowany_nie_moze_odpowiadac(self):
        self.client.logout()
        self.client.post(reverse("create_reply", args=[self.comment.pk]), {"content": "Hack"})
        self.assertFalse(Reply.objects.exists())
        reply = Reply.objects.create(comment=self.comment, author=self.moderator, content="Szkic")
        self.client.post(reverse("publish_reply", args=[reply.pk]))
        reply.refresh_from_db()
        self.assertEqual(reply.status, Reply.Status.DRAFT)

    def test_odpowiedzi_wymagaja_post(self):
        reply = Reply.objects.create(comment=self.comment, author=self.moderator, content="Szkic")
        self.assertEqual(self.client.get(reverse("create_reply", args=[self.comment.pk])).status_code, 405)
        self.assertEqual(self.client.get(reverse("publish_reply", args=[reply.pk])).status_code, 405)
class GeminiTests(TestCase):
    def setUp(self):
        self.moderator = get_user_model().objects.create_user(username="moderator", password="TajneHaslo123!")
        self.event = Event.objects.create(
            title="Juwenalia", status=Event.Status.PUBLISHED, start_at=timezone.now() + timedelta(days=7)
        )
        self.comment = Comment.objects.create(
            event=self.event, author_nick="Ola", content="Kiedy start?", status=Comment.Status.VISIBLE
        )
        self.reply = Reply.objects.create(comment=self.comment, author=self.moderator, content="no bedzie o 18")
        self.template = PromptTemplate.objects.create(name="ton", version=1, template_text="Popraw: {tekst}")
        self.client.login(username="moderator", password="TajneHaslo123!")

    @patch("events.views.suggest_reply", return_value="Wydarzenie rozpocznie się o 18:00.")
    def test_sugestia_zapisuje_sie_i_wyswietla(self, mock_suggest):
        response = self.client.post(reverse("suggest_ai_reply", args=[self.reply.pk]))
        self.assertContains(response, "Wydarzenie rozpocznie się o 18:00.")
        mock_suggest.assert_called_once_with("no bedzie o 18", "Popraw: {tekst}")
        suggestion = LLMSuggestion.objects.get()
        self.assertEqual(suggestion.reply, self.reply)
        self.assertEqual(suggestion.template, self.template)
        self.assertEqual(suggestion.moderator, self.moderator)
        self.assertEqual(suggestion.original_text, "no bedzie o 18")
        self.assertIsNone(suggestion.accepted)
        self.reply.refresh_from_db()
        self.assertEqual(self.reply.content, "no bedzie o 18")

    @patch("events.views.suggest_reply", return_value="Nowa wersja")
    def test_uzywa_najnowszej_aktywnej_wersji_szablonu(self, mock_suggest):
        PromptTemplate.objects.create(name="ton", version=2, template_text="Wersja 2: {tekst}")
        PromptTemplate.objects.create(name="ton", version=3, template_text="Wersja 3: {tekst}", is_active=False)
        self.client.post(reverse("suggest_ai_reply", args=[self.reply.pk]))
        mock_suggest.assert_called_once_with("no bedzie o 18", "Wersja 2: {tekst}")

    @patch("events.views.suggest_reply", side_effect=RuntimeError("503 UNAVAILABLE"))
    def test_awaria_gemini_pokazuje_komunikat(self, mock_suggest):
        with self.assertLogs("events.views", level="ERROR"):
            response = self.client.post(reverse("suggest_ai_reply", args=[self.reply.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Asystent AI jest chwilowo niedostępny")
        self.assertFalse(LLMSuggestion.objects.exists())

    def test_przyjecie_sugestii_podmienia_szkic(self):
        suggestion = LLMSuggestion.objects.create(
            template=self.template, reply=self.reply, moderator=self.moderator,
            original_text="no bedzie o 18", suggested_text="Zaczynamy o 18:00.", model_name="test",
        )
        response = self.client.post(reverse("accept_suggestion", args=[suggestion.pk]))
        self.assertContains(response, "Zaczynamy o 18:00.")
        self.reply.refresh_from_db()
        suggestion.refresh_from_db()
        self.assertEqual(self.reply.content, "Zaczynamy o 18:00.")
        self.assertEqual(self.reply.status, Reply.Status.DRAFT)
        self.assertTrue(suggestion.accepted)

    def test_odrzucenie_sugestii_nie_zmienia_szkicu(self):
        suggestion = LLMSuggestion.objects.create(
            template=self.template, reply=self.reply, moderator=self.moderator,
            original_text="no bedzie o 18", suggested_text="Zaczynamy o 18:00.", model_name="test",
        )
        self.client.post(reverse("reject_suggestion", args=[suggestion.pk]))
        self.reply.refresh_from_db()
        suggestion.refresh_from_db()
        self.assertEqual(self.reply.content, "no bedzie o 18")
        self.assertFalse(suggestion.accepted)

    @patch("events.views.suggest_reply", return_value="x")
    def test_niezalogowany_nie_ma_dostepu_do_ai(self, mock_suggest):
        self.client.logout()
        self.client.post(reverse("suggest_ai_reply", args=[self.reply.pk]))
        mock_suggest.assert_not_called()
        self.assertFalse(LLMSuggestion.objects.exists())

    def test_panel_pokazuje_przycisk_ai_przy_szkicu(self):
        response = self.client.get(reverse("moderation_queue"), {"status": Comment.Status.VISIBLE})
        self.assertContains(response, "Popraw z AI")
        self.assertContains(response, f'id="ai-{self.reply.pk}"')


class LlmModuleTests(TestCase):
    @patch("events.llm._client")
    def test_wstawia_szkic_do_szablonu(self, mock_client):
        mock_client.return_value.models.generate_content.return_value.text = "  Poprawiony tekst.  "
        from .llm import suggest_reply
        with self.settings(GEMINI_API_KEY="testowy"):
            result = suggest_reply("szkic", "Popraw: {tekst}")
        self.assertEqual(result, "Poprawiony tekst.")
        kwargs = mock_client.return_value.models.generate_content.call_args.kwargs
        self.assertEqual(kwargs["contents"], "Popraw: szkic")

    def test_brak_klucza_daje_czytelny_blad(self):
        from .llm import suggest_reply
        with self.settings(GEMINI_API_KEY=""):
            with self.assertRaises(RuntimeError):
                suggest_reply("szkic", "Popraw: {tekst}")

from django.db import IntegrityError, transaction

class ConstraintTests(TestCase):
    def test_koniec_wydarzenia_przed_poczatkiem_odrzucony(self):
        start = timezone.now()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Event.objects.create(title="Zle daty", start_at=start, end_at=start - timedelta(hours=1))
        Event.objects.create(title="Bez konca", start_at=start)
        Event.objects.create(title="Dobre daty", start_at=start, end_at=start + timedelta(hours=2))
        self.assertEqual(Event.objects.count(), 2)

    def test_pewnosc_poza_przedzialem_odrzucona(self):
        event = Event.objects.create(title="Juwenalia", start_at=timezone.now())
        comment = Comment.objects.create(event=event, author_nick="x", content="y")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Classification.objects.create(comment=comment, ml_label="positive", ml_confidence="1.500",
                                          model_version="t")
        Classification.objects.create(comment=comment, ml_label="positive", ml_confidence="1.000",
                                      model_version="t")
        self.assertEqual(Classification.objects.count(), 1)

class QueueOrderTests(TestCase):
    def setUp(self):
        self.moderator = get_user_model().objects.create_user(username="moderator", password="TajneHaslo123!")
        start = timezone.now() + timedelta(days=7)
        self.event = Event.objects.create(title="Juwenalia", status=Event.Status.PUBLISHED, start_at=start)
        self.other_event = Event.objects.create(title="Koncert", status=Event.Status.PUBLISHED, start_at=start)
        self.client.login(username="moderator", password="TajneHaslo123!")

    def make(self, text, label=None, confidence=None, final=None, event=None):
        comment = Comment.objects.create(event=event or self.event, author_nick="x", content=text)
        if label:
            Classification.objects.create(
                comment=comment, ml_label=label, ml_confidence=confidence, model_version="test", final_label=final
            )
        return comment

    def order(self, response):
        return [c.content for c in response.context["comments"]]

    def test_negatywne_i_niepewne_najpierw(self):
        self.make("pewny pozytyw", "positive", "0.990")
        self.make("niepewny neutralny", "neutral", "0.550")
        self.make("negatyw", "negative", "0.950")
        self.make("bez klasyfikacji")
        self.make("pewny neutralny", "neutral", "0.950")
        response = self.client.get(reverse("moderation_queue"))
        order = self.order(response)
        self.assertEqual(order[0], "negatyw")
        self.assertEqual(set(order[1:3]), {"niepewny neutralny", "bez klasyfikacji"})
        self.assertEqual(set(order[3:]), {"pewny pozytyw", "pewny neutralny"})

    def test_korekta_moderatora_zmienia_kolejnosc(self):
        self.make("model mowi negatyw, moderator neutral", "negative", "0.900", final="neutral")
        self.make("pewny pozytyw", "positive", "0.990")
        self.make("prawdziwy negatyw", "negative", "0.800")
        order = self.order(self.client.get(reverse("moderation_queue")))
        self.assertEqual(order[0], "prawdziwy negatyw")

    def test_wsrod_negatywnych_najpierw_mniej_pewne(self):
        self.make("negatyw pewny", "negative", "0.990")
        self.make("negatyw niepewny", "negative", "0.600")
        order = self.order(self.client.get(reverse("moderation_queue")))
        self.assertEqual(order[:2], ["negatyw niepewny", "negatyw pewny"])

    def test_filtr_po_wydarzeniu(self):
        self.make("o juwenaliach")
        self.make("o koncercie", event=self.other_event)
        response = self.client.get(reverse("moderation_queue"), {"event": self.other_event.pk})
        self.assertEqual(self.order(response), ["o koncercie"])
        self.assertContains(response, f'value="{self.other_event.pk}" selected')
        response = self.client.get(reverse("moderation_queue"), {"event": ""})
        self.assertEqual(len(self.order(response)), 2)

from django.core.cache import cache


class RateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        patcher = patch("events.views.classify", return_value=("neutral", 0.9))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.event = Event.objects.create(
            title="Juwenalia", status=Event.Status.PUBLISHED, start_at=timezone.now() + timedelta(days=7)
        )
        self.url = reverse("add_comment", args=[self.event.pk])

    def test_szosty_komentarz_w_minucie_odrzucony(self):
        for i in range(5):
            response = self.client.post(self.url, {"author_nick": "Spamer", "content": f"wpis {i}"})
            self.assertContains(response, "Dziękujemy")
        response = self.client.post(self.url, {"author_nick": "Spamer", "content": "wpis 6"})
        self.assertContains(response, "Za dużo komentarzy")
        self.assertEqual(Comment.objects.count(), 5)

    def test_limit_liczony_osobno_dla_kazdego_ip(self):
        for i in range(5):
            self.client.post(self.url, {"author_nick": "A", "content": f"a{i}"}, REMOTE_ADDR="10.0.0.1")
        response = self.client.post(self.url, {"author_nick": "B", "content": "b"}, REMOTE_ADDR="10.0.0.2")
        self.assertContains(response, "Dziękujemy")
        self.assertEqual(Comment.objects.count(), 6)