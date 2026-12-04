"""不联网也能画分表：用内置的假数据渲染两张预览图。

用法::

    python tools/render_preview.py [输出目录] [--no-network]

默认会从落雪资源 CDN / 水鱼封面接口下载真实曲绘，缓存到输出目录下的
``cache/``；加 ``--no-network`` 则只用占位图，适合纯离线检查版式。
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# 允许直接 `python tools/render_preview.py` 运行
PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

from b50.assets import AssetStore  # noqa: E402
from b50.fonts import FontSet  # noqa: E402
from b50.models import ChuPlayer, ChuScore, MaiPlayer, MaiScore  # noqa: E402
from b50.rating import chunithm_rating, maimai_rank, maimai_rating  # noqa: E402
from b50.render import render_chunithm_b50  # noqa: E402
from b50.render.magical import render_maimai_magical  # noqa: E402

# (曲目 id, 曲名, 定数)，取自落雪公开曲库，仅用于预览
MAI_SONGS = [
    (1663, "系ぎて", 15.0),
    (1820, "Xaleid◆scopiX", 15.0),
    (1311, "躯樹の墓守", 14.9),
    (1379, "sølips", 14.9),
    (1394, "World's end loneliness", 14.9),
    (1612, "Latent Kingdom", 14.9),
    (1662, "raputa", 14.9),
    (1753, "宙天", 14.9),
    (1818, "World's end BLACKBOX", 14.9),
    (1102, "封焔の135秒", 14.8),
    (1223, "Heavenly Blast", 14.8),
    (1388, "チューリングの跡", 14.8),
    (1391, "WiPE OUT MEMORIES", 14.8),
    (1530, "VeRForTe αRtE:VEiN", 14.8),
    (1537, "Straight into the lights", 14.8),
    (1685, "ℝ∈Χ LUNATiCA", 14.8),
    (1745, "氷滅の135小節", 14.8),
    (1746, "Divide et impera!", 14.8),
    (1814, "FLΛME/FRΦST", 14.8),
    (2025, "魔法仕掛けのファンタジア", 14.8),
    (1026, "TEmPTaTiON", 14.7),
    (1106, "Valsqotch", 14.7),
    (1165, "Regulus", 14.7),
    (1235, "VIIIbit Explorer", 14.7),
    (1364, "Lia=Fail", 14.7),
    (1374, "GIGANTØMAKHIA", 14.7),
    (1392, "Metamorphosism", 14.7),
    (1470, "康莊大道", 14.7),
    (1554, "LAMIA", 14.7),
    (1619, "KHYMΞXΛ", 14.7),
    (1661, "Apollo", 14.7),
    (1720, "Re:Unknown X", 14.7),
    (1741, "Cryptarithm", 14.7),
    (1752, "雨露霜雪", 14.7),
    (1810, "ATLAS RUSH", 14.7),
    (1029, "Titania", 14.6),
    (1103, "渦状銀河のシンフォニエッタ", 14.6),
    (1222, "BREaK! BREaK! BREaK!", 14.6),
    (1238, "AMABIE", 14.6),
    (1295, "脳天直撃", 14.6),
    (1302, "BLACK SWAN", 14.6),
    (1307, "Yorugao", 14.6),
    (1457, "mystique as iris", 14.6),
    (1523, "ViRTUS", 14.6),
    (1548, "超熊猫的周遊記（ワンダーパンダートラベラー）", 14.6),
    (1646, "神威", 14.6),
    (1673, "IF:U", 14.6),
    (1686, "Λzure Vixen", 14.6),
    (1809, "Åntinomiε", 14.6),
    (70, "ジングルベル", 14.6),
]

# (曲目 id, 曲名, 定数, 难度下标)，难度 3 = MASTER，4 = ULTIMA
CHU_SONGS = [
    (1086, "祈 -我ら神祖と共に歩む者なり-", 15.7, 3),
    (2652, "Forsaken Tale", 15.7, 3),
    (2802, "Crossmythos Rhapsodia", 15.7, 3),
    (618, "業 -善なる神とこの世の悪について-", 15.6, 3),
    (2241, "DA'AT -The First Seeker of Souls-", 15.6, 3),
    (2279, "グラウンドスライダー協奏曲第一番「風唄」", 15.6, 3),
    (2339, "Daphnis", 15.6, 3),
    (2475, "Chaotic Ørder", 15.6, 3),
    (2582, "Ultimate Force", 15.6, 3),
    (2838, "神鳴", 15.6, 3),
    (2846, "Tru'nembra", 15.6, 3),
    (407, "混沌を越えし我らが神聖なる調律主を讃えよ", 15.5, 3),
    (464, "World Vanquisher", 15.5, 3),
    (972, "宿星審判", 15.5, 3),
    (2140, "ピアノ協奏曲第１番”蠍火”", 15.5, 3),
    (2233, "Λzure Vixen", 15.5, 3),
    (2340, "To：Be Continued", 15.5, 3),
    (2407, "Makear", 15.5, 3),
    (2579, "ラストピースに祝福と栄光を", 15.5, 3),
    (2648, "Tuatha Dé Danann", 15.5, 3),
    (2739, "Aether Crest: Celestial", 15.5, 3),
    (2768, "MegiddØ", 15.5, 3),
    (180, "怒槌", 15.4, 3),
    (428, "Aleph-0", 15.4, 4),
    (465, "macrocosmos", 15.4, 3),
    (788, "Rebellion", 15.4, 3),
    (2184, "ENDYMION", 15.4, 3),
    (2442, "βlαnoir", 15.4, 3),
    (2651, "Acid God", 15.4, 3),
    (2744, "Crush the Dystopia", 15.4, 3),
    (2858, "Everything Will Be One", 15.4, 3),
    (76, "luna blu", 15.3, 4),
    (219, "玩具狂奏曲 -終焉-", 15.3, 3),
    (258, "TiamaT:F minor", 15.3, 3),
    (777, "Killing Rhythm", 15.3, 3),
    (881, "Trrricksters!!", 15.3, 3),
    (1017, "ANU", 15.3, 3),
    (1079, "X7124", 15.3, 3),
    (2119, "parvorbital", 15.3, 3),
    (2121, "Strange Love", 15.3, 3),
    (2161, "POTENTIAL", 15.3, 3),
    (2338, "Disruptor Array", 15.3, 3),
    (2400, "LAMIA", 15.3, 3),
    (2477, "sølips", 15.3, 3),
    (2597, "Stardust:RAY", 15.3, 3),
    (2606, "リ・フィクション・O", 15.3, 3),
    (2660, "What's up? Pop!", 15.3, 3),
    (2711, "The Devil Incarnate", 15.3, 3),
    (2712, "Theatore Creatore", 15.3, 4),
    (2767, "HeinousЯeaper", 15.3, 3),
    (2799, "キミとボクへの葬送歌", 15.3, 3),
    (201, "Contrapasso -inferno-", 15.2, 3),
    (317, "Air", 15.2, 4),
    (328, "★LittlE HearTs★", 15.2, 3),
    (386, "神威", 15.2, 3),
    (393, "Dengeki Tube", 15.2, 3),
    (409, "Finite", 15.2, 3),
    (455, "Vampire", 15.2, 4),
    (559, "otorii INNOVATED -[i]3-", 15.2, 3),
    (918, "《破滅》 ～ Rhapsody for The End", 15.2, 3),
]


def level_text(value: float) -> str:
    whole = int(value)
    return f"{whole}+" if value - whole >= 0.5 else str(whole)


def build_mai_player() -> MaiPlayer:
    sd: list[MaiScore] = []
    dx: list[MaiScore] = []
    for index in range(50):
        song_id, title, level_value = MAI_SONGS[index % len(MAI_SONGS)]
        is_dx = index >= 35
        sid = song_id + 10000 if is_dx else song_id
        achievement = round(100.5 - (index % 13) * 0.04, 4)
        score = MaiScore(
            song_id=sid,
            title=title,
            level_index=4 if index % 17 == 0 else 3,
            level=level_text(level_value),
            achievements=achievement,
            dx_score=2600 - index * 11,
            rating=maimai_rating(level_value, achievement),
            rate=maimai_rank(achievement).lower().replace("+", "p"),
            fc="ap" if index % 4 == 0 else ("fc" if index % 3 == 0 else None),
            fs="fsd" if index % 5 == 0 else None,
            ds=level_value,
            chart_type="DX" if is_dx else "SD",
        )
        (dx if is_dx else sd).append(score)
    sd.sort(key=lambda score: score.rating, reverse=True)
    dx.sort(key=lambda score: score.rating, reverse=True)
    return MaiPlayer(
        name="柚子厨",
        rating=sum(score.rating for score in sd + dx) + 321,
        plate="真·舞姬",
        additional_rating=12,
        b35=sd,
        b15=dx,
        username="yuzu",
    )


def build_chu_player() -> ChuPlayer:
    sections: list[list[ChuScore]] = [[], [], []]
    for index in range(60):
        song_id, title, level_value, level_index = CHU_SONGS[index % len(CHU_SONGS)]
        score_value = 1010000 - (index % 15) * 400
        rating = float(chunithm_rating(level_value, score_value))
        sections[0 if index < 30 else (1 if index < 40 else 2)].append(
            ChuScore(
                song_id=song_id,
                title=title,
                level_index=level_index,
                level=level_text(level_value),
                score=score_value,
                rating=rating,
                ds=level_value,
                clear="clear",
                full_combo="alljusticecritical" if index % 6 == 0 else ("alljustice" if index % 4 == 0 else None),
                rank=None,
            )
        )
    for item in sections:
        item.sort(key=lambda score: score.rating, reverse=True)
    rated = sections[0] + sections[2]
    return ChuPlayer(
        name="理论值",
        rating=round(sum(score.rating for score in rated) / 50, 2),
        friend_code=888888888888888,
        level=99,
        over_power=17.2,
        trophy="在名为人生的垃圾游戏中，打出最棒的连击吧",
        trophy_color="gold",
        b30=sections[0],
        s10=sections[1],
        n20=sections[2],
    )


async def run(outdir: Path, network: bool) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    fonts = FontSet.resolve()
    store = AssetStore(outdir / "cache", enabled=network)

    mai = build_mai_player()
    chu = build_chu_player()

    mai_jackets = {}
    for score in mai.b35 + mai.b15:
        mai_jackets[score.song_id] = await store.mai_jacket(score.song_id)

    chu_jackets = {}
    for score in chu.b30 + chu.s10 + chu.n20:
        chu_jackets[score.song_id] = await store.chu_jacket(score.song_id)

    character = await store.chu_character(16620)
    plate = await store.chu_plate(10131)

    mai_path = render_maimai_magical(
        mai,
        mai_jackets,
        fonts,
        outdir / "preview_maimai_b50.png",
        cache_dir=outdir / "magical-cache",
    )
    chu_path = render_chunithm_b50(
        chu,
        chu_jackets,
        fonts,
        outdir / "preview_chunithm_b50.png",
        character=character,
        plate=plate,
    )
    await store.close()
    print(f"舞萌：{mai_path}")
    print(f"中二：{chu_path}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("outdir", nargs="?", default=str(PLUGIN_ROOT / ".preview"))
    parser.add_argument("--no-network", action="store_true", help="不下载曲绘，只用占位图")
    args = parser.parse_args()
    asyncio.run(run(Path(args.outdir), not args.no_network))


if __name__ == "__main__":
    main()
