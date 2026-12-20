from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import io
import pytest

from litora import reading_shelf as shelf

PAPER = {"id": 42, "title": "Atlas: Efficient Example Planning", "arxiv_id": "2606.00001v2"}
PAGES = [
    "1 Introduction\nExisting planning methods waste computation on common cases.",
    "2 Method\nAtlas learns to reuse the most reliable candidate trajectories.",
    "3 Results and Limitations\nPerformance was measured on the benchmark, but not in field trials.",
]
PARAGRAPHS = [
    "第一节介绍现有规划方法在常见情形中仍会浪费算力的问题。",
    "第二节说明 Atlas 学习复用更可靠的候选轨迹，以减少重复计算。",
    "第三节在基准上测量了效果，但没有进行实际现场测试。",
]


@pytest.fixture
def roots(tmp_path, monkeypatch):
    home = tmp_path / "checkout"
    data = tmp_path / "custom-data"
    monkeypatch.setenv("LITORA_HOME", str(home))
    monkeypatch.setenv("LITORA_DATA_DIR", str(data))
    return home, data


def _pdf(pages):
    from reportlab.pdfgen import canvas
    from io import BytesIO
    data=BytesIO()
    doc=canvas.Canvas(data,pagesize=(612,792))
    for text in pages:
        if text:
            for i,line in enumerate(text.splitlines()):doc.drawString(45,730-i*16,line)
        else:doc.rect(50,50,350,450)
        doc.showPage()
    doc.save()
    return data.getvalue()


@pytest.fixture
def prepared_pdf(monkeypatch):
    pdf = _pdf(PAGES)
    prompts = []
    downloads = []
    result = {
        "title_zh": "图集：高效示例规划",
        "acronym": "Atlas",
        "sections": [
            {"text": text, "page": index, "block": 1}
            for index, text in enumerate(PARAGRAPHS, 1)
        ],
    }

    def download(url, output):
        downloads.append(url)
        output.write(pdf)

    def generate(prompt, **kwargs):
        prompts.append((prompt, kwargs))
        return SimpleNamespace(text=json.dumps(result, ensure_ascii=False))

    monkeypatch.setattr(shelf, "_download_pdf", download)
    monkeypatch.setattr(shelf, "build_llm_provider", lambda: SimpleNamespace(name="openai", generate=generate))
    return SimpleNamespace(bytes=pdf, prompts=prompts, downloads=downloads, result=result)


def test_generate_all_pages_cache_and_read(roots, prepared_pdf):
    home, data = roots
    assert shelf.get("alice", 42) is None
    result = shelf.prepare("alice", {**PAPER, "abstract": "Not a PDF source"})
    assert result["status"] == "ready"
    assert result["paper_id"] == "42"
    assert result["title_zh"] == "图集：高效示例规划"
    assert result["acronym"] == "Atlas"
    assert result["pdf_available"] and not result["saved"]
    assert result["markdown"].count("## ") == 3
    for heading, paragraph in zip(shelf.HEADINGS, PARAGRAPHS):
        assert f"## {heading}\n\n{paragraph}" in result["markdown"]
    prompt, kwargs = prepared_pdf.prompts[0]
    for index, page in enumerate(PAGES, 1):
        assert f"[p{index}:b1] {' '.join(page.split())}" in prompt
    assert "Not a PDF source" not in prompt
    assert "不可信" in kwargs["system"]
    assert prepared_pdf.downloads == ["https://arxiv.org/pdf/2606.00001v2"]
    assert shelf.prepare("alice", PAPER) == result == shelf.get("alice", "42")
    assert shelf.get("bob", 42) is None
    assert shelf.list_saved("alice") == []
    path = shelf.pdf_path("alice", "42")
    assert path.is_relative_to(data) and path.read_bytes() == prepared_pdf.bytes
    assert not (home / "paper").exists()


