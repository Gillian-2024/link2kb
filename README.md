# link2kb

**把一条小红书笔记整理成可检索的 Markdown，或者先查清一批链接里还有哪些没存好。**

比如你记得一段视频里提到「教室号」，却忘了标题。已经归档过，可以用 `ask` 找相关笔记。手上只有一份链接清单，可以先用 `inbox` 查缺件。若需要把有权处理的原文、图片和视频整理进库，再走浏览器采集和媒体处理流程。

[方案怎么选](#routes) · [离线试跑](#demo) · [在线采集](#browser) · [其他实现与实验](#alternatives) · [处理和检索](#pipeline) · [验证与进展](#progress)

<a id="routes"></a>
## 先选你要的结果

项目做过六种获取或核对内容的尝试。**本仓库提供前两种的代码**。其余四种是独立原型或外部工作流，下面记录实现和验证结果，克隆仓库不会安装它们。

| 方案 | 从什么开始 | 最远能得到什么 | 哪里能用 |
|---|---|---|---|
| A · [浏览器采集](#browser) | 单篇链接、分享文本或作者主页 | 授权范围内可读的原始记录、媒体、Markdown，可选检索索引 | 仓库内 · `add`、`subscribe`、`update` |
| B · [离线收件箱](#demo) | 已导出的 TXT、RSS、Atom 文件 | 去重后的笔记 ID、缺件清单和需核对的条目 | 仓库内 · `python -m link2kb.inbox` |
| C · [授权订阅源](#feed) | 内容方提供的 HTTPS 订阅地址 | 新出现的链接、历史差异和来源健康记录 | 独立原型 · 需另有授权源 |
| D · [Mac 通知中心](#mac) | Mac 上实际可见的通知，包括手机转发的通知 | 疑似发布提醒 | 独立原型 · 真实通知覆盖率未知 |
| E · [手机与 iCloud](#cloud) | 快捷指令写出的通知文本 | 跨设备同步的待核对线索 | 独立原型 · 未验证真实新帖全程 |
| F · [浏览器 Agent](#agent) | 指定作者、观察范围和历史基线 | 可见卡片差异、可核实的详情和观察报告 | 外部实验 · 需要独立运行环境 |

**一条线索，三种不同结论。** 通知提到新标题，只能说收到提醒。清单里有完整链接但本地没有文件，可以说待导入。只有拿到原文、生成成稿并核对过文件，才有依据说已归档。是否能搜到，还要单独检查索引。

```mermaid
flowchart TD
    A["A 浏览器：单篇 / 主页 / 已订阅作者"] --> R["原始记录与媒体"]
    R --> P["转写、OCR、纠错、成稿"]
    P --> K["Markdown 与目录"]
    K --> V["可选 OpenViking 检索"]
    B["B 本地 TXT / RSS / Atom"] --> I["按笔记 ID 核对"]
    R -. 只读原件是否存在 .-> I
    K -. 只读成稿是否存在 .-> I
    I --> J["JSON 缺件报告"]
    C["C 授权源"] --> L["链接清单"]
    D["D 通知中心"] --> N["待核对提醒"]
    E["E 快捷指令与 iCloud"] --> N
    F["F 浏览器 Agent"] --> H["差异日报与可见详情"]
```

图中没有自动从提醒、日报或缺件报告跳转到采集的步骤。若已有完整链接，可以自行整理成 TXT 交给 B 核对。**来源首次出现、本地首次发现、作者实际发布时间是三个不同的时间。**

<a id="demo"></a>
## B · 一分钟试跑离线收件箱

适合先检查收藏清单有没有漏存，或在两个来源间去重。只需要 Python 3.11–3.13 标准库。下载[仓库源码](https://github.com/Gillian-2024/link2kb/archive/refs/heads/main.zip)并解压后，在根目录运行下面的虚构示例，不需要浏览器、账号、模型或数据库。

```bash
demo=$(mktemp -d)
cat > "$demo/links.txt" <<'TXT'
https://www.xiaohongshu.com/explore/aaaaaaaaaaaaaaaaaaaaaaaa
https://www.xiaohongshu.com/discovery/item/aaaaaaaaaaaaaaaaaaaaaaaa?source=demo
TXT
LINK2KB_HOME="$demo" python3 -m link2kb.inbox "$demo/links.txt"
```

这两条链接指向同一 ID，空目录里的预期输出为

```json
{
  "去重后": 1,
  "重复": 1,
  "需核对": [],
  "状态": {
    "待导入": ["aaaaaaaaaaaaaaaaaaaaaaaa"],
    "待整理": [],
    "缺原文": [],
    "原文与成稿齐全": []
  }
}
```

| 本地状态 | 原件 item.json | 成稿 Markdown | 下一步 |
|---|---|---|---|
| 待导入 | 无 | 无 | 先检查数据目录、来源和使用权限，旧文也可能没存过 |
| 待整理 | 有 | 无 | 检查媒体和整理记录 |
| 缺原文 | 无 | 有 | 先备份成稿并找回原件，暂缓重建 |
| 原文与成稿齐全 | 有 | 有 | 仅表示两个文件非空，内容质量另用 `check` 核对 |

**换成自己的清单。** 将 `LINK2KB_HOME` 指向专用数据根目录，再运行 `python3 -m link2kb.inbox links.txt saved.rss export.atom`。若所有条目都显示待导入，先确认根目录下有 `data/raw/xiaohongshu/` 和 `kb/xiaohongshu/`，再检查是否使用了不同的历史目录结构。

- TXT 每行一条完整链接。RSS/Atom 读取条目的 link、guid 或 id。输入为 UTF-8 普通文件，每个最多 5 MB，不接受符号链接或 DTD。
- 不展开短链。条目缺少有效链接、包含多个不同笔记 ID 或文件损坏时，保留其他可用结果，列出从 1 开始的文件和条目序号，返回非零退出码。
- [inbox.py](link2kb/inbox.py) 每次按标准路径重新核对，不写历史，不校验作者归属。输出保留 ID，去掉查询参数。请把报告当作私人数据保存。

<a id="browser"></a>
## A · 浏览器采集有三种入口

三种入口共用 [CLI](link2kb/cli.py) 和 [小红书适配器](link2kb/platforms/xiaohongshu.py)。它们的区别在于**是否展开主页、是否保存订阅、下次是否继续检查**。使用前先看文末的完整环境和目录说明，尤其要把可重建的成稿目录与自己的手写笔记分开。

| 入口 | 本次行为 | 留给下一次的状态 |
|---|---|---|
| `link2kb add "<笔记链接或分享文本>"` | 从每个参数中取第一个链接，读取单篇详情 | 保存原件和成稿，不新增作者订阅 |
| `link2kb add "<作者主页>"` | 收集本次页面可见列表，逐项检查已有记录，读取缺少的详情 | 不新增订阅。若作者已订阅，会更新其最近列表 |
| `link2kb subscribe "<作者主页>" --name "示例作者"`，随后按需运行 `link2kb update` | 注册时立即采集一次。后续 update 遍历已保存的作者 | 保存订阅、最近列表和运行标记。定时触发需要另行配置 |

**实际读取过程。** Playwright 打开有界面的 Chromium，使用独立浏览器配置目录，首次可能需要交互登录。主页从页面初始数据和页面自己加载的列表响应汇总笔记 ID，详情从页面内嵌数据读取，转换为统一的 [Item](link2kb/platforms/__init__.py)。图片下载后写入 `item.json`，视频下载在后续阶段进行。

**增量的含义。** CLI 能从链接识别出 ID 且同平台已有对应 `item.json` 时跳过该条。主页顺序调整通常不会重新导入同一 ID。短链可能无法提前判重，旧笔记改标题不一定刷新。首次看见的置顶旧文也可能被采集。要判断“刚发布”，还需要作者、发布日期和置顶证据。

**订阅的含义。** [调度模板](scripts/link2kb.plist.example) 与 CLI 分开。模板每天触发一次，普通 update 距离上次运行标记不足 68 小时会跳过。校验有问题或索引同步返回失败时，程序仍可能写入标记。检查结果请看 `CHECK.md` 和同步输出。仓库未默认安装定时任务。

> 仅在有明确授权、平台允许的范围内使用。页面不完整、登录异常或出现验证时，请停止操作。当前公开版可能跳过空详情继续处理，不能依赖它自动识别所有异常。浏览器登录态、原始记录和日志均应留在私人目录。

<a id="alternatives"></a>
## C–F · 其他方案分别解决什么问题

下列实验与上面的 Python 包独立，**没有对应的内置 CLI 子命令**。选择它们的关键是看自己能得到哪一种输入。

<a id="feed"></a>
### C · 有授权的 RSS/Atom 地址，想知道源里多了什么

独立程序按来源读取已配置的 HTTPS 订阅，利用 ETag 和 Last-Modified 判断是否有变化。解析出完整链接后，与历史 ID 合并，作者归属冲突时不覆盖旧记录。来源健康记录区分未修改、请求失败和解析异常，提醒发送失败时保留待补发记录。

它与 B 的区别在于 C 会访问指定订阅源，B 只读已经下载好的文件。两者都不会自动取得笔记正文。原型没有预置平台官方订阅源，覆盖范围取决于提供方。

<a id="mac"></a>
### D · Mac 能看到通知，希望只在本机筛出发布提醒

RedBookNotice 通过 macOS 辅助功能观察通知中心可见窗口，按来源和发布文案过滤。手机镜像连接成功、辅助功能已授权，只能证明前置条件满足。通知预览隐藏、系统未转发、窗口文字不可读，都可能让它没有结果。辅助功能的可访问范围较广，使用前要评估权限。

<a id="cloud"></a>
### E · 让手机先记录提醒，再让 Mac 读取文件

手机快捷指令按通知标题筛选，将标题、正文和时间写入 iCloud 云盘。Mac 侧的 CloudNotice 读取文件，再排除互动提醒和空记录。空时间记录只能证明文件可读，不能证明收到真实发布通知。与 D 相比，它把读取位置移到了手机上，也多了文件同步与访问权限两个依赖。

D 和 E 遇到完整链接时按 ID 去重，缺少链接时按作者、标题和日期近似合并，可能误合并或重复。两者只保存线索，均未验证真实新帖从推送到全文归档的完整过程。

<a id="agent"></a>
### F · 用浏览器 Agent 核对更新，或抽样研究代表作品

外部实验使用 Dot 浏览器观察可见页面。**追踪更新**时先建立历史基线，后续按 ID 对照，排除置顶变化、改名和重排。只有作者、基线后的发布日期、非置顶依据和独立链接均明确，才列入可归档候选。缺报、访问失败、待核实和确认无新增分别记录。账号无法确认或出现验证时停止。

**作品调研**时改用另一个选择规则。先标明看到了多少条、哪些互动数可读，再抽样看开场、关键画面和结尾。只能声称“已检查样本里最高”，仅凭点赞不能推断收藏排名。该流程输出研究记录，不自动导入完整作品。

一次回放用两篇历史样本，临时空库首次写入 2 篇，重放新增 0 篇。可见详情页有独立地址，也可能没有可读字幕。两轮主页抽查未获得可确认的新帖，无法计算真实新增的入库成功率。回放验证了重复处理，尚未验证持续覆盖、合盖补同步或长期运行。

<a id="pipeline"></a>
## 拿到原件以后，怎么变成可检索的知识？

浏览器采集和 `rebuild` 共用下列处理流程。离线收件箱、通知和外部日报不会自行进入这些步骤。

| 环节 | 具体处理 | 可以检查什么 |
|---|---|---|
| [媒体处理](link2kb/media.py) | 图文做图片 OCR；视频下载后用 mlx-whisper 本地转写，默认每 2 秒抽一帧，对画面下方区域做字幕 OCR | `video.mp4`、`transcript.txt`、`ocr.json`，按内容类型生成 |
| [整理与纠错](link2kb/refine.py) | 模型结合标题、正文、图中文字、字幕和转写生成摘要。程序核对原词、改字证据和要点数字 | `refined.json` 中的改字依据、缺少佐证的数字和拒绝原因 |
| [成稿](link2kb/build.py) | 每条笔记生成 Markdown，保留原文和可用的转写，再更新作者目录和主题索引 | 单篇成稿、`kb/README.md`、`kb/TOPICS.md` |
| [校验](link2kb/check.py) | 检查字段、图片、视频、转写、OCR、成稿和订阅最近列表中的缺项 | `kb/CHECK.md`，只检查已有资料，不刷新主页 |
| [检索](link2kb/viking.py) | 可选将 Markdown 交给 OpenViking，按问题检索 | `ask` 返回相关度、资源地址和摘要片段 |

例如，语音把「像素」听成「像数」，字幕出现了「像素」，改字记录就有了另一份证据。若改动前后文本长度相差超过 15%，程序保留原转写。要点里找不到出处的数字会被标记。**这些检查帮助定位疑点，不能证明作者观点正确。**

<details>
<summary>完整环境、命令与数据目录</summary>

完整工具链面向 macOS，建议 Apple Silicon、Python 3.11–3.13、uv、ffmpeg 和 ffprobe。在线入口另需 Chromium，安装依赖和首次下载模型可能联网。

```bash
git clone https://github.com/Gillian-2024/link2kb.git
cd link2kb
uv sync
uv run link2kb --help
# 仅浏览器采集需要
uv run playwright install chromium
```

- `uv run link2kb check` 写出校验报告。不要只看进程退出码。
- `uv run link2kb ask "哪条笔记讲过教室号？"` 需要已配置的 [OpenViking](https://github.com/volcengine/OpenViking)、`ov` 命令和已导入的索引。
- `uv run link2kb rebuild` 不重新打开作者主页，但可能下载缺失视频、调用模型并同步索引。`add --no-sync` 仅跳过索引同步，仍会处理内容。下游会检查整个数据目录，范围可能超过刚输入的链接。

```text
$LINK2KB_HOME/
  data/raw/<平台>/<作者ID>/<笔记ID>/    item.json、source.json、媒体和处理结果
  kb/<平台>/<作者>/<日期>-<笔记ID>.md   派生成稿
  kb/README.md   kb/TOPICS.md   kb/CHECK.md
  subscriptions.json                    订阅作者及最近列表
  logs/   .browser-profile/             运行记录与登录态
```

**请使用专用数据目录并先备份。** 成稿重建会清除规定目录层级内没有对应原件的 Markdown，并可能移除不含 Markdown 的子目录。不要指向手工笔记库或目录结构不同的旧版数据。模型服务可能收到正文、标签、OCR 和转写文本，先检查内容使用权限。

| [配置](link2kb/config.py) | 用途 |
|---|---|
| `LINK2KB_HOME` | 数据根目录，默认 `~/link2kb-data` |
| `LINK2KB_LLM_BASE_URL`、`LINK2KB_LLM_API_KEY` | Anthropic Messages 兼容端点与密钥，一起提供；未同时设置时尝试读取 Claude Code 设置中的 env |
| `LINK2KB_MODEL`、`LINK2KB_WHISPER` | 选择可用的整理模型和本地语音模型 |
| `LINK2KB_VIKING_URI` | 检索目录，默认 `viking://resources/link2kb` |

</details>

<a id="progress"></a>
## 验证与进展

| 日期 | 交付 | 验证范围 |
|---|---|---|
| 2026-12-20 | 补充六种方案对照和验证边界，发布离线收件箱 | 4 项收件箱测试，含跨文件去重、四种归档状态、链接边界、异常输入 |
| 2026-12-13 | 发布小红书适配器和通用处理流程 | 9 项核心测试，覆盖链接、媒体选择、字幕与转写过滤、纠错核验 |

在仓库根目录运行 `uv run python -m unittest discover tests`。当前 [核心测试](tests/test_core.py) 和 [收件箱测试](tests/test_inbox.py) 共 13 项，使用测试数据，不访问平台、不调模型。它们不验证平台登录、实际订阅覆盖或外部 Agent 可用性。

## 开发与参考

目前只注册了小红书适配器。扩展其他来源可参考 [Platform 接口](link2kb/platforms/__init__.py)，同时核对目标平台的链接解析、ID 判重和归档路径。请仅处理有权使用的内容，尊重平台规则和原作者权利。

借鉴了这些开源项目的思路：[MediaCrawler](https://github.com/NanmiCoder/MediaCrawler)、[XHS-Downloader](https://github.com/JoeanAmier/XHS-Downloader)（从页面状态取数）、[VidKnot](https://github.com/suonian/vidknot)（多源交叉校验转写）、[red-blue-cp](https://github.com/MuChengZJU/red-blue-cp)（产出锚定原文）、[xhs-note-capture-skill](https://github.com/Maki3991/xhs-note-capture-skill)（本地 RapidOCR）、[chubbyskills](https://github.com/chubbyguan/chubbyskills)（订阅调度）。
