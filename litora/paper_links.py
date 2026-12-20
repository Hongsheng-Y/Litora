"""Click-only links evidenced by publication metadata or an authorized local PDF."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from . import reading_shelf as shelf
from .external_sources import is_github_url
from .recommendations import arxiv_id, publication_link, publication_url

_DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]", re.I | re.ASCII)
_LOCAL_SUFFIXES = {"local", "localhost", "localdomain", "internal", "lan", "home", "onion", "test", "invalid", "example"}
_REPO = re.compile(r"/([a-z\d](?:[a-z\d-]{0,37}[a-z\d])?)/([a-z\d_.-]{1,100})/?", re.I | re.ASCII)
_GITHUB_PAGES = re.compile(r"[a-z\d-]+\.github\.io", re.I | re.ASCII)
_GITHUB_ROUTES = set("about account apps collections contact enterprise events explore features github integrations issues login marketplace new notifications orgs organizations pricing pulls search security settings site sponsors topics trending users".split())
_PROJECT = r"project(?:[ -](?:page|website|site|homepage))?|home[ -]?page"
_CODE = r"(?:source\s+)?code(?:\s+(?:repository|and data))?|(?:github\s+)?repository|github\s+repo"
_NAMED_URL = re.compile(
    rf"(?:^|(?<=[.!?])\s+|(?<=\n))[ \t]*(?:our\s+)?(?P<label>{_PROJECT}|{_CODE})"
    r"(?:\s*[:：–—-]\s*|\s+(?:(?:is|are)\s+)?(?:publicly\s+)?available\s+(?:at|on)\s+)"
    r"(?P<url>https://[^\s<>\"']+)", re.I,
)
_REFERENCES = re.compile(r"\s*(?:(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s+)?(?:references(?: and notes)?|bibliography|works cited)\s*[:.]?\s*", re.I)
_FRONT_PAGES = 2


def _https(url):
    # Syntax checks only: no DNS resolution or fetching, including for GitHub Pages.
    if not isinstance(url, str) or not 1 <= len(url) <= 2048 or any(
        c.isspace() or c in "\\<>\"'" or unicodedata.category(c).startswith("C") for c in url
    ):
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if (parts.scheme == "https" and len(host) <= 253 and _DOMAIN.fullmatch(host)
                and host.rsplit(".", 1)[-1] not in _LOCAL_SUFFIXES
                and parts.netloc.lower() in {host, host + ":443"}):
            return parts
    except ValueError:
        pass
    return None


def _github(url):
    parts = _https(url)
    if parts is None or parts.netloc.lower() != "github.com" or parts.query or parts.fragment:
        return None
    match = _REPO.fullmatch(parts.path)
    if match:
        owner, repo = match.groups()
        repo = repo.removesuffix(".git")
        if owner.lower() not in _GITHUB_ROUTES and repo.strip("."):
            return f"https://github.com/{owner}/{repo}"
    return None


def _project(url):
    parts = _https(url)
    if (parts is not None and not publication_link(url) and not parts.path.lower().endswith(".pdf")
            and (not is_github_url(url) or _GITHUB_PAGES.fullmatch(parts.hostname))
            and not (parts.hostname == "huggingface.co" and parts.path.startswith("/papers/"))):
        return url
    return None


def _named_link(label, url):
    if re.fullmatch(_PROJECT, label, re.I):
        return "project_url", _project(url)
    if re.fullmatch(_CODE, label, re.I):
        return "github_url", _github(url)
    return None, None


def _standalone_label(text, label):
    # A link labelled only “Code” may be embedded in a sentence about prior work.
    # Require the label to be a standalone item within the containing PDF line.
    chunks = re.split(r"(?<=[.!?])\s+|[|•｜]", text)
    cleaned = (re.sub(r"^[^\w]+|[^\w]+$", "", chunk).casefold() for chunk in chunks)
    return label.casefold() in cleaned


def _text_links(text):
    for match in _NAMED_URL.finditer(text):
        url = match["url"].rstrip(".,;:!?)]}").replace("\N{NON-BREAKING HYPHEN}", "-")
        key, value = _named_link(match["label"], url)
        if value:
            yield key, value


def document_links(document) -> dict:
    """Extract the author's explicitly labelled URLs from an already-open PDF."""
    found = {}
    from .pdf_engine import front_pages
    for body, annotations in front_pages(document):
        lines=[]
        for line in body.splitlines():
            if _REFERENCES.fullmatch(line.strip()):break
            lines.append(line.strip())
        for i,line in enumerate(lines):
            if i and lines[i-1].startswith('https://') and line.endswith(('-',':','：')):
                line+='\n'+lines[i-1]
            elif i+1<len(lines) and lines[i+1].startswith('https://'):
                line+='\n'+lines[i+1]
            for key, value in _text_links(line):
                found.setdefault(key,value)
        for label, line, url in annotations:
            label=label.rstrip(':：')
            key,value=_named_link(label,url)
            if value and label.lower()!='project' and _standalone_label(line,label) and line in '\n'.join(lines):
                found.setdefault(key,value)
        if len(lines)<len(body.splitlines()) or len(found)==2:break
    return found


def _publication(fields):
    def candidates(*names):
        return (row.get(name) for name in names for row in fields)

    def published(url):
        parts = _https(url)
        if parts is not None and not is_github_url(url) and not (
            parts.hostname == "huggingface.co" and parts.path.startswith("/papers/")
        ):
            return url
        return None

    official_articles = tuple(candidates("official_article_url"))
    for url in candidates("paper_url", "openreview_url", "doi_url"):
        if published(url) and url not in official_articles:
            return publication_url(key) if (key := publication_link(url)) else url
    if aid := next(filter(None, map(arxiv_id, candidates("arxiv_id"))), None):
        return publication_url(("arxiv", aid))
    for url in candidates("url", "pdf_url"):
        if published(url) and (key := publication_link(url)):
            return publication_url(key)
    for doi in candidates("doi"):
        if isinstance(doi, str):
            url = "https://doi.org/" + doi.strip().removeprefix("doi:").removeprefix("https://doi.org/")
            if _https(url) and (key := publication_link(url)):
                return publication_url(key)
    return next((url for url in candidates("pdf_url", "url") if published(url) and url not in official_articles), None)


def links(paper: dict, *, pdf_path: Path | None = None) -> dict:
    """Return optional paper_url, github_url and project_url; never fetch URLs."""
    metadata = paper.get("metadata")
    fields = (paper, metadata) if isinstance(metadata, dict) else (paper,)
    structured = paper.get("links")
    sources = (*fields, structured) if isinstance(structured, dict) else fields
    github = next((url for row in sources for key in ("github_url", "repository_url")
                   if (url := _github(row.get(key)))), None)
    project = next((url for row in sources for key in ("project_url", "project_page_url", "project_page")
                    if (url := _project(row.get(key)))), None)
    result = {"paper_url": _publication(fields), "github_url": github, "project_url": project}
    for row in fields:
        for field in ("abstract", "arxiv_comment"):
            if isinstance(text := row.get(field), str):
                for key, value in _text_links(text):
                    result[key] = result[key] or value
    if pdf_path is not None and not all((result["project_url"], result["github_url"])):
        try:
            from .pdf_engine import document
            if 0 < pdf_path.stat().st_size <= shelf.MAX_PDF_BYTES:
                with document(pdf_path) as doc:
                    if len(doc)<=shelf.MAX_PDF_PAGES:
                        for key,value in document_links(doc).items():
                            result[key]=result[key] or value
        except (ImportError, OSError, RuntimeError, ValueError, OverflowError):
            pass
    return result
