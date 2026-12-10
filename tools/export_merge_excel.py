#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把一个或多个「资产采集」导出包校验、合并成一份 Excel 总表。

用法：
    python tools/export_merge_excel.py --packages 包1.zip 包2.zip --out 结果.xlsx
    python tools/export_merge_excel.py --packages 包1.zip 包2.zip --out 结果.xlsx --photo-size 120
    python tools/export_merge_excel.py --packages 包目录 --out 结果.xlsx --qr-only-collected

输入：
    --packages  一个或多个导出包（ZIP 或已解压目录）。每个包应含：
                资产清单_更新.csv / 变更记录.csv / 对应关系.csv /
                异常清单.csv / 清单外资产.csv / photos/
    --out       输出 xlsx 文件路径。

输出工作簿包含：
    资产总表    全部资产，原有列 +「照片」列（嵌入缩略图，点击打开原图）+「资产二维码」列（二维码图片）
    校验报告    数据校验发现的问题（编号重复/为空、扫码不符、照片缺失、行号错位、包间差异等）
    冲突明细    多个包对同一行同一字段给出不同值的情况
    清单外资产  扫到但不在基准清单里的资产
    变更记录    各包现场修改历史汇总

照片查看方式（表格里放缩略图，点击放大为原图）：
    - 原始照片导出到「--out 同目录/原图/」，与 xlsx 保持相对路径，整个文件夹拷走仍可用；
    - 每张缩略图写入超链接，Excel / WPS 中单击（部分版本按 Ctrl+单击）即可用系统看图程序打开原图；
    - 同时「照片文件名」列写入同名超链接作为兼容方案。缩略图只作预览，原图不失真。

合并策略（全部取并集 + 标记冲突，不静默覆盖）：
    - 资产行按「导入行号」取并集；
    - 照片按文件名取并集，去重；
    - 字段值多包不一致时，取最新包的值，并在「冲突明细」逐项列出各包提交值；
    - 采集状态只要任一包为「已采集」即为已采集；采集时间统一成本地时间，多包/多批次取最近一次。

不定期盘点的照片控制（避免表格越滚越大）：
    - 每个资产只保留最近 --keep-batches 次盘点（默认 2 次）的照片做前后对比；
    - 一次盘点的连拍（相邻照片间隔 < --batch-gap 分钟，默认 30）算同一批，不会被拆散；
    - 更早批次的照片不嵌入表格，且会从输出目录的「原图/」里删除（只动本工具产出的图片，
      手机导出的原始 ZIP 一律不动）；「照片文件名」列不再显示，照片以缩略图呈现。

依赖：openpyxl、Pillow、qrcode（见 requirements.txt）。
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import re
import shutil
import sys
import tempfile
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.properties import PageSetupProperties
except ImportError:
    sys.exit("缺少 openpyxl：请先执行 python -m pip install -r requirements.txt")

try:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_M
except ImportError:
    sys.exit("缺少 qrcode：请先执行 python -m pip install -r requirements.txt")

try:
    from PIL import Image as PILImage
    from PIL import ImageDraw
except ImportError:
    sys.exit("缺少 Pillow：请先执行 python -m pip install -r requirements.txt")


UPDATED = "资产清单_更新.csv"
CHANGES = "变更记录.csv"
RELATIONS = "对应关系.csv"
ANOMALIES = "异常清单.csv"
OUTSIDE = "清单外资产.csv"
PHOTO_DIR = "photos"

ROW_KEY = "导入行号"
CODE_COL = "财政编号"
ASSET_CODE_COL = "资产编号"
SCAN_COL = "扫码结果"
PHOTO_COL = "照片文件名"
STATUS_COL = "采集状态"
TIME_COL = "采集时间"

PHOTO_HEADER = "照片"
QR_HEADER = "资产二维码"

# 只读字段也参与比对：包间不一致同样要标记，不能悄悄覆盖。
MATCH_KEYS = (ROW_KEY, CODE_COL, ASSET_CODE_COL)


# ---------------------------------------------------------------------------
# 基础 IO
# ---------------------------------------------------------------------------

def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """按 UTF-8 BOM 读取 CSV；兼容 GBK 兜底。

    不去重表头：旧版 App 导出的「资产清单_更新.csv」出现过同名表头重复
    （如两列「导入行号」、尾部又追加一套「采集状态/采集时间/人员代号」），
    这里按列位置显式取值，同名多列取「最后一个非空值」，避免整行错位。
    """
    text = ""
    for enc in ("utf-8-sig", "gbk"):
        try:
            text = path.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue

    reader = csv.reader(io.StringIO(text))
    try:
        raw_headers = next(reader)
    except StopIteration:
        return [], []

    headers: list[str] = []
    index_map: dict[str, list[int]] = {}
    for i, raw in enumerate(raw_headers):
        name = clean(raw) or "列{}".format(i + 1)
        if name not in index_map:
            index_map[name] = []
            headers.append(name)
        index_map[name].append(i)

    rows: list[dict[str, str]] = []
    for cells in reader:
        if not any(clean(cell) for cell in cells):
            continue  # 跳过空行，免得 merge 里出现空主键
        row: dict[str, str] = {}
        for name, positions in index_map.items():
            value = ""
            for pos in positions:
                if pos < len(cells):
                    candidate = clean(cells[pos])
                    if candidate:
                        value = candidate
            row[name] = value
        rows.append(row)
    return headers, rows


def find_file(base: Path, name: str) -> Path | None:
    """兼容包内多套一层目录的情况。"""
    direct = base / name
    if direct.exists():
        return direct
    for candidate in base.rglob(name):
        return candidate
    return None


def unpack(path: Path, workdir: Path) -> Path:
    if path.is_dir():
        return path
    if path.suffix.lower() == ".zip":
        target = workdir / path.stem
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path) as archive:
            archive.extractall(target)
        return target
    raise SystemExit("导出包既不是目录也不是 ZIP：{}".format(path))


def clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


# ---------------------------------------------------------------------------
# 加载导出包
# ---------------------------------------------------------------------------

def load_package(folder: Path, source: Path) -> dict[str, Any] | None:
    updated = find_file(folder, UPDATED)
    if updated is None:
        print("跳过（缺少 {}）：{}".format(UPDATED, source), file=sys.stderr)
        return None

    headers, rows = read_csv(updated)

    def load_side(name: str) -> list[dict[str, str]]:
        path = find_file(folder, name)
        if path is None:
            return []
        return read_csv(path)[1]

    relations = load_side(RELATIONS)
    anomalies = load_side(ANOMALIES)
    outside = load_side(OUTSIDE)
    changes = load_side(CHANGES)

    photo_root = find_file(folder, PHOTO_DIR)
    photo_files: dict[str, Path] = {}
    if photo_root is not None and photo_root.is_dir():
        for photo in photo_root.rglob("*"):
            if photo.is_file():
                photo_files.setdefault(photo.name.lower(), photo)

    collectors = sorted({clean(row.get("人员代号")) for row in rows if clean(row.get("人员代号"))})
    mtime = updated.stat().st_mtime
    # 文件名里的 yyyymmdd_hhmm 是导出时间，比 zip 内部 mtime 更可靠。
    stamp = ""
    digits = "".join(ch for ch in source.stem if ch.isdigit())
    if len(digits) >= 12:
        stamp = digits[-12:]

    return {
        "source": source,
        "folder": folder,
        "headers": headers,
        "rows": rows,
        "relations": relations,
        "anomalies": anomalies,
        "outside": outside,
        "changes": changes,
        "photos": photo_files,
        "collectors": collectors,
        "mtime": mtime,
        "stamp": stamp,
    }


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------

