"""B50 上传后的成绩变化提取与「锐评」提示词。"""

from __future__ import annotations

import random
from statistics import median
from typing import Any

from .rating import maimai_rating

DIFFICULTY_NAMES = ["Basic", "Advanced", "Expert", "Master", "Re:Master"]
FC_LABELS = {"fc": "FC", "ap": "AP", "fcp": "FC+", "app": "AP+", "fc+": "FC+", "ap+": "AP+"}
FS_LABELS = {"fs": "FS", "fsp": "FS+", "fsd": "FSD", "fs+": "FS+"}

REVIEW_DOMAIN_PROMPT = """# 舞萌/中二成绩锐评与吃分推荐

你在锐评玩家刚通过机台扫码上传或查询的街机音游成绩（舞萌 DX / 中二节奏），并在有吃分候选时附带「吃分推荐」。请严格遵守：

- 你了解这两款游戏，不要说“我也看不懂音游”“看起来像音游”之类的话，也不要解释基础术语。
- 【达成率与术语铁律】舞萌 DX 达成率与评级对应关系必须严格准确，严禁编造或混用：
  - SSS+ = 100.5000% 及以上 =「鸟+ / 鸟加」（单谱 DX Rating 在 100.5000% 封顶，超过不再涨分）
  - SSS = 100.0000% ~ 100.4999% =「鸟」（未到 100.5000% 绝对不能叫鸟+）
  - SS+ = 99.5000% ~ 99.9999%，SS = 99.0000% ~ 99.4999%，S+ = 98.0000% ~ 98.9999%，S = 97.0000% ~ 97.9999%
  - 严禁发明或乱用不存在的达成率/评级说法。
- 【难度与定数铁律】舞萌 DX 谱面难度 1~15 级（15 为当前上限），难度档位为 Basic、Advanced、Expert、Master、Re:Master（俗称绿、黄、红、紫、白）。严禁编造或修改任何曲目名、谱面类型（SD/DX）、难度档位、标级或定数。
- 【FC 与 Rating 铁律】FC / FC+ / AP / AP+ 仅代表连击或判定评价，对 DX Rating 增长没有任何作用。推分/吃分建议只谈达成率目标（例如推到鸟 100.0000% 或鸟+ 100.5000%），绝不盲目要求玩家为了涨分去打 FC。
- 成绩里的“DX 分”是舞萌的 DX Score；FS 是同步。
- 【输出格式与结构】
  1. 先结合当前人格写 2~4 句简短、口语化的锐评：可以夸、可以吐槽、可以调侃进步或“糊”，不要逐条复述数据，也不要写成官方报告。
  2. 如果素材中附带了【吃分推荐候选】，则另起一行以“吃分推荐：”开头，用当前人格口吻写 2~3 句具体吃分建议：严格只能从候选清单中挑选 2~3 首谱面，准确使用清单里给出的曲名、难度、定数与目标达成率，不要推荐清单以外的任何曲目，也不要推荐超出玩家实力定数上限的谱面。
  3. 不要使用编号、列表、Markdown 语法；保持最多两段（锐评一段、吃分推荐一段）。
- 严格依据清单里的数字和状态说话，不要编造“全都 SS”“五个 14 全鸟”这类清单没有的概括；不确定就用“这几首”“这批”。
- 材料可能是“本次发生变化的成绩”，也可能是“本次没有变化时随机抽取的当前 B50 曲目”。如果材料说明没有变化，就不要假装有变化，直接评价这些现有成绩的成色、难度和水平。"""


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _label_fc(value: Any) -> str:
    text = str(value or "").strip().lower()
    return FC_LABELS.get(text, text.upper() if text else "")


def _label_fs(value: Any) -> str:
    text = str(value or "").strip().lower()
    return FS_LABELS.get(text, text.upper() if text else "")


def _record_key(record: dict) -> tuple[int, int] | None:
    song_id = _as_int(record.get("song_id") or record.get("id") or record.get("songs_id"))
    if song_id <= 0:
        return None
    level_index = _as_int(record.get("level_index"), 0)
    if level_index < 0 or level_index > 4:
        level_index = 0
    return song_id, level_index


