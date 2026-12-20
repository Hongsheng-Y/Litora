"""Native media derived from an authorized local PDF, never from generated art."""

from __future__ import annotations

import http.client
import json
import re
import socket
import time
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from . import reading_shelf as shelf
from .external_sources import is_github_url

_VIDEO_SUFFIX = re.compile(r"\.(?:mp4|m4v|webm|mov)$", re.I)
_OTHER_GITHUB_HOSTS = ("github.dev", "github.blog", "ghcr.io", "githubapp.com")
_MAX_PAGE_BATCH = 4
_VIDEO_SECONDS = 4
_MAX_HTML_BYTES = 192 * 1024
_PDF_ERRORS = (OSError, RuntimeError, ValueError, OverflowError)


def render_path(user_id, paper_id):
    path=shelf.pdf_path(user_id,paper_id)
    if path is None:raise shelf.ReadingShelfError("missing_pdf","没有可用的本地论文 PDF。")
    if path.stat().st_size > shelf.MAX_PDF_BYTES:
        raise shelf.ReadingShelfError("pdf_too_large","PDF 超出本地渲染大小限制。")
    return path

def render_pdf_pages(user_id, paper_id, *, page=1, num_pages=1, max_edge=1440) -> dict:
    """Render up to four native raster pages, numbered from 1; stop at EOF."""
    if (type(page) is not int or page < 1 or type(num_pages) is not int
            or not 1 <= num_pages <= _MAX_PAGE_BATCH or type(max_edge) is not int
            or not 256 <= max_edge <= 2048):
        raise shelf.ReadingShelfError("invalid_pdf_page", "页码从 1 开始，每次最多 4 页，最长边须在 256–2048 像素。")
    from . import pdf_engine
    try:
        with pdf_engine.document(render_path(user_id,paper_id)) as doc:
            total=len(doc)
            if total>shelf.MAX_PDF_PAGES:
                raise shelf.ReadingShelfError("pdf_too_large","PDF 超出本地渲染页数限制。")
            if page>total:
                raise shelf.ReadingShelfError("invalid_pdf_page","请求的起始页超出 PDF 页数。")
            pages=[pdf_engine.page_image(doc,i,max_edge) for i in range(page-1,min(total,page-1+num_pages))]
            return dict(page=page,num_pages=len(pages),total_pages=total,pages=pages)
    except _PDF_ERRORS as exc:
        raise shelf.ReadingShelfError("unreadable_pdf","无法渲染本地 PDF。") from exc

def _https_host(url):
    if not isinstance(url, str) or not 1 <= len(url) <= 2048:
        return None
    if any(ord(c) <= 32 or ord(c) == 127 or c == "\\" for c in url):
        return None
    try:
        parts = urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                or parts.password is not None or parts.port not in (None, 443)):
            return None
        host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
        if is_github_url(f"https://{host}") or any(
                host == domain or host.endswith("." + domain) for domain in _OTHER_GITHUB_HOSTS):
            return None
        return host
    except ValueError:
        return None


def _hosted_video(url, host):
    parts = urlsplit(url)
    if host == "youtu.be":
        video_id = parts.path.removeprefix("/")
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "www.youtube-nocookie.com"}:
        if parts.path == "/watch":
            video_id = parse_qs(parts.query).get("v", [""])[0]
        else:
            video_id = parts.path.split("/")[-1] if parts.path.startswith(("/embed/", "/shorts/")) else ""
    elif host in {"vimeo.com", "www.vimeo.com", "player.vimeo.com"}:
        match = re.fullmatch(r"/(?:video/)?(\d{1,12})/?", parts.path)
        if match:
            watch = "https://vimeo.com/" + match[1]
            return watch, "https://vimeo.com/api/oembed.json?" + urlencode({"url": watch})
        return None
    else:
        return None
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        watch = "https://www.youtube.com/watch?v=" + video_id
        return watch, "https://www.youtube.com/oembed?" + urlencode({"url": watch, "format": "json"})
    return None


def _looks_like_video(url):
    host = _https_host(url)
    return host is not None and (_VIDEO_SUFFIX.search(urlsplit(url).path) or _hosted_video(url, host))


