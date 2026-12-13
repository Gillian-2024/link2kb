"""不联网、不调模型的核心逻辑测试：链接识别、字幕过滤、纠错核验、幻觉过滤。

运行：uv run python -m unittest discover tests
"""
import unittest

from link2kb.media import _is_hallucination, _is_subtitle
from link2kb.platforms import extract_url, resolve
from link2kb.platforms.xiaohongshu import pick_video_url
from link2kb.refine import verify


class TestLinks(unittest.TestCase):
    def test_extract_from_share_text(self):
        text = "【@示例博主 在小红书已经有100个粉丝，点击链接查看Ta的主页>> https://xhslink.com/o/AbCdEf123】"
        self.assertEqual(extract_url(text), "https://xhslink.com/o/AbCdEf123")

    def test_resolve_and_kind(self):
        p = resolve("https://www.xiaohongshu.com/explore/aaaaaaaaaaaaaaaaaaaaaaaa")
        self.assertEqual(p.name, "xiaohongshu")
        self.assertEqual(p.kind("https://www.xiaohongshu.com/explore/aaaaaaaaaaaaaaaaaaaaaaaa"), "item")
        self.assertEqual(p.kind("https://www.xiaohongshu.com/user/profile/bbbbbbbbbbbbbbbbbbbbbbbb"), "author")
        self.assertEqual(p.kind("https://www.xiaohongshu.com/user/profile/bbbbbbbbbbbbbbbbbbbbbbbb/"
                                "aaaaaaaaaaaaaaaaaaaaaaaa"), "item")

    def test_unsupported(self):
        with self.assertRaises(ValueError):
            resolve("https://example.com/a")

    def test_pick_video_prefers_small_mp4(self):
        note = {"video": {"media": {"stream": {"EF5": [{"masterUrl": "b", "format": "fmp4", "size": 1}],
                                               "EF4": [{"masterUrl": "a", "format": "mp4", "size": 9}]}}}}
        self.assertEqual(pick_video_url(note), "a")


class TestMediaFilters(unittest.TestCase):
    def test_subtitle_filter(self):
        self.assertTrue(_is_subtitle("今年我在互联网正好十年了"))
        for noise in ("0210", "JUay", "200", "大厂"):
            self.assertFalse(_is_subtitle(noise))

    def test_hallucination(self):
        self.assertTrue(_is_hallucination("字幕志愿者 李宗盛\n字幕志愿者 李宗盛"))
        self.assertFalse(_is_hallucination("今天聊聊大厂\n字幕志愿者"))


class TestVerify(unittest.TestCase):
    base = {"summary": "s", "topics": ["职场"]}

    def test_drops_invented_fix_and_marks_evidence(self):
        transcript = "我在成员公司工作，用技优的惯性去适应"
        out = verify({**self.base, "key_points": ["工作 10 年"], "transcript_fixed": "我在创业公司工作，用绩优的惯性去适应",
                      "fixes": [{"from": "成员", "to": "创业"}, {"from": "技优", "to": "绩优"}, {"from": "不存在", "to": "x"}]},
                     transcript, material="正好10年 创业公司\n" + transcript, evidence="从一开始在创业公司")
        self.assertEqual([f["from"] for f in out["fixes"]], ["成员", "技优"])
        self.assertEqual(out["fixes"][0]["evidence"], "有佐证")
        self.assertEqual(out["fixes"][1]["evidence"], "仅上下文")
        self.assertEqual(len(out["checks"]["dropped_fixes"]), 1)
        self.assertEqual(out["checks"]["unanchored_points"], [])

    def test_unanchored_number(self):
        out = verify({**self.base, "key_points": ["收入翻了 5 倍"], "transcript_fixed": "", "fixes": []},
                     "", material="收入翻了三到五倍", evidence="")
        self.assertEqual(out["checks"]["unanchored_points"], ["收入翻了 5 倍"])

    def test_rewrite_rejected(self):
        out = verify({**self.base, "key_points": [], "transcript_fixed": "短", "fixes": [{"from": "很长", "to": "短"}]},
                     "这是一段很长很长的原始转写文字", material="", evidence="")
        self.assertEqual(out["transcript_fixed"], "")
        self.assertEqual(out["fixes"], [])
        self.assertTrue(out["checks"]["rewrite_rejected"])


if __name__ == "__main__":
    unittest.main()
