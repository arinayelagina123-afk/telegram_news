import hashlib
import unicodedata
from collections.abc import Sequence
from typing import Protocol, TypeVar
from urllib.parse import urlsplit, urlunsplit

from langdetect import DetectorFactory, LangDetectException, detect

DetectorFactory.seed = 0
MIN_LANG_TEXT = 20


class NewsLike(Protocol):
    id: str
    title: str
    summary: str
    source: str
    raw_text: str | None


class KeywordLike(Protocol):
    word: str


NewsItemT = TypeVar("NewsItemT", bound=NewsLike)


def filter_raw_text(
    raw_text: str | None, keywords: Sequence[KeywordLike | str]
) -> list[str]:
    """Return keywords that occur in the supplied text."""
    if not raw_text:
        return []

    text = raw_text.casefold()
    result: list[str] = []
    for keyword in keywords:
        word = keyword if isinstance(keyword, str) else keyword.word
        word = word.strip()
        if word and word.casefold() in text:
            result.append(word)
    return result


def _language(item: NewsLike) -> str | None:
    text = " ".join(part for part in (item.title, item.summary, item.raw_text) if part)
    if sum(char.isalnum() for char in text) < MIN_LANG_TEXT:
        return None
    try:
        return detect(text).lower()
    except LangDetectException:
        return None


def filter_news(
    items: Sequence[NewsItemT],
    *,
    languages: list[str] | None = None,
    sources: list[str] | None = None,
    keywords: Sequence[KeywordLike | str] | None = None,
) -> list[NewsItemT]:
    """Keep news matching language, source, and keyword rules."""
    languages = [] if languages is None else languages
    sources = [] if sources is None else sources

    allowed_languages = {lang.strip().lower() for lang in languages if lang.strip()}
    allowed_sources = {name.strip().casefold() for name in sources if name.strip()}

    result = []
    for item in items:
        if allowed_sources and item.source.casefold() not in allowed_sources:
            continue
        if allowed_languages and _language(item) not in allowed_languages:
            continue
        if keywords:
            text = " ".join(
                part for part in (item.title, item.summary, item.raw_text) if part
            )
            if not filter_raw_text(text, keywords):
                continue
        result.append(item)
    return result


def exists_new(raw_text: str | None, news: Sequence[NewsLike]) -> bool:
    if not raw_text:
        return False
    normalized = raw_text.strip().casefold()
    return any((new.raw_text or "").strip().casefold() == normalized for new in news)


def normalize_url(url: str) -> str:
    """Normalize a news URL while retaining meaningful query parameters."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if (
        scheme not in ("http", "https")
        or not parts.hostname
        or parts.username
        or parts.password
    ):
        raise ValueError(f"Некорректный URL новости: {url!r}")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError(f"Некорректный URL новости: {url!r}") from exc

    host = parts.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    if port and (scheme, port) not in (("http", 80), ("https", 443)):
        host = f"{host}:{port}"
    return urlunsplit((scheme, host, parts.path or "/", parts.query, ""))


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_content(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).lower()
    words = "".join(char if char.isalnum() else " " for char in normalized).split()
    return " ".join(words)


def title_hash(title: str) -> str:
    return _sha256(normalize_content(title))


def content_hash(raw_text: str | None, summary: str) -> str:
    return _sha256(normalize_content(raw_text or summary))


def news_id(
    kind: str,
    source_url: str,
    *,
    url: str | None = None,
    external_id: str | int | None = None,
) -> str:
    """Build a stable identifier from a site URL or external source ID."""
    if kind not in ("site", "tg"):
        raise ValueError(f"Неизвестный тип источника: {kind!r}")
    if kind == "site" and url:
        return f"site:{_sha256(normalize_url(url))}"
    key = str(external_id).strip() if external_id is not None else ""
    if not key:
        raise ValueError("Для ID новости нужен URL или внешний ID")
    if kind == "tg":
        channel = urlsplit(normalize_url(source_url)).path.strip("/").split("/")[-1]
        return f"tg:{channel}:{key}"
    payload = f"{normalize_url(source_url)}\n{key}"
    return f"{kind}:{_sha256(payload)}"