def _probe(url, deadline, max_bytes, *, byte_range=False):
    """At most three HTTPS hops; use the shelf's public-IP checks and pin DNS for TLS."""
    for _ in range(3):
        if time.monotonic() >= deadline or _https_host(url) is None:
            return None
        _, host, port, target, addresses = shelf._public_endpoint(url)
        timeout = min(1.5, deadline - time.monotonic())
        if timeout <= 0:
            return None
        connection = http.client.HTTPSConnection(host, port, timeout=timeout)
        # Keep the validated hostname for certificate/SNI checks, not a second DNS resolution.
        def connect(_address, timeout, source):
            for index, ip in enumerate(addresses):
                try:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    return socket.create_connection((ip, port), min(timeout, remaining), source)
                except OSError:
                    if index + 1 == len(addresses):
                        raise

        connection._create_connection = connect
        headers = {"Accept-Encoding": "identity", "User-Agent": "Litora/1.0"}
        if byte_range:
            headers["Range"] = f"bytes=0-{max_bytes - 1}"
        try:
            connection.request("GET", target, headers=headers)
            with connection.getresponse() as response:
                location = response.getheader("Location")
                if response.status in {301, 302, 303, 307, 308} and location:
                    url = urljoin(url, location)
                    continue
                if response.status not in ({200, 206} if byte_range else {200}):
                    return None
                mime = (response.getheader("Content-Type") or "").split(";", 1)[0].strip().lower()
                data = bytearray()
                while len(data) < max_bytes and time.monotonic() < deadline:
                    chunk = response.read1(min(16384, max_bytes - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                return url, mime, bytes(data)
        finally:
            connection.close()
    return None


class _VideoSources(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []
        self.in_video = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "video":
            self.in_video = True
        if tag in {"video", "iframe"} or (tag == "source" and self.in_video):
            if attrs.get("src"):
                self.urls.append((attrs["src"], tag == "iframe"))
        if tag == "meta" and attrs.get("property") in {"og:video", "og:video:url", "og:video:secure_url"}:
            if attrs.get("content"):
                self.urls.append((attrs["content"], False))

    def handle_endtag(self, tag):
        if tag == "video":
            self.in_video = False


def _verified_video(candidates):
    deadline = time.monotonic() + _VIDEO_SECONDS
    queue = list(dict.fromkeys(candidates))[:8]
    seen = set()
    for _ in range(10):
        if not queue or time.monotonic() >= deadline:
            break
        url, project = queue.pop(0)
        host = _https_host(url)
        if host is None or url in seen:
            continue
        seen.add(url)
        try:
            hosted = _hosted_video(url, host)
            if hosted:
                watch, oembed = hosted
                result = _probe(oembed, deadline, 16 * 1024)
                if result and result[1] == "application/json":
                    info = json.loads(result[2])
                    if isinstance(info, dict) and info.get("type") == "video":
                        return {"url": watch, "kind": "external"}
            elif project:
                result = _probe(url, deadline, _MAX_HTML_BYTES)
                if result and result[1] == "text/html":
                    resolved, _, html = result
                    parser = _VideoSources()
                    parser.feed(html.decode("utf-8", errors="replace"))
                    discovered = []
                    for candidate, iframe in parser.urls:
                        try:
                            source = urljoin(resolved, candidate)
                        except ValueError:
                            continue
                        # Unrelated project-page embeds are not video evidence.
                        if _https_host(source) is not None and (not iframe or _looks_like_video(source)):
                            discovered.append((source, False))
                        if len(discovered) == 6:
                            break
                    queue[:0] = discovered
            else:
                result = _probe(url, deadline, 512, byte_range=True)
                if result:
                    resolved, mime, header = result
                    if (mime in {"video/mp4", "video/quicktime", "video/x-m4v"} and header[4:8] == b"ftyp"
                            or mime == "video/webm" and header.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in header):
                        return {"url": resolved, "kind": "external"}
        except (OSError, ValueError, http.client.HTTPException, shelf.ReadingShelfError):
            continue
    return None


def paper_media(user_id,paper_id,paper=None):
    from . import pdf_engine
    candidates=[]
    paper=paper or {}
    for fields in (paper, paper.get("metadata")):
            if isinstance(fields, dict):
                for key, project in (("video_url", False), ("project_video_url", False), ("demo_video_url", False),
                                     ("project_url", True), ("project_page_url", True), ("project_page", True)):
                    if isinstance(fields.get(key), str):
                        candidates.append((fields[key], project))
    try:
        with pdf_engine.document(render_path(user_id,paper_id)) as doc:
            for body,links in pdf_engine.front_pages(doc):
                for label,_,uri in links:
                    if _https_host(uri) and _looks_like_video(uri):candidates.append((uri,False))
                    elif re.fullmatch(r'(?:project|demo) (?:page|website|site)',label,re.I):
                        candidates.append((uri,True))
    except (shelf.ReadingShelfError,*_PDF_ERRORS):
        pass
    return {"video":_verified_video(candidates)}