def _changed_entry(old: dict | None, new: dict) -> dict | None:
    new_ach = _as_float(new.get("achievements"))
    old_ach = _as_float(old.get("achievements")) if old else None
    new_fc = _label_fc(new.get("fc"))
    old_fc = _label_fc(old.get("fc")) if old else ""
    new_fs = _label_fs(new.get("fs"))
    old_fs = _label_fs(old.get("fs")) if old else ""
    new_dx = _as_int(new.get("dxScore") or new.get("dx_score"))
    old_dx = _as_int(old.get("dxScore") or old.get("dx_score")) if old else None

    if old is not None:
        changed = (
            abs(new_ach - old_ach) > 0.0001
            or new_dx != old_dx
            or new_fc != old_fc
            or new_fs != old_fs
        )
        if not changed:
            return None

    level_index = _as_int(new.get("level_index"), 0)
    level_index = max(0, min(4, level_index))
    difficulty = str(new.get("level_label") or "").strip() or DIFFICULTY_NAMES[level_index]
    entry = {
        "title": str(new.get("title") or "").strip() or f"ID {new.get('song_id')}",
        "difficulty": difficulty,
        "level": str(new.get("level") or "").strip(),
        "ds": _as_float(new.get("ds")),
        "type": str(new.get("type") or "").strip().upper(),
        "new_achievement": new_ach,
        "new_dx": new_dx,
        "new_fc": new_fc,
        "new_fs": new_fs,
        "rating": _as_int(new.get("ra")),
        "new": old is None,
    }
    if old is not None:
        entry.update(
            {
                "old_achievement": old_ach,
                "old_dx": old_dx,
                "old_fc": old_fc,
                "old_fs": old_fs,
            }
        )
    return entry


def diff_records(old_records: list[dict], new_records: list[dict], limit: int = 12) -> list[dict]:
    """按曲目+难度比较旧/新水鱼记录，返回有变化的条目。"""
    old_map: dict[tuple[int, int], dict] = {}
    for record in old_records or []:
        if not isinstance(record, dict):
            continue
        key = _record_key(record)
        if key:
            old_map[key] = record

    changes: list[dict] = []
    seen: set[tuple[int, int]] = set()
    for record in new_records or []:
        if not isinstance(record, dict):
            continue
        key = _record_key(record)
        if not key or key in seen:
            continue
        seen.add(key)
        entry = _changed_entry(old_map.get(key), record)
        if entry and entry["new_achievement"] > 0:
            changes.append(entry)

    def sort_key(entry: dict) -> tuple:
        delta = entry["new_achievement"] - entry.get("old_achievement", entry["new_achievement"])
        return (entry["new"], delta, entry["new_achievement"], entry["rating"])

    changes.sort(key=sort_key, reverse=True)
    return changes[: max(1, limit)]


def _fmt_achievement(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.4f}%"


def _fmt_mark(value: str) -> str:
    return value or "无"


def format_changes(changes: list[dict], player_name: str = "", rating: int = 0) -> str:
    lines = ["【本次上传后发生变化的成绩】"]
    for index, entry in enumerate(changes, 1):
        title = entry["title"]
        diff = entry["difficulty"]
        level = entry["level"]
        ds = f" {entry['ds']:.1f}" if entry.get("ds") else ""
        type_text = f"[{entry['type']}] " if entry.get("type") else ""
        if entry.get("new"):
            lines.append(
                f"{index}. {title} {type_text}{diff} Lv.{level}{ds}："
                f"新成绩 {_fmt_achievement(entry['new_achievement'])}，"
                f"DX 分 {entry['new_dx']}，FC/AP {_fmt_mark(entry['new_fc'])}，"
                f"FS {_fmt_mark(entry['new_fs'])}，Rating {entry['rating']}"
            )
        else:
            delta = entry["new_achievement"] - entry.get("old_achievement", 0.0)
            lines.append(
                f"{index}. {title} {type_text}{diff} Lv.{level}{ds}："
                f"{_fmt_achievement(entry.get('old_achievement'))} → "
                f"{_fmt_achievement(entry['new_achievement'])}"
                f"（{delta:+.4f}%），DX 分 {entry.get('old_dx')} → {entry['new_dx']}，"
                f"FC/AP {_fmt_mark(entry.get('old_fc'))} → {_fmt_mark(entry['new_fc'])}，"
                f"FS {_fmt_mark(entry.get('old_fs'))} → {_fmt_mark(entry['new_fs'])}，"
                f"Rating {entry['rating']}"
            )
    if player_name:
        lines.append(f"\n玩家：{player_name}" + (f"，当前 Rating {rating}" if rating else ""))
    lines.append("请按系统提示中的人格，对以上变化写 2~4 句简短锐评。")
    return "\n".join(lines)


