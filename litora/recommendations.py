"""Evidence patterns and canonical publication links."""
import re
from urllib.parse import parse_qs,urlsplit

_METHOD = re.compile(r"\b(?:we (?:introduce|propose|present|develop|derive|design|release)|our (?:method|architecture|framework|approach)|new (?:method|architecture|framework|algorithm)|technical report)\b", re.I)
_EVIDENCE = re.compile(r"\b(?:benchmark|experiment|evaluation|ablation|generalization|state[- ]of[- ]the[- ]art|compared (?:with|to)|baseline|theorem|proof|we (?:prove|show|demonstrate|evaluate))\w*\b", re.I)
_IMPACT = re.compile(r"\b(?:foundation model|first (?:open|unified|large-scale)|new (?:architecture|paradigm|benchmark)|technical report|scaling law|state[- ]of[- ]the[- ]art|new (?:training|learning) (?:recipe|paradigm)|formal guarantee)\b", re.I)
_WEAK = re.compile(r"\b(?:prompt engineering|using (?:the )?chatgpt api|small pilot study|marketing|press release)\b", re.I)
_METRIC = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|fps\b|ms\b|gb\b|×|x\b)", re.I)


def arxiv_id(value) -> str:
    match = re.fullmatch(r"((?:\d{4}\.\d{4,5}|[a-z][\w.-]+/\d{7}))(?:v\d+)?", str(value or "").strip().lower())
    return match.group(1) if match else ""


def publication_link(value) -> tuple[str, str] | None:
    """Canonical durable IDs, not arbitrary URLs or lookalike domains."""
    if not value:
        return None
    try:
        url = urlsplit(str(value))
        host = url.hostname
    except ValueError:
        return None
    if url.scheme not in ("http", "https") or url.username or url.password:
        return None
    if host in {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}:
        aid = arxiv_id(re.sub(r"^/(?:abs|pdf|html)/", "", url.path).removesuffix(".pdf"))
        return ("arxiv", aid) if aid else None
    if host == "openreview.net" and url.path in {"/forum", "/pdf"}:
        oid = parse_qs(url.query).get("id", [""])[0]
        return ("openreview", oid) if re.fullmatch(r"[A-Za-z0-9_-]+", oid) else None
    if host in {"doi.org", "dx.doi.org"}:
        doi = url.path.lstrip("/").casefold()
        return ("doi", doi) if re.fullmatch(r"10\.\d{4,9}/\S+", doi) else None
    return None


def publication_url(key: tuple[str, str]) -> str:
    kind, value = key
    return {"arxiv": "https://arxiv.org/abs/", "openreview": "https://openreview.net/forum?id=", "doi": "https://doi.org/"}[kind] + value

