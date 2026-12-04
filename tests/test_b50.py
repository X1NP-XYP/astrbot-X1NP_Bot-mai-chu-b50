"""离线测试：解析、Rating 公式、渲染、触发词。

运行（在插件目录下）::

    python -m unittest discover -s tests -v
"""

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

# 导入 main 会连带导入 astrbot，astrbot 默认会在当前目录下建 data/；把它的根目录
# 指到测试输出目录，避免污染插件源码目录。
os.environ.setdefault("ASTRBOT_ROOT", str(PLUGIN_ROOT / "tests" / "_out" / "astrbot_root"))

from b50.divingfish import DivingFishClient  # noqa: E402
from b50.lxns import ChuCatalog, build_player  # noqa: E402
from b50.models import ChuPlayer, ChuScore, MaiScore  # noqa: E402
from b50.rating import chunithm_rating, maimai_rating  # noqa: E402
from b50.render import render_chunithm_b50, render_maimai_b50  # noqa: E402

OUT_DIR = PLUGIN_ROOT / "tests" / "_out"


def mai_chart(index: int, is_dx: bool, **overrides):
    chart = {
        "song_id": (10000 + index) if is_dx else index,
        "title": f"Song {index}",
        "type": "DX" if is_dx else "SD",
        "level_index": 3,
        "level": "14+",
        "ds": 14.7,
        "achievements": 100.5,
        "dxScore": 2500,
        "ra": 330,
        "rate": "sss",
        "fc": "ap",
        "fs": "fsd",
    }
    chart.update(overrides)
    return chart


class DivingFishParseTest(unittest.TestCase):
    def test_b50_parse(self):
        payload = {
            "nickname": "测试玩家",
            "username": "tester",
            "rating": 16000,
            "plate": "真·舞姬",
            "additional_rating": 12,
            "charts": {
                "sd": [mai_chart(i, False) for i in range(1, 36)],
                "dx": [mai_chart(i, True) for i in range(15)],
            },
        }
        player = DivingFishClient._parse_player(payload)
        self.assertEqual(player.name, "测试玩家")
        self.assertEqual(player.rating, 16000)
        self.assertEqual(len(player.b35), 35)
        self.assertEqual(len(player.b15), 15)
        self.assertEqual(player.b35_sum, 35 * 330)
        self.assertEqual(player.b15_sum, 15 * 330)
        self.assertEqual(player.b35[0].diff_name, "MASTER")
        self.assertTrue(player.b15[0].is_dx)
        self.assertEqual(player.b35[0].fc_name, "AP")
        self.assertEqual(player.b35[0].fs_name, "FDX")

    def test_old_field_names(self):
        # 老版本水鱼接口使用 songs_id，且可能没有 rate
        chart = mai_chart(3, False)
        chart.pop("song_id")
        chart["songs_id"] = 3
        chart.pop("rate")
        payload = {"user": {"nickname": "旧接口", "rating": 1000}, "charts": {"sd": [chart], "dx": []}}
        player = DivingFishClient._parse_player(payload)
        self.assertEqual(player.b35[0].song_id, 3)
        self.assertEqual(player.b35[0].rate, "sssp")

    def test_empty_charts(self):
        with self.assertRaises(Exception):
            DivingFishClient._parse_player({"nickname": "空", "charts": {"sd": [], "dx": []}})


class RatingTest(unittest.TestCase):
    def test_maimai_rating(self):
        self.assertEqual(maimai_rating(13.0, 100.5), int(13.0 * 22.4 * 100.5 / 100))
        self.assertEqual(maimai_rating(13.0, 100.0), int(13.0 * 21.6))
        self.assertEqual(maimai_rating(14.0, 97.0), int(14.0 * 20.0 * 97 / 100))

    def test_chunithm_rating(self):
        self.assertEqual(float(chunithm_rating(15.0, 1_009_000)), 17.15)
        self.assertEqual(float(chunithm_rating(15.0, 1_007_500)), 17.00)
        self.assertEqual(float(chunithm_rating(15.0, 975_000)), 15.00)
        self.assertEqual(float(chunithm_rating(14.0, 900_000)), 9.00)
        self.assertEqual(float(chunithm_rating(14.0, 400_000)), 0.0)


class ChunithmParseTest(unittest.TestCase):
    def setUp(self):
        self.catalog = ChuCatalog.from_payload(
            {
                "songs": [
                    {
                        "id": 7,
                        "title": "初音ミクの消失",
                        "difficulties": [
                            {"difficulty": 3, "level": "14+", "level_value": 14.5},
                        ],
                    },
                    {
                        "id": 20,
                        "title": "taboo tears you up",
                        "difficulties": [
                            {"difficulty": 4, "level": "15", "level_value": 15.0},
                        ],
                    },
                ]
            }
        )

    def test_build_player(self):
        info = {
            "name": "测试",
            "rating": 16.42,
            "friend_code": 123456789012345,
            "level": 88,
            "over_power": 15.5,
            "trophy": {"id": 1, "name": "称号", "color": "gold"},
            "character": {"id": 2},
            "name_plate": {"id": 3},
        }

        def score(song_id, index):
            return {"id": song_id, "level_index": index, "score": 1_008_000, "clear": "clear", "full_combo": "alljustice"}

        bests = {
            "bests": [score(7, 3) for _ in range(30)],
            "selections": [score(20, 4) for _ in range(10)],
            "new_bests": [score(7, 3) for _ in range(20)],
        }
        player = build_player(info, bests, self.catalog)
        self.assertEqual(player.name, "测试")
        self.assertEqual(player.friend_code, 123456789012345)
        self.assertEqual(len(player.b30), 30)
        self.assertEqual(len(player.s10), 10)
        self.assertEqual(len(player.n20), 20)
        self.assertEqual(player.b30[0].title, "初音ミクの消失")
        self.assertEqual(player.s10[0].title, "taboo tears you up")
        self.assertAlmostEqual(player.b30[0].rating, 16.55, places=2)
        # Rating 只由 B30 + N20 决定
        self.assertAlmostEqual(player.total_rating, 16.42, places=2)

    def test_missing_catalog_falls_back_to_id(self):
        bests = {"bests": [{"id": 999, "level_index": 3, "score": 1_000_000}], "selections": [], "new_bests": []}
        player = build_player({"name": "x", "rating": 0, "friend_code": 1}, bests, None)
        self.assertEqual(player.b30[0].title, "ID 999")


class RenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from b50.fonts import FontSet

        cls.fonts = FontSet.resolve()
        OUT_DIR.mkdir(parents=True, exist_ok=True)

    def _mai_player(self) -> "object":
        from b50.models import MaiPlayer

        scores = [
            MaiScore(
                song_id=index,
                title=f"Song {index} 这是很长的曲名用来测试截断",
                level_index=3,
                level="14+",
                achievements=100.5,
                dx_score=2500,
                rating=330 - index % 5,
                rate="sss",
                fc="ap",
                ds=14.7,
            )
            for index in range(35)
        ]
        dx = [
            MaiScore(
                song_id=10000 + index,
                title=f"DX Song {index}",
                level_index=3,
                level="14+",
                achievements=100.0,
                dx_score=2400,
                rating=310 - index % 3,
                rate="sss",
                ds=14.5,
                chart_type="DX",
            )
            for index in range(15)
        ]
        return MaiPlayer(name="测试玩家", rating=16000, plate="牌子", additional_rating=10, b35=scores, b15=dx)

    def _chu_player(self) -> ChuPlayer:
        def make(index: int) -> ChuScore:
            return ChuScore(
                song_id=index,
                title=f"曲目 {index}",
                level_index=3,
                level="14+",
                score=1_008_000,
                rating=16.2,
                ds=14.7,
            )

        return ChuPlayer(
            name="测试",
            rating=16.2,
            friend_code=1,
            b30=[make(i) for i in range(30)],
            s10=[make(i) for i in range(10)],
            n20=[make(i) for i in range(20)],
        )

    def test_render_maimai(self):
        from PIL import Image

        from b50.assets import placeholder

        player = self._mai_player()
        jackets = {score.song_id: placeholder((96, 96)) for score in player.b35 + player.b15}
        path = render_maimai_b50(player, jackets, self.fonts, OUT_DIR / "maimai.png")
        self.assertTrue(path.is_file())
        with Image.open(path) as img:
            self.assertEqual(img.size, (1600, 1702))
            self.assertGreater(path.stat().st_size, 200_000)

    def test_render_chunithm(self):
        from PIL import Image

        from b50.assets import placeholder

        player = self._chu_player()
        jackets = {score.song_id: placeholder((96, 96)) for score in player.b30 + player.s10 + player.n20}
        path = render_chunithm_b50(player, jackets, self.fonts, OUT_DIR / "chunithm.png")
        self.assertTrue(path.is_file())
        with Image.open(path) as img:
            self.assertEqual(img.size, (1600, 2038))
            self.assertGreater(path.stat().st_size, 200_000)


class ErrorTextTest(unittest.TestCase):
    def test_user_text(self):
        from b50.errors import B50Error, NotConfigured

        plain = B50Error("出错了")
        self.assertEqual(plain.user_text(), "出错了")

        with_hint = NotConfigured("缺少密钥", "去配置里填")
        self.assertEqual(with_hint.user_text(), "缺少密钥\n去配置里填")

    def test_no_undefined_names(self):
        """所有异常子类的 user_text 都不能再抛 NameError。"""
        from b50 import errors

        for name in ("B50Error", "NotConfigured", "PlayerNotFound", "PrivacyBlocked", "RateLimited", "UpstreamError"):
            cls = getattr(errors, name)
            self.assertEqual(cls("消息", "提示").user_text(), "消息\n提示", name)


class TriggerTest(unittest.TestCase):
    def test_patterns(self):
        import re

        from astrbot_plugin_maimai_b50.main import CHU_PATTERN, MAI_PATTERN

        mai = re.compile(MAI_PATTERN, re.I)
        chu = re.compile(CHU_PATTERN, re.I)

        for text in ["查查b", "查b", "查b50", "wmb50", "WMB50", "舞萌b50", "b50", "b50 123456", "查查b yuzu"]:
            self.assertTrue(mai.match(text), text)
        for text in ["b50帮助", "chub50", "zeb50"]:
            self.assertFalse(mai.match(text), text)

        for text in ["查查z", "查z", "zeb50", "中二b50", "chu50", "chu50 888888888888888"]:
            self.assertTrue(chu.match(text), text)
        for text in ["chub50", "b50", "zeb50x"]:
            self.assertFalse(chu.match(text), text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