def validate(packages: list[dict[str, Any]]) -> list[dict[str, str]]:
    """返回校验问题列表。每条：类型 / 来源 / 行号 / 财政编号 / 资产编号 / 说明。"""
    issues: list[dict[str, str]] = []

    def add(kind: str, source: str, row: str, code: str, asset: str, detail: str) -> None:
        issues.append({
            "类型": kind,
            "来源": source,
            ROW_KEY: row,
            CODE_COL: code,
            ASSET_CODE_COL: asset,
            "说明": detail,
        })

    for package in packages:
        source = package["source"].name
        for row in package["rows"]:
            key = clean(row.get(ROW_KEY))
            code = clean(row.get(CODE_COL))
            asset = clean(row.get(ASSET_CODE_COL))
            if not code:
                add("财政编号为空", source, key, code, asset, "该资产没有财政编号，无法生成二维码")
            if not key:
                add("导入行号为空", source, key, code, asset, "缺少导入行号，无法与其他包对齐")

        # 财政编号重复（同一包内）
        seen_codes: dict[str, list[str]] = {}
        for row in package["rows"]:
            code = clean(row.get(CODE_COL))
            if code:
                seen_codes.setdefault(code, []).append(clean(row.get(ROW_KEY)))
        for code, keys in seen_codes.items():
            if len(keys) > 1:
                add("财政编号重复", source, ",".join(keys), code, "",
                    "同一财政编号出现在 {} 行，扫码后需人工选择".format(len(keys)))

        # 对应关系里的数据一致性
        for rel in package["relations"]:
            row_key = clean(rel.get(ROW_KEY))
            code = clean(rel.get(CODE_COL))
            scan = clean(rel.get(SCAN_COL))
            asset = clean(rel.get(ASSET_CODE_COL))
            photo = clean(rel.get(PHOTO_COL))
            if code and scan and code != scan:
                add("扫码结果不符", source, row_key, code, asset,
                    "财政编号={}，扫码结果={}".format(code, scan))
            if photo and photo.lower() not in package["photos"]:
                add("照片文件缺失", source, row_key, code, asset,
                    "对应关系引用了 {}，但包内 photos/ 没有该文件".format(photo))
            if row_key:
                matched = next((r for r in package["rows"] if clean(r.get(ROW_KEY)) == row_key), None)
                if matched is None:
                    add("对应关系行号无匹配", source, row_key, code, asset,
                        "对应关系里的导入行号在资产清单里找不到")
                else:
                    base_code = clean(matched.get(CODE_COL))
                    if code and base_code and code != base_code:
                        add("对应关系编号错位", source, row_key, base_code, asset,
                            "资产清单财政编号={}，对应关系财政编号={}".format(base_code, code))

        # 资产清单「照片文件名」引用的文件是否都在包里
        for row in package["rows"]:
            names = [n for n in clean(row.get(PHOTO_COL)).split(";") if n.strip()]
            for name in names:
                if name.lower() not in package["photos"]:
                    add("照片文件缺失", source, clean(row.get(ROW_KEY)),
                        clean(row.get(CODE_COL)), clean(row.get(ASSET_CODE_COL)),
                        "资产清单引用了 {}，但包内 photos/ 没有该文件".format(name))

    # 包间同编号字段差异
    if len(packages) > 1:
        by_key: dict[str, list[tuple[str, dict[str, str]]]] = {}
        for package in packages:
            for row in package["rows"]:
                key = clean(row.get(ROW_KEY))
                if key:
                    by_key.setdefault(key, []).append((package["source"].name, row))
        compare_fields = [CODE_COL, ASSET_CODE_COL, "资产名称", "资产分类", "使用状况",
                          "使用部门", "管理部门", "存放地点", "规格型号", "备注"]
        for key, entries in by_key.items():
            if len(entries) < 2:
                continue
            for field in compare_fields:
                values = {clean(row.get(field)) for _, row in entries if clean(row.get(field))}
                if len(values) > 1:
                    detail = "；".join("{}:{}".format(src, clean(row.get(field)) or "空")
                                      for src, row in entries)
                    add("包间字段差异", "多包对比", key,
                        clean(entries[0][1].get(CODE_COL)),
                        clean(entries[0][1].get(ASSET_CODE_COL)),
                        "{} 不一致 → {}".format(field, detail))

    return issues


# ---------------------------------------------------------------------------
# 照片批次筛选（不定期盘点：每个资产只留最近 N 次拍照，控制表格体积）
# ---------------------------------------------------------------------------

def parse_time(text: str) -> datetime | None:
    """解析时间文本。支持两种来源：

    - App 0.2.5 及更早写的是 UTC ISO8601，如 2026-12-09T04:09:02.178Z；
    - 0.2.6 起写本地时间，如 2026-12-09 22:00:20。

    带时区的返回值保留时区，交给 format_local_time 转本地；无时区视为本地时间。
    """
    text = clean(text)
    if not text:
        return None
    candidate = text.replace("Z", "+00:00")
    for parser in (
        lambda value: datetime.fromisoformat(value),
        lambda value: datetime.strptime(value, "%Y-%m-%d %H:%M:%S"),
        lambda value: datetime.strptime(value, "%Y-%m-%d %H:%M"),
        lambda value: datetime.strptime(value, "%Y/%m/%d %H:%M:%S"),
        lambda value: datetime.strptime(value, "%Y/%m/%d %H:%M"),
    ):
        try:
            return parser(candidate)
        except ValueError:
            continue
    return None


def to_local(stamp: datetime) -> datetime:
    """带时区的转本地时区；不带时区的原样返回（视作本地时间）。"""
    if stamp.tzinfo is None:
        return stamp
    return stamp.astimezone().replace(tzinfo=None)


def format_local_time(text: str) -> str:
    """把采集时间统一成本地「YYYY-MM-DD HH:MM:SS」；无法解析时原样返回。"""
    stamp = parse_time(text)
    if stamp is None:
        return clean(text)
    return to_local(stamp).strftime("%Y-%m-%d %H:%M:%S")


def package_export_stamp(package: dict[str, Any], source_rank: int) -> str:
    """导出包排序键：优先用包名末尾的 yyyymmddHHMM，缺失时用内部时间戳。"""
    source = package.get("source")
    name = source.name if isinstance(source, Path) else clean(source)
    digits = "".join(ch for ch in Path(name).stem if ch.isdigit())
    stamp = clean(package.get("stamp"))
    if len(digits) >= 12:
        stamp = digits[-12:]
    if not stamp:
        stamp = "{:012d}".format(int(package.get("mtime", 0) or 0))
    return "{}-{:04d}".format(stamp, source_rank)


def collection_event(
    row: dict[str, str],
    package: dict[str, Any],
    source_rank: int,
) -> dict[str, Any] | None:
    """从采集包的一行构造采集事件；没有人员代号且未采集的行不产生事件。"""
    collector = clean(row.get("人员代号"))
    status = clean(row.get(STATUS_COL))
    raw_time = clean(row.get(TIME_COL))
    # 未采集行可能残留旧人员代号，不能让它参与采集事件，否则无有效时间兜底会
    # 把先前真实采集的人员覆盖掉。变更记录/清单外资产仍保留原始留痕。
    if status == "未采集":
        return None
    if not collector and status != "已采集" and not raw_time:
        return None
    parsed = parse_time(raw_time)
    local = to_local(parsed) if parsed is not None else None
    return {
        "人员代号": collector,
        "采集时间原文": raw_time,
        "采集时间": local.strftime("%Y-%m-%d %H:%M:%S") if local is not None else "",
        "_local": local,
        "_rank": package_export_stamp(package, source_rank),
    }


def event_sort_key(event: dict[str, Any]) -> tuple[Any, ...]:
    """有效时间优先；无有效时间时排在所有有效事件之后。"""
    local = event.get("_local")
    return (
        0 if local is not None else 1,
        local or datetime.max,
        clean(event.get("_rank")),
    )


def keep_recent_batches(
    photos: list[Path],
    time_of: dict[str, datetime],
    keep_batches: int,
    gap_minutes: int,
) -> tuple[list[Path], int]:
    """按盘点批次只保留最近 keep_batches 次拍照，返回(保留照片, 被裁掉张数)。

    批次划分：同一资产的照片按拍摄时间排序，相邻两张间隔 > gap_minutes
    即视为新的一次盘点（连拍间隔通常几秒，同批不会被拆开）。
    没有拍摄时间的照片无法判断新旧，保守全部保留（计入返回值但不裁）。
    """
    if keep_batches <= 0 or not photos:
        return photos, 0

    timed: list[tuple[Path, datetime]] = []
    untimed: list[Path] = []
    for path in photos:
        stamp = time_of.get(path.name.lower())
        if stamp is None:
            untimed.append(path)
        else:
            # 统一成本地时间再排序/相减：老包的 Z 时间与新包的本地时间混在一起会炸
            timed.append((path, to_local(stamp)))
    if not timed:
        return photos, 0  # 全部无时间信息，不做裁减

    timed.sort(key=lambda item: item[1])
    gap = gap_minutes * 60
    batches: list[list[tuple[Path, datetime]]] = [[timed[0]]]
    for item in timed[1:]:
        if (item[1] - batches[-1][-1][1]).total_seconds() > gap:
            batches.append([item])
        else:
            batches[-1].append(item)

    kept_batches = batches[-keep_batches:] if len(batches) > keep_batches else batches
    keep_ids = {id(path) for batch in kept_batches for path, _ in batch}
    keep_ids |= {id(path) for path in untimed}

    retained = [path for path in photos if id(path) in keep_ids]
    # 被裁掉的是「有时间但不在保留批次里」的照片
    dropped = len(timed) - sum(len(batch) for batch in kept_batches)
    return retained, max(0, dropped)


