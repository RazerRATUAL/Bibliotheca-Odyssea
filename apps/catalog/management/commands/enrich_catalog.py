from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import threading
from urllib.parse import quote

import requests
from django.core.management.base import BaseCommand

from apps.accounts.models import ActivityLog
from apps.catalog.assistant import normalize_text
from apps.catalog.models import Book


USER_AGENT = "BibliothecaOdyssea/1.0 (UTCN SE Educational Library Project)"
_thread_local = threading.local()


def get_session() -> requests.Session:
    if not hasattr(_thread_local, "session"):
        s = requests.Session()
        s.headers.update({"User-Agent": USER_AGENT})
        _thread_local.session = s
    return _thread_local.session


def clean_query_title(title: str) -> str:
    t = re.sub(r"\b\d+\s*(vol|buc)\.?\b", "", title, flags=re.IGNORECASE)
    t = re.sub(r"\bvol\.?\s*\d+\b", "", t, flags=re.IGNORECASE)
    t = t.replace("…", " ").replace("...", " ")
    t = re.sub(r"[,;:/]+", " ", t)
    return " ".join(t.split()).strip()


def meaningful_tokens(text: str, min_len: int = 3) -> list[str]:
    return [tok for tok in re.findall(r"[a-z0-9]+", normalize_text(text)) if len(tok) >= min_len]


def infer_category(book: Book) -> str:
    room_slug = book.shelf.room.slug if book.shelf and book.shelf.room else ""
    shelf_code = normalize_text(book.shelf.shelf_code) if book.shelf else ""
    t = normalize_text(book.title)
    a = normalize_text(book.author)
    text = f"{t} {a}"

    if room_slug == "mate-info":
        if any(k in text for k in (
            "pascal", "programare", "limbaj", "felix", "lisp", "fortran", "cobol",
            "prolog", "ada", "dbase", "grafica", "inteligenta", "algoritm",
            "calculator", "calculatoare", "dos-pc", "microcalc", "turbo", "assiris",
            "analist", "u-micro", "limbajul 'c'",
        )):
            return "Informatică & Programare"
        if any(k in text for k in ("algebra", "analiza", "geometrie", "matematica", "ecuatii", "trigonometrie")):
            return "Matematică"
        if any(k in text for k in ("fizica", "chimie", "mecanica")):
            return "Fizică & Științe"
        return "Știință & Tehnic"

    if room_slug == "prima-camera":
        if "sus" in shelf_code or any(k in text for k in (
            "biblia", "psaltirea", "acatistier", "evanghelii", "rugaciuni",
            "arsenie", "teofil", "manastiri", "sfantul", "testament", "parintele",
            "duhovnicesti", "porfirie", "nectarie",
        )):
            return "Religie & Spiritualitate"
        return "Basme & Literatură pentru Copii"

    if any(k in text for k in (
        "poezii", "versuri", "eminescu", "blaga", "arghezi", "bacovia",
        "cosbuc", "stanescu", "topirceanu", "labis", "minulescu",
    )):
        return "Poezie"

    if any(k in text for k in (
        "detectiv", "asasin", "complot", "dosar", "crima", "agatha", "christie",
        "wallace", "edgar alan", "poe edgar", "narcejac", "boileau", "simenon",
        "tecuceanu", "capitanul apostolescu", "chirita", "frontul nevazut",
    )):
        return "Roman Polițist & Mister"

    if any(k in text for k in (
        "teatru", "comedii", "dramaturgie", "shakespeare", "moliere", "cehov", "ibsen",
    )):
        return "Teatru & Dramaturgie"

    if any(k in text for k in (
        "dictionar", "indreptar", "enciclopedie", "gramatica", "ghid", "atlas",
        "ortografic", "lexicon",
    )):
        return "Dicționare & Ghiduri"

    if any(k in text for k in (
        "istoria", "istorie", "memorii", "jurnal", "cronica", "biografie",
        "viata lui", "razboi", "revolutia", "panaitescu", "istoric",
    )):
        return "Istorie & Memorii"

    if any(k in text for k in (
        "basme", "povesti", "povestiri", "aventurile", "jules verne", "ispirescu",
        "creanga", "munchhausen", "cuore", "dumas", "karl may", "jack london",
    )):
        return "Basme & Aventură"

    if any(k in a for k in (
        "sadoveanu", "rebreanu", "eliade", "calinescu", "preda", "teodoreanu",
        "slavici", "petrescu", "vlahuta", "delavrancea", "postelnicu", "dumitriu",
        "mitru", "barbu", "galaction", "breban", "buzura", "sorescu", "zamfirescu",
        "agirbiceanu", "goga", "alecsandri", "caragiale", "odobescu", "hasdeu",
        "kogalniceanu", "iorga", "lovinescu", "maiorescu", "stancu", "voiculescu",
    )):
        return "Literatură Română"

    if any(k in a for k in (
        "tolstoi", "dostoievski", "mitchell", "bellow", "allende", "druon",
        "stendhal", "haley", "annunzio", "faulkner", "greene", "mccullers",
        "balzac", "hugo", "dickens", "hemingway", "kafka", "marquez", "zola",
        "flaubert", "mann", "camus", "sartre", "steinbeck", "orwell", "twain",
        "london", "cervantes", "goethe", "puskin", "turgheniev", "gorki",
        "bulgakov", "soljenitin", "stein", "remarque", "hess", "hesse", "eco",
        "borges", "cortazar", "nabokov", "joyce", "woolf", "austen", "bronte",
        "cronin", "maugham", "greene", "huxley", "bradbury", "asimov",
    )):
        return "Literatură Universală"

    return "Literatură & Beletristică"