def format_b50_samples(
    scores: list,
    player_name: str = "",
    rating: int = 0,
    *,
    no_change: bool = True,
) -> str:
    """把当前 B50 里随机抽出的 5 首格式化成锐评素材。"""
    header = (
        "【本次没有分数变化，随机抽取当前 B50 中的 5 首】"
        if no_change
        else "【随机抽取当前 B50 中的 5 首】"
    )
    lines = [header]
    for index, score in enumerate(scores, 1):
        level_index = max(0, min(4, _as_int(getattr(score, "level_index", 0), 0)))
        difficulty = DIFFICULTY_NAMES[level_index]
        level = str(getattr(score, "level", "") or "")
        ds = _as_float(getattr(score, "ds", 0.0))
        type_text = str(getattr(score, "chart_type", "") or "").upper()
        type_text = f"[{type_text}] " if type_text else ""
        title = str(getattr(score, "title", "") or "").strip() or "未知曲目"
        lines.append(
            f"{index}. {title} {type_text}{difficulty} Lv.{level}"
            f"{f' {ds:.1f}' if ds else ''}："
            f"{_fmt_achievement(_as_float(getattr(score, 'achievements', 0.0)))}，"
            f"DX 分 {_as_int(getattr(score, 'dx_score', 0))}，"
            f"FC/AP {_fmt_mark(_label_fc(getattr(score, 'fc', '')))}，"
            f"FS {_fmt_mark(_label_fs(getattr(score, 'fs', '')))}，"
            f"Rating {_as_int(getattr(score, 'rating', 0))}"
        )
    if player_name:
        lines.append(f"\n玩家：{player_name}" + (f"，当前 Rating {rating}" if rating else ""))
    lines.append("请根据这些当前 B50 成绩写 2~4 句简短锐评；不要编造成绩变化。")
    return "\n".join(lines)


def _rank_label_for_target(target_ach: float) -> str:
    if target_ach >= 100.5:
        return "SSS+/鸟+"
    if target_ach >= 100.0:
        return "SSS/鸟"
    if target_ach >= 99.5:
        return "SS+"
    if target_ach >= 99.0:
        return "SS"
    if target_ach >= 98.0:
        return "S+"
    return "S"


def _next_target_for_score(achievements: float) -> tuple[float, str] | None:
    """为 B50 内尚未达到 SSS+（100.5000%）的谱面选择合理的下一档达成率目标。"""
    if achievements >= 100.5:
        return None
    if achievements >= 100.0:
        return (100.5, "SSS+/鸟+")
    if achievements >= 99.0:
        return (100.0, "SSS/鸟")
    if achievements >= 98.0:
        return (99.5, "SS+")
    if achievements >= 97.0:
        return (99.0, "SS")
    return (97.0, "S")