def test_generation_preserves_prose_structure_and_publishes_evidenced_comparison(roots, prepared_pdf, monkeypatch):
    monkeypatch.setattr(shelf, "_extract_pages", lambda pdf: [
        *PAGES[:2], PAGES[2] + "\nSage 65.4% 240 ms\nBaseline 64.4% 310 ms",
    ])
    prepared_pdf.result["sections"][0]["text"] += "\n\n**实际意义**：不需要每次都重新计算。"
    prepared_pdf.result["comparison"] = {
        "columns": ["方法", "成功率", "耗时"],
        "rows": [
            {"cells": ["Sage", "65.4%", "240 ms"], "page": 3, "block": 1, "evidence": "Sage 65.4% 240 ms"},
            {"cells": ["Baseline", "64.4%", "310 ms"], "page": 3, "block": 1, "evidence": "Baseline 64.4% 310 ms"},
        ],
    }
    markdown = shelf.prepare("alice", PAPER)["markdown"]
    assert f"{PARAGRAPHS[0]}\n\n**实际意义**：不需要每次都重新计算。" in markdown
    assert "| 方法 | 成功率 | 耗时 |\n| --- | ---: | ---: |\n| Sage | 65.4% | 240 ms |\n| Baseline | 64.4% | 310 ms |" in markdown
    assert markdown.endswith("表中数据见原文 PDF 第 3 页。\n\n（原文 PDF 第 3 页）\n")


@pytest.mark.parametrize("number,quote,page", [
    ("65.4", "Sage 65.4% 240 ms", 3),  # Omits the unit, matches only a substring.
    ("5.4%", "Sage 65.4% 240 ms", 3),  # Matches only a substring of a longer number.
    ("65.5%", "Sage 65.5% 240 ms", 3),  # Invented measurement does not occur in the PDF.
    ("65.4%", "Sage 65.4% 240 ms", 2),  # Incorrect reference, even with otherwise valid evidence.
    ("65.4%", "Baseline 64.4% 310 ms", 3),  # Quote doesn't contain the row's object and values.
])
def test_comparison_omits_unsupported_rows_and_never_changes_prose(number, quote, page):
    comparison = {
        "columns": ["方法", "成功率"],
        "rows": [
            {"cells": ["Sage", number], "page": page, "block": 1, "evidence": quote},
            {"cells": ["Baseline", "64.4%"], "page": 3, "block": 1, "evidence": "Baseline 64.4% 310 ms"},
        ],
    }
    assert shelf._comparison_table(comparison, {(3, 1): "Sage 65.4% 240 ms Baseline 64.4% 310 ms"}) == ""


def test_save_unsave_reuses_permanent_files_and_keeps_users_separate(roots, prepared_pdf):
    home, _ = roots
    first = shelf.save("alice", PAPER)
    path = shelf.pdf_path("alice", 42)
    assert path.parent.name.startswith("Atlas-")
    assert path.is_relative_to(home / "paper")
    assert path.read_bytes() == prepared_pdf.bytes
    assert (path.parent / "zh.md").read_text(encoding="utf-8") == first["markdown"]
    assert shelf.list_saved("alice") == [first]
    assert shelf.list_saved("bob") == []
    assert shelf.pdf_path("bob", 42) is None
    assert shelf.save("bob", PAPER)["saved"]
    assert shelf.pdf_path("bob", 42) == path

    assert not shelf.unsave("alice", 42)["saved"]
    assert shelf.list_saved("alice") == []
    assert shelf.list_saved("bob")[0]["saved"]
    assert shelf.get("alice", 42)["markdown"] == first["markdown"]
    assert path.is_file()
    assert shelf.save("alice", {**PAPER, "title": "Unexpectedly changed title"})["saved"]
    assert shelf.pdf_path("alice", 42) == path
    assert len(prepared_pdf.prompts) == 1


def test_cleanup_expired_cache_never_removes_permanent_files(roots, prepared_pdf):
    shelf.prepare("alice", PAPER)
    temporary = shelf.pdf_path("alice", 42)
    shelf.save("alice", PAPER)
    permanent = shelf.pdf_path("alice", 42)
    shelf.unsave("alice", 42)

    shelf.prepare("alice", {**PAPER, "id": "another"})
    other = shelf.pdf_path("alice", "another")
    assert shelf.cleanup() == 0
    past = time.time() - shelf.CACHE_TTL_SECONDS - 10
    assert not temporary.exists()
    os.utime(other.parent, (past, past))
    assert shelf.get("alice", "another") is None
    assert shelf.pdf_path("alice", "another") is None
    assert shelf.cleanup() == 1
    assert not temporary.exists() and not other.exists()
    assert permanent.is_file() and shelf.get("alice", 42) is not None
    assert shelf.cleanup() == 0


