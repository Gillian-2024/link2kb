# link2kb

一个链接进，一篇可检索的知识出：抓取小红书等平台内容，转写、OCR、纠错、整理后入库 OpenViking，支持自然语言调取。

## 我在做什么

刷到好内容时，收藏夹只解决了「存下来」，没解决「以后找得到、看得懂」。视频里说的话搜不到，图片里的字搜不到，过几个月连自己收藏过什么都不记得。

link2kb 想把这件事变成一句话：丢一个链接进来，它自动把内容抓下来、把视频里说的话和画面里的字都转成文字、纠正识别错误、写好摘要和要点，存成一篇 Markdown，再导入本地知识库。之后用自然语言提问就能找回来，比如「之前收藏的那篇平价登山鞋推荐了哪几款」。

先做小红书，架构按「平台适配器 + 通用流水线」拆开，之后接 B 站、抖音、微信公众号、新闻资讯，只需要新增一个适配器。

## 做了什么

| 日期 | 进展 |
|---|---|
| 12-13 | 跑通小红书全链路：拟人化抓取 → 视频下载 → 本地语音转写 → 本地 OCR（图片文字 + 视频画面字幕）→ LLM 纠错整理 + 机器核验 → Markdown 成稿 → 完整性校验 → 订阅与每 3 天例行增量；用两位博主共 67 条笔记（43 条视频）实测，校验 0 异常。重构为平台无关的 `link2kb` 包与命令行，9 项单元测试 |

**当前状态**：流水线各环节已在真实数据上分别跑通；整合后的 `link2kb` 命令在测试数据上跑通了成稿、校验和纠错。以下还没做完：

- [ ] 用整合后的 `link2kb` 命令对全量数据跑一遍端到端（含画面字幕参与的新版纠错）
- [ ] 导入 OpenViking 并实测 `link2kb ask` 的检索效果
- [ ] 用 `link2kb update` 接管例行任务
- [ ] 接入 B 站、抖音、微信公众号、新闻资讯

## 你想用，怎么做

**环境**：macOS（Apple Silicon，转写用 mlx-whisper）、Python 3.11–3.13、[uv](https://docs.astral.sh/uv/)、ffmpeg。入库和检索需要本机跑着 [OpenViking](https://github.com/volcengine/OpenViking) 并装好 `ov` 命令；不装也能用，只是跳过入库。

```bash
git clone https://github.com/Gillian-2024/link2kb.git && cd link2kb
uv sync && uv run playwright install chromium
export LINK2KB_HOME=~/link2kb-data              # 数据放哪，默认就是这个
export LINK2KB_LLM_BASE_URL=https://你的网关      # 任意 Anthropic Messages 兼容接口
export LINK2KB_LLM_API_KEY=你的密钥
export LINK2KB_MODEL=claude-sonnet-5           # 你的网关里的模型名

uv run link2kb add "<小红书笔记链接，或整段分享口令>"   # 也可以是作者主页链接，会抓全部笔记
uv run link2kb ask "平价登山鞋推荐了哪几款"
```

首次运行会弹出浏览器，扫码登录小红书。登录态存在数据目录，之后复用。**建议用小号**。

其他命令：

```bash
uv run link2kb subscribe "<作者主页链接>" --name 某博主   # 订阅，例行任务会抓它的增量
uv run link2kb update --force                          # 立即抓一遍订阅增量
uv run link2kb rebuild                                 # 只重跑下游（不抓取）
uv run link2kb check                                   # 完整性校验
```

例行任务（每 3 天抓一次订阅增量）：把 `scripts/link2kb.plist.example` 里的 `__REPO__`、`__UV__`、`__DATA__` 换成你的路径，放进 `~/Library/LaunchAgents/` 后 `launchctl load`。

## 怎么做到的

每一步只处理新增或过期的内容，结果缓存在条目目录，重跑不会重复花时间和钱。

| 步骤 | 文件 | 做法 |
|---|---|---|
| 抓取 | `platforms/xiaohongshu.py` | Playwright 驱动有界面的浏览器，单线程、随机停顿、滚动、每 15 条长休息；从页面内嵌的 `window.__INITIAL_STATE__` 取数据，不调私有签名接口、不注入 Cookie |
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

代码仓库不存任何数据和密钥。数据目录由 `LINK2KB_HOME` 指定：

```text
$LINK2KB_HOME/
  data/raw/<平台>/<作者id>/<内容id>/   原始抓取：item.json source.json 图片 视频 transcript.txt ocr.json refined.json
  kb/<平台>/<作者>/<日期>-<内容id>.md    成稿；kb/README.md（目录）TOPICS.md（主题索引）CHECK.md（校验结果）
  subscriptions.json                   订阅清单
  logs/  .browser-profile/             日志、登录态
```

`data/raw` 是原件，生成后不改；`kb/` 全是派生物，删了能重建。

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

- **仅供个人学习检索**。小红书用户协议禁止未经授权的自动化抓取；请只抓公开内容、控制频率、不要再分发或商用。抓取内容的版权归原作者。
- 平台改版可能让抓取失效，需要修对应的适配器；下游不受影响。
- AI 纠错没有逐句人工复核；拿不准时宁可不改，所以仍可能残留错字。
- 摘要只依据内容本身，不核查作者观点对错。