def enrich_single_book_web(book: Book) -> dict | None:
    session = get_session()
    q_title = clean_query_title(book.title)
    if len(q_title) < 2:
        return None
    q_author = clean_query_title(book.author) if book.author else ""
    title_tokens = meaningful_tokens(q_title, min_len=3)
    author_tokens = meaningful_tokens(q_author, min_len=3)

    if not title_tokens:
        return None

    updates: dict = {}

    # 1) Open Library Search (strict match verification)
    try:
        ol_query = f"{q_title} {q_author}".strip()
        resp = session.get(
            "https://openlibrary.org/search.json",
            params={
                "q": ol_query,
                "limit": 3,
                "fields": "title,author_name,isbn,first_publish_year,cover_i,first_sentence",
            },
            timeout=4,
        )
        if resp.status_code == 200:
            docs = resp.json().get("docs") or []
            for doc in docs:
                doc_title_norm = normalize_text(doc.get("title") or "")
                doc_authors_norm = normalize_text(" ".join(doc.get("author_name") or []))

                # Title match check
                matched_t = sum(1 for tok in title_tokens if tok in doc_title_norm)
                title_ok = (matched_t >= max(1, (len(title_tokens) + 1) // 2)) or (
                    normalize_text(q_title) in doc_title_norm
                )
                if not title_ok:
                    continue

                # Author match check if book has author
                if author_tokens and doc_authors_norm:
                    if not any(atok in doc_authors_norm for atok in author_tokens):
                        continue

                if not book.isbn:
                    isbns = doc.get("isbn") or []
                    for candidate in isbns:
                        clean_isbn = re.sub(r"[^0-9Xx]", "", str(candidate))
                        if len(clean_isbn) in (10, 13):
                            updates["isbn"] = clean_isbn[:32]
                            break

                if book.publication_year is None and doc.get("first_publish_year"):
                    try:
                        yr = int(doc["first_publish_year"])
                        if 1450 <= yr <= 2026:
                            updates["publication_year"] = yr
                    except (TypeError, ValueError):
                        pass

                if not book.cover_image_url and doc.get("cover_i"):
                    updates["cover_image_url"] = f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-L.jpg"

                if not book.description and doc.get("first_sentence"):
                    fs = doc["first_sentence"]
                    if isinstance(fs, list):
                        desc = " ".join(str(x) for x in fs if x).strip()
                    elif isinstance(fs, dict):
                        desc = str(fs.get("value") or "").strip()
                    else:
                        desc = str(fs or "").strip()
                    if desc:
                        updates["description"] = desc[:600]
                break
    except Exception:
        pass

    # 2) Romanian Wikipedia for rich Romanian descriptions (if description still missing)
    if not book.description and "description" not in updates:
        try:
            wiki_query = f"{q_title} {q_author}".strip()
            wsearch = session.get(
                "https://ro.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": wiki_query,
                    "format": "json",
                    "srlimit": 2,
                },
                timeout=4,
            )
            if wsearch.status_code == 200:
                hits = ((wsearch.json().get("query") or {}).get("search")) or []
                strong_title_tokens = [tok for tok in title_tokens if len(tok) >= 4] or title_tokens
                for hit in hits:
                    hit_title = (hit.get("title") or "").strip()
                    hit_norm = normalize_text(hit_title)
                    if not any(tok in hit_norm for tok in strong_title_tokens):
                        continue
                    encoded = quote(hit_title.replace(" ", "_"), safe="")
                    wsum = session.get(
                        f"https://ro.wikipedia.org/api/rest_v1/page/summary/{encoded}",
                        timeout=4,
                    )
                    if wsum.status_code != 200:
                        continue
                    wdata = wsum.json()
                    if wdata.get("type") == "disambiguation":
                        continue
                    extract = (wdata.get("extract") or "").strip()
                    if not extract:
                        continue
                    ext_norm = normalize_text(extract)
                    literary_tag = any(tag in hit_norm for tag in ("(roman)", "(carte)", "(nuvela)", "(piesa)", "(poem)"))
                    if author_tokens and not literary_tag and not any(atok in ext_norm for atok in author_tokens):
                        continue
                    updates["description"] = extract[:600]
                    thumb = ((wdata.get("thumbnail") or {}).get("source")) or ""
                    if thumb and not book.cover_image_url and "cover_image_url" not in updates:
                        updates["cover_image_url"] = thumb[:200]
                    break
        except Exception:
            pass

    return updates or None


