import socket

import pytest

from litora import paper_links


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Click-only links must not resolve DNS or open a socket")

    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)


from reportlab.pdfgen import canvas


def test_structured_metadata_and_canonical_paper():
    paper = {"arxiv_id": "2612.27115v1", "metadata": {
        "repository_url": "https://github.com/ThinkMorph/miha.git/",
        "project_page_url": "https://thinkmorph.github.io/miha/",
    }}
    expected = {"paper_url": "https://arxiv.org/abs/2612.27115",
                "github_url": "https://github.com/ThinkMorph/miha",
                "project_url": "https://thinkmorph.github.io/miha/"}
    assert paper_links.links(paper) == expected
    assert paper_links.links({"arxiv_id": paper["arxiv_id"], "links": expected}) == expected
    assert "github_url" not in paper


@pytest.mark.parametrize(("paper", "expected"), [
    ({"doi": "10.1038/s43588-026-01072-z"}, "https://doi.org/10.1038/s43588-026-01072-z"),
    ({"pdf_url": "https://openreview.net/pdf?id=AB"}, "https://openreview.net/forum?id=AB"),
    ({"paper_url": "https://www.nature.com/articles/x"}, "https://www.nature.com/articles/x"),
    ({"official_article_url": "https://research.nvidia.com/blog", "url": "https://research.nvidia.com/blog",
      "pdf_url": "https://research.nvidia.com/paper.pdf"}, "https://research.nvidia.com/paper.pdf"),
    ({"url": "https://huggingface.co/papers/2612.27115"}, None),
    ({"url": "http://localhost/private"}, None),
])
def test_publication_fallbacks(paper, expected):
    assert paper_links.links(paper)["paper_url"] == expected


@pytest.mark.parametrize("unsafe", [
    "javascript:alert(1)", "http://github.com/owner/repo", "https://github.com@evil.net/owner/repo",
    "https://user@github.com/owner/repo", "https://github.com./owner/repo", "https://github.com:9443/a/b",
    "https://github.com.evil.net/a/b", "https://github.com/owner/repo/issues", "https://github.com/topics/ai",
    "https://github.com/owner/repo?redirect=bad", "https://github.com/owner/repo#readme",
    "https://github.com/owner/%2e%2e", "https://github.com/owner/..", "https://github.com/trending",
])
def test_github_must_be_exact_repository_url(unsafe):
    assert paper_links.links({"repository_url": unsafe})["github_url"] is None


@pytest.mark.parametrize("unsafe", [
    "https://github.com/owner/repo", "https://raw.githubusercontent.com/owner/repo",
    "https://huggingface.co/papers/2612.27115", "https://arxiv.org/abs/2612.27115",
    "https://localhost/path", "https://host.internal/path", "https://127.0.0.1/path", "https://[::1]/",
    "https://0x7f000001/", "https://x.0x7f01/", "https://a.b\\@evil.net/", "https://a.b.org/\x00foo",
])
def test_project_must_be_clickable_public_website(unsafe):
    assert paper_links.links({"project_url": unsafe})["project_url"] is None


def test_only_explicit_claims_from_source_abstract_or_comment():
    assert paper_links.links({"abstract": "Code and data are available at https://github.com/EonHao/AgentEcho."})[
        "github_url"] == "https://github.com/EonHao/AgentEcho"
    assert paper_links.links({"arxiv_comment": "13 pages. Project Page: https://lab.stanford.edu/model"})[
        "project_url"] == "https://lab.stanford.edu/model"
    assert paper_links.links({"abstract": "We compare with code available at https://github.com/wrong/baseline."})[
        "github_url"] is None


def test_pdf_reads_only_front_page_label_evidence(tmp_path):
    path = tmp_path / "paper.pdf"
    doc=canvas.Canvas(str(path))
    doc.setPageRotation(90)
    doc.drawString(50,540,"A Sample Paper")
    doc.drawString(50,510,"Compared against https://github.com/Wrong/baseline.")
    doc.drawString(50,470,"Project Page -")
    doc.drawString(50,455,"https://paper-team.github.io/demo/")
    doc.drawString(50,400,"Code")
    doc.linkURL("https://github.com/PaperTeam/Demo",(48,398,84,415))
    doc.showPage()
    doc.drawString(50,540,"References")
    doc.drawString(50,520,"Code: https://github.com/OtherTeam/Baseline")
    doc.showPage()
    doc.drawString(50,500,"Homepage: https://reference.org/project")
    doc.save()
    before = path.stat().st_mtime_ns
    result = paper_links.links({"arxiv_id": "2612.27115"}, pdf_path=path)
    assert result == {"paper_url": "https://arxiv.org/abs/2612.27115",
                      "github_url": "https://github.com/PaperTeam/Demo", "project_url": "https://paper-team.github.io/demo/"}
    assert path.stat().st_mtime_ns == before


def test_pdf_bibliography_unlabelled_annotations_and_page_three_are_ignored(tmp_path):
    path = tmp_path / "paper.pdf"
    doc=canvas.Canvas(str(path))
    doc.drawString(50,740,"Supplemental baselines")
    doc.linkURL('https://github.com/Reference/Baseline',(48,738,190,754))
    text = "We evaluated the baseline's "
    doc.drawString(50,700,text+"Code here.")
    left=50+doc.stringWidth(text)
    doc.linkURL('https://github.com/Reference/Baseline',(left,698,left+doc.stringWidth("Code"),714))
    doc.drawString(50,650,'5. References')
    doc.drawString(50,630,"Project Page: https://reference.org/site")
    doc.showPage()
    doc.drawString(50,700,"Code: https://github.com/Reference/Baseline")
    doc.showPage()
    doc.save()
    assert paper_links.links({}, pdf_path=path) == dict.fromkeys(("paper_url", "github_url", "project_url"))


def test_bad_local_pdf_does_not_hide_structured_link(tmp_path):
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"not a pdf")
    assert paper_links.links({"github_url": "https://github.com/owner/demo"}, pdf_path=path)[
        "github_url"] == "https://github.com/owner/demo"