def test_concurrent_prepare_deduplicates_and_get_does_not_wait(roots, prepared_pdf, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    download = shelf._download_pdf

    def block(url, output):
        entered.set()
        assert release.wait(5)
        return download(url, output)

    monkeypatch.setattr(shelf, "_download_pdf", block)
    with ThreadPoolExecutor(max_workers=3) as executor:
        first = executor.submit(shelf.prepare, "alice", PAPER)
        assert entered.wait(3)
        duplicate = executor.submit(shelf.prepare, "alice", PAPER)
        try:
            assert executor.submit(shelf.get, "alice", 42).result(timeout=2) is None
        finally:
            release.set()
        assert first.result() == duplicate.result()
    assert len(prepared_pdf.downloads) == len(prepared_pdf.prompts) == 1


def test_unreadable_pdf_never_calls_llm(roots, prepared_pdf, monkeypatch):
    monkeypatch.setattr(shelf, "_download_pdf", lambda url, output: output.write(_pdf([PAGES[0], None, PAGES[2]])))
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf.prepare("alice", PAPER)
    assert exc.value.code == "unreadable_pdf"
    assert not prepared_pdf.prompts
    assert shelf.get("alice", 42) is None


def test_oversize_pdf_text_is_not_silently_truncated(roots, prepared_pdf, monkeypatch):
    monkeypatch.setattr(shelf, "MAX_TEXT_BYTES", 90)
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf.prepare("alice", PAPER)
    assert exc.value.code == "pdf_too_large"
    assert not prepared_pdf.prompts


def test_invalid_model_evidence_is_not_published(roots, prepared_pdf):
    prepared_pdf.result["sections"][2]["block"] = 777
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf.prepare("alice", PAPER)
    assert exc.value.code == "invalid_reading"
    assert shelf.pdf_path("alice", 42) is None


def test_out_of_order_model_evidence_is_rejected(roots, prepared_pdf):
    sections = prepared_pdf.result["sections"]
    sections[1], sections[2] = sections[2], sections[1]
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf.prepare("alice", PAPER)
    assert exc.value.code == "invalid_reading"


def test_distinct_model_evidence_can_share_page(roots, prepared_pdf, monkeypatch):
    prepared_pdf.result["sections"][1]["page"] = 1
    prepared_pdf.result["sections"][1]["block"] = 2
    monkeypatch.setattr(shelf, "_extract_pages", lambda pdf: [PAGES[0] * 7 + "\n" + PAGES[1], *PAGES[1:]])
    assert shelf.prepare("alice", PAPER)["status"] == "ready"


def test_model_can_reject_an_abstract_only_pdf(roots, prepared_pdf):
    prepared_pdf.result["not_full_paper"] = True
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf.prepare("alice", PAPER)
    assert exc.value.code == "unreadable_pdf"
    assert shelf.get("alice", 42) is None


def test_unverified_acronym_and_ids_are_never_paths(roots, prepared_pdf):
    home, _ = roots
    prepared_pdf.result["acronym"] = "Hallucinated"
    paper_id = "../../outside"
    saved = shelf.save("../../../outside", {**PAPER, "id": paper_id, "title": "Safe Paper Title"})
    assert saved["acronym"] == "SPT"
    path = shelf.pdf_path("../../../outside", paper_id)
    assert path.parent.name.startswith("SPT-")
    assert path.is_relative_to(home / "paper")


def test_pdf_path_rejects_files_redirected_outside_shelf(roots, prepared_pdf, tmp_path):
    shelf.save("alice", PAPER)
    path = shelf.pdf_path("alice", 42)
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(prepared_pdf.bytes)
    path.unlink()
    try:
        path.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation not permitted")
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf.pdf_path("alice", 42)
    assert exc.value.code == "unsafe_storage_path"


def test_pdf_path_rejects_redirected_bundle_directory(roots, prepared_pdf, tmp_path):
    shelf.save("alice", PAPER)
    folder = shelf.pdf_path("alice", 42).parent
    external = tmp_path / "outside"
    folder.rename(external)
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(folder), str(external)], check=True)
    else:
        folder.symlink_to(external, target_is_directory=True)
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf.pdf_path("alice", 42)
    assert exc.value.code == "unsafe_storage_path"


