import hashlib
import re
from dataclasses import dataclass

from django.utils.text import slugify


@dataclass(frozen=True)
class RoomSpec:
    name: str
    slug: str
    subtitle: str
    icon_name: str
    display_order: int


SHEET_ROOM_MAP: dict[str, RoomSpec] = {
    "BIBLIOTECA": RoomSpec(
        name="BIBLIOTECA",
        slug="biblioteca",
        subtitle="CAMERA PRINCIPALĂ",
        icon_name="local_library",
        display_order=1,
    ),
    "SUFRAGERIE": RoomSpec(
        name="SUFRAGERIE",
        slug="sufragerie",
        subtitle="ZONA CENTRALĂ",
        icon_name="weekend",
        display_order=2,
    ),
    "PRIMA CAMERA - POVEST": RoomSpec(
        name="PRIMA CAMERĂ",
        slug="prima-camera",
        subtitle="LITERATURĂ & BASME",
        icon_name="menu_book",
        display_order=3,
    ),
    "PRIMA CAMERĂ": RoomSpec(
        name="PRIMA CAMERĂ",
        slug="prima-camera",
        subtitle="LITERATURĂ & BASME",
        icon_name="menu_book",
        display_order=3,
    ),
    "PRIMA CAMERA": RoomSpec(
        name="PRIMA CAMERĂ",
        slug="prima-camera",
        subtitle="LITERATURĂ & BASME",
        icon_name="menu_book",
        display_order=3,
    ),
    "MATEMATICA SI INFORMATICA": RoomSpec(
        name="MATE & INFO",
        slug="mate-info",
        subtitle="ȘTIINȚĂ & TEHNIC",
        icon_name="terminal",
        display_order=4,
    ),
    "MATE & INFO": RoomSpec(
        name="MATE & INFO",
        slug="mate-info",
        subtitle="ȘTIINȚĂ & TEHNIC",
        icon_name="terminal",
        display_order=4,
    ),
}

_VOLUME_SUFFIX_RE = re.compile(
    r"(?:\s*[\(\[]?\s*(\d+\s*vol(?:ume|\.)?|vol\.?\s*\d+)\s*[\)\]]?\s*)$",
    re.IGNORECASE,
)
_FLOAT_INT_STR_RE = re.compile(r"^\d+\.0+$")
_SHELF_POSITION_WORDS = {"SUS", "JOS", "FATA", "SPATE"}


def clean_cell(value) -> str:
    """Convert an Excel cell value into a clean, trimmed string."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value).strip()
    text = re.sub(r"\s+", " ", str(value).strip())
    if _FLOAT_INT_STR_RE.match(text):
        return text.split(".", 1)[0]
    return text


def map_sheet_to_room(sheet_name: str, fallback_order: int = 99) -> RoomSpec:
    """Map an Excel sheet name to canonical Room metadata."""
    cleaned = re.sub(r"\s+", " ", (sheet_name or "").strip())
    key = cleaned.upper()
    if key in SHEET_ROOM_MAP:
        return SHEET_ROOM_MAP[key]
    room_slug = slugify(cleaned) or f"camera-{fallback_order}"
    return RoomSpec(
        name=cleaned or f"Cameră {fallback_order}",
        slug=room_slug,
        subtitle="",
        icon_name="menu_book",
        display_order=fallback_order,
    )


def _tokenize_shelf_part(raw_value) -> list[str]:
    text = clean_cell(raw_value)
    if not text:
        return []
    tokens = []
    for tok in text.split():
        if _FLOAT_INT_STR_RE.match(tok):
            tok = tok.split(".", 1)[0]
        upper = tok.upper()
        if upper in _SHELF_POSITION_WORDS or upper.isalnum():
            tokens.append(upper)
        else:
            tokens.append(upper)
    return tokens


def normalize_shelf_code(col_a, col_b, col_c) -> tuple[str, str, str | None]:
    """Normalize shelf code from Col A, B, C and extract physical_note.

    Returns (shelf_code, physical_note, warning_or_none).
    """
    a_tokens = _tokenize_shelf_part(col_a)
    b_tokens = _tokenize_shelf_part(col_b)
    c_tokens = _tokenize_shelf_part(col_c)

    ab_tokens = a_tokens + b_tokens
    physical_note = " ".join(c_tokens)

    if not ab_tokens or all(tok in {"SPATE", "FATA"} for tok in ab_tokens):
        return (
            "NEALOCAT",
            physical_note,
            f"Raft nealocat (A={clean_cell(col_a)!r}, B={clean_cell(col_b)!r}, C={clean_cell(col_c)!r})",
        )

    combined = ab_tokens + c_tokens
    deduped: list[str] = []
    seen_numeric: set[str] = set()
    for tok in combined:
        if tok.isdigit():
            if tok in seen_numeric:
                continue
            seen_numeric.add(tok)
        elif deduped and deduped[-1] == tok:
            continue
        deduped.append(tok)

    shelf_code = re.sub(r"\s+", " ", " ".join(deduped)).strip()
    return shelf_code, physical_note, None


def extract_volume_details(raw_title: str) -> tuple[str, str]:
    """Extract volume info (e.g. '2 vol', 'vol.1') from title while keeping clean title."""
    cleaned = re.sub(r"\s+", " ", clean_cell(raw_title))
    if not cleaned:
        return "", ""
    match = _VOLUME_SUFFIX_RE.search(cleaned)
    if not match:
        return cleaned, ""
    volume = re.sub(r"\s+", " ", match.group(1).strip())
    stripped_title = cleaned[: match.start()].strip(" -,\t")
    if not stripped_title:
        return cleaned, ""
    return stripped_title, volume


def build_legacy_loan_note(col_g, col_h) -> str:
    """Combine Col G (borrower/date) and Col H (extra note, e.g. vol.1) into legacy_loan_note."""
    g = clean_cell(col_g)
    h = clean_cell(col_h)
    if g and h:
        if h.startswith("(") and h.endswith(")"):
            return f"{g} {h}"
        return f"{g} ({h})"
    return g or h


def normalize_key_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).lower()


def compute_excel_row_key(
    room_slug: str,
    shelf_code: str,
    author: str,
    title: str,
    occurrence_idx: int,
) -> str:
    """Compute deterministic SHA-256 key for idempotent Excel re-imports."""
    payload = (
        f"{room_slug}|{shelf_code}|{normalize_key_text(author)}|"
        f"{normalize_key_text(title)}|{occurrence_idx}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
