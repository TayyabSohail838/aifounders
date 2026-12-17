"""Free web research: search, read pages, and check that quotes are real.

Search uses Tavily's free tier when a key is set, otherwise DuckDuckGo
(no key needed). Pages are read with plain HTTP; nothing is rendered."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from .config import settings

USER_AGENT = (
    "Mozilla/5.0 (compatible; ProoflineResearchBot/1.0; +https://github.com/) "
    "AppleWebKit/537.36 (KHTML, like Gecko)"
)
MAX_PAGE_BYTES = 1_500_000
SKIP_DOMAINS = {"youtube.com", "www.youtube.com", "facebook.com", "www.facebook.com",
                "instagram.com", "www.instagram.com", "tiktok.com", "x.com", "twitter.com",
                "pinterest.com", "linkedin.com", "www.linkedin.com"}


def domain_of(url: str) -> str:
    host = urlparse(url).hostname or ""
    return host.removeprefix("www.")


async def search(query: str, max_results: int = 5, tavily_key: str = "") -> list[dict]:
    """Return [{url, title, snippet}]. Never raises: an empty list means no results."""
    if settings.llm_mode == "fake":
        from . import fake_llm

        return fake_llm.search_results(query)
    key = tavily_key or settings.tavily_api_key
    if key:
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.post(
                    "https://api.tavily.com/search",
                    headers={"Authorization": f"Bearer {key}"},
                    json={"query": query, "max_results": max_results, "search_depth": "basic"},
                )
            resp.raise_for_status()
            return [
                {"url": r["url"], "title": r.get("title", ""), "snippet": r.get("content", "")[:500]}
                for r in resp.json().get("results", [])
                if r.get("url")
            ]
        except Exception:
            pass  # fall through to DuckDuckGo
    return await asyncio.to_thread(_ddg, query, max_results)


def _ddg(query: str, max_results: int) -> list[dict]:
    try:
        from ddgs import DDGS

        rows = DDGS().text(query, max_results=max_results)
    except Exception:
        return []
    return [
        {"url": r.get("href", ""), "title": r.get("title", ""), "snippet": (r.get("body") or "")[:500]}
        for r in rows or []
        if r.get("href", "").startswith("http")
    ]


def _is_public_host(host: str) -> bool:
    """Block private, loopback and link-local targets (SSRF guard)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


async def fetch_text(url: str, client: httpx.AsyncClient) -> str:
    """Readable text of a page, or '' if it can't be read safely and quickly."""
    if settings.llm_mode == "fake":
        from . import fake_llm

        return fake_llm.page_text(url)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return ""
    if parsed.hostname in SKIP_DOMAINS or url.lower().endswith((".pdf", ".zip", ".mp4")):
        return ""
    if not await asyncio.to_thread(_is_public_host, parsed.hostname):
        return ""
    try:
        async with client.stream("GET", url, headers={"User-Agent": USER_AGENT,
                                                     "Accept": "text/html"},
                                 timeout=9, follow_redirects=True) as resp:
            if resp.status_code >= 400 or "html" not in resp.headers.get("content-type", ""):
                return ""
            chunks, size = [], 0
            async for chunk in resp.aiter_bytes():
                chunks.append(chunk)
                size += len(chunk)
                if size > MAX_PAGE_BYTES:
                    break
            html = b"".join(chunks).decode(resp.encoding or "utf-8", errors="ignore")
    except Exception:
        return ""
    return html_to_text(html)


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside", "form",
                     "svg", "iframe", "button"]):
        tag.decompose()
    blocks = []
    for el in soup.find_all(["h1", "h2", "h3", "p", "li", "td", "blockquote"]):
        text = " ".join(el.get_text(" ", strip=True).split())
        if len(text) >= 40 or el.name in ("h1", "h2", "h3"):
            blocks.append(text)
    text = "\n".join(dict.fromkeys(blocks))  # drop repeated blocks, keep order
    return text[:20000]


_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if len(w) > 3}