def assess_player_profile(player: Any) -> dict:
    """根据当前 B50 数据评估玩家真实实力区间与地板分，避免越级推谱。"""
    b35 = list(getattr(player, "b35", []) or [])
    b15 = list(getattr(player, "b15", []) or [])
    all_scores = b35 + b15

    b35_ratings = sorted((_as_int(getattr(s, "rating", 0)) for s in b35), reverse=True)
    b15_ratings = sorted((_as_int(getattr(s, "rating", 0)) for s in b15), reverse=True)
    b35_floor = b35_ratings[34] if len(b35_ratings) >= 35 else 0
    b15_floor = b15_ratings[14] if len(b15_ratings) >= 15 else 0

    ds_values = sorted(_as_float(getattr(s, "ds", 0.0)) for s in all_scores if _as_float(getattr(s, "ds", 0.0)) > 0)
    ach_values = sorted(_as_float(getattr(s, "achievements", 0.0)) for s in all_scores if _as_float(getattr(s, "achievements", 0.0)) > 0)

    if not ds_values:
        return {
            "rating": _as_int(getattr(player, "rating", 0)),
            "b35_floor": b35_floor,
            "b15_floor": b15_floor,
            "median_ds": 0.0,
            "p75_ds": 0.0,
            "max_ds": 0.0,
            "median_ach": median(ach_values) if ach_values else 0.0,
            "sss_max_ds": 0.0,
            "sssp_max_ds": 0.0,
            "comfortable_ds_cap": 0.0,
        }

    med_ds = round(float(median(ds_values)), 1)
    p75_idx = min(len(ds_values) - 1, int(len(ds_values) * 0.75))
    p75_ds = round(float(ds_values[p75_idx]), 1)
    max_ds = round(float(ds_values[-1]), 1)
    med_ach = float(median(ach_values)) if ach_values else 0.0

    sss_ds = [
        _as_float(getattr(s, "ds", 0.0))
        for s in all_scores
        if _as_float(getattr(s, "ds", 0.0)) > 0 and _as_float(getattr(s, "achievements", 0.0)) >= 100.0
    ]
    sssp_ds = [
        _as_float(getattr(s, "ds", 0.0))
        for s in all_scores
        if _as_float(getattr(s, "ds", 0.0)) > 0 and _as_float(getattr(s, "achievements", 0.0)) >= 100.5
    ]

    # 严格限制定数上限在玩家 B50 真实驾驭区间内，不越级推荐
    comfortable_cap = round(min(max_ds, p75_ds + 0.3, med_ds + 0.6), 1)
    return {
        "rating": _as_int(getattr(player, "rating", 0)),
        "b35_floor": b35_floor,
        "b15_floor": b15_floor,
        "median_ds": med_ds,
        "p75_ds": p75_ds,
        "max_ds": max_ds,
        "median_ach": med_ach,
        "sss_max_ds": round(max(sss_ds), 1) if sss_ds else 0.0,
        "sssp_max_ds": round(max(sssp_ds), 1) if sssp_ds else 0.0,
        "comfortable_ds_cap": comfortable_cap,
    }


