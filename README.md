# link2kb

把有权使用的内容整理成可检索的 Markdown。先用本地清单找出还有哪些笔记缺原件、缺成稿，再按需做视频转写、图文识别、纠错和检索。

## 我在做什么

收藏过的内容，常常只剩一个链接。想再找到视频里的一句话，需要知道原文在哪、语音识别有没有听错、关键词能不能搜到。link2kb 保留原件和纠错依据，把它们整理到按作者和主题索引的知识库中。

当前适配小红书。**离线核对**只读取本地导出和归档，不登录、不访问平台、不调用模型。**在线采集和内容加工**有额外权限和外部服务要求，见下文。

## 做了什么

| 日期 | 进展 |
|---|---|
| 12-20 | 新增[离线收件箱](link2kb/inbox.py)。合并 TXT、RSS 和 Atom 导出，按笔记 ID 去重，对照原件与成稿。新增 4 项测试，覆盖重复、缺件、异常输入和离线运行。 |
| 12-13 | 将采集、媒体处理、纠错、成稿、校验和 OpenViking 接口整理成 Python 包，首批 9 项单元测试。旧流程的归档校验结果与新包端到端验证分开记录。 |

**验收范围**　离线清点和核心逻辑使用虚构数据验证。完整订阅周期、真实新增自动入库、其他平台接入均未作为本版本的验收结果。仓库不含个人数据、日报、登录态或已启用的定时任务。

## 你想用，怎么做

### 1. 先用两条虚构链接试跑

在仓库根目录运行（例如先用 `git clone https://github.com/Gillian-2024/link2kb.git` 克隆，再进入 `link2kb`），离线核对只需要 Python 3.11–3.13 标准库。示例使用临时空目录，不会改动已有知识库。

```bash
demo=$(mktemp -d)
cat > "$demo/links.txt" <<'TXT'
https://www.xiaohongshu.com/explore/aaaaaaaaaaaaaaaaaaaaaaaa
https://www.xiaohongshu.com/discovery/item/aaaaaaaaaaaaaaaaaaaaaaaa?source=demo
TXT
LINK2KB_HOME="$demo" python3 -m link2kb.inbox "$demo/links.txt"
```

预期为去重后 1 条、重复 1 条、待导入 1 条。换成自己的本地文件时，将 `LINK2KB_HOME` 指向独立的 link2kb 数据目录。可一次传入多个文件，例如 `python3 -m link2kb.inbox links.txt saved.rss export.atom`。

- 每个文件最多 5 MB，UTF-8。TXT 每行一条完整链接。RSS/Atom 读取条目的 link、guid 或 id。只接受本地普通文件，不跟随输入文件的符号链接，不解析 DTD。
- 结果以 JSON 输出到终端，包含笔记 ID，仍应按私人数据保管。链接参数、文件路径和原文不输出。短链不展开，条目有多个不同笔记 ID 时留待核对。文件与条目序号从 1 开始。发现异常时保留其余结果，并以非零状态退出。
- 同一 ID 在不同文件、不同 URL 形式下只算一条。置顶、标题和顺序不参与判断。**待导入只说明本地没找到对应文件**，不能据此判断刚刚发布，也不能证明作者归属。空数据目录会让全部有效链接显示为待导入。

|本地状态|原件 item.json|成稿 Markdown|建议|
|---|---|---|---|
|待导入|无|无|先核对来源、作者、日期和使用权限|
|待整理|有|无|检查下游处理记录|
|缺原文|无|有|先备份成稿、找回原件，暂缓重建|
|原文与成稿齐全|有|有|内容完整性另用 check 检查|

以上仅按标准路径、文件名和非空文件判断。清点不写入状态，不拉取订阅源，不自动转入采集流程。

### 2. 使用完整工具链

