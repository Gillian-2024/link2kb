"""平台适配器。每个平台只负责「链接 → 原始数据落盘」，下游流水线（下载、转写、OCR、纠错、建库、入库）通用。

新增平台：在本目录加一个模块，实现 Platform 子类并加进 REGISTRY。
抓到的每条内容落成 data/raw/<platform>/<author_id>/<item_id>/item.json，字段统一为 Item：
  id, platform, type(text|image|video), title, desc, tags[], author{id,name}, published_at(epoch 秒),
  url, stats{likes,collects,comments}, images[url], video_url
"""
import re
from dataclasses import asdict, dataclass, field


@dataclass
class Item:
    id: str
    platform: str
    type: str
    title: str
    desc: str
    url: str
    author: dict
    published_at: int | None = None
    tags: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    images: list = field(default_factory=list)
    video_url: str = ""

    def to_dict(self):
        return asdict(self)


class Platform:
    name = ""
    url_patterns: list[str] = []

    def matches(self, url: str) -> bool:
        return any(re.search(p, url) for p in self.url_patterns)

    def kind(self, url: str) -> str:
        """'item' 单条内容，'author' 作者主页（订阅用）。"""
        raise NotImplementedError

    async def fetch_item(self, url: str) -> tuple[Item, dict] | None:
        """返回 (统一字段, 平台原始数据)；取不到返回 None。"""
        raise NotImplementedError

    async def close(self):
        pass

    async def list_author(self, url: str) -> tuple[str, list[str]]:
        """返回 (author_id, 该作者全部内容链接)。"""
        raise NotImplementedError


def registry():
    from .xiaohongshu import Xiaohongshu
    return [Xiaohongshu()]


def resolve(url: str) -> Platform:
    for p in registry():
        if p.matches(url):
            return p
    raise ValueError(f"暂不支持的链接：{url}（已支持：{', '.join(p.name for p in registry())}）")


def extract_url(text: str) -> str:
    """分享口令里常带标题、emoji、中文尾巴，只取第一个 http(s) 链接。"""
    m = re.search(r"https?://[^\s，。】)）\"']+", text)
    if not m:
        raise ValueError("没找到链接")
    return m.group(0)