def build_rating_recommendations(
    player: Any,
    music_data: list[dict] | None = None,
    *,
    max_in_b50: int = 3,
    max_catalog: int = 3,
    rng: random.Random | None = None,
) -> dict:
    """基于当前 B50 与水鱼真实曲库，计算可切实增加 DX Rating 且符合玩家实力的吃分候选。"""
    profile = assess_player_profile(player)
    b35 = list(getattr(player, "b35", []) or [])
    b15 = list(getattr(player, "b15", []) or [])
    ds_cap = profile["comfortable_ds_cap"]
    if ds_cap <= 0:
        return {"profile": profile, "in_b50": [], "catalog": []}

    # 1. B50 在榜推分候选（达成率 < 100.5000% 且提档后 Rating 明确上涨）
    in_b50_candidates: list[dict] = []
    existing_keys: set[tuple[int, int]] = set()
    for pool_name, scores in (("B35", b35), ("B15", b15)):
        for score in scores:
            song_id = _as_int(getattr(score, "song_id", 0))
            level_index = max(0, min(4, _as_int(getattr(score, "level_index", 0), 0)))
            if song_id > 0:
                existing_keys.add((song_id, level_index))
            ds = _as_float(getattr(score, "ds", 0.0))
            ach = _as_float(getattr(score, "achievements", 0.0))
            cur_ra = _as_int(getattr(score, "rating", 0))
            if ds <= 0 or ds > ds_cap:
                continue
            target = _next_target_for_score(ach)
            if target is None:
                continue
            target_ach, target_label = target
            target_ra = maimai_rating(ds, target_ach)
            gain = target_ra - cur_ra
            if gain < 2:
                continue
            in_b50_candidates.append(
                {
                    "pool": pool_name,
                    "title": str(getattr(score, "title", "") or f"ID {song_id}").strip(),
                    "type": str(getattr(score, "chart_type", "") or "").upper(),
                    "difficulty": DIFFICULTY_NAMES[level_index],
                    "level": str(getattr(score, "level", "") or "").strip(),
                    "ds": round(ds, 1),
                    "current_ach": ach,
                    "current_ra": cur_ra,
                    "target_ach": target_ach,
                    "target_label": target_label,
                    "target_ra": target_ra,
                    "gain": gain,
                    "_gap": max(0.01, target_ach - ach),
                }
            )

    in_b50_candidates.sort(key=lambda item: (-item["gain"] / item["_gap"], item["_gap"], -item["gain"]))
    in_b50 = [{k: v for k, v in item.items() if not k.startswith("_")} for item in in_b50_candidates[:max_in_b50]]

    # 2. 水鱼真实曲库未在榜吃分候选（严格过滤定数区间与真实涨分）
    catalog_b35: list[dict] = []
    catalog_b15: list[dict] = []
    if music_data:
        med_ach = profile["median_ach"]
        if med_ach >= 100.4 and profile["sssp_max_ds"] > 0:
            cat_target_ach = 100.5
            cat_ds_cap = round(min(ds_cap, profile["sssp_max_ds"] + 0.1), 1)
        elif med_ach >= 99.9 and profile["sss_max_ds"] > 0:
            cat_target_ach = 100.0
            cat_ds_cap = round(min(ds_cap, profile["sss_max_ds"] + 0.1), 1)
        elif med_ach >= 99.4:
            cat_target_ach = 99.5
            cat_ds_cap = ds_cap
        elif med_ach >= 98.8:
            cat_target_ach = 99.0
            cat_ds_cap = ds_cap
        else:
            cat_target_ach = 98.0
            cat_ds_cap = ds_cap

        cat_target_label = _rank_label_for_target(cat_target_ach)
        cat_ds_min = round(max(1.0, profile["median_ds"] - 0.8), 1)

        for song in music_data:
            if not isinstance(song, dict):
                continue
            song_id = _as_int(song.get("id"))
            if song_id <= 0 or song_id >= 100000:
                continue
            chart_type = str(song.get("type") or "").upper()
            if chart_type not in {"SD", "DX"}:
                continue
            basic = song.get("basic_info") if isinstance(song.get("basic_info"), dict) else {}
            if str(basic.get("genre") or "").strip() == "宴会場":
                continue
            is_new = bool(basic.get("is_new"))
            pool_name = "B15" if is_new else "B35"
            floor_ra = profile["b15_floor"] if is_new else profile["b35_floor"]
            title = str(song.get("title") or basic.get("title") or "").strip()
            if not title:
                continue
            ds_list = song.get("ds") if isinstance(song.get("ds"), list) else []
            level_list = song.get("level") if isinstance(song.get("level"), list) else []

            for level_index, raw_ds in enumerate(ds_list):
                if level_index < 0 or level_index >= len(DIFFICULTY_NAMES):
                    continue
                if (song_id, level_index) in existing_keys:
                    continue
                ds = round(_as_float(raw_ds), 1)
                if ds < cat_ds_min or ds > cat_ds_cap:
                    continue
                target_ra = maimai_rating(ds, cat_target_ach)
                gain = target_ra - floor_ra
                if gain < 2:
                    continue
                level_str = str(level_list[level_index]).strip() if level_index < len(level_list) else ""
                entry = {
                    "pool": pool_name,
                    "title": title,
                    "type": chart_type,
                    "difficulty": DIFFICULTY_NAMES[level_index],
                    "level": level_str,
                    "ds": ds,
                    "floor_ra": floor_ra,
                    "target_ach": cat_target_ach,
                    "target_label": cat_target_label,
                    "target_ra": target_ra,
                    "gain": gain,
                }
                if is_new:
                    catalog_b15.append(entry)
                else:
                    catalog_b35.append(entry)

    picker = rng or random
    catalog: list[dict] = []
    if max_catalog > 0:
        if catalog_b15 and catalog_b35 and max_catalog >= 2:
            pick_b15 = min(len(catalog_b15), max(1, max_catalog // 2))
            pick_b35 = min(len(catalog_b35), max_catalog - pick_b15)
            catalog.extend(picker.sample(catalog_b15, pick_b15))
            catalog.extend(picker.sample(catalog_b35, pick_b35))
        else:
            combined = catalog_b15 + catalog_b35
            if combined:
                catalog.extend(picker.sample(combined, min(len(combined), max_catalog)))

    return {"profile": profile, "in_b50": in_b50, "catalog": catalog}


def format_rating_recommendations(rec: dict) -> str:
    """将真实计算出的吃分候选格式化为给 LLM 的约束素材。"""
    in_b50 = rec.get("in_b50") or []
    catalog = rec.get("catalog") or []
    if not in_b50 and not catalog:
        return ""

    profile = rec.get("profile") or {}
    lines = [
        "\n【玩家实力画像与吃分推荐候选（均为真实谱面数据，严禁编造或修改）】",
        (
            f"当前 DX Rating {profile.get('rating', 0)}，"
            f"B35 地板 {profile.get('b35_floor', 0)} / B15 地板 {profile.get('b15_floor', 0)}，"
            f"B50 中位定数 {profile.get('median_ds', 0):.1f}，"
            f"推荐定数上限 {profile.get('comfortable_ds_cap', 0):.1f}。"
        ),
    ]
    if in_b50:
        lines.append("（一）B50 在榜可推分谱面（提升达成率即可直接涨 Rating）：")
        for idx, item in enumerate(in_b50, 1):
            type_tag = f"[{item['type']}] " if item.get("type") else ""
            lv = f"Lv.{item['level']} " if item.get("level") else ""
            lines.append(
                f"{idx}. [{item['pool']}] {item['title']} {type_tag}{item['difficulty']} {lv}"
                f"(定数 {item['ds']:.1f})：当前 {item['current_ach']:.4f}%（{item['current_ra']} 分）→ "
                f"推到 {item['target_ach']:.4f}%（{item['target_label']}）可达 {item['target_ra']} 分（预计 +{item['gain']} Rating）"
            )
    if catalog:
        lines.append("（二）水鱼真实曲库未在榜吃分候选（打到目标达成率即可顶掉地板涨 Rating）：")
        for idx, item in enumerate(catalog, 1):
            type_tag = f"[{item['type']}] " if item.get("type") else ""
            lv = f"Lv.{item['level']} " if item.get("level") else ""
            lines.append(
                f"{idx}. [{item['pool']}] {item['title']} {type_tag}{item['difficulty']} {lv}"
                f"(定数 {item['ds']:.1f})：目标 {item['target_ach']:.4f}%（{item['target_label']}）"
                f"可得 {item['target_ra']} 分（对比 {item['pool']} 地板 {item['floor_ra']}，预计 +{item['gain']} Rating）"
            )
    lines.append(
        "请在锐评后另起一行以“吃分推荐：”开头，从以上候选中挑选 2~3 首给出具体吃分建议；"
        "严禁编造清单以外的曲目/难度/定数，严禁混淆鸟(100.0000%)与鸟+(100.5000%)，严禁要求追求 FC。"
    )
    return "\n".join(lines)


__all__ = [
    "assess_player_profile",
    "build_rating_recommendations",
    "diff_records",
    "format_changes",
    "format_b50_samples",
    "format_rating_recommendations",
    "REVIEW_DOMAIN_PROMPT",
    "DIFFICULTY_NAMES",
]