def best_excerpt(text: str, focus: str, budget: int = 1800) -> str:
    """The chunks of a page most related to the assumption, within a size budget.
    Keeps prompts small, which matters on free-tier token limits."""
    if len(text) <= budget:
        return text
    focus_words = _tokens(focus)
    paragraphs: list[str] = []
    for p in text.split("\n"):
        if not p.strip():
            continue
        if len(p) <= 500:
            paragraphs.append(p)
            continue
        # A long paragraph (an abstract, a wall of text) is split at sentence ends,
        # otherwise it is larger than the budget and would be dropped whole.
        piece = ""
        for sentence in re.split(r"(?<=[.!?])\s+", p):
            if piece and len(piece) + len(sentence) > 450:
                paragraphs.append(piece.strip())
                piece = ""
            piece += sentence[:500] + " "
        if piece.strip():
            paragraphs.append(piece.strip())
    chunks: list[str] = []
    current = ""
    for p in paragraphs:
        if len(current) + len(p) > 500 and current:
            chunks.append(current)
            current = ""
        current += p + "\n"
    if current:
        chunks.append(current)
    scored = sorted(
        enumerate(chunks),
        key=lambda ic: -(len(_tokens(ic[1]) & focus_words) + (0.5 if ic[0] == 0 else 0)),
    )
    picked: list[tuple[int, str]] = []
    used = 0
    for idx, chunk in scored:
        if used + len(chunk) > budget:
            continue
        picked.append((idx, chunk))
        used += len(chunk)
    return "\n…\n".join(c.strip() for _, c in sorted(picked))


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[‘’'`\"“”]", "", text)
    text = re.sub(r"[^a-z0-9%$€£.,]+", " ", text)
    return " ".join(text.split())


def quote_in_source(quote: str, source_text: str) -> bool:
    """True if the quote really appears in the text the model was shown.

    Exact match after normalising, or one contiguous run covering 85% of it
    (tolerates small punctuation changes, not invented text). A quote that skips
    words with "…" passes only if every part of it is on the page."""
    parts = [p for p in re.split(r"\s*(?:\.\.\.|…)\s*", quote) if len(_normalize(p)) >= 12]
    if len(parts) > 1:
        return all(quote_in_source(p, source_text) for p in parts)
    q, s = _normalize(quote), _normalize(source_text)
    if not q or len(q) < 12:
        return False
    if q in s:
        return True
    match = SequenceMatcher(None, s, q, autojunk=False).find_longest_match(0, len(s), 0, len(q))
    return match.size >= 0.85 * len(q)


def relevance(text: str, focus: str) -> float:
    """How many of the focus words a search result mentions (cheap ranking)."""
    words = _tokens(focus)
    return float(len(_tokens(text) & words)) if words else 0.0


async def studies(query: str, max_results: int = 2) -> list[dict]:
    """Research papers with abstracts from OpenAlex (free, no key).

    Web search for niche markets returns mostly vendor pages; studies give the
    statistics an assumption actually rests on. Returns [{url, title, snippet, text}].
    Well-cited papers are preferred; duplicates (preprint + journal) are merged."""
    if settings.llm_mode == "fake":
        return []
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get("https://api.openalex.org/works", params={
                "search": query, "per-page": 8, "filter": "has_abstract:true,publication_year:>2009",
                "select": "id,doi,title,publication_year,abstract_inverted_index,cited_by_count"})
        resp.raise_for_status()
        works = resp.json().get("results", [])
    except Exception:
        return []
    out, titles = [], set()
    for rank, w in sorted(enumerate(works), key=lambda iw: (iw[1].get("cited_by_count", 0) < 5, iw[0])):
        title = (w.get("title") or "").strip()
        key = title.lower()[:80]
        if not title or key in titles:
            continue
        titles.add(key)
        inv = w.get("abstract_inverted_index") or {}
        words = sorted((p, word) for word, ps in inv.items() for p in ps)
        abstract = " ".join(word for _, word in words)
        if len(abstract) < 200:
            continue
        year, cites = w.get("publication_year"), w.get("cited_by_count", 0)
        out.append({
            "url": w.get("doi") or w.get("id"),
            "title": f"{title} ({year}, cited {cites}×)",
            "snippet": abstract[:300],
            "text": abstract[:6000],
        })
        if len(out) >= max_results:
            break
    return out
