<h1 align="center">
  <img src="litora/ui/logo.svg" width="68" alt=""><br>
  Litora
</h1>

<p align="center"><strong>Scroll through papers like you scroll through X.</strong></p>
<p align="center">Skim figures, verify claims against the original PDF, and map everything you save.</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a>
  &nbsp;&nbsp; ／ &nbsp;&nbsp;
  <a href="#start">Quick start</a> · <a href="docs/profile-template.md">Profile template</a> · <a href="#radar">Radar</a> · <a href="#library">Reading lists</a> · <a href="#ranking">Ranking</a> · <a href="#dev">Run from source</a>
</p>

![Open a daily pick, compare its Chinese explainer with the original PDF, then ask the floating assistant what a reported gain means.](docs/media/read-en.gif)

<p align="center"><sub>Windows x64　·　v1.6.3　·　On-device ranking　·　Optional AI</sub></p>

The [OpenVLA abstract](https://arxiv.org/abs/2406.09246) reports a 16.5% gain over RT-2-X—**relative improvement or 16.5 percentage points?** Open the card, read beside the PDF, click **Ask paper**, and jump straight to the cited page to verify: it's an absolute **16.5 percentage points** across 29 tasks.

> The UI and assistant support English and Simplified Chinese; full-paper explainers are generated in Simplified Chinese. Demo recordings use published papers with scripted demo scenarios.

<a id="start"></a>
## Quick start

**Install** — Download `Litora-1.6.3-x64.msi` from [Releases](https://github.com/Hongsheng-Y/Litora/releases/latest) (per-user install, unsigned—verify the `SHA256SUMS.txt` checksum). Requires the [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/). Or [run from source](#dev).

| Step | Where |
| --- | --- |
| Set up a profile | **Research profile** (bottom left) — fill in topics, authors, and exclusions, or edit the [Markdown profile template](docs/profile-template.md) and upload it via **Import template (.md)**. Switch profiles per project. |
| Tune your daily feed | **Settings** — set topic mix, daily count, and local refresh time (default: **12 papers at 08:00**). |
| Sync & refine | **Sources** to manage feeds, **Sync sources** on Home to fetch. Use **Refresh picks** or the `···` menu to steer recommendations. |
| Enable AI *(optional)* | **Settings** — connect an OpenAI-compatible API, Anthropic, or Ollama, pick a model, and test. Daily picks prepare explainers automatically; Radar generates on demand. |

Updates run while Litora is open (and catch up on wake or launch); no Windows scheduled tasks are added. Press <kbd>Ctrl</kbd> + <kbd>K</kbd> anytime to search locally or online across arXiv, OpenAlex, Crossref, and Hugging Face by title, author, keyword, DOI, or arXiv ID.

<details>
<summary><strong>Built-in sources & deadlines</strong></summary>

- **Sources**: 8 arXiv categories (`cs.CV`, `GR`, `LG`, `CL`, `AI`, `RO`, `NE`, `DC`), Hugging Face Daily Papers, OpenReview, OpenAI & Google DeepMind blogs, plus custom HTTPS RSS/Atom feeds.
- **GitHub**: Top-starred repositories created in the last 7 days, with a link to GitHub Trending.
- **Deadlines**: [CCFDDL](https://ccfddl.com/) deadlines in local time, cached offline and refreshed in the background every 6 hours. Always confirm dates with conference organizers.

</details>

## Persistent paper chat

Click the **clock** icon in the home or floating paper assistant to search, resume, rename, or delete conversations in the active profile.

- Resumed chats stay linked to their original paper (clickable page citations require the local PDF).
- Conversations persist locally and survive cache cleanup.
- PDF downloads support up to **256 MiB**; full-paper explainers accept up to **250 pages** and **450,000 bytes** of extracted text.

<a id="radar"></a>
## Paper radar

Radar loads local results immediately, checks feeds in the background, and lets you pull in new items without losing your scroll position. Previously recommended papers for the active profile are automatically excluded.

| View | Purpose |
| --- | --- |
| **Latest** | Browse synced papers by publication time. |
| **Trending** | Rank synced Hugging Face Daily Papers (**24h / 7d / All time**) by votes, vote velocity, and freshness. |

**Radar uses zero model tokens** and never resets your daily picks. While running, Litora checks Hugging Face every 15 min, arXiv / OpenReview / GitHub hourly, and blogs / custom feeds every 3 hours, falling back to cached items if offline or rate limited.

<a id="library"></a>
## Reading lists & knowledge graph

Bookmark papers directly into one or more custom lists (e.g., *To read*, *Robot manipulation*), and use **Knowledge graph** to trace connections across saved papers, lists, daily editions, and notes.

![Bookmark a paper in Paper radar, filter the Robot manipulation reading list, and reopen the paper from a title search in the knowledge graph.](docs/media/library-en.gif)

Manage lists under **Reading lists → Manage lists** (deleting a list always keeps your saved papers).

<a id="ranking"></a>
## How ranking works

**Ranking runs entirely on-device with zero model tokens.** AI is only used separately for explainers and Q&A.

![Litora ranking architecture. Deduplicate source records, filter by profile, score matches and evidence, then balance topics and diversity. Feedback informs future picks. The model handles explanations and questions separately.](docs/media/ranking-en.svg)

1. **Deduplicate & filter**: Merges versions across sources by ID, arXiv ID, DOI, and normalized title; removes prior picks, saved papers, negative feedback, and excluded terms. Prefers the last 7 days (expanding to 30 days only for direct title/author matches if core slots are short).
2. **Evidence-aware scoring**: Weights title matches above abstract mentions, boosts rarer terms, and factors in preferred authors, quantitative evidence, code links, recency, and capped community votes.
3. **Balanced & diverse batches**: Defaults to **55% core / 25% related / 12% foundations / 8% discovery** (**7 / 3 / 1 / 1** for 12 picks), penalizing duplicate authors and near-identical titles.
4. **Profile-scoped feedback**: Opens, saves, and explicit feedback adapt future picks per profile with time decay (click influence halves in ~4 days).

<details>
<summary><strong>MMR reranking formula & source code</strong></summary>

At each step, Litora evaluates the top 18 candidates per eligible channel using a greedy maximal marginal relevance (MMR) score:

```text
selection score = base score
                + 18 × remaining channel slots / target batch size
                − 24 × max title cosine similarity to a chosen paper
                −  7 × author overlap indicator (first 3 authors)
```

[Paper identity](litora/identity.py) · [Profiles & quotas](litora/picks.py) · [Scoring & reranking](litora/ranking.py) · [Explainer queue](litora/preparation.py)

</details>

## Data, privacy & costs

- **Local storage**: Workspace lives in `%LOCALAPPDATA%\Litora\Workspace` (main DB: `data\litora.db`) and is preserved on uninstall. Unsaved caches expire after 3 days.
- **Network & API costs**: Online search queries selected indexes. When a cloud LLM is configured, explainers (up to 2 concurrent) and Q&A send paper excerpts and questions to your provider and incur API usage. Always verify answers against the PDF.
- **Credentials**: API keys saved in Settings are encrypted on Windows via current-user DPAPI. Never commit personal workspaces, keys, PDFs, or chats.

<a id="dev"></a>
## Run from source

Requires **CPython 3.12 x64** on Windows x64. From the repository root in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:LITORA_HOME = Join-Path $env:LOCALAPPDATA "Litora\DevWorkspace"
.\.venv\Scripts\python.exe -m litora.server
```

Open the temporary local URL printed in the terminal (it contains a session token—do not share it). Press <kbd>Ctrl</kbd> + <kbd>C</kbd> to stop.

<details>
<summary><strong>Tests, daily check & MSI build</strong></summary>

```powershell
.\.venv\Scripts\python.exe -m pip install pytest reportlab
$env:LITORA_HOME = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
.\.venv\Scripts\python.exe -m pytest -q
```

Run `python -m litora.server --daily` for a one-shot daily update check. To build the MSI installer, see the [Windows build guide](litora/windows/README.md) (Chinese).

</details>

## License & acknowledgments

<details>
<summary><strong>Demo papers & figures (CC BY 4.0)</strong></summary>

The arXiv versions below are licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Demo recordings crop, scale, and compress pages/figures with scripted demo explanations. No author endorsement is implied.

- Moo Jin Kim et al. · [OpenVLA](https://arxiv.org/abs/2406.09246v3) · p. 1
- Bernhard Kerbl et al. · [3D Gaussian Splatting for Real-Time Radiance Field Rendering](https://arxiv.org/abs/2308.04079v1) · p. 10
- Yanyu Li et al. · [SnapFusion](https://arxiv.org/abs/2306.00980v3) · p. 1
- Ruiyuan Gao et al. · [MagicDrive](https://arxiv.org/abs/2310.02601v7) · p. 2
- Alexander Khazatsky et al. · [DROID](https://arxiv.org/abs/2403.12945v2) · p. 1
- Ze Liu et al. · [Swin Transformer](https://arxiv.org/abs/2103.14030v2) · p. 1
- Open X-Embodiment Collaboration et al. · [Open X-Embodiment](https://arxiv.org/abs/2310.08864v9) · p. 4

</details>

Litora includes MIT-licensed portions of PaperFlow ([copyright notice](licenses/PaperFlow-MIT.txt)). See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full terms.
