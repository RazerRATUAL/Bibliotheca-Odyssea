import difflib
import os
import re
import unicodedata
from typing import Any

import requests
from django.db.models import Count, Q
from django.urls import reverse

from apps.accounts.models import UserAccount
from apps.borrowing.models import BorrowingRecord
from apps.catalog.models import Book
from apps.catalog.web_knowledge import FreeWebKnowledgeService
from apps.spatial.models import Room, Shelf


STOP_WORDS = {
    "a", "ai", "al", "ale", "am", "are", "as", "au", "avem", "ba", "ca", "care",
    "ce", "cea", "cel", "cele", "cu", "da", "de", "despre", "din", "doar", "e",
    "este", "eu", "fost", "gasesc", "gasim", "in", "la", "le", "li", "lor", "lui",
    "ma", "mai", "me", "mea", "mei", "meu", "mi", "ne", "ni", "noi", "nu", "o",
    "pe", "pentru", "poti", "prin", "sa", "sau", "se", "si", "sunt", "te", "ti",
    "un", "una", "unde", "unei", "unui", "va", "voi", "vreau", "vreo", "the",
    "and", "for", "with", "about", "find", "book", "books", "carte", "carti",
    "cartile", "cartea", "informatii", "detalii", "spune", "spune-mi", "spunemi",
    "recomanda", "recomanda-mi", "recomandami", "recomandare", "sugestie",
    "rezumat", "cine", "scris", "autor", "autorul", "titlu", "raft", "raftul",
    "camera", "cum", "ii", "merita", "citit", "buna", "faina", "interesanta",
    "parere", "recenzie", "review", "zi", "zimi", "povesteste", "explica",
    "actiunea", "personaje", "personajele", "teme",
}

TOPIC_EXPANSIONS = {
    "informatica": ["informatica", "programare", "pascal", "algoritm", "felix", "lisp", "fortran", "cobol", "dbase", "calculator"],
    "programare": ["programare", "pascal", "algoritm", "lisp", "fortran", "cobol", "prolog", "ada"],
    "matematica": ["matematica", "algebra", "analiza", "geometrie", "fizica"],
    "poezie": ["poezii", "versuri", "eminescu", "blaga", "arghezi", "bacovia", "stanescu"],
    "basme": ["basme", "povesti", "povestiri", "ispire", "creanga", "grimm", "andersen"],
    "detectiv": ["detectiv", "politist", "asasin", "dosar", "crima", "complot", "agatha"],
    "politist": ["detectiv", "asasin", "dosar", "complot", "agatha", "simenon"],
    "istorie": ["istorie", "istoria", "romanilor", "vlad", "stefan", "batalia"],
    "religie": ["biblia", "psaltirea", "rugaciuni", "evanghelii", "arsenie", "parintele", "manastiri"],
}


def normalize_text(value: str) -> str:
    """Lowercase and strip Romanian/Unicode diacritics for resilient matching."""
    if not value:
        return ""
    replacements = {
        "ș": "s", "ş": "s", "ț": "t", "ţ": "t",
        "ă": "a", "â": "a", "î": "i",
        "Ș": "s", "Ş": "s", "Ț": "t", "Ţ": "t",
        "Ă": "a", "Â": "a", "Î": "i",
    }
    for src, dst in replacements.items():
        value = value.replace(src, dst)
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_text).strip().lower()


def extract_tokens(query: str) -> list[str]:
    norm = normalize_text(query)
    raw_tokens = re.findall(r"[a-z0-9]{2,}", norm)
    return [t for t in raw_tokens if t not in STOP_WORDS]