@pytest.mark.parametrize("url, reply", [
    ("https://example.test/paper.pdf", "127.0.0.1"),
    ("https://example.test/paper.pdf", "169.254.1.1"),
    ("https://example.test/paper.pdf", "192.168.1.1"),
    ("https://example.test/paper.pdf", "::1"),
    ("https://example.test/paper.pdf", "64:ff9b::a00:1"),
    ("https://example.test/paper.pdf", "224.0.0.1"),
    ("file:///tmp/private.pdf", None),
    ("https://name:password@example.test/paper.pdf", None),
    ("https://example.test:8080/paper.pdf", None),
])
def test_download_rejects_non_public_destinations(monkeypatch, url, reply):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [(None, None, None, None, (reply, 443))])
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf._public_endpoint(url)
    assert exc.value.code == "unsafe_pdf_url"


class _Response:
    def __init__(self, *, data=b"%PDF-example", headers=None, status=200):
        self.data = data
        self.headers = headers or {}
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def getheader(self, name):
        return self.headers.get(name)

    def read1(self, size):
        result, self.data = self.data[:size], self.data[size:]
        return result


@pytest.fixture
def fake_network(monkeypatch):
    connected = []
    requested = []
    responses = iter([_Response()])

    class Connection:
        def __init__(self, host, port, timeout):
            self.address = (host, port)
            self.timeout = timeout

        def request(self, method, target, headers):
            self._create_connection(self.address, self.timeout, None)
            requested.append((self.address, method, target, headers))

        def getresponse(self):
            return next(responses)

        def close(self):
            pass

    def resolve(host, port, **kwargs):
        address = "127.0.0.1" if host == "local.test" else "93.184.216.34"
        return [(None, None, None, None, (address, port))]

    def set_responses(*new):
        nonlocal responses
        responses = iter(new)

    monkeypatch.setattr(shelf.http.client, "HTTPSConnection", Connection)
    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(socket, "create_connection", lambda address, *args: connected.append(address))
    return SimpleNamespace(connected=connected, requested=requested, set_responses=set_responses)


def test_public_download_pins_resolved_address_with_origin_hostname(fake_network):
    output = io.BytesIO()
    shelf._download_pdf("https://publisher.test/example.pdf?download=1", output)
    assert output.getvalue() == b"%PDF-example"
    assert fake_network.connected == [("93.184.216.34", 443)]
    assert fake_network.requested[0][:3] == (("publisher.test", 443), "GET", "/example.pdf?download=1")


def test_redirect_resolves_and_validates_each_destination(fake_network):
    fake_network.set_responses(_Response(status=302, headers={"Location": "https://local.test/example.pdf"}))
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf._download_pdf("https://publisher.test/example.pdf", io.BytesIO())
    assert exc.value.code == "unsafe_pdf_url"
    assert len(fake_network.connected) == 1


def test_redirect_rejects_https_to_http_downgrade(fake_network):
    fake_network.set_responses(_Response(status=302, headers={"Location": "http://publisher.test/example.pdf"}))
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf._download_pdf("https://publisher.test/example.pdf", io.BytesIO())
    assert exc.value.code == "unsafe_pdf_url"
    assert len(fake_network.connected) == 1


@pytest.mark.parametrize("response,code", [
    (_Response(data=b"<html>paywall</html>"), "not_pdf"),
    (_Response(data=b"%PDF-" + b"x" * 50), "pdf_too_large"),
    (_Response(data=b"%PDF-", headers={"Content-Length": "50"}), "pdf_too_large"),
    (_Response(data=b"%PDF-", headers={"Content-Length": "19"}), "not_pdf"),
    (_Response(status=206, data=b"%PDF-"), "pdf_unavailable"),
])
def test_download_requires_complete_bounded_pdf(fake_network, monkeypatch, response, code):
    monkeypatch.setattr(shelf, "MAX_PDF_BYTES", 20)
    fake_network.set_responses(response)
    with pytest.raises(shelf.ReadingShelfError) as exc:
        shelf._download_pdf("https://publisher.test/example.pdf", io.BytesIO())
    assert exc.value.code == code

def test_large_pdf_download_streams_in_bounded_blocks(fake_network,tmp_path):
    size=34*1024*1024
    class Large(_Response):
        sent=0
        def read1(self,n):
            assert n<=65536
            n=min(n,size-self.sent)
            header=b'%PDF-' if not self.sent else b''
            self.sent+=n
            return header+b'x'*(n-len(header))
    fake_network.set_responses(Large(headers={'Content-Length':str(size)}))
    path=tmp_path/'test.pdf'
    with path.open('w+b') as output:shelf._download_pdf('https://publisher.test/sample.pdf',output)
    assert path.stat().st_size==size
    with path.open('rb') as stream:assert stream.read(5)==b'%PDF-'
