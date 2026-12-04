"""成绩变化与锐评提示词测试。"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))
if str(PLUGIN_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT.parent))

os.environ.setdefault("ASTRBOT_ROOT", str(PLUGIN_ROOT / "tests" / "_out" / "review" / "astrbot_root"))

from astrbot_plugin_maimai_b50.b50.review import (  # noqa: E402
    REVIEW_DOMAIN_PROMPT,
    assess_player_profile,
    build_rating_recommendations,
    diff_records,
    format_b50_samples,
    format_changes,
    format_rating_recommendations,
)


def record(song_id, ach, dx=0, fc="", fs="", level_index=3, title="Song", level="14", ra=0, ds=14.5):
    return {
        "song_id": song_id,
        "level_index": level_index,
        "level_label": ["Basic", "Advanced", "Expert", "Master", "Re:Master"][level_index],
        "title": title,
        "level": level,
        "ds": ds,
        "type": "DX",
        "achievements": ach,
        "dxScore": dx,
        "fc": fc,
        "fs": fs,
        "ra": ra,
    }


class ReviewDiffTest(unittest.TestCase):
    def test_new_improved_and_fc_changes(self):
        old = [record(1, 99.0, 1000, "fc"), record(2, 98.0, 900)]
        new = [
            record(1, 99.5, 1100, "ap"),  # 成绩和 FC 都变
            record(2, 98.0, 900),         # 没变
            record(3, 100.5, 1200, "ap", "fs"),  # 新成绩
        ]
        changes = diff_records(old, new)
        self.assertEqual(len(changes), 2)
        titles = {entry["title"] for entry in changes}
        self.assertIn("Song", titles)
        by_song = {entry["title"] + str(entry["new"]): entry for entry in changes}
        self.assertTrue(any(entry["new"] for entry in changes))
        self.assertTrue(any(not entry["new"] and entry["old_fc"] == "FC" and entry["new_fc"] == "AP" for entry in changes))

    def test_no_change(self):
        old = [record(1, 99.0), record(2, 98.0)]
        new = [record(1, 99.0), record(2, 98.0)]
        self.assertEqual(diff_records(old, new), [])

    def test_format_contains_game_terms(self):
        changes = diff_records([record(1, 98.0, 900, "none")], [record(1, 99.5, 1100, "ap", "fs")])
        text = format_changes(changes, "TestPlayer", 16000)
        self.assertIn("99.5000%", text)
        self.assertIn("DX 分", text)
        self.assertIn("FC/AP", text)
        self.assertIn("TestPlayer", text)

    def test_format_b50_samples(self):
        from types import SimpleNamespace

        scores = [
            SimpleNamespace(
                title=f"Song {index}", level_index=3, level="14", ds=14.5,
                chart_type="DX", achievements=99.5, dx_score=1100,
                fc="ap", fs="fs", rating=300,
            )
            for index in range(1, 6)
        ]
        text = format_b50_samples(scores, "TestPlayer", 16000)
        self.assertIn("没有分数变化", text)
        self.assertEqual(text.count("Song "), 5)
        self.assertIn("当前 B50", text)


class RatingRecommendationTest(unittest.TestCase):
    def _make_player(self):
        from types import SimpleNamespace
        from astrbot_plugin_maimai_b50.b50.rating import maimai_rating

        b35 = [
            SimpleNamespace(
                song_id=idx,
                title=f"Old {idx}",
                level_index=3,
                level="13+",
                ds=13.7,
                chart_type="SD",
                achievements=100.5 if idx <= 30 else 100.1,
                dx_score=2000,
                fc="fc" if idx % 2 == 0 else None,
                fs=None,
                rating=maimai_rating(13.7, 100.5 if idx <= 30 else 100.1),
            )
            for idx in range(1, 36)
        ]
        b15 = [
            SimpleNamespace(
                song_id=10000 + idx,
                title=f"New {idx}",
                level_index=3,
                level="13+",
                ds=13.6,
                chart_type="DX",
                achievements=100.5 if idx <= 10 else 99.7,
                dx_score=2000,
                fc=None,
                fs=None,
                rating=maimai_rating(13.6, 100.5 if idx <= 10 else 99.7),
            )
            for idx in range(1, 16)
        ]
        total = sum(s.rating for s in b35 + b15)
        return SimpleNamespace(name="TestPlayer", rating=total, b35=b35, b15=b15)

    def test_recommendations_respect_skill_cap_and_gain(self):
        import random

        player = self._make_player()
        music_data = [
            # 合理定数（13.7），打到鸟+（308）高于 B35 地板（296），应该入选
            {
                "id": "5001",
                "title": "Good Old Chart",
                "type": "SD",
                "ds": [5.0, 8.0, 11.5, 13.7],
                "level": ["5", "8", "11+", "13+"],
                "basic_info": {"is_new": False, "genre": "舞萌"},
            },
            # 合理新曲定数（13.6），打到鸟+（306）高于 B15 地板（286），应该入选
            {
                "id": "15002",
                "title": "Good New Chart",
                "type": "DX",
                "ds": [5.0, 8.0, 11.5, 13.6],
                "level": ["5", "8", "11+", "13+"],
                "basic_info": {"is_new": True, "genre": "舞萌"},
            },
            # 定数 14.9 严重超出玩家实力（13.7），绝对不能推荐
            {
                "id": "5003",
                "title": "Way Too Hard Boss",
                "type": "SD",
                "ds": [6.0, 9.0, 13.0, 14.9],
                "level": ["6", "9", "13", "14+"],
                "basic_info": {"is_new": False, "genre": "舞萌"},
            },
            # 宴会场谱面（id >= 100000），绝对不能推荐
            {
                "id": "100501",
                "title": "Utage Chart",
                "type": "DX",
                "ds": [13.7],
                "level": ["13+?"],
                "basic_info": {"is_new": True, "genre": "宴会場"},
            },
        ]

        profile = assess_player_profile(player)
        self.assertLessEqual(profile["comfortable_ds_cap"], 13.7)

        rec = build_rating_recommendations(player, music_data, rng=random.Random(42))
        self.assertTrue(rec["in_b50"])
        # 在榜候选不能包含已经 100.5% 鸟+ 封顶的谱面
        for item in rec["in_b50"]:
            self.assertLess(item["current_ach"], 100.5)
            self.assertGreaterEqual(item["gain"], 2)
            self.assertLessEqual(item["ds"], profile["comfortable_ds_cap"])

        catalog_titles = {item["title"] for item in rec["catalog"]}
        self.assertIn("Good Old Chart", catalog_titles)
        self.assertIn("Good New Chart", catalog_titles)
        self.assertNotIn("Way Too Hard Boss", catalog_titles)
        self.assertNotIn("Utage Chart", catalog_titles)

        formatted = format_rating_recommendations(rec)
        self.assertIn("吃分推荐：", formatted)
        self.assertIn("严禁要求追求 FC", formatted)
        self.assertIn("100.5000%", REVIEW_DOMAIN_PROMPT)
        self.assertIn("100.0000%", REVIEW_DOMAIN_PROMPT)
        self.assertIn("对 DX Rating 增长没有任何作用", REVIEW_DOMAIN_PROMPT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