class BookAssistantService:
    """Hybrid Catalog RAG + Free Live Web Knowledge (Wikipedia/OpenLibrary/DDG) + optional Gemini/Ollama."""

    @classmethod
    def answer(cls, *, user, message: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        clean_msg = (message or "").strip()
        norm_msg = normalize_text(clean_msg)
        history = history or []

        intent = cls._detect_intent(norm_msg)
        books: list[Book] = []
        web_source: dict[str, Any] | None = None
        reply = ""
        suggestions: list[str] = [
            "Despre ce este Baltagul?",
            "Cine a fost Mircea Eliade?",
            "Recomandă-mi o carte de informatică",
            "Câte cărți sunt disponibile?",
        ]

        if intent == "greeting":
            total = Book.objects.count()
            available = Book.objects.filter(status=Book.BookStatus.AVAILABLE).count()
            reply = (
                f"Salut! Sunt Asistentul Cărți AI pentru Bibliotheca Odyssea. "
                f"Cunosc toate cele {total} cărți din catalog ({available} disponibile la raft) "
                "și pot căuta live pe Wikipedia & Open Library informații despre orice carte sau autor!"
            )
        elif intent == "rules":
            reply = (
                "Regulile Bibliotecii Odyssea:\n"
                "• Maxim 1 împrumut activ per utilizator la un moment dat.\n"
                "• 1 exemplar fizic per titlu — dacă o carte este împrumutată, trebuie restituită înainte de un nou împrumut.\n"
                "• Nu există termen limită (due date) impus pe împrumuturi.\n"
                "• Conturile noi pornesc în starea PENDING și necesită aprobarea Administratorului.\n"
                "• Folosește butonul 3D de pe orice carte pentru a evidenția raftul fizic în vizualizatorul Three.js."
            )
            suggestions = [
                "Ce am împrumutat acum?",
                "Câte cărți sunt disponibile?",
                "Recomandă-mi o carte disponibilă",
            ]
        elif intent == "stats":
            reply = cls._build_stats_reply()
            suggestions = [
                "Cărți în MATE & INFO",
                "Recomandă-mi o carte de literatură",
                "Care sunt regulile de împrumut?",
            ]
        elif intent == "my_loan":
            reply, books = cls._build_my_loan_reply(user)
        elif intent == "shelf_or_room":
            reply, books = cls._handle_shelf_or_room_query(norm_msg)
        elif intent == "recommend":
            reply, books = cls._handle_recommendation(norm_msg)
        elif intent == "synopsis":
            reply, books, web_source = cls._handle_synopsis_query(clean_msg, norm_msg)
        else:
            reply, books, web_source = cls._handle_catalog_search(clean_msg, norm_msg)

        serialized_books = [cls._serialize_book(b, user=user) for b in books]

        mode = "local_web_rag" if web_source else "local_rag"
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        ollama_url = os.environ.get("OLLAMA_URL", "").strip()

        if api_key and intent not in ("rules", "my_loan"):
            gemini_reply = cls._try_gemini_synthesis(
                api_key=api_key,
                user_message=clean_msg,
                fallback_reply=reply,
                books=serialized_books,
                web_source=web_source,
                history=history,
            )
            if gemini_reply:
                reply = gemini_reply
                mode = "gemini_rag"
        elif ollama_url and intent not in ("rules", "my_loan"):
            ollama_reply = cls._try_ollama_synthesis(
                ollama_url=ollama_url,
                user_message=clean_msg,
                fallback_reply=reply,
                books=serialized_books,
                web_source=web_source,
            )
            if ollama_reply:
                reply = ollama_reply
                mode = "ollama_rag"

        return {
            "reply": reply,
            "mode": mode,
            "books": serialized_books,
            "web_source": web_source,
            "suggestions": suggestions,
        }

    @staticmethod
    def _detect_intent(norm_msg: str) -> str:
        if any(p in norm_msg for p in ("ce am imprumutat", "imprumutul meu", "cartea mea", "ce carti am imprumutat")):
            return "my_loan"
        if any(p in norm_msg for p in ("reguli", "cum imprumut", "termen", "due date", "limita", "cum restitui", "aprobare cont")):
            return "rules"
        if any(p in norm_msg for p in ("cate carti", "statistici", "total carti", "cate rafturi", "cate disponibile", "cate imprumutate")):
            return "stats"
        if any(p in norm_msg for p in ("recomanda", "recomandare", "ce sa citesc", "sugestie", "sugereaza")):
            return "recommend"
        if any(
            p in norm_msg
            for p in (
                "cum e", "cum ii", "cum este", "merita", "e buna", "e faina",
                "e interesanta", "zi-mi", "zimi", "povesteste", "explica",
                "actiunea", "personaje", "teme", "parere", "recenzie", "review",
                "despre", "rezumat", "informatii", "detalii", "cine a scris",
                "cine a fost", "cine este", "ce este", "spune-mi", "spunemi",
            )
        ):
            return "synopsis"
        if re.search(r"\b(raft|raftul|rafturi)\b", norm_msg) or (
            any(r in norm_msg for r in ("biblioteca", "sufragerie", "prima camera", "mate", "info"))
            and len(extract_tokens(norm_msg)) <= 3
        ):
            return "shelf_or_room"
        if norm_msg in ("salut", "buna", "hello", "hi", "hey", "ajutor", "help") or "ce poti face" in norm_msg:
            return "greeting"
        return "search"

    @staticmethod
    def _build_stats_reply() -> str:
        total = Book.objects.count()
        available = Book.objects.filter(status=Book.BookStatus.AVAILABLE).count()
        borrowed = Book.objects.filter(status=Book.BookStatus.BORROWED).count()
        unavailable = Book.objects.filter(status=Book.BookStatus.UNAVAILABLE).count()
        shelves_count = Shelf.objects.count()
        rooms = Room.objects.annotate(book_total=Count("shelves__books")).order_by("display_order", "name")
        room_lines = ", ".join(f"{r.name}: {r.book_total}" for r in rooms)
        return (
            f"Catalogul are {total} cărți pe {shelves_count} rafturi ({available} la raft, "
            f"{borrowed} împrumutate activ, {unavailable} indisponibile / note vechi).\n"
            f"Distribuție pe camere: {room_lines}."
        )

    @staticmethod
    def _build_my_loan_reply(user) -> tuple[str, list[Book]]:
        if not user or not user.is_authenticated or user.account_status != UserAccount.AccountStatus.ACTIVE:
            return (
                "Autentifică-te cu un cont activ pentru a vedea împrumutul tău curent și pentru a putea împrumuta cărți.",
                [],
            )
        active = (
            BorrowingRecord.objects.filter(user=user, status=BorrowingRecord.BorrowingStatus.ACTIVE)
            .select_related("book", "book__shelf", "book__shelf__room")
            .first()
        )
        if not active:
            return ("Nu ai niciun împrumut activ în acest moment. Poți împrumuta o carte disponibilă din catalog.", [])
        return (
            f"Ai împrumutată cartea „{active.book.title}” din data de {active.borrow_date:%d.%m.%Y}. "
            "O poți restitui din Catalog sau din pagina Urmărire Împrumuturi.",
            [active.book],
        )

    @classmethod
    def _handle_shelf_or_room_query(cls, norm_msg: str) -> tuple[str, list[Book]]:
        shelves = list(Shelf.objects.select_related("room").all())
        matched_shelf = None
        for shelf in shelves:
            code_norm = normalize_text(shelf.shelf_code)
            if code_norm and re.search(rf"\b{re.escape(code_norm)}\b", norm_msg):
                matched_shelf = shelf
                break

        if matched_shelf:
            qs = Book.objects.filter(shelf=matched_shelf).select_related("shelf", "shelf__room")
            total = qs.count()
            avail = qs.filter(status=Book.BookStatus.AVAILABLE).count()
            return (
                f"Pe raftul {matched_shelf.shelf_code} din camera {matched_shelf.room.name} sunt {total} cărți ({avail} la raft). Iată câteva exemple:",
                list(qs[:6]),
            )

        for room in Room.objects.all():
            rnorm = normalize_text(room.name)
            if (
                rnorm in norm_msg
                or (room.slug == "mate-info" and any(k in norm_msg for k in ("mate", "info", "informatica")))
                or (room.slug == "prima-camera" and "prima" in norm_msg)
            ):
                qs = Book.objects.filter(shelf__room=room).select_related("shelf", "shelf__room")
                total = qs.count()
                avail = qs.filter(status=Book.BookStatus.AVAILABLE).count()
                return (
                    f"Camera {room.name} conține {total} cărți ({avail} disponibile la raft). Iată câteva titluri disponibile:",
                    list(qs.filter(status=Book.BookStatus.AVAILABLE)[:6]),
                )

        reply, books, _ = cls._handle_catalog_search(norm_msg, norm_msg)
        return reply, books

    @classmethod
    def _handle_recommendation(cls, norm_msg: str) -> tuple[str, list[Book]]:
        tokens = extract_tokens(norm_msg)
        expanded: list[str] = []
        for tok in tokens:
            expanded.extend(TOPIC_EXPANSIONS.get(tok, [tok]))

        qs = Book.objects.filter(status=Book.BookStatus.AVAILABLE).select_related("shelf", "shelf__room")
        if expanded:
            q_obj = Q()
            for kw in expanded[:12]:
                q_obj |= (
                    Q(title__icontains=kw)
                    | Q(author__icontains=kw)
                    | Q(category__icontains=kw)
                    | Q(shelf__room__name__icontains=kw)
                )
            matched = list(qs.filter(q_obj)[:5])
            if matched:
                return ("Iată câteva recomandări disponibile acum la raft care se potrivesc cererii tale:", matched)

        return ("Iată 5 cărți disponibile acum la raft din colecția bibliotecii:", list(qs.order_by("?")[:5]))

    @classmethod
    def _handle_synopsis_query(cls, clean_msg: str, norm_msg: str) -> tuple[str, list[Book], dict[str, Any] | None]:
        tokens = extract_tokens(norm_msg)
        topic_query = " ".join(tokens) if tokens else clean_msg
        books = cls._search_ranked_books(clean_msg, norm_msg, limit=4)

        if not books:
            web_source = FreeWebKnowledgeService.lookup(topic_query)
            if web_source:
                return (
                    f"{web_source['summary']}\n\n"
                    "(Notă: nu am găsit acest titlu în catalogul fizic al bibliotecii.)",
                    [],
                    web_source,
                )
            return (
                "Nu am găsit această carte în catalogul bibliotecii și nici informații online. Încearcă un alt titlu sau autor.",
                [],
                None,
            )

        top = books[0]
        loc = f"{top.shelf.room.name} · Raft {top.shelf.shelf_code}" if top.shelf else "Nealocat"
        local_desc = (top.description or "").strip()

        # Prefer matching Wikipedia/OpenLibrary for the user's specific topic if asking about an author ("Mircea Eliade"),
        # otherwise look up the matched book title + author.
        is_author_query = bool(tokens and normalize_text(top.author) and all(t in normalize_text(top.author) for t in tokens))
        if is_author_query:
            web_source = FreeWebKnowledgeService.lookup(top.author)
        else:
            web_source = FreeWebKnowledgeService.lookup(topic_query, book_title=top.title, author=top.author)

        header_parts = [f"„{top.title}” — {top.display_author} ({loc}, status: {top.get_status_display()})."]
        if top.volume_details:
            header_parts.append(f"Detalii volum: {top.volume_details}.")
        if top.publication_year:
            header_parts.append(f"An publicare: {top.publication_year}.")
        header = " ".join(header_parts)

        if web_source:
            return (f"{header}\n\n{web_source['summary']}", books, web_source)
        if local_desc:
            return (
                f"{header}\n\nDespre carte: {local_desc[:420]}{'...' if len(local_desc) > 420 else ''}",
                books,
                None,
            )
        return (
            f"{header} Nu există un rezumat salvat local; poți încerca și „Îmbogățește metadate API” din pagina cărții.",
            books,
            None,
        )

    @classmethod
    def _handle_catalog_search(cls, clean_msg: str, norm_msg: str) -> tuple[str, list[Book], dict[str, Any] | None]:
        scored = cls._search_ranked_books_with_scores(clean_msg, norm_msg, limit=6)
        books = [b for _, b in scored]
        tokens = extract_tokens(norm_msg)
        if not books:
            web_source = FreeWebKnowledgeService.lookup(" ".join(tokens) if tokens else clean_msg)
            if web_source:
                return (
                    f"Nu am găsit cartea în catalogul fizic, dar am găsit informații online:\n{web_source['summary']}",
                    [],
                    web_source,
                )
            return (
                "Nu am găsit nicio carte potrivită în catalog. Încearcă după un cuvânt din titlu, numele autorului (ex: Eliade, Sadoveanu) sau codul raftului (ex: 40 JOS).",
                [],
                None,
            )

        top_score, top_book = scored[0]
        same_work = len(books) > 1 and (
            normalize_text(books[0].title) == normalize_text(books[1].title)
            or any(w in normalize_text(books[1].title) for w in normalize_text(books[0].title).split() if len(w) >= 4)
        )
        is_specific_title = bool(tokens) and any(
            t in normalize_text(top_book.title) for t in tokens if len(t) >= 4
        )
        clear_top_match = len(books) == 1 or (top_score >= 30 and (same_work or is_specific_title))

        web_source: dict[str, Any] | None = None
        if clear_top_match:
            web_source = FreeWebKnowledgeService.lookup(
                " ".join(tokens) if tokens else clean_msg,
                book_title=top_book.title,
                author=top_book.author,
            )

        if len(books) == 1:
            b = books[0]
            loc = f"camera {b.shelf.room.name}, raftul {b.shelf.shelf_code}" if b.shelf else "raft nealocat"
            base = f"Am găsit „{b.title}” ({b.display_author}) în {loc}. Status curent: {b.get_status_display()}."
            reply = f"{base}\n\n{web_source['summary']}" if web_source else base
            return (reply, books, web_source)

        base = f"Am găsit {len(books)} potriviri relevante în catalog (poți deschide detaliile sau sări direct în 3D):"
        reply = f"{base}\n\n{web_source['summary']}" if web_source else base
        return (reply, books, web_source)

    @classmethod
    def _search_ranked_books(cls, clean_msg: str, norm_msg: str, limit: int = 6) -> list[Book]:
        return [b for _, b in cls._search_ranked_books_with_scores(clean_msg, norm_msg, limit=limit)]

    @classmethod
    def _search_ranked_books_with_scores(
        cls, clean_msg: str, norm_msg: str, limit: int = 6
    ) -> list[tuple[int, Book]]:
        tokens = extract_tokens(norm_msg)
        if not tokens:
            return []

        q_filter = Q()
        for tok in tokens[:6]:
            q_filter |= (
                Q(title__icontains=tok)
                | Q(author__icontains=tok)
                | Q(category__icontains=tok)
                | Q(isbn__icontains=tok)
                | Q(shelf__shelf_code__icontains=tok)
                | Q(shelf__room__name__icontains=tok)
            )
        candidates = list(Book.objects.select_related("shelf", "shelf__room").filter(q_filter)[:160])
        loaded_all = False
        if not candidates and len(tokens[0]) >= 3:
            candidates = list(Book.objects.select_related("shelf", "shelf__room").all()[:2500])
            loaded_all = True

        phrase = " ".join(tokens)
        scored: list[tuple[int, Book]] = []
        for book in candidates:
            t_norm = normalize_text(book.title)
            a_norm = normalize_text(book.author)
            c_norm = normalize_text(book.category)
            s_norm = normalize_text(book.shelf.shelf_code) if book.shelf else ""
            r_norm = normalize_text(book.shelf.room.name) if book.shelf else ""
            haystack = f"{t_norm} {a_norm} {c_norm} {s_norm} {r_norm}"

            score = 0
            if phrase and phrase in t_norm:
                score += 40
            if phrase and phrase in a_norm:
                score += 35
            matched_tokens = 0
            for tok in tokens:
                if tok in t_norm:
                    score += 14
                    matched_tokens += 1
                elif tok in a_norm:
                    score += 12
                    matched_tokens += 1
                elif tok in haystack:
                    score += 6
                    matched_tokens += 1
            if matched_tokens == len(tokens):
                score += 20
            if score > 0 and book.status == Book.BookStatus.AVAILABLE:
                score += 2
            if score > 0:
                scored.append((score, book))

        long_tokens = [t for t in tokens if len(t) >= 4]
        if not scored and long_tokens:
            all_books = candidates if loaded_all else list(
                Book.objects.select_related("shelf", "shelf__room").all()[:2500]
            )
            for book in all_books:
                title_words = re.findall(r"[a-z0-9]{3,}", normalize_text(book.title))
                author_words = re.findall(r"[a-z0-9]{3,}", normalize_text(book.author))
                fuzzy_score = 0
                for tok in long_tokens:
                    best_title = max(
                        (difflib.SequenceMatcher(None, tok, w).ratio() for w in title_words),
                        default=0.0,
                    )
                    if best_title >= 0.72:
                        fuzzy_score += int(round(best_title * 20))
                        continue
                    best_author = max(
                        (difflib.SequenceMatcher(None, tok, w).ratio() for w in author_words),
                        default=0.0,
                    )
                    if best_author >= 0.72:
                        fuzzy_score += int(round(best_author * 18))
                if fuzzy_score > 0 and book.status == Book.BookStatus.AVAILABLE:
                    fuzzy_score += 2
                if fuzzy_score > 0:
                    scored.append((fuzzy_score, book))

        scored.sort(key=lambda item: (-item[0], item[1].title))
        return scored[:limit]

    @staticmethod
    def _try_gemini_synthesis(
        *,
        api_key: str,
        user_message: str,
        fallback_reply: str,
        books: list[dict[str, Any]],
        web_source: dict[str, Any] | None,
        history: list[dict[str, Any]],
    ) -> str:
        model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

        books_context = "\n".join(
            f"- {b['title']} | {b['author']} | {b['room']} · Raft {b['shelf_code']} | {b['status_display']}"
            for b in books
        ) or "Nicio carte potrivită găsită în catalog."
        web_ctx = f"\nSursă Web ({web_source['source_name']}): {web_source['summary']}" if web_source else ""
        recent_hist = "\n".join(
            f"{'Utilizator' if h.get('role') == 'user' else 'Asistent'}: {str(h.get('text', ''))[:200]}"
            for h in history[-4:]
        )

        prompt = (
            "Ești Asistentul Cărți AI pentru Bibliotheca Odyssea. Răspunde concis în limba română (maxim 4 fraze). "
            "Folosește DOAR cărțile reale de mai jos pentru locații și disponibilitate; nu inventa rafturi sau due date.\n\n"
            f"Context local:\n{fallback_reply}{web_ctx}\n\n"
            f"Cărți relevante:\n{books_context}\n\n"
            f"Istoric:\n{recent_hist}\n\n"
            f"Întrebare: {user_message}"
        )
        try:
            resp = requests.post(endpoint, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=8)
            if resp.status_code != 200:
                return ""
            candidates = resp.json().get("candidates") or []
            if not candidates:
                return ""
            parts = (candidates[0].get("content") or {}).get("parts") or []
            return "".join(p.get("text", "") for p in parts).strip()
        except Exception:
            return ""

    @staticmethod
    def _try_ollama_synthesis(
        *,
        ollama_url: str,
        user_message: str,
        fallback_reply: str,
        books: list[dict[str, Any]],
        web_source: dict[str, Any] | None,
    ) -> str:
        model = os.environ.get("OLLAMA_MODEL", "llama3.2").strip() or "llama3.2"
        endpoint = f"{ollama_url.rstrip('/')}/api/generate"
        books_context = "\n".join(
            f"- {b['title']} ({b['author']}) -> {b['room']} · {b['shelf_code']} [{b['status_display']}]"
            for b in books
        )
        web_ctx = f"\nInfo Web ({web_source['source_name']}): {web_source['summary']}" if web_source else ""
        prompt = (
            "Răspunde concis în română (max 4 fraze) pe baza acestor date reale din bibliotecă:\n"
            f"{fallback_reply}{web_ctx}\n{books_context}\nÎntrebare: {user_message}"
        )
        try:
            resp = requests.post(endpoint, json={"model": model, "prompt": prompt, "stream": False}, timeout=8)
            if resp.status_code != 200:
                return ""
            return (resp.json().get("response") or "").strip()
        except Exception:
            return ""

    @staticmethod
    def _serialize_book(book: Book, *, user=None) -> dict[str, Any]:
        room_name = book.shelf.room.name if book.shelf else "Fără cameră"
        shelf_code = book.shelf.shelf_code if book.shelf else "NEALOCAT"
        is_active_user = bool(
            user
            and user.is_authenticated
            and user.account_status == UserAccount.AccountStatus.ACTIVE
        )
        return {
            "id": str(book.id),
            "title": book.title,
            "author": book.display_author,
            "room": room_name,
            "shelf_code": shelf_code,
            "status": book.status,
            "status_display": book.get_status_display(),
            "volume_details": book.volume_details,
            "description_snippet": (book.description[:140] + "...") if len(book.description) > 140 else book.description,
            "detail_url": reverse("catalog:book_detail", args=[book.id]) if is_active_user else reverse("accounts:login"),
            "explore_3d_url": (f"{reverse('spatial:explore_3d')}?book={book.id}") if is_active_user else reverse("accounts:login"),
            "requires_login": not is_active_user,
        }