# ---------------------------------------------------------------------------
# 合并
# ---------------------------------------------------------------------------

def merge(
    packages: list[dict[str, Any]],
    keep_batches: int = 2,
    batch_gap_minutes: int = 30,
) -> dict[str, Any]:
    """按导入行号取并集，照片取并集，冲突逐项记录。

    照片按盘点批次只保留最近 keep_batches 次，避免不定期盘点后表格无限膨胀。
    """
    headers: list[str] = []
    for package in packages:
        for header in package["headers"]:
            if header and header not in headers:
                headers.append(header)
    if ROW_KEY not in headers:
        headers.insert(0, ROW_KEY)

    merged: dict[str, dict[str, str]] = {}
    row_order: list[str] = []
    row_sources: dict[str, list[tuple[str, dict[str, str]]]] = {}
    photo_map: dict[str, list[Path]] = {}
    # 行号 -> {小写文件名 -> 拍摄时间}，用于按盘点批次筛选照片
    photo_time_map: dict[str, dict[str, datetime]] = {}
    scan_map: dict[str, str] = {}
    # 行号 -> 各包提交的采集时间原文，最后统一本地化并取最近一次
    time_map: dict[str, list[str]] = {}
    events_by_key: dict[str, list[dict[str, Any]]] = {}
    source_rank = {package["source"].name: i for i, package in enumerate(packages)}

    for package_index, package in enumerate(packages):
        # 关系表：行号 -> [(照片文件名, 扫码结果, 拍摄时间)]
        rel_photos: dict[str, list[tuple[str, str, datetime | None]]] = {}
        for rel in package["relations"]:
            key = clean(rel.get(ROW_KEY))
            if not key:
                continue
            rel_photos.setdefault(key, []).append(
                (clean(rel.get(PHOTO_COL)), clean(rel.get(SCAN_COL)),
                 parse_time(rel.get("拍摄时间", "")))
            )

        for row in package["rows"]:
            key = clean(row.get(ROW_KEY))
            if not key:
                continue
            if key not in merged:
                merged[key] = {header: "" for header in headers}
                row_order.append(key)
                row_sources[key] = []
                photo_map[key] = []
            row_sources[key].append((package["source"].name, row))

            target = merged[key]
            event = collection_event(row, package, package_index)
            if event is not None:
                events_by_key.setdefault(key, []).append(event)
            for header in package["headers"]:
                if not header:
                    continue
                value = clean(row.get(header))
                if not value:
                    continue
                # 冲突不在这里裁决，留到下面统一按最新包处理。
                current = clean(target.get(header))
                if not current:
                    target[header] = value

            # 采集状态 / 采集时间单独聚合（时间先收集，最后统一本地化取最近一次）
            if clean(row.get(STATUS_COL)) == "已采集":
                target[STATUS_COL] = "已采集"
            time_value = clean(row.get(TIME_COL))
            if time_value:
                bucket = time_map.setdefault(key, [])
                if time_value not in bucket:
                    bucket.append(time_value)

            # 照片并集：资产清单字段 + 对应关系
            names: list[str] = []
            names.extend(n for n in clean(row.get(PHOTO_COL)).split(";") if n.strip())
            # 先从对应关系补拍摄时间（对应关系才是逐张照片时间的可靠来源）
            time_slot = photo_time_map.setdefault(key, {})
            for photo, _scan, stamp in rel_photos.get(key, []):
                if photo and stamp is not None:
                    time_slot.setdefault(photo.lower(), stamp)
                if photo:
                    names.append(photo)
            for name in names:
                found = package["photos"].get(name.lower())
                if found is not None:
                    paths = photo_map[key]
                    lower = found.name.lower()
                    duplicate = next((p for p in paths if p.name.lower() == lower), None)
                    if duplicate is None:
                        paths.append(found)
                    else:
                        # 同名照片可能来自不同包且内容不同（重拍会覆盖同名文件），
                        # 保留拍摄时间更新的那一份，否则打包顺序一变就会留下旧照片。
                        previous = time_slot.get(lower)
                        candidate = None
                        for photo, _scan, stamp in rel_photos.get(key, []):
                            if photo and photo.lower() == lower and stamp is not None:
                                candidate = stamp
                                break
                        # 老包写带时区的 UTC、新包写本地时间，比较前必须先统一成本地时间
                        if candidate is not None:
                            candidate_local = to_local(candidate)
                            previous_local = to_local(previous) if previous is not None else None
                            if previous_local is None or candidate_local > previous_local:
                                paths[paths.index(duplicate)] = found
                                time_slot[lower] = candidate
                    # 资产清单里的文件名若缺少时间，用对应关系里同名的补上
                    if name.lower() not in time_slot:
                        for photo, _scan, stamp in rel_photos.get(key, []):
                            if photo.lower() == name.lower() and stamp is not None:
                                time_slot[name.lower()] = stamp
                                break

            scan = clean(row.get(SCAN_COL)) or clean(row.get(CODE_COL))
            if scan:
                scan_map.setdefault(key, scan)

    # 按最新包裁决字段冲突，并记录明细
    conflicts: list[dict[str, str]] = []
    compare_fields = [h for h in headers
                      if h not in (PHOTO_COL, STATUS_COL, TIME_COL, "采集备注", "人员代号")]
    for key, entries in row_sources.items():
        target = merged[key]
        for field in compare_fields:
            values = [(src, clean(row.get(field))) for src, row in entries if clean(row.get(field))]
            if not values:
                continue
            distinct = {value for _, value in values}
            if len(distinct) <= 1:
                target[field] = values[0][1]
                continue
            newest_src, newest_value = max(values, key=lambda item: source_rank.get(item[0], 0))
            target[field] = newest_value
            conflicts.append({
                ROW_KEY: key,
                CODE_COL: clean(target.get(CODE_COL)),
                ASSET_CODE_COL: clean(target.get(ASSET_CODE_COL)),
                "字段名": field,
                "采用值": newest_value,
                "采用来源": newest_src,
                "各包提交值": "；".join("{}:{}".format(src, value or "空") for src, value in values),
            })

        target[PHOTO_COL] = ";".join(p.name for p in photo_map.get(key, []))
        if photo_map.get(key):
            target[STATUS_COL] = "已采集"

    # 按盘点批次裁减照片：每个资产只保留最近 keep_batches 次拍照。
    dropped_total = 0
    for key, paths in photo_map.items():
        retained, dropped = keep_recent_batches(
            paths, photo_time_map.get(key, {}), keep_batches, batch_gap_minutes)
        photo_map[key] = retained
        dropped_total += dropped

    # 照片文件名与采集时间列以「保留后」的为准
    for key, target in merged.items():
        target[PHOTO_COL] = ";".join(p.name for p in photo_map.get(key, []))
        stamps: list[datetime] = []
        unparsed: list[str] = []
        for raw in time_map.get(key, []):
            stamp = parse_time(raw)
            if stamp is None:
                unparsed.append(raw)
            else:
                stamps.append(to_local(stamp))
        # 多次盘点只显示最近一次，避免一格里串起多个人类读不出来的时间串
        if stamps:
            target[TIME_COL] = max(stamps).strftime("%Y-%m-%d %H:%M:%S")
        elif unparsed:
            target[TIME_COL] = unparsed[-1]
        else:
            target[TIME_COL] = ""

        events = sorted(events_by_key.get(key, []), key=event_sort_key)
        valid_events = [event for event in events if event["_local"] is not None]
        if valid_events:
            target["人员代号"] = valid_events[-1]["人员代号"]
        elif clean(target.get(STATUS_COL)) == "已采集" or target.get(TIME_COL):
            # 采集时间不可解析时，按导出包时间戳取最新包的非空人员代号。
            fallback = next((event for event in reversed(events) if event["人员代号"]), None)
            target["人员代号"] = "" if fallback is None else fallback["人员代号"]
        else:
            target["人员代号"] = ""

        # 旧版 App 无条件给每行写当前人员代号，未采集资产也带上，汇总后像是别人盘过。
        # 新导出包已在源头修正，这里再兜一层，让旧包重新汇总时也能自愈。
        if clean(target.get(STATUS_COL)) == "未采集" and not clean(target.get(TIME_COL)):
            target["人员代号"] = ""

    def sort_key(key: str) -> tuple[int, int | str]:
        return (0, int(key)) if key.isdigit() else (1, key)

    ordered_keys = sorted(merged.keys(), key=sort_key)

    repeat_collections: list[dict[str, str | int]] = []
    for key in ordered_keys:
        valid = sorted(
            [event for event in events_by_key.get(key, []) if event["_local"] is not None],
            key=lambda event: (event["_local"], clean(event["_rank"])),
        )
        distinct_times: list[str] = []
        for event in valid:
            stamp = event["采集时间"]
            if stamp not in distinct_times:
                distinct_times.append(stamp)
        if len(distinct_times) < 2:
            continue
        records: list[str] = []
        for event in valid:
            record = "{} {}".format(event["人员代号"] or "（空）", event["采集时间"])
            if record not in records:
                records.append(record)
        target = merged[key]
        repeat_collections.append({
            "导入行号": key,
            "财政编号": clean(target.get(CODE_COL)),
            "资产编号": clean(target.get(ASSET_CODE_COL)),
            "资产名称": clean(target.get("资产名称")),
            "采集次数": len(distinct_times),
            "采集记录": "；".join(records),
            "最终采用人员代号": clean(target.get("人员代号")),
            "最终采集时间": clean(target.get(TIME_COL)),
        })

    return {
        "headers": headers,
        "repeat_collections": repeat_collections,
        "keys": ordered_keys,
        "rows": merged,
        "photos": photo_map,
        "scans": scan_map,
        "conflicts": conflicts,
        "outside": [row for package in packages for row in package["outside"]],
        "changes": [row for package in packages for row in package["changes"]],
        "dropped_photos": dropped_total,
    }


