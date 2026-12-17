import json
from unittest.mock import MagicMock, patch

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import UserAccount
from apps.borrowing.models import BorrowingRecord
from apps.catalog.models import Book
from apps.catalog.web_knowledge import FreeWebKnowledgeService
from apps.spatial.models import Room, Shelf


class BookAssistantTests(TestCase):
    def setUp(self):
        FreeWebKnowledgeService.clear_cache()
        self.room_bib = Room.objects.create(
            name="BIBLIOTECA",
            slug="biblioteca",
            display_order=1,
        )
        self.room_mate = Room.objects.create(
            name="MATE & INFO",
            slug="mate-info",
            display_order=2,
        )
        self.shelf_12 = Shelf.objects.create(room=self.room_bib, shelf_code="12")
        self.shelf_40 = Shelf.objects.create(room=self.room_bib, shelf_code="40 JOS")
        self.shelf_info = Shelf.objects.create(room=self.room_mate, shelf_code="SUS")

        self.book_baltagul = Book.objects.create(
            shelf=self.shelf_12,
            title="HANUL ANCUTEI, BALTAGUL",
            author="MIHAIL SADOVEANU",
            status=Book.BookStatus.AVAILABLE,
        )
        self.book_eliade = Book.objects.create(
            shelf=self.shelf_40,
            title="MEMORII",
            author="MIRCEA ELIADE",
            status=Book.BookStatus.AVAILABLE,
        )
        self.book_pascal = Book.objects.create(
            shelf=self.shelf_info,
            title="LIMBAJUL TURBO PASCAL",
            author="DOINA RANCEA",
            status=Book.BookStatus.AVAILABLE,
        )
        self.book_borrowed = Book.objects.create(
            shelf=self.shelf_info,
            title="ELEMENTE DE GRAFICA 3-D",
            author="DORIAN DOGARU",
            status=Book.BookStatus.BORROWED,
        )

        self.user = UserAccount.objects.create_user(
            username="reader1",
            email="reader1@test.local",
            password="Password123!",
            role=UserAccount.Role.REGISTERED_USER,
            account_status=UserAccount.AccountStatus.ACTIVE,
            is_active=True,
        )
        BorrowingRecord.objects.create(
            user=self.user,
            book=self.book_borrowed,
            status=BorrowingRecord.BorrowingStatus.ACTIVE,
        )

    def _chat(self, message, history=None):
        return self.client.post(
            reverse("catalog:api_assistant_chat"),
            data=json.dumps({"message": message, "history": history or []}),
            content_type="application/json",
        )

    @patch("apps.catalog.web_knowledge.requests.get", side_effect=Exception("offline"))
    def test_diacritic_insensitive_title_and_author_search(self, _mock_get):
        self.client.force_login(self.user)
        resp = self._chat("Unde găsesc Baltagul?")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "local_rag")
        titles = [b["title"] for b in data["books"]]
        self.assertIn("HANUL ANCUTEI, BALTAGUL", titles)
        first = data["books"][0]
        self.assertEqual(first["room"], "BIBLIOTECA")
        self.assertEqual(first["shelf_code"], "12")
        self.assertIn(str(self.book_baltagul.id), first["explore_3d_url"])

    def test_stats_intent_returns_live_counts(self):
        resp = self._chat("Câte cărți sunt disponibile?")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("4 cărți", data["reply"])
        self.assertIn("3 la raft", data["reply"])
        self.assertIn("BIBLIOTECA: 2", data["reply"])

    def test_rules_intent_mentions_no_due_date_and_one_loan(self):
        resp = self._chat("Care sunt regulile de împrumut?")
        self.assertEqual(resp.status_code, 200)
        reply = resp.json()["reply"]
        self.assertIn("1 împrumut activ", reply)
        self.assertIn("due date", reply.lower())

    def test_recommendations_only_return_available_books(self):
        self.client.force_login(self.user)
        resp = self._chat("Recomandă-mi o carte de informatică")
        self.assertEqual(resp.status_code, 200)
        books = resp.json()["books"]
        self.assertTrue(len(books) >= 1)
        for b in books:
            self.assertEqual(b["status"], "AVAILABLE")
        self.assertIn("LIMBAJUL TURBO PASCAL", [b["title"] for b in books])

    @patch("apps.catalog.web_knowledge.requests.get", side_effect=Exception("offline"))
    def test_shelf_lookup_intent(self, _mock_get):
        self.client.force_login(self.user)
        resp = self._chat("Ce este pe raftul 40 JOS?")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("40 JOS", data["reply"])
        self.assertEqual(data["books"][0]["title"], "MEMORII")

    @patch("apps.catalog.web_knowledge.requests.get")
    def test_synopsis_intent_uses_ro_wikipedia_and_handles_offline(self, mock_get):
        ro_search = MagicMock(status_code=200)
        ro_search.json.return_value = {"query": {"search": [{"title": "Baltagul (roman)"}]}}
        ro_extract = MagicMock(status_code=200)
        ro_extract.json.return_value = {
            "query": {
                "pages": {
                    "12345": {
                        "pageid": 12345,
                        "title": "Baltagul (roman)",
                        "extract": "Baltagul este un roman social scris de Mihail Sadoveanu.",
                        "fullurl": "https://ro.wikipedia.org/wiki/Baltagul_(roman)",
                    }
                }
            }
        }
        mock_get.side_effect = [ro_search, ro_extract]

        resp = self._chat("Despre ce este Baltagul?")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "local_web_rag")
        self.assertIn("Mihail Sadoveanu", data["reply"])
        self.assertEqual(data["web_source"]["source_name"], "Wikipedia RO")
        self.assertIn("google.com/search", data["web_source"]["google_search_url"])

        FreeWebKnowledgeService.clear_cache()
        mock_get.side_effect = Exception("Network unreachable")
        resp2 = self._chat("Spune-mi despre Memorii")
        self.assertEqual(resp2.status_code, 200)
        self.assertIn("MEMORII", resp2.json()["reply"])

    @patch("apps.catalog.web_knowledge.requests.get")
    def test_unknown_book_falls_back_to_live_web_knowledge_and_cache(self, mock_get):
        ro_empty = MagicMock(status_code=200)
        ro_empty.json.return_value = {"query": {"search": []}}
        en_empty = MagicMock(status_code=200)
        en_empty.json.return_value = {"query": {"search": []}}
        ol_empty = MagicMock(status_code=200)
        ol_empty.json.return_value = {"docs": []}
        ddg_ok = MagicMock(status_code=200)
        ddg_ok.json.return_value = {
            "Heading": "Dune (novel)",
            "AbstractText": "Dune is a 1965 epic science fiction novel by Frank Herbert.",
            "AbstractURL": "https://en.wikipedia.org/wiki/Dune_(novel)",
        }
        mock_get.side_effect = [ro_empty, en_empty, ol_empty, ddg_ok]

        resp = self._chat("Cine a scris Dune?")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "local_web_rag")
        self.assertEqual(data["books"], [])
        self.assertIn("Frank Herbert", data["reply"])
        self.assertEqual(data["web_source"]["source_name"], "DuckDuckGo")

        # Second identical lookup should hit in-memory TTL cache (no new requests.get calls)
        call_count_before = mock_get.call_count
        cached = FreeWebKnowledgeService.lookup("dune")
        self.assertIsNotNone(cached)
        self.assertEqual(mock_get.call_count, call_count_before)

    @patch("apps.catalog.web_knowledge.requests.get", side_effect=Exception("offline"))
    @patch("apps.catalog.assistant.requests.post")
    def test_optional_gemini_rag_and_fallback(self, mock_post, _mock_get):
        ok_resp = MagicMock(status_code=200)
        ok_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Găsești Baltagul pe raftul 12 în BIBLIOTECA."}]}}]
        }
        mock_post.return_value = ok_resp

        with patch.dict("os.environ", {"GEMINI_API_KEY": "fake-test-key"}):
            resp = self._chat("Unde găsesc Baltagul?")
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["mode"], "gemini_rag")
            self.assertIn("raftul 12", data["reply"])

            mock_post.side_effect = Exception("API Error")
            resp_fallback = self._chat("Unde găsesc Baltagul?")
            self.assertEqual(resp_fallback.status_code, 200)
            self.assertEqual(resp_fallback.json()["mode"], "local_rag")

    @patch("apps.catalog.web_knowledge.requests.get", side_effect=Exception("offline"))
    def test_validation_and_guest_links(self, _mock_get):
        self.assertEqual(self._chat("").status_code, 400)
        self.assertEqual(self._chat("x" * 501).status_code, 400)

        guest_resp = self._chat("Cărți de Mircea Eliade")
        self.assertEqual(guest_resp.status_code, 200)
        first = guest_resp.json()["books"][0]
        self.assertTrue(first["requires_login"])
        self.assertEqual(first["detail_url"], reverse("accounts:login"))

    @patch("apps.catalog.web_knowledge.requests.get")
    def test_typo_query_cum_e_baltagus_matches_fuzzy_and_returns_rich_wikipedia(self, mock_get):
        ro_search = MagicMock(status_code=200)
        ro_search.json.return_value = {"query": {"search": [{"title": "Baltagul (roman)"}]}}
        ro_extract = MagicMock(status_code=200)
        ro_extract.json.return_value = {
            "query": {
                "pages": {
                    "101": {
                        "pageid": 101,
                        "title": "Baltagul (roman)",
                        "extract": (
                            "Baltagul este un roman social și polițist scris de Mihail Sadoveanu.\n\n"
                            "Vitoria Lipan pornește pe urmele soțului ei, Nechifor Lipan, alături de fiul său Gheorghiță."
                        ),
                        "fullurl": "https://ro.wikipedia.org/wiki/Baltagul_(roman)",
                    }
                }
            }
        }
        mock_get.side_effect = [ro_search, ro_extract]

        resp = self._chat("cum e Baltaguș?")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "local_web_rag")
        self.assertEqual(data["books"][0]["title"], "HANUL ANCUTEI, BALTAGUL")
        self.assertEqual(data["web_source"]["source_name"], "Wikipedia RO")
        self.assertIn("Vitoria Lipan", data["reply"])
        self.assertIn("BIBLIOTECA · Raft 12", data["reply"])
        self.assertIn("carte%20recenzie", data["web_source"]["google_search_url"])

    @patch("apps.catalog.web_knowledge.requests.get")
    def test_merita_citit_triggers_synopsis_and_web_source(self, mock_get):
        ro_search = MagicMock(status_code=200)
        ro_search.json.return_value = {"query": {"search": [{"title": "Baltagul (roman)"}]}}
        ro_extract = MagicMock(status_code=200)
        ro_extract.json.return_value = {
            "query": {
                "pages": {
                    "102": {
                        "pageid": 102,
                        "title": "Baltagul (roman)",
                        "extract": "Baltagul este una dintre capodoperele literaturii române interbelice.",
                        "fullurl": "https://ro.wikipedia.org/wiki/Baltagul_(roman)",
                    }
                }
            }
        }
        mock_get.side_effect = [ro_search, ro_extract]

        resp = self._chat("merită citit Baltagul?")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "local_web_rag")
        self.assertIsNotNone(data["web_source"])
        self.assertIn("BIBLIOTECA · Raft 12", data["reply"])
        self.assertIn("capodoperele literaturii române", data["reply"])

    @patch("apps.catalog.web_knowledge.requests.get")
    def test_direct_single_book_query_returns_web_source_with_catalog_card(self, mock_get):
        ro_search = MagicMock(status_code=200)
        ro_search.json.return_value = {"query": {"search": [{"title": "Baltagul (roman)"}]}}
        ro_extract = MagicMock(status_code=200)
        ro_extract.json.return_value = {
            "query": {
                "pages": {
                    "103": {
                        "pageid": 103,
                        "title": "Baltagul (roman)",
                        "extract": "Roman publicat în 1930 de Mihail Sadoveanu.",
                        "fullurl": "https://ro.wikipedia.org/wiki/Baltagul_(roman)",
                    }
                }
            }
        }
        mock_get.side_effect = [ro_search, ro_extract]

        resp = self._chat("Baltagul")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "local_web_rag")
        self.assertEqual(len(data["books"]), 1)
        self.assertEqual(data["books"][0]["title"], "HANUL ANCUTEI, BALTAGUL")
        self.assertIsNotNone(data["web_source"])
        self.assertIn("raftul 12", data["reply"])
        self.assertIn("Roman publicat în 1930", data["reply"])

    @patch("apps.catalog.web_knowledge.requests.get")
    def test_wikipedia_search_suggestion_fallback_for_typos(self, mock_get):
        first_search = MagicMock(status_code=200)
        first_search.json.return_value = {
            "query": {
                "search": [],
                "searchinfo": {"suggestion": "Baltagul"},
            }
        }
        second_search = MagicMock(status_code=200)
        second_search.json.return_value = {"query": {"search": [{"title": "Baltagul (roman)"}]}}
        mw_extract = MagicMock(status_code=200)
        mw_extract.json.return_value = {
            "query": {
                "pages": {
                    "104": {
                        "pageid": 104,
                        "title": "Baltagul (roman)",
                        "extract": "Roman de Mihail Sadoveanu.",
                        "fullurl": "https://ro.wikipedia.org/wiki/Baltagul_(roman)",
                    }
                }
            }
        }
        mock_get.side_effect = [first_search, second_search, mw_extract]

        result = FreeWebKnowledgeService.lookup("Baltaguș")
        self.assertIsNotNone(result)
        self.assertEqual(result["title"], "Baltagul (roman)")
        self.assertIn("Mihail Sadoveanu", result["summary"])
