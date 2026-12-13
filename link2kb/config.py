"""路径与外部服务配置。代码仓库不存任何数据与密钥。

数据根目录 LINK2KB_HOME（默认 ~/link2kb-data）：
  data/raw/<platform>/<author_id>/<item_id>/   原始抓取，生成后不改
  kb/<platform>/<作者>/<日期>-<item_id>.md      成稿（派生物，可随时重建）
  subscriptions.json                           订阅清单
  logs/  .browser-profile/                     运行日志、登录态
"""
import json
import os
from pathlib import Path

HOME = Path(os.environ.get("LINK2KB_HOME", Path.home() / "link2kb-data")).expanduser()
RAW = HOME / "data" / "raw"
KB = HOME / "kb"
LOGS = HOME / "logs"
PROFILE = HOME / ".browser-profile"
SUBS = HOME / "subscriptions.json"

# OpenViking：kb/ 整体镜像到这个 URI，供 viking-solo / Claude Code 自然语言检索
VIKING_URI = os.environ.get("LINK2KB_VIKING_URI", "viking://resources/link2kb")

# LLM：默认复用 Claude Code 的网关配置（~/.claude/settings.json 的 env），也可用环境变量覆盖
CLAUDE_SETTINGS = Path.home() / ".claude" / "settings.json"
LLM_MODEL = os.environ.get("LINK2KB_MODEL", "claude-sonnet-5")
WHISPER_MODEL = os.environ.get("LINK2KB_WHISPER", "mlx-community/whisper-large-v3-turbo")


def llm_gateway():
    base = os.environ.get("LINK2KB_LLM_BASE_URL")
    key = os.environ.get("LINK2KB_LLM_API_KEY")
    if base and key:
        return base.rstrip("/"), key
    # 不读进程里的 ANTHROPIC_*：交互会话可能临时指向本地代理，定时任务读不到
    env = json.loads(CLAUDE_SETTINGS.read_text()).get("env", {})
    return env["ANTHROPIC_BASE_URL"].rstrip("/"), env.get("ANTHROPIC_AUTH_TOKEN") or env.get("ANTHROPIC_API_KEY")
