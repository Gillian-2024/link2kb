"""只使用临时目录和虚构 ID。"""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from link2kb.inbox import MAX_BYTES, note_id, scan

A, B, C, D = [ch * 24 for ch in "abcd"]
BASE = "https://www.xiaohongshu.com/explore/"


class TestInbox(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def test_local_state(self):
        src = self.write("links.txt", "\n".join(BASE + x for x in [D, C, B, A]))
        for nid in (B, D):
            self.write(f"data/raw/xiaohongshu/author/{nid}/item.json", "{}")
        for nid in (C, D):
            self.write(f"kb/xiaohongshu/sample/2026-01-01-{nid}.md", "draft")
        self.write(f"kb/xiaohongshu/sample/unknown-{A}.md", "")
        self.write(f"data/raw/other/author/{A}/item.json", "{}")
        self.assertEqual(scan([src], self.root)["状态"],
                         {"待导入": [A], "待整理": [B], "缺原文": [C], "原文与成稿齐全": [D]})

    @patch("socket.socket", side_effect=AssertionError("unexpected network"))
    def test_dedup_offline(self, _):
        files = [
            self.write("one.txt", "\ufeff" + BASE + A + "?private=hidden"),
            self.write("two.rss", f"<rss><channel><item><link>{BASE}{A}</link></item></channel></rss>"),
            self.write("three.atom", f'<feed xmlns="urn:test"><entry><link href="{BASE}{A.upper()}#private"/></entry></feed>'),
        ]
        report = scan(files, self.root)
        self.assertEqual((report["去重后"], report["重复"], report["需核对"]), (1, 2, []))
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual(report, scan(files, self.root))
        self.assertEqual(set(self.root.iterdir()), set(files))

    def test_link_boundaries(self):
        self.assertEqual(note_id(f"https://m.xiaohongshu.com/user/profile/{A}/{B}"), B)
        self.assertEqual(note_id(f"https://xiaohongshu.com/discovery/item/{A}/"), A)
        for link in ["https://xhslink.com/o/example", BASE + A + "x", "https://example.org/?" + BASE + A,
                     BASE.replace(".com/", ".com.example/") + A, "https://[invalid"]:
            self.assertIsNone(note_id(link))

    def test_partial_failure(self):
        files = [
            self.write("mixed.txt", BASE + A + "\nhttps://xhslink.com/o/private"),
            self.write("bad.xml", "<rss>"),
            self.write("ambiguous.xml", f"<item><link>{BASE}{A}</link><guid>{BASE}{B}</guid></item>"),
            self.write("entity.xml", '<!DOCTYPE rss [<!ENTITY x "private">]><rss/>'),
            self.write("empty.txt", " "),
            self.write("large.txt", "x" * (MAX_BYTES + 1)),
            self.root / "private.txt",
        ]
        report = scan(files, self.root)
        self.assertEqual(report["状态"]["待导入"], [A])
        self.assertEqual([e["source"] for e in report["需核对"]], list(range(1, 8)))
        self.assertNotIn("private", json.dumps(report))
