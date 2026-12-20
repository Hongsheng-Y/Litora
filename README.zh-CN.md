<h1 align="center">
  <img src="litora/ui/logo.svg" width="68" alt=""><br>
  Litora
</h1>

<p align="center"><strong>像刷小红书一样刷论文。</strong></p>
<p align="center">看图挑论文，对照原文读，随手存进自己的知识星图。</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
  &nbsp;&nbsp; ／ &nbsp;&nbsp;
  <a href="#start">快速开始</a> · <a href="docs/profile-template.zh-CN.md">画像模板</a> · <a href="#radar">论文雷达</a> · <a href="#library">收藏与星图</a> · <a href="#ranking">推荐原理</a> · <a href="#dev">源码运行</a>
</p>

![在今日推荐打开一篇论文，对照右侧 PDF 阅读中文讲解，再展开悬浮助手追问 OpenVLA 的成功率提升](docs/media/read-zh.gif)

<p align="center"><sub>Windows x64　·　v1.6.3　·　本地排序　·　模型可选</sub></p>

[OpenVLA](https://arxiv.org/abs/2406.09246) 摘要里写着比 RT-2-X 提高了 16.5%——**是相对提升，还是 16.5 个百分点？** 点开卡片对照原文，点击 **问论文** 并按页码核对：作者报告的是 29 项任务上的绝对差，即 **16.5 个百分点**。

> 界面与助手支持中英文，全文解读为简体中文。动图基于公开论文在预设演示场景下录制。

<a id="start"></a>
## 快速开始

**安装** — 前往 [Releases](https://github.com/Hongsheng-Y/Litora/releases/latest) 下载 `Litora-1.6.3-x64.msi` 按当前用户安装（未签名，可对照 `SHA256SUMS.txt` 核验），需系统具备 [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)。也可直接[从源码运行](#dev)。

| 步骤 | 操作位置 |
| --- | --- |
| 建立研究画像 | 左下角 **研究画像** — 手动填写方向与排除词，或直接编辑 [研究画像模板 (.md)](docs/profile-template.zh-CN.md) 后点 **导入模板 (.md)** 一键载入；多课题可建多个画像隔离推荐。 |
| 设定阅读节奏 | **设置** — 调整四个方向占比、篇数与更新时间（默认本机 **08:00 推荐 12 篇**）。 |
| 同步与调优 | 在 **信息源** 管理订阅，首页点 **同步信息源**；用 **刷新推荐** 或卡片 `···` 反馈调整偏好。 |
| 按需接入 AI *（可选）* | **设置** — 配置 OpenAI 兼容接口、Anthropic 或 Ollama 并测试连接；今日推荐自动准备中文解读，雷达按需生成。 |

应用运行时自动按时更新，错过时间会在唤醒或下次启动时补跑（不创建系统计划任务）。随时按 <kbd>Ctrl</kbd> + <kbd>K</kbd> 检索本地或联网搜索 arXiv、OpenAlex、Crossref 与 Hugging Face（支持标题、作者、关键词、DOI、arXiv ID）。

<details>
<summary><strong>内置信息源与会议日历</strong></summary>

- **信息源**：arXiv 8 个分类（`cs.CV` / `GR` / `LG` / `CL` / `AI` / `RO` / `NE` / `DC`）、Hugging Face Daily Papers、OpenReview、OpenAI 与 Google DeepMind 博客，并支持自定义公开 HTTPS RSS/Atom。
- **GitHub**：展示近 7 天高星新项目，保留官方 Trending 入口。
- **会议日历**：按本机时区显示 [CCFDDL](https://ccfddl.com/) 截稿时间，本地缓存快照并每 6 小时后台更新；投稿前请以会议官网为准。

</details>

## 持久化的论文对话

点击首页或论文悬浮窗的 **时钟** 图标，可搜索、继续、重命名或删除当前画像下的全部对话。

- 恢复旧会话后仍自动绑定原论文（点击页码跳转需本机保留对应 PDF）。
- 对话记录持久化保存在本地，清理缓存不会删除聊天记录。
- 单份 PDF 下载上限 **256 MiB**；全文解读上限为 **250 页** 与 **450,000 字节**正文。

<a id="radar"></a>
## 论文雷达

打开雷达优先展示本地结果并在后台同步，有新论文时由你决定何时刷新，不打断阅读位置，且自动排除当前画像已推荐过的论文。

| 视图 | 用途 |
| --- | --- |
| **最新发布** | 按发布时间浏览已同步的全部订阅论文。 |
| **社区热门** | 基于已同步的 Hugging Face Daily Papers（**24 小时 / 7 天 / 全部**），综合点赞、涨赞速度与新鲜度排序。 |

**雷达同步与排序零 Token 消耗**，不影响今日推荐。运行时默认每 15 分钟检查 Hugging Face，每小时检查 arXiv / OpenReview / GitHub，每 3 小时检查博客与自定义源；断网或限流时自动保留缓存。

<a id="library"></a>
## 收藏书单与知识星图

在卡片上点 **书签** 即可同时归入多个自定义书单，并在 **知识星图** 中按论文、书单、推荐批次与历史笔记快速回溯关联。

![从论文雷达将 OpenVLA 加入机器人操作书单，按书单筛选，再从知识星图中搜索并打开原文](docs/media/library-zh.gif)

在 **收藏书单 → 管理书单** 中可新建、重命名或删除书单（删除书单不会删除已收藏的论文）。

<a id="ranking"></a>
## 推荐原理

**论文筛选完全在本机完成，不消耗模型 Token。** 模型仅在后续生成解读与问答时调用。

![Litora 推荐架构。订阅记录去重后按画像筛选，结合术语、证据与偏好评分，最后按方向配额和多样性选出论文。阅读反馈影响下一批，模型只参与后续讲解和问答。](docs/media/ranking-zh.svg)

1. **去重与过滤**：按记录 ID、arXiv ID、DOI 和规范化标题合并跨源版本；排除已推荐、已收藏、负向反馈与排除词。优先近 7 天论文，核心名额不足时回溯近 30 天内标题或关注作者直接命中的候选。
2. **主题与证据评分**：标题命中权重高于摘要，稀有匹配词区分度更高，同时综合关注作者、量化实验、公开代码、时效性与带上限的社区热度。
3. **方向配额与去冗余**：默认按核心 / 交叉 / 基础 / 探索 **55% / 25% / 12% / 8%** 分配（12 篇为 **7 / 3 / 1 / 1**），并抑制标题高相似与作者重复的候选。
4. **画像级反馈衰减**：浏览、收藏与显式反馈按画像隔离并随时间衰减（单次点击影响约 4 天减半）。

<details>
<summary><strong>查看 MMR 重排公式与源码</strong></summary>

每轮从各方向前 18 名中按贪心最大边际相关性（MMR）选出当前最高分：

```text
本轮得分 = 基础分
         + 18 × 当前方向剩余名额 / 目标篇数
         − 24 × 与已选标题的最大词集合余弦相似度
         −  7 × 前三位作者重合指示（0 或 1）
```

[论文识别](litora/identity.py) · [画像与名额](litora/picks.py) · [评分与重排](litora/ranking.py) · [讲解队列](litora/preparation.py)

</details>

## 数据、隐私与费用

- **本地保存**：工作区位于 `%LOCALAPPDATA%\Litora\Workspace`（主库 `data\litora.db`），卸载应用会保留；未收藏缓存 3 天后自动清理。
- **联网与费用**：联网搜索仅向所选检索平台发词；配置云模型后，自动解读（最多 2 项并发）与问答会向服务商发送片段并产生费用，结论请对照原 PDF 核实。
- **密钥保护**：Windows 下通过设置保存的密钥默认使用当前用户 DPAPI 加密。切勿将工作区、密钥、PDF 或聊天记录提交至仓库。

<a id="dev"></a>
## 从源码运行

需在 Windows x64 安装 **CPython 3.12 x64**，于项目根目录打开 PowerShell：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:LITORA_HOME = Join-Path $env:LOCALAPPDATA "Litora\DevWorkspace"
.\.venv\Scripts\python.exe -m litora.server
```

在浏览器打开终端输出的本机临时链接（含会话凭据，请勿转发），按 <kbd>Ctrl</kbd> + <kbd>C</kbd> 停止服务。

<details>
<summary><strong>测试、每日任务与 MSI 打包</strong></summary>

```powershell
.\.venv\Scripts\python.exe -m pip install pytest reportlab
$env:LITORA_HOME = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
.\.venv\Scripts\python.exe -m pytest -q
```

运行 `python -m litora.server --daily` 可执行单次到期更新检查。构建 MSI 参见 [Windows 构建说明](litora/windows/README.md)。

</details>

## 许可与致谢

<details>
<summary><strong>演示动图中的论文与配图来源（CC BY 4.0）</strong></summary>

下列 arXiv 版本均标注为 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。动图裁切、缩放并压缩了原文页面或局部插图，中文标题、讲解与问答为演示编写，不代表作者背书。

- Moo Jin Kim et al. · [OpenVLA](https://arxiv.org/abs/2406.09246v3) · p. 1
- Bernhard Kerbl et al. · [3D Gaussian Splatting for Real-Time Radiance Field Rendering](https://arxiv.org/abs/2308.04079v1) · p. 10
- Yanyu Li et al. · [SnapFusion](https://arxiv.org/abs/2306.00980v3) · p. 1
- Ruiyuan Gao et al. · [MagicDrive](https://arxiv.org/abs/2310.02601v7) · p. 2
- Alexander Khazatsky et al. · [DROID](https://arxiv.org/abs/2403.12945v2) · p. 1
- Ze Liu et al. · [Swin Transformer](https://arxiv.org/abs/2103.14030v2) · p. 1
- Open X-Embodiment Collaboration et al. · [Open X-Embodiment](https://arxiv.org/abs/2310.08864v9) · p. 4

</details>

Litora 包含部分 MIT 许可的 PaperFlow 代码（[版权声明](licenses/PaperFlow-MIT.txt)），完整条款见 [LICENSE](LICENSE) 与 [第三方声明](THIRD_PARTY_NOTICES.md)。
