"""Low-latency web search via the Tavily Search API."""

import re
from urllib.parse import urlparse

import httpx

from config import SEARCH_MAX_RESULTS, SEARCH_TIMEOUT
from groq_key import load_key_optional

TAVILY_URL = "https://api.tavily.com/search"
SEARCH_DEPTH = "ultra-fast"
NEWS_SEARCH_DEPTH = "fast"
_NEWS_SOURCES = [
    "nvidia.com", "reuters.com", "apnews.com", "bloomberg.com",
    "cnbc.com", "bbc.com", "theguardian.com", "nytimes.com", "ft.com",
    "theverge.com", "techcrunch.com", "tomshardware.com", "pcgamer.com",
]
_NEWS_QUERY = re.compile(
    r"\b(news|headlines|breaking|recent developments|latest developments)\b",
    re.IGNORECASE,
)

_TLDS = {
    "com","br","org","net","gov","edu","co","uk","io","app","info",
    "www","pt","en","es","m"
}

_DISPLAY_NAMES = {
    "wikipedia": "Wikipédia",
    "uol": "UOL",
    "globo": "Globo",
    "g1": "G1",
    "bbc": "BBC",
    "folha": "Folha",
    "estadao": "Estadão",
    "cnn": "CNN",
    "britannica": "Britannica",
}


def _clear_text(text):
    """Remove invisible characters and normalize whitespace."""

    text = re.sub(r"【[^】]*】", "", text or "")
    text = re.sub(r"[\u202f\u00a0\u200b]", " ", text)
    text = text.replace("\u2011", "-")
    return re.sub(r"\s+", " ", text).strip()


def _name_of_site(url):
    """mundoeducacao.uol.com.br -> UOL, pt.wikipedia.org -> Wikipedia"""

    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return ""

    parts = [p for p in host.split(".") if p and p not in _TLDS]
    if not parts:
        return ""

    base = parts[-1]
    return _DISPLAY_NAMES.get(base, base.capitalize())


def _search_parameters(query):
    """Use a recency window for news requests while keeping factual lookup broad."""

    payload = {
        "query": query.strip(),
        "search_depth": SEARCH_DEPTH,
        "max_results": SEARCH_MAX_RESULTS,
        "include_answer": "basic",
        "include_raw_content": False,
        "include_images": False,
        "language": "en",
    }

    if _NEWS_QUERY.search(query):
        payload["topic"] = "news"
        payload["time_range"] = "week"
        payload["filter_by_published_date"] = True
        payload["search_depth"] = NEWS_SEARCH_DEPTH
        payload["include_domains"] = _NEWS_SOURCES
        payload["include_domains_mode"] = "restrict"

    return payload


def tool_search_web(query=""):
    if not query or not query.strip():
        return {"success": False, "error": "No query was provided."}

    key = load_key_optional("TAVILY_API_KEY")
    if not key:
        return {
            "success": False,
            "error": (
                "Tavily search is not configured. Add TAVILY_API_KEY to "
                "~/.config/jarvisb/env or the user service environment."
            ),
        }

    payload = _search_parameters(query)
    timeout = SEARCH_TIMEOUT if SEARCH_TIMEOUT is not None else 12

    try:
        response = httpx.post(
            TAVILY_URL,
            json=payload,
            headers={"Authorization": f"Bearer {key}"},
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as error:
        code = error.response.status_code
        message = (
            "Tavily rejected the API key." if code == 401 else
            "Tavily rate limit reached." if code == 429 else
            f"Tavily search failed (HTTP {code})."
        )
        return {"success": False, "error": message}
    except httpx.RequestError as error:
        return {"success": False, "error": f"I couldn't reach Tavily: {error}."}
    except (ValueError, TypeError):
        return {"success": False, "error": "Tavily returned invalid JSON."}

    results = []
    names = []
    for item in (data.get("results") or [])[:SEARCH_MAX_RESULTS]:
        url = item.get("url") or ""
        site = _name_of_site(url)
        results.append({
            "title": _clear_text(item.get("title", "")),
            "url": url,
            "site": site,
            "published_date": item.get("published_date"),
        })
        if site and site not in names:
            names.append(site)

    answer = _clear_text(data.get("answer", ""))
    if not answer:
        return {"success": False, "error": "Tavily returned no answer."}

    return {
        "success": True,
        "response": answer,
        "fontes": names[:3],
        "resultados": results[:3],
    }