# ---------------------------------------------------------------------------
# Excel 输出
# ---------------------------------------------------------------------------

def make_thumb(path: Path, size: int) -> bytes:
    """把照片缩成 size×size 的 PNG，居中留白。"""
    with PILImage.open(path) as image:
        image = image.convert("RGB")
    image.thumbnail((size, size), PILImage.LANCZOS)
    canvas = PILImage.new("RGB", (size, size), "white")
    canvas.paste(image, ((size - image.width) // 2, (size - image.height) // 2))
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG")
    return buffer.getvalue()


def make_qr(code: str, size: int) -> bytes:
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(code)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    image = image.resize((size, size), PILImage.NEAREST)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def make_overflow_badge(count: int, size: int) -> bytes:
    canvas = PILImage.new("RGB", (size, size), "white")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((2, 2, size - 3, size - 3), fill=(60, 64, 72))
    text = "+{}".format(count)
    box = draw.textbbox((0, 0), text)
    draw.text(((size - (box[2] - box[0])) // 2, (size - (box[3] - box[1])) // 2 - box[1]),
              text, fill="white")
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG")
    return buffer.getvalue()


def add_float_image(ws, data: bytes, col: int, row: int, x_px: int, y_px: int, size: int) -> None:
    """兼容模式用的传统浮动图片。

    老版本 Office/WPS 也能显示，但浮动图片不随行隐藏，筛选时会挤在一起。
    """
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
    from openpyxl.drawing.xdr import XDRPositiveSize2D
    from openpyxl.utils.units import pixels_to_EMU

    image = XLImage(io.BytesIO(data))
    image.width = size
    image.height = size
    anchor = OneCellAnchor()
    anchor._from = AnchorMarker(
        col=col, row=row,
        colOff=pixels_to_EMU(x_px), rowOff=pixels_to_EMU(y_px),
    )
    anchor.ext = XDRPositiveSize2D(pixels_to_EMU(size), pixels_to_EMU(size))
    image.anchor = anchor
    ws.add_image(image)


def compose_strip(frames: list[bytes], cell_px: int, gap: int = 2) -> bytes:
    """把若干等尺寸缩略图横向拼成一张 PNG。

    单元格内嵌图一格只能放一张，所以一行多张照片要先拼条。
    """
    if len(frames) == 1:
        return frames[0]
    step = cell_px + gap
    canvas = PILImage.new("RGB", (step * len(frames) - gap, cell_px), "white")
    for index, data in enumerate(frames):
        with PILImage.open(io.BytesIO(data)) as piece:
            canvas.paste(piece.convert("RGB"), (index * step, 0))
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG")
    return buffer.getvalue()


# --- 单元格内嵌图（Excel「放置在单元格中」/ WPS「嵌入单元格图片」）------------
# 浮动图片不随行隐藏：表格一旦被筛选，隐藏行上的图片会被挤到可见区域重叠成一坨。
# 内嵌图属于单元格本身，筛选、隐藏行、排序时都跟着单元格一起走。
# openpyxl 只会写浮动图片，所以保存后自己补齐 rich value 那一套部件。
RICH_NS = "http://schemas.microsoft.com/office/spreadsheetml/2017/richdata"
RICH2_NS = "http://schemas.microsoft.com/office/spreadsheetml/2017/richdata2"
RICH_REL_NS = "http://schemas.microsoft.com/office/spreadsheetml/2022/richvaluerel"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'

RICH_VALUE_STRUCTURE = (
    XML_HEAD
    + '<rvStructures xmlns="{ns}" count="1">'
    '<s t="_localImage">'
    '<k n="_rvRel:LocalImageIdentifier" t="i"/><k n="CalcOrigin" t="i"/>'
    "</s></rvStructures>"
).format(ns=RICH_NS)

RICH_VALUE_TYPES = (
    XML_HEAD
    + '<rvTypesInfo xmlns="{ns2}" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'mc:Ignorable="x" xmlns:x="{ns}"><global><keyFlags>'
    '<key name="_Self"><flag name="ExcludeFromFile" value="1"/>'
    '<flag name="ExcludeFromCalcComparison" value="1"/></key>'
    '<key name="_DisplayString"><flag name="ExcludeFromCalcComparison" value="1"/></key>'
    '<key name="_Flags"><flag name="ExcludeFromCalcComparison" value="1"/></key>'
    '<key name="_Format"><flag name="ExcludeFromCalcComparison" value="1"/></key>'
    '<key name="_SubLabel"><flag name="ExcludeFromCalcComparison" value="1"/></key>'
    '<key name="_Attribution"><flag name="ExcludeFromCalcComparison" value="1"/></key>'
    '<key name="_Icon"><flag name="ExcludeFromCalcComparison" value="1"/></key>'
    '<key name="_Display"><flag name="ExcludeFromCalcComparison" value="1"/></key>'
    '<key name="_CanonicalPropertyNames"><flag name="ExcludeFromCalcComparison" value="1"/></key>'
    '<key name="_ClassificationId"><flag name="ExcludeFromCalcComparison" value="1"/></key>'
    "</keyFlags></global></rvTypesInfo>"
).format(ns2=RICH2_NS, ns=MAIN_NS)


def mark_cell_image(sheet_xml: str, coord: str, vm: int) -> str | None:
    """把 <c r="AC2" s="12"/> 改成图片占位 <c r="AC2" s="12" t="e" vm="1">…</c>。

    找不到该单元格时返回 None：绝不猜位置插进去，否则整行列会错位。
    """
    pattern = re.compile(r'<c r="' + coord + r'"(?P<attrs>[^>]*?)(?:/>|>.*?</c>)', re.S)
    match = pattern.search(sheet_xml)
    if match is None:
        return None
    style = re.search(r'\bs="(\d+)"', match.group("attrs"))
    style_attr = ' s="{}"'.format(style.group(1)) if style else ""
    cell = '<c r="{c}"{s} t="e" vm="{vm}"><v>#VALUE!</v></c>'.format(
        c=coord, s=style_attr, vm=vm)
    return sheet_xml[: match.start()] + cell + sheet_xml[match.end():]


def apply_cell_images(xlsx_path: Path, items: list[dict[str, Any]]) -> None:
    """把登记的图片写成单元格内嵌图。

    items 每项：{"sheet": 工作表名, "row": 行号(1 起), "col": 列号(1 起), "data": PNG 字节}
    """
    if not items:
        return

    with zipfile.ZipFile(xlsx_path) as archive:
        entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
    blobs = {info.filename: data for info, data in entries}

    workbook = blobs["xl/workbook.xml"].decode("utf-8")
    workbook_rels = blobs["xl/_rels/workbook.xml.rels"].decode("utf-8")

    rel_targets: dict[str, str] = {}
    for tag in re.findall(r"<Relationship\b[^>]*/>", workbook_rels):
        rid = re.search(r'Id="([^"]+)"', tag)
        target = re.search(r'Target="([^"]+)"', tag)
        if rid and target:
            rel_targets[rid.group(1)] = target.group(1)

    sheet_parts: dict[str, str] = {}
    for tag in re.findall(r"<sheet\b[^>]*/>", workbook):
        name = re.search(r'name="([^"]+)"', tag)
        rid = re.search(r'r:id="([^"]+)"', tag)
        if not (name and rid) or rid.group(1) not in rel_targets:
            continue
        target = rel_targets[rid.group(1)].lstrip("/")
        sheet_parts[html.unescape(name.group(1))] = (
            target if target.startswith("xl/") else "xl/" + target)

    # 先确认单元格都真实存在，编号只发给能落地的图片，避免 vm 出现空洞。
    placed: list[tuple[str, dict[str, Any]]] = []
    for item in items:
        part = sheet_parts.get(item["sheet"])
        if part is None:
            print("警告：找不到工作表 {}，有图片未写入".format(item["sheet"]), file=sys.stderr)
            continue
        coord = "{}{}".format(get_column_letter(item["col"]), item["row"])
        if re.search(r'<c r="' + coord + r'"', blobs[part].decode("utf-8")) is None:
            print("警告：{}{} 单元格不存在，该图片未写入".format(item["sheet"], coord),
                  file=sys.stderr)
            continue
        placed.append((part, item))
    if not placed:
        return

    used = set(blobs)
    media_parts: dict[str, bytes] = {}
    by_sheet: dict[str, list[tuple[str, int]]] = {}
    for order, (part, item) in enumerate(placed, start=1):
        coord = "{}{}".format(get_column_letter(item["col"]), item["row"])
        by_sheet.setdefault(part, []).append((coord, order))
        media_name = "xl/media/cellimage{}.png".format(order)
        bump = order
        while media_name in used:
            bump += 1
            media_name = "xl/media/cellimage{}.png".format(bump)
        used.add(media_name)
        media_parts[media_name] = item["data"]

    replacements: dict[str, str] = {}
    for part, targets in by_sheet.items():
        sheet_xml = blobs[part].decode("utf-8")
        for coord, vm in targets:
            sheet_xml = mark_cell_image(sheet_xml, coord, vm) or sheet_xml
        replacements[part] = sheet_xml

    count = len(placed)
    rich_values = XML_HEAD + '<rvData xmlns="{}" count="{}">{}</rvData>'.format(
        RICH_NS, count,
        "".join('<rv s="0"><v>{}</v><v>5</v></rv>'.format(i) for i in range(count)))
    rich_rels = XML_HEAD + '<richValueRels xmlns="{}" xmlns:r="{}">{}</richValueRels>'.format(
        RICH_REL_NS, REL_NS,
        "".join('<rel r:id="rId{}"/>'.format(i + 1) for i in range(count)))
    media_names = list(media_parts)
    rich_rels_rels = XML_HEAD + '<Relationships xmlns="{}">{}</Relationships>'.format(
        PKG_REL_NS,
        "".join(
            '<Relationship Id="rId{i}" Type="{rel}/image" Target="../media/{name}"/>'.format(
                i=i + 1, rel=REL_NS, name=media_names[i].split("/")[-1])
            for i in range(count)))
    bks = "".join(
        '<bk><extLst><ext uri="{{3e2802c4-a4d2-4d8b-9148-e3be6c30e623}}">'
        '<xlrd:rvb i="{}"/></ext></extLst></bk>'.format(i) for i in range(count))
    vms = "".join('<bk><rc t="1" v="{}"/></bk>'.format(i) for i in range(count))
    metadata = (
        XML_HEAD
        + '<metadata xmlns="{m}" xmlns:xlrd="{r}">'
        '<metadataTypes count="1"><metadataType name="XLRICHVALUE" minSupportedVersion="120000"'
        ' copy="1" pasteAll="1" pasteValues="1" merge="1" splitFirst="1" rowColShift="1"'
        ' clearFormats="1" clearComments="1" assign="1" coerce="1"/></metadataTypes>'
        '<futureMetadata name="XLRICHVALUE" count="{c}">{bks}</futureMetadata>'
        '<valueMetadata count="{c}">{vms}</valueMetadata></metadata>'
    ).format(m=MAIN_NS, r=RICH_NS, c=count, bks=bks, vms=vms)

    extra_rels = [
        ("sheetMetadata", REL_NS + "/sheetMetadata", "metadata.xml"),
        ("richValueRel",
         "http://schemas.microsoft.com/office/2022/10/relationships/richValueRel",
         "richData/richValueRel.xml"),
        ("rdRichValue",
         "http://schemas.microsoft.com/office/2017/06/relationships/rdRichValue",
         "richData/rdrichvalue.xml"),
        ("rdRichValueStructure",
         "http://schemas.microsoft.com/office/2017/06/relationships/rdRichValueStructure",
         "richData/rdrichvaluestructure.xml"),
        ("rdRichValueTypes",
         "http://schemas.microsoft.com/office/2017/06/relationships/rdRichValueTypes",
         "richData/rdRichValueTypes.xml"),
    ]
    pieces = []
    taken = set(rel_targets)
    for key, rel_type, target in extra_rels:
        rid = "rId" + key
        suffix = 1
        while rid in taken:
            suffix += 1
            rid = "rId{}{}".format(key, suffix)
        taken.add(rid)
        pieces.append('<Relationship Id="{}" Type="{}" Target="{}"/>'.format(rid, rel_type, target))
    replacements["xl/_rels/workbook.xml.rels"] = workbook_rels.replace(
        "</Relationships>", "".join(pieces) + "</Relationships>")

    content_types = blobs["[Content_Types].xml"].decode("utf-8")
    extra_types = ""
    if 'Extension="png"' not in content_types:
        extra_types += '<Default Extension="png" ContentType="image/png"/>'
    for part, content_type in (
        ("/xl/metadata.xml",
         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheetMetadata+xml"),
        ("/xl/richData/rdRichValueTypes.xml", "application/vnd.ms-excel.rdrichvaluetypes+xml"),
        ("/xl/richData/rdrichvalue.xml", "application/vnd.ms-excel.rdrichvalue+xml"),
        ("/xl/richData/rdrichvaluestructure.xml",
         "application/vnd.ms-excel.rdrichvaluestructure+xml"),
        ("/xl/richData/richValueRel.xml", "application/vnd.ms-excel.richvaluerel+xml"),
    ):
        if part in content_types:
            continue
        extra_types += '<Override PartName="{}" ContentType="{}"/>'.format(part, content_type)
    replacements["[Content_Types].xml"] = content_types.replace(
        "</Types>", extra_types + "</Types>")

    new_parts: dict[str, str | bytes] = {
        "xl/metadata.xml": metadata,
        "xl/richData/rdrichvalue.xml": rich_values,
        "xl/richData/rdrichvaluestructure.xml": RICH_VALUE_STRUCTURE,
        "xl/richData/rdRichValueTypes.xml": RICH_VALUE_TYPES,
        "xl/richData/richValueRel.xml": rich_rels,
        "xl/richData/_rels/richValueRel.xml.rels": rich_rels_rels,
    }
    new_parts.update(media_parts)

    # 同样先在内存里重建整个 zip 再覆盖写回，避免预览面板占用文件导致 PermissionError。
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as out:
        for info, data in entries:
            name = info.filename
            if name in replacements:
                data = replacements[name].encode("utf-8")
            out.writestr(info, data)
        for name, payload in new_parts.items():
            out.writestr(name, payload.encode("utf-8") if isinstance(payload, str) else payload)
    xlsx_path.write_bytes(buffer.getvalue())


# ---------------------------------------------------------------------------
# 表格样式
# ---------------------------------------------------------------------------

# 样式对象全部复用：资产总表有几万个单元格，逐个新建样式会很慢且文件臃肿。
HEADER_FONT = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="305496")
BODY_FONT = Font(name="微软雅黑", size=10, color="262626")
BOLD_FONT = Font(name="微软雅黑", size=10, bold=True, color="262626")
MUTED_FONT = Font(name="微软雅黑", size=10, color="8C8C8C")
DONE_FONT = Font(name="微软雅黑", size=10, bold=True, color="006100")
DONE_FILL = PatternFill("solid", fgColor="C6EFCE")
WARN_FILL = PatternFill("solid", fgColor="FDE2E2")
ZEBRA_FILL = PatternFill("solid", fgColor="F3F6FB")
_EDGE = Side(style="thin", color="D6DCE5")
CELL_BORDER = Border(left=_EDGE, right=_EDGE, top=_EDGE, bottom=_EDGE)
CENTER_ALIGN = Alignment(vertical="center", horizontal="center", wrap_text=True)
LEFT_ALIGN = Alignment(vertical="center", horizontal="left", wrap_text=True)

# 自由文本列允许更宽（放不下再折行），其余列超过 30 字宽即折行。
DEFAULT_WIDTH_CAP = 30
LONG_TEXT_CAP = 45
LONG_TEXT_COLUMNS = ("规格型号", "备注", "采集备注", "说明", "各包提交值")
# 纯短值列居中显示更整齐。
CENTERED_COLUMNS = (ROW_KEY, STATUS_COL, "归属", "资产分类", "价值类型", "使用状况", "数量",
                    "计量单位", "人员代号", "字段名")
# 图片在行内的上下留白（像素）；行高 = 图片高度 + 2 × 留白，图片因此垂直居中。
IMAGE_INSET = 5
# 图片在行内的上下留白（像素）；行高 = 图片高度 + 2 × 留白，图片因此垂直居中。
IMAGE_INSET = 5
# 资产总表里由图片决定行高，文字行按内容估算高度时的上限。
MAX_TEXT_ROW_HEIGHT = 120


def display_width(text: str) -> int:
    """按 Excel 列宽单位估算文本宽度：中文等全角字符占 2，其余占 1。"""
    return sum(2 if unicodedata.east_asian_width(char) in ("W", "F") else 1 for char in text)


def width_cap(header: str, caps: dict[str, int] | None) -> int:
    if caps and header in caps:
        return caps[header]
    return LONG_TEXT_CAP if header in LONG_TEXT_COLUMNS else DEFAULT_WIDTH_CAP


def auto_widths(headers: list[str], rows: list[list[Any]], caps: dict[str, int] | None = None) -> list[float]:
    """按各列实际内容算列宽：取 95% 分位（个别超长值折行，不撑宽整列），
    非空值不足 20 个时直接取最长；封顶后折行，至少容得下表头。"""
    widths: list[float] = []
    for index, header in enumerate(headers):
        lengths = [display_width(header)]
        for row in rows:
            value = row[index]
            if value in (None, ""):
                continue
            lengths.append(max(display_width(line) for line in str(value).split("\n")))
        lengths.sort()
        if len(lengths) > 20:
            picked = lengths[-max(1, (len(lengths) + 19) // 20)]
        else:
            picked = lengths[-1]
        cap = width_cap(header, caps)
        widths.append(max(6, min(picked + 2, cap), display_width(header) + 2))
    return widths


def text_row_height(values: list[Any], widths: list[float]) -> float:
    """按折行数估算行高（磅）。一行文字约 15 磅。"""
    lines = 1
    for value, width in zip(values, widths):
        if value in (None, ""):
            continue
        wrapped = 0
        for line in str(value).split("\n"):
            wrapped += max(1, -(-display_width(line) // max(1, int(width) - 1)))
        lines = max(lines, wrapped)
    return min(MAX_TEXT_ROW_HEIGHT, max(20, lines * 15 + 3))


def style_header_row(ws, row: int, columns: int, height: float = 30) -> None:
    for col in range(1, columns + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.border = CELL_BORDER
        cell.alignment = CENTER_ALIGN
    ws.row_dimensions[row].height = height


def style_body_rows(ws, headers: list[str], first_row: int, last_row: int,
                   widths: list[float]) -> None:
    """斑马纹 + 细边框 + 统一字体；短值列居中，其余左对齐折行。"""
    centered = [header in CENTERED_COLUMNS for header in headers]
    for row in range(first_row, last_row + 1):
        zebra = (row - first_row) % 2 == 1
        for col in range(1, len(headers) + 1):
            cell = ws.cell(row=row, column=col)
            cell.font = BODY_FONT
            cell.border = CELL_BORDER
            cell.alignment = CENTER_ALIGN if centered[col - 1] else LEFT_ALIGN
            if zebra:
                cell.fill = ZEBRA_FILL
        ws.row_dimensions[row].height = max(
            ws.row_dimensions[row].height or 0,
            text_row_height([ws.cell(row, col).value for col in range(1, len(headers) + 1)], widths),
        )


def set_widths(ws, widths: list[float]) -> None:
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width


def tidy_sheet(ws, tab_color: str | None = None) -> None:
    """隐藏网格线（已画边框）、横向打印、表头逐页重复。"""
    ws.sheet_view.showGridLines = False
    if tab_color:
        ws.sheet_properties.tabColor = tab_color
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.print_title_rows = "1:1"


def write_table(ws, headers: list[str], rows: list[dict[str, str]], widths: dict[str, int] | None = None,
                tab_color: str | None = None) -> None:
    # widths 现作为各列宽度上限；实际宽度按内容自动计算。
    ws.append(headers)
    values = [[clean(row.get(header)) for header in headers] for row in rows]
    for row in values:
        ws.append(row)
    style_header_row(ws, 1, len(headers))
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = "A1:{}{}".format(get_column_letter(len(headers)), len(rows) + 1)
    column_widths = auto_widths(headers, values, widths)
    set_widths(ws, column_widths)
    style_body_rows(ws, headers, 2, len(rows) + 1, column_widths)
    tidy_sheet(ws, tab_color)


def write_overview(
    wb,
    result: dict[str, Any],
    issues: list[dict[str, str]],
    out_path: Path,
) -> None:
    """第一个工作表：一眼看到总条数与采集进度。

    用户遇到过「打开只看到两条记录」，实际是「资产总表」处于筛选（按填充色）状态。
    总览页不参与筛选，任何情况下都是全量数字，能立刻判断数据有没有丢。
    """
    ws = wb.create_sheet("总览", 0)
    total = len(result["keys"])
    collected = sum(
        1 for key in result["keys"]
        if clean(result["rows"][key].get(STATUS_COL)) == "已采集"
    )
    photos = sum(len(paths) for paths in result["photos"].values())
    kinds: dict[str, int] = {}
    for issue in issues:
        kinds[issue["类型"]] = kinds.get(issue["类型"], 0) + 1

    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 66

    ws["A1"] = "资产盘点汇总 · 总览"
    ws["A1"].font = Font(name="微软雅黑", size=16, bold=True, color="305496")
    ws.merge_cells("A1:C1")
    ws.row_dimensions[1].height = 36

    meta = [
        ("生成时间", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("输出文件", str(out_path)),
        ("数据来源", "；".join(result.get("sources") or []) or "（未记录）"),
    ]
    row = 3
    for label, value in meta:
        ws.cell(row, 1, label).font = MUTED_FONT
        cell = ws.cell(row, 2, value)
        cell.font = BODY_FONT
        cell.alignment = LEFT_ALIGN
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=3)
        row += 1

    row += 1
    headers = ["指标", "数值", "说明"]
    for col, name in enumerate(headers, start=1):
        cell = ws.cell(row, col, name)
        cell.font, cell.fill, cell.border = HEADER_FONT, HEADER_FILL, CELL_BORDER
        cell.alignment = CENTER_ALIGN
    ws.row_dimensions[row].height = 24
    header_row = row

    metrics = [
        ("资产总数", total, "清单里的全部资产，未采集也计入"),
        ("已采集", collected, "至少有一个导出包采集过"),
        ("未采集", total - collected, ""),
        ("采集完成率", "{:.1%}".format(collected / total) if total else "0.0%", ""),
        ("保留照片", photos, "按「每个资产保留最近 N 次盘点」裁剪后"),
        ("已裁掉旧照片", result.get("dropped_photos", 0), "更早批次的照片不放进表格"),
        ("清单外资产", len(result["outside"]), "扫到但不在清单里的资产"),
        ("变更记录", len(result["changes"]), "现场修改过的字段"),
        ("字段冲突", len(result["conflicts"]), "多个包提交值不一致，已在「冲突明细」逐项列出"),
        ("重复采集资产数", len(result.get("repeat_collections") or []),
         "同一资产出现两个及以上不同有效采集时间"),
        ("重复采集次数合计", sum(int(item["采集次数"])
                          for item in (result.get("repeat_collections") or [])),
         "各重复采集资产的采集次数求和"),
        ("校验问题", len(issues),
         "；".join("{} {} 条".format(k, v) for k, v in sorted(kinds.items())) or "无"),
    ]
    for offset, (label, value, note) in enumerate(metrics, start=1):
        r = header_row + offset
        ws.cell(r, 1, label).font = BOLD_FONT
        value_cell = ws.cell(r, 2, value)
        value_cell.font = BOLD_FONT
        value_cell.alignment = CENTER_ALIGN
        note_cell = ws.cell(r, 3, note)
        note_cell.font = BODY_FONT
        note_cell.alignment = LEFT_ALIGN
        for col in (1, 2, 3):
            ws.cell(r, col).border = CELL_BORDER
        if offset % 2 == 0:
            for col in (1, 2, 3):
                ws.cell(r, col).fill = ZEBRA_FILL
        ws.row_dimensions[r].height = 22

    tips = [
        "提示：「资产总表」只看得到少数几行，是那张表处于筛选状态"
        "（常见是按填充颜色筛选）。点「数据 → 清除」或按 Ctrl+Shift+L 即可显示全部 {} 行。".format(total),
        "另：二维码与照片是「放置在单元格中」的单元格图片，筛选、隐藏行、排序时都跟着单元格走，"
        "不会再像浮动图片那样被挤到可见区域重叠。若某列为空白，请用 Excel 或较新版本 WPS 打开。",
    ]
    tip_row = header_row + len(metrics) + 2
    for offset, text in enumerate(tips):
        cell = ws.cell(tip_row + offset, 1, text)
        cell.font = Font(name="微软雅黑", size=10, color="C00000")
        cell.alignment = LEFT_ALIGN
        ws.merge_cells(start_row=tip_row + offset, start_column=1,
                       end_row=tip_row + offset, end_column=3)
        ws.row_dimensions[tip_row + offset].height = 34

    repeats = result.get("repeat_collections") or []
    if repeats:
        detail_row = tip_row + len(tips) + 1
        ws.cell(detail_row, 1, "重复采集明细（最终人员代号与资产总表一致）")
        ws.cell(detail_row, 1).font = Font(name="微软雅黑", size=12, bold=True, color="305496")
        ws.merge_cells(start_row=detail_row, start_column=1, end_row=detail_row, end_column=8)
        ws.row_dimensions[detail_row].height = 28

        detail_headers = [
            "导入行号", "财政编号", "资产编号", "资产名称", "采集次数",
            "采集记录（按时间顺序）", "最终采用人员代号", "最终采集时间",
        ]
        detail_keys = [
            "导入行号", "财政编号", "资产编号", "资产名称", "采集次数",
            "采集记录", "最终采用人员代号", "最终采集时间",
        ]
        header_row_detail = detail_row + 1
        for col, name in enumerate(detail_headers, start=1):
            cell = ws.cell(header_row_detail, col, name)
            cell.font, cell.fill, cell.border = HEADER_FONT, HEADER_FILL, CELL_BORDER
            cell.alignment = CENTER_ALIGN
        ws.row_dimensions[header_row_detail].height = 28

        for offset, item in enumerate(repeats, start=1):
            row_num = header_row_detail + offset
            values = [item.get(key, "") for key in detail_keys]
            for col, value in enumerate(values, start=1):
                cell = ws.cell(row_num, col, value)
                cell.font, cell.border = BODY_FONT, CELL_BORDER
                cell.alignment = LEFT_ALIGN if col in (4, 6) else CENTER_ALIGN
                if offset % 2 == 0:
                    cell.fill = ZEBRA_FILL
            ws.row_dimensions[row_num].height = max(24, 18 * (1 + len(str(item["采集记录"])) // 42))

        for col, width in ((4, 22), (5, 12), (6, 72), (7, 20), (8, 22)):
            current = ws.column_dimensions[get_column_letter(col)].width
            if current is None or current < width:
                ws.column_dimensions[get_column_letter(col)].width = width

    ws.sheet_view.showGridLines = False
    ws.sheet_properties.tabColor = "305496"


def write_excel(
    result: dict[str, Any],
    issues: list[dict[str, str]],
    out_path: Path,
    photo_size: int,
    max_photos: int,
    qr_for_all: bool,
    qr_size: int,
    original_dir: Path | None = None,
    float_images: bool = False,
) -> None:
    """original_dir 不为空时，把原图导出到此目录，照片格可点开该目录。

    float_images=True 时退回传统浮动图片（老版本 Office/WPS 兼容），
    代价是筛选隐藏行时图片不会跟着一起隐藏。
    """
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "资产总表"

    # 「照片文件名」列不对外显示（照片以缩略图呈现），其余列保留。
    headers = [h for h in result["headers"] if h != PHOTO_COL]
    for header in (PHOTO_HEADER, QR_HEADER):
        if header not in headers:
            headers.append(header)

    photo_index = headers.index(PHOTO_HEADER)
    qr_index = headers.index(QR_HEADER)
    photo_col = photo_index + 1
    qr_col = qr_index + 1

    ws.append(headers)
    style_header_row(ws, 1, len(headers))
    ws.freeze_panes = "A2"

    # 列宽按内容自动计算；照片列要放得下实际最多的那行缩略图，二维码列放得下二维码。
    values = [[clean(result["rows"][key].get(header)) for header in headers] for key in result["keys"]]
    widths = auto_widths(headers, values)
    most_photos = max((len(result["photos"].get(key, [])) for key in result["keys"]), default=0)
    widths[photo_index] = max(14, min(max_photos, most_photos) * (photo_size + 2) / 7 + 2)
    widths[qr_index] = max(12, qr_size / 7 + 3)
    set_widths(ws, widths)
    del values

    # 图片一律写成「单元格内嵌图」，筛选/隐藏行时会跟着行一起消失。
    cell_images: list[dict[str, Any]] = []
    if original_dir is not None:
        original_dir.mkdir(parents=True, exist_ok=True)
    # 原图目录超链接用相对 xlsx 所在目录的路径，整个文件夹拷走仍可用。
    if original_dir is not None:
        try:
            rel_prefix = str(original_dir.relative_to(out_path.parent)).replace("\\", "/")
        except ValueError:
            rel_prefix = str(original_dir).replace("\\", "/")
    else:
        rel_prefix = ""

    status_index = headers.index(STATUS_COL) + 1
    code_index = headers.index(CODE_COL) + 1
    for excel_row, key in enumerate(result["keys"], start=2):
        row_data = result["rows"][key]
        ws.append([clean(row_data.get(header)) for header in headers])
        image_px = 0  # 本行图片的最大高度（像素），决定行高

        # 照片缩略图：多张横向拼成一张嵌进单元格；整格点击打开原图目录
        photos = result["photos"].get(key, [])
        shown = photos[:max_photos]
        frames: list[bytes] = []
        exported = False
        for path in shown:
            try:
                frames.append(make_thumb(path, photo_size))
            except Exception as exc:  # 单张坏图不应中断整表生成
                print("警告：照片无法读取 {}：{}".format(path, exc), file=sys.stderr)
                continue
            if original_dir is not None:
                original_name = "{}_{}".format(key, path.name)
                original_path = original_dir / original_name
                try:
                    if not original_path.exists():
                        shutil.copy2(path, original_path)
                    exported = True
                except Exception as exc:
                    print("警告：原图导出失败 {}：{}".format(path, exc), file=sys.stderr)
        if len(photos) > max_photos:
            frames.append(make_overflow_badge(photo_size // 6, photo_size))
        if frames:
            image_px = max(image_px, photo_size)
            if float_images:
                for offset, frame in enumerate(frames):
                    add_float_image(ws, frame, photo_col - 1, excel_row - 1,
                                    offset * (photo_size + 2), IMAGE_INSET, photo_size)
            else:
                cell_images.append({"sheet": ws.title, "row": excel_row, "col": photo_col,
                                    "data": compose_strip(frames, photo_size)})
            if exported:
                ws.cell(excel_row, photo_col).hyperlink = rel_prefix

        # 资产二维码
        code = clean(row_data.get(CODE_COL)) or clean(result["scans"].get(key))
        if code and (qr_for_all or clean(row_data.get(STATUS_COL)) == "已采集"):
            try:
                data = make_qr(code, qr_size)
                image_px = max(image_px, qr_size)
                if float_images:
                    add_float_image(ws, data, qr_col - 1, excel_row - 1, 2, 2, qr_size)
                else:
                    cell_images.append({"sheet": ws.title, "row": excel_row, "col": qr_col,
                                        "data": data})
            except Exception as exc:
                print("警告：二维码生成失败 {}：{}".format(code, exc), file=sys.stderr)

        # 行高：有图片的行按图片高度；没有图片的行只按文字折行数，不再整表留大片空白。
        row_values = [cell.value for cell in ws[excel_row]]
        height = text_row_height(row_values, widths)
        if image_px:
            height = max(height, image_px * 0.75 + IMAGE_INSET * 1.5)
        ws.row_dimensions[excel_row].height = height

    style_body_rows(ws, headers, 2, len(result["keys"]) + 1, widths)
    # 状态与异常一眼可见：已采集绿色加粗，财政编号为空标浅红底。
    for excel_row in range(2, len(result["keys"]) + 2):
        if ws.cell(excel_row, status_index).value == "已采集":
            cell = ws.cell(excel_row, status_index)
            cell.font, cell.fill = DONE_FONT, DONE_FILL
        if ws.cell(excel_row, code_index).value in (None, ""):
            ws.cell(excel_row, code_index).fill = WARN_FILL
        ws.cell(excel_row, photo_col).alignment = CENTER_ALIGN
        ws.cell(excel_row, qr_col).alignment = CENTER_ALIGN

    ws.auto_filter.ref = "A1:{}{}".format(get_column_letter(len(headers)), len(result["keys"]) + 1)
    tidy_sheet(ws, "305496")

    report = wb.create_sheet("校验报告")
    write_table(report, ["类型", "来源", ROW_KEY, CODE_COL, ASSET_CODE_COL, "说明"], issues,
                widths={"类型": 18, "来源": 34, ROW_KEY: 12, CODE_COL: 24,
                        ASSET_CODE_COL: 30, "说明": 70}, tab_color="C00000")

    conflict_sheet = wb.create_sheet("冲突明细")
    write_table(conflict_sheet,
                [ROW_KEY, CODE_COL, ASSET_CODE_COL, "字段名", "采用值", "采用来源", "各包提交值"],
                result["conflicts"],
                widths={ROW_KEY: 12, CODE_COL: 24, ASSET_CODE_COL: 30, "字段名": 14,
                        "采用值": 22, "采用来源": 34, "各包提交值": 70}, tab_color="BF8F00")

    outside_sheet = wb.create_sheet("清单外资产")
    outside_headers = ["财政编号", PHOTO_COL, SCAN_COL, "拍摄时间", "设备标识", "人员代号", "备注"]
    write_table(outside_sheet, outside_headers, result["outside"],
                widths={CODE_COL: 24, PHOTO_COL: 28, SCAN_COL: 24, "备注": 40})

    change_sheet = wb.create_sheet("变更记录")
    change_headers = [CODE_COL, ASSET_CODE_COL, ROW_KEY, "字段名", "修改前", "修改后",
                      "修改时间", "人员代号", "备注"]
    write_table(change_sheet, change_headers, result["changes"],
                widths={CODE_COL: 24, ASSET_CODE_COL: 30, "备注": 40})

    write_overview(wb, result, issues, out_path)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)

    # openpyxl 只会写浮动图片，保存后再补成单元格内嵌图（筛选时随行隐藏）。
    apply_cell_images(out_path, cell_images)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

def prune_original_dir(original_dir: Path, keep_names: set[str]) -> int:
    """删掉原图目录里本次不再保留的旧批次照片，返回删除数量。

    只删本工具自己产出的图片文件，不碰目录外任何东西。
    """
    if not original_dir.is_dir():
        return 0
    removed = 0
    for file in original_dir.iterdir():
        if not file.is_file():
            continue
        if file.suffix.lower() not in (".jpg", ".jpeg", ".png", ".bmp", ".gif"):
            continue
        if file.name not in keep_names:
            try:
                file.unlink()
                removed += 1
            except OSError as exc:
                print("警告：旧原图删除失败 {}：{}".format(file, exc), file=sys.stderr)
    return removed


def run(package_paths: list[Path], out_path: Path, photo_size: int, max_photos: int,
        qr_for_all: bool, qr_size: int, export_originals: bool = True,
        keep_batches: int = 2, batch_gap_minutes: int = 30,
        float_images: bool = False) -> dict[str, Any]:
    for path in package_paths:
        if not path.exists():
            raise SystemExit("找不到导出包：{}".format(path))

    workdir = Path(tempfile.mkdtemp(prefix="merge_excel_"))
    try:
        packages: list[dict[str, Any]] = []
        for path in package_paths:
            folder = unpack(path, workdir)
            package = load_package(folder, path)
            if package is not None:
                packages.append(package)
        if not packages:
            raise SystemExit("没有可用的导出包（都缺少 {}）".format(UPDATED))

        issues = validate(packages)
        result = merge(packages, keep_batches=keep_batches,
                       batch_gap_minutes=batch_gap_minutes)
        result["sources"] = [package["source"].name for package in packages]
        original_dir = out_path.parent / "原图" if export_originals else None
        if original_dir is not None:
            # 先把本次要保留的原图文件名算出来，供清理与导出共用
            keep_names = {
                "{}_{}".format(key, path.name)
                for key, paths in result["photos"].items() for path in paths
            }
            result["removed_originals"] = prune_original_dir(original_dir, keep_names)
        write_excel(result, issues, out_path, photo_size, max_photos, qr_for_all, qr_size,
                    original_dir, float_images)
        result["issues"] = issues
        return result
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验并合并资产采集导出包，生成带照片和二维码的 Excel")
    parser.add_argument("--packages", nargs="+", required=True, help="导出包 ZIP 或目录，可多个")
    parser.add_argument("--out", required=True, help="输出 xlsx 路径")
    parser.add_argument("--photo-size", type=int, default=120, help="照片缩略图边长像素，默认 120")
    parser.add_argument("--max-photos", type=int, default=6, help="每行最多显示几张照片，默认 6")
    parser.add_argument("--qr-size", type=int, default=72, help="二维码图片边长像素，默认 72")
    parser.add_argument("--qr-only-collected", action="store_true",
                        help="只给已采集资产生成二维码；默认给所有有财政编号的资产生成")
    parser.add_argument("--no-originals", action="store_true",
                        help="不导出原图、不给缩略图加点击超链接（默认导出到 out 同目录的 原图/）")
    parser.add_argument("--keep-batches", type=int, default=2,
                        help="每个资产保留最近几次盘点的照片，默认 2；0 表示全部保留")
    parser.add_argument("--batch-gap", type=int, default=30,
                        help="相邻照片间隔超过多少分钟算新一次盘点，默认 30")
    parser.add_argument("--float-images", action="store_true",
                        help="用传统浮动图片代替单元格内嵌图：老版本 Office/WPS 兼容，"
                             "但筛选隐藏行时图片不会跟着隐藏")
    args = parser.parse_args(argv)

    if args.photo_size < 32 or args.photo_size > 200:
        parser.error("--photo-size 需在 32~200 之间")
    if args.qr_size < 32 or args.qr_size > 200:
        parser.error("--qr-size 需在 32~200 之间")
    if args.max_photos < 1 or args.max_photos > 20:
        parser.error("--max-photos 需在 1~20 之间")

    result = run(
        [Path(p) for p in args.packages],
        Path(args.out),
        args.photo_size,
        args.max_photos,
        not args.qr_only_collected,
        args.qr_size,
        not args.no_originals,
        args.keep_batches,
        args.batch_gap,
        args.float_images,
    )
    kinds: dict[str, int] = {}
    for issue in result["issues"]:
        kinds[issue["类型"]] = kinds.get(issue["类型"], 0) + 1
    summary = "、".join("{} {} 条".format(k, v) for k, v in sorted(kinds.items())) or "无"
    print("完成：{} 个资产，{} 张照片（每个资产保留最近 {} 次盘点），{} 条校验问题（{}），{} 条字段冲突".format(
        len(result["keys"]),
        sum(len(paths) for paths in result["photos"].values()),
        args.keep_batches if args.keep_batches > 0 else "全部",
        len(result["issues"]), summary, len(result["conflicts"]),
    ))
    if result.get("dropped_photos"):
        print("已按批次裁掉旧照片 {} 张，删除旧原图文件 {} 个".format(
            result["dropped_photos"], result.get("removed_originals", 0)))
    print("输出：{}".format(args.out))
    if not args.no_originals:
        print("原图：{}（点表格里的照片格即可打开该目录）".format(
            Path(args.out).parent / "原图"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