class Command(BaseCommand):
    help = "Bulk-enrich Book categories, ISBNs, publication years, descriptions, and cover URLs."

    def add_arguments(self, parser):
        parser.add_argument("--workers", type=int, default=12, help="Number of concurrent web workers.")
        parser.add_argument("--limit", type=int, default=0, help="Optional max number of books for web enrichment.")
        parser.add_argument("--skip-web", action="store_true", help="Only run local smart categorization.")

    def handle(self, *args, **options):
        workers = max(1, min(20, options["workers"]))
        limit = options["limit"]
        skip_web = options["skip_web"]

        # Pass 1: Local Smart Categorization
        all_books = list(Book.objects.select_related("shelf", "shelf__room").all())
        cat_updates = []
        for book in all_books:
            if not book.category:
                book.category = infer_category(book)
                cat_updates.append(book)
        if cat_updates:
            Book.objects.bulk_update(cat_updates, ["category"], batch_size=250)
        self.stdout.write(self.style.SUCCESS(f"Pass 1 (Categorizare locală): {len(cat_updates)} cărți actualizate."))

        if skip_web:
            return

        # Pass 2: Concurrent Free Web Enrichment
        candidates = [
            b for b in all_books
            if not b.isbn or b.publication_year is None or not b.description or not b.cover_image_url
        ]
        if limit > 0:
            candidates = candidates[:limit]

        total = len(candidates)
        self.stdout.write(f"Pass 2 (Open Library + Wikipedia RO): procesare {total} cărți cu {workers} thread-uri...")

        enriched_books: list[Book] = []
        stats = {"isbn": 0, "year": 0, "desc": 0, "cover": 0}
        processed = 0

        with ThreadPoolExecutor(max_workers=workers) as executor:
            future_map = {executor.submit(enrich_single_book_web, book): book for book in candidates}
            batch: list[Book] = []
            for future in as_completed(future_map):
                processed += 1
                book = future_map[future]
                try:
                    updates = future.result()
                except Exception:
                    updates = None

                if updates:
                    for field, val in updates.items():
                        setattr(book, field, val)
                    if "isbn" in updates:
                        stats["isbn"] += 1
                    if "publication_year" in updates:
                        stats["year"] += 1
                    if "description" in updates:
                        stats["desc"] += 1
                    if "cover_image_url" in updates:
                        stats["cover"] += 1
                    batch.append(book)
                    enriched_books.append(book)

                if len(batch) >= 100:
                    Book.objects.bulk_update(
                        batch,
                        ["isbn", "publication_year", "description", "cover_image_url"],
                    )
                    batch.clear()

                if processed % 250 == 0 or processed == total:
                    self.stdout.write(
                        f"  Progres: {processed}/{total} | Îmbogățite: {len(enriched_books)} "
                        f"(ISBN: {stats['isbn']}, Ani: {stats['year']}, Descrieri: {stats['desc']}, Coperți: {stats['cover']})"
                    )

            if batch:
                Book.objects.bulk_update(
                    batch,
                    ["isbn", "publication_year", "description", "cover_image_url"],
                )

        ActivityLog.log(
            None,
            "CATALOG_METADATA_ENRICHED",
            f"Categorii: {len(cat_updates)}, Web îmbogățite: {len(enriched_books)} "
            f"(ISBN={stats['isbn']}, Ani={stats['year']}, Descrieri={stats['desc']}, Coperți={stats['cover']}).",
        )
        self.stdout.write(
            self.style.SUCCESS(
                f"Finalizat! Total cărți îmbogățite web: {len(enriched_books)}/{total}."
            )
        )
