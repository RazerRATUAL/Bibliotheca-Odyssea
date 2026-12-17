import time
from typing import Any
from urllib.parse import quote

import requests


class FreeWebKnowledgeService:
    """Zero-API-key live web knowledge lookup via Wikipedia RO/EN, Open Library, and DuckDuckGo."""

    HEADERS = {"User-Agent": "BibliothecaOdyssea/1.0 (UTCN SE Educational Library Project)"}
    CACHE_TTL_SECONDS = 900  # 15 minutes
    MAX_CACHE_SIZE = 128
    _cache: dict[str, tuple[float, dict[str, Any] | None]] = {}

    @classmethod
    def clear_cache(cls) -> None:
        cls._cache.clear()

    @classmethod
    def lookup(
        cls,
        query: str,
        *,
        book_title: str = "",
        author: str = "",
    ) -> dict[str, Any] | None:
        clean_query = " ".join((query or "").split()).strip()
        if not clean_query and not book_title:
            return None

        search_term = f"{book_title} {author}".strip() if book_title else clean_query
        cache_key = search_term.lower()
        now = time.monotonic()

        cached = cls._cache.get(cache_key)
        if cached and (now - cached[0]) < cls.CACHE_TTL_SECONDS:
            return cached[1]

        google_url = f"https://www.google.com/search?q={quote(search_term + ' carte recenzie')}"
        result = (
            cls._lookup_wikipedia("ro", "Wikipedia RO", search_term, google_url, prefer_literary=bool(book_title))
            or cls._lookup_wikipedia("en", "Wikipedia EN", search_term, google_url, prefer_literary=bool(book_title))
            or cls._lookup_open_library(book_title or search_term, author, google_url)
            or cls._lookup_duckduckgo(search_term, google_url)
        )

        if len(cls._cache) >= cls.MAX_CACHE_SIZE:
            cls._cache.clear()
        cls._cache[cache_key] = (now, result)
        return result

    @classmethod
    def _lookup_wikipedia(
        cls,
        lang: str,
        source_label: str,
        search_term: str,
        google_url: str,
        *,
        prefer_literary: bool = False,
    ) -> dict[str, Any] | None:
        try:
            search_resp = requests.get(
                f"https://{lang}.wikipedia.org/w/api.php",
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": search_term,
                    "format": "json",
                    "srlimit": 4,
                },
                headers=cls.HEADERS,
                timeout=4,
            )
            if search_resp.status_code != 200:
                return None
            query_data = search_resp.json().get("query") or {}
            hits = query_data.get("search") or []
            if not hits:
                suggestion = (query_data.get("searchinfo") or {}).get("suggestion")
                if suggestion:
                    sug_resp = requests.get(
                        f"https://{lang}.wikipedia.org/w/api.php",
                        params={
                            "action": "query",
                            "list": "search",
                            "srsearch": suggestion,
                            "format": "json",
                            "srlimit": 4,
                        },
                        headers=cls.HEADERS,
                        timeout=4,
                    )
                    if sug_resp.status_code == 200:
                        hits = ((sug_resp.json().get("query") or {}).get("search")) or []
            if not hits:
                return None

            if prefer_literary:
                literary_hints = ("(roman)", "(carte)", "(nuvelă)", "(nuvela)", "(novel)", "(book)", "(poem)", "(scriitor)")
                hits = sorted(
                    hits,
                    key=lambda h: 0 if any(tag in (h.get("title") or "").lower() for tag in literary_hints) else 1,
                )

            for hit in hits[:3]:
                title = (hit.get("title") or "").strip()
                if not title:
                    continue
                encoded = quote(title.replace(" ", "_"), safe="")
                extract = ""
                page_title = title
                page_url = f"https://{lang}.wikipedia.org/wiki/{encoded}"
                is_disambig = False

                mw_resp = requests.get(
                    f"https://{lang}.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "prop": "extracts|pageimages|info",
                        "inprop": "url",
                        "exintro": 1,
                        "explaintext": 1,
                        "exchars": 900,
                        "pithumbsize": 400,
                        "titles": title,
                        "format": "json",
                    },
                    headers=cls.HEADERS,
                    timeout=4,
                )
                if mw_resp.status_code == 200:
                    pages = ((mw_resp.json().get("query") or {}).get("pages")) or {}
                    page_list = pages.values() if isinstance(pages, dict) else pages
                    page = next((p for p in page_list if isinstance(p, dict) and "missing" not in p), None)
                    if page:
                        pageprops = page.get("pageprops") or {}
                        candidate_extract = (page.get("extract") or "").strip()
                        lower_ext = candidate_extract.lower()
                        if (
                            "disambiguation" in pageprops
                            or "se poate referi la" in lower_ext
                            or "may refer to" in lower_ext
                        ):
                            is_disambig = True
                        elif candidate_extract:
                            extract = candidate_extract
                            page_title = page.get("title") or title
                            page_url = page.get("fullurl") or page.get("canonicalurl") or page_url

                if is_disambig:
                    continue

                if not extract:
                    sum_resp = requests.get(
                        f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{encoded}",
                        headers=cls.HEADERS,
                        timeout=4,
                    )
                    if sum_resp.status_code != 200:
                        continue
                    data = sum_resp.json()
                    if data.get("type") == "disambiguation":
                        continue
                    extract = (data.get("extract") or "").strip()
                    lower_ext = extract.lower()
                    if not extract or "se poate referi la" in lower_ext or "may refer to" in lower_ext:
                        continue
                    page_title = data.get("title") or page_title
                    page_url = (
                        ((data.get("content_urls") or {}).get("desktop") or {}).get("page")
                        or page_url
                    )

                return {
                    "title": page_title,
                    "summary": cls._trim_summary(extract),
                    "source_name": source_label,
                    "source_url": page_url,
                    "google_search_url": google_url,
                }
        except Exception:
            return None
        return None

    @classmethod
    def _lookup_open_library(
        cls,
        title: str,
        author: str,
        google_url: str,
    ) -> dict[str, Any] | None:
        try:
            params: dict[str, Any] = {"q": title, "limit": 2}
            if author:
                params = {"title": title, "author": author, "limit": 2}
            resp = requests.get(
                "https://openlibrary.org/search.json",
                params=params,
                headers=cls.HEADERS,
                timeout=4,
            )
            if resp.status_code != 200:
                return None
            docs = resp.json().get("docs") or []
            if not docs:
                return None
            doc = docs[0]
            work_key = doc.get("key")
            summary = ""
            if work_key:
                wresp = requests.get(
                    f"https://openlibrary.org{work_key}.json",
                    headers=cls.HEADERS,
                    timeout=4,
                )
                if wresp.status_code == 200:
                    desc = wresp.json().get("description")
                    if isinstance(desc, dict):
                        desc = desc.get("value", "")
                    if isinstance(desc, str):
                        summary = desc.strip()
            if not summary:
                first_sentence = doc.get("first_sentence")
                if isinstance(first_sentence, list) and first_sentence:
                    summary = str(first_sentence[0]).strip()
            if not summary:
                year = doc.get("first_publish_year")
                subjects = ", ".join((doc.get("subject") or [])[:4])
                if year or subjects:
                    summary = f"Publicată inițial în {year or 'an necunoscut'}." + (
                        f" Tematici: {subjects}." if subjects else ""
                    )
            if not summary:
                return None
            return {
                "title": doc.get("title") or title,
                "summary": cls._trim_summary(summary),
                "source_name": "Open Library",
                "source_url": f"https://openlibrary.org{work_key}" if work_key else "https://openlibrary.org",
                "google_search_url": google_url,
            }
        except Exception:
            return None

    @classmethod
    def _lookup_duckduckgo(cls, search_term: str, google_url: str) -> dict[str, Any] | None:
        try:
            resp = requests.get(
                "https://api.duckduckgo.com/",
                params={"q": search_term, "format": "json", "no_html": 1, "skip_disambig": 1},
                headers=cls.HEADERS,
                timeout=4,
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            abstract = (data.get("AbstractText") or "").strip()
            if not abstract:
                return None
            return {
                "title": data.get("Heading") or search_term,
                "summary": cls._trim_summary(abstract),
                "source_name": "DuckDuckGo",
                "source_url": data.get("AbstractURL") or google_url,
                "google_search_url": google_url,
            }
        except Exception:
            return None

    @staticmethod
    def _trim_summary(text: str, max_len: int = 850) -> str:
        paragraphs = [" ".join(p.split()) for p in text.splitlines() if p.strip()]
        clean = "\n\n".join(paragraphs)
        if len(clean) <= max_len:
            return clean
        limit = max(1, max_len - 3)
        cut = clean[:limit].rsplit(" ", 1)[0] or clean[:limit]
        return f"{cut}..."