本地测试环境为 macOS、Apple Silicon、Python 3.12。完整功能依赖 uv、ffmpeg，浏览器适配器另需 Chromium。运行下列安装命令需要网络。检索需要已配置的 [OpenViking](https://github.com/volcengine/OpenViking) 和 `ov` 命令。

```bash
uv sync
export LINK2KB_HOME=~/link2kb-data
uv run link2kb --help
```

|命令|影响范围|
|---|---|
| `check` | 检查已有归档，写入 kb/CHECK.md。订阅漏项对照上次保存的列表，不刷新主页。 |
| `ask` | 查询已配置的 OpenViking 索引。 |
| `rebuild` | 可能下载缺失媒体、请求模型、重建成稿及同步索引。会清理派生目录下没有对应原件的成稿。仅在备份后对专用目录使用。 |
| `add`、`subscribe`、`update` | 会访问平台或外部服务。subscribe 会立即执行首次采集。只在具有明确授权时使用，遇到登录异常、验证或访问限制应停止。 |

不要将手工维护的笔记或第三方归档直接放进工具管理的 `kb/`。整理阶段可能将正文、转写和图片识别结果发送到配置的模型服务，请在使用前确认数据权限。

## 怎么做到的

媒体处理会复用已有文件。成稿和目录会全量重建，外部调用可能产生费用。

| 步骤 | 文件 | 做法 |
|---|---|---|
| 清点 | `inbox.py` | 本地导出与归档按 ID 核对，独立运行 |
| 采集 | `platforms/xiaohongshu.py` | 浏览器适配器，输出统一条目和原始资料 |
| 下载 | `media.py` | 视频直接走 CDN，4 路并发；先写临时文件再改名，中断不留坏文件 |
| 转写 | `media.py` | 本机 mlx-whisper（large-v3-turbo）；无人声视频常被识别出「字幕志愿者」之类的幻觉句，识别后标成「未识别到人声」 |
| OCR | `media.py` | 本机 RapidOCR：图片里的文字，以及视频画面字幕（每 2 秒取一帧、只看下方字幕区、过滤时间码和水印、跨帧去重） |
| 纠错整理 | `refine.py` | LLM 按「画面字幕 > 正文和图片文字 > 上下文」的证据顺序纠正语音识别错字，并写摘要、要点、主题 |
| 机器核验 | `refine.py` | 不靠模型自觉：改字的原词必须真的在原转写里，否则丢弃；改后的词在字幕或正文里出现才算「有佐证」；要点里的数字必须能在原材料里找到，找不到标 ⚠；纠错前后字数差超过 15% 视为改写过度，整段弃用 |
| 成稿 | `build.py` | 每条一篇 Markdown，全量重建；生成按作者的目录和跨平台主题索引 |
| 校验 | `check.py` | 字段、图片张数、视频能否打开、转写字数与时长之比、OCR、整理、成稿，以及订阅作者主页上有没有漏抓 |
| 入库 | `viking.py` | 用 `ov add-resource` 把成稿目录镜像进 OpenViking（再次导入自动差异更新），`ov find` 检索 |

一个实测例子：一条口播视频的语音识别把「创业公司」听成「成员公司」、「绩优」听成「技优」、「脱颖而出」听成「脱印而出」。画面字幕里有正确写法，纠错时 5 处改字全部找到了佐证。

每篇成稿的结构：元信息（平台、作者、日期、原文链接、标签、主题、互动数）→ 摘要 → 要点 → 正文 → 图片文字 → 视频转写（纠错版，列出每处改字和有没有佐证，原始识别结果折叠保留）→ 图片。

借鉴了这些开源项目的思路：[MediaCrawler](https://github.com/NanmiCoder/MediaCrawler)、[XHS-Downloader](https://github.com/JoeanAmier/XHS-Downloader)（从页面状态取数）、[VidKnot](https://github.com/suonian/vidknot)（多源交叉校验转写）、[red-blue-cp](https://github.com/MuChengZJU/red-blue-cp)（产出锚定原文）、[xhs-note-capture-skill](https://github.com/Maki3991/xhs-note-capture-skill)（本地 RapidOCR）、[chubbyskills](https://github.com/chubbyguan/chubbyskills)（订阅调度）。

## 数据放在哪

请把数据和密钥放在仓库之外。数据目录由 `LINK2KB_HOME` 指定：

```text
$LINK2KB_HOME/
  data/raw/<平台>/<作者id>/<内容id>/   原始抓取：item.json source.json 图片 视频 transcript.txt ocr.json refined.json
  kb/<平台>/<作者>/<日期>-<内容id>.md    成稿；kb/README.md（目录）TOPICS.md（主题索引）CHECK.md（校验结果）
  subscriptions.json                   订阅清单
  logs/  .browser-profile/             日志、登录态
```

`data/raw` 是原件，生成后不改；`kb/` 全是派生物，重建前先备份。

## 配置

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `LINK2KB_HOME` | `~/link2kb-data` | 数据目录 |
| `LINK2KB_LLM_BASE_URL` / `LINK2KB_LLM_API_KEY` | 读 `~/.claude/settings.json` 的 `env` | Anthropic Messages 兼容网关 |
| `LINK2KB_MODEL` | `claude-sonnet-5` | 纠错整理用的模型 |
| `LINK2KB_WHISPER` | `mlx-community/whisper-large-v3-turbo` | 转写模型 |
| `LINK2KB_VIKING_URI` | `viking://resources/link2kb` | OpenViking 入库位置 |

## 扩展新平台

在 `link2kb/platforms/` 加一个模块，实现 `Platform` 的 `kind` / `fetch_item` / `list_author`，产出统一的 `Item` 字段，再加进 `registry()`。下载、转写、OCR、纠错、成稿、校验、入库都不用改。

## 开发

```bash
uv run python -m unittest discover tests   # 不联网、不调模型
```

## 边界

- **仅供个人学习检索**。遵守平台规则和授权范围，公开可见不等于允许自动采集。内容版权归原作者。
- 平台改版可能让抓取失效，需要修对应的适配器；下游不受影响。
- AI 纠错没有逐句人工复核；拿不准时宁可不改，所以仍可能残留错字。
- 摘要只依据内容本身，不核查作者观点对错。
