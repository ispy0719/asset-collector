#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把多台手机的离线采集包合并成一份最终资产清单。

用法：
    python tools/merge_offline.py --baseline 基准清单.csv --packages 包1 包2 ... --out 合并输出

输入：
    --baseline  基准 CSV。可以是最初的 Excel 另存 CSV（无「导入行号」，按 2 起算），
                也可以是 App 导出的「资产清单_更新.csv」（自带「导入行号」）。
    --packages  若干采集包目录或 ZIP。ZIP 会自动解压到输出目录下的 _tmp 里。

输出（--out 目录）：
    资产清单_最终.csv  冲突清单.csv  漏采清单.csv  清单外资产_汇总.csv  照片库/  合并报告.txt

设计要点：
    - 只合并 9 个可编辑字段，只读字段永远以基准清单为准；
    - 不同人改了不同字段直接合并；同一字段最终值不一致写入冲突清单，不自动覆盖；
    - 同一人员代号多次导出，以最新包为准；不同人员代号累加；
    - 采集完成以「至少一张照片」为准，没照片的行进入漏采清单。
    - 基准清单列顺序按真实表头读取，兼容 22 列无「二维码」的原始台账。
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

UPDATED = "资产清单_更新.csv"
CHANGES = "变更记录.csv"
RELATIONS = "对应关系.csv"
ANOMALIES = "异常清单.csv"
OUTSIDE = "清单外资产.csv"
PHOTO_DIR = "photos"

ROW_KEY = "导入行号"
COLLECTOR = "人员代号"

# 与 App 内 fields.uts 保持一致，只允许这 9 个字段被现场修改。
EDITABLE_FIELDS = [
    "资产名称",
    "资产分类",
    "使用状况",
    "使用部门",
    "管理部门",
    "存放地点",
    "规格型号",
    "备注",
    "待报",
]

# 基准清单的列顺序不再写死：用户原始台账是 22 列、没有「二维码」列，
# 旧版模板才是 23 列。合并时一律以 --baseline 的真实表头为准，
# 只有基准 CSV 完全没有表头时才退回这份标准列顺序。
LEGACY_SOURCE_FIELDS = [
    "归属",
    "资产分类代码",
    "资产编号",
    "卡片编号",
    "财政编号",
    "资产名称",
    "资产分类",
    "价值类型",
    "原值（单价）",
    "估值（单价）",
    "入账日期",
    "发票日期",
    "使用状况",
    "使用年限（月）",
    "使用部门",
    "管理部门",
    "存放地点",
    "数量",
    "计量单位",
    "规格型号",
    "备注",
    "待报",
]


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    """按 UTF-8 BOM 读取 CSV，返回表头与按行字典。"""
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = [dict(row) for row in reader]
        headers = list(reader.fieldnames or [])
    return headers, rows


def write_csv(path: Path, headers: list[str], rows: list[dict]) -> None:
    """统一 utf-8-sig，Excel 打开中文不乱码。"""
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in headers})


def load_baseline(path: Path) -> tuple[list[str], list[dict]]:
    """基准清单统一补出「导入行号」，列顺序完全沿用基准 CSV 的真实表头。

    用户原始台账可能是 22 列（无「二维码」），也可能是旧版 23 列，
    甚至带自定义列。这里不再按固定字段表裁剪，避免凭空补列或丢列。
    """
    headers, rows = read_csv(path)
    source = [h for h in headers if h and h != ROW_KEY]
    if not source:
        source = list(LEGACY_SOURCE_FIELDS)
    normalized = []
    for index, row in enumerate(rows):
        item = {field: row.get(field, "") for field in source}
        raw = (row.get(ROW_KEY) or "").strip()
        item[ROW_KEY] = raw if raw.isdigit() else str(index + 2)
        for extra in (COLLECTOR, "照片文件名", "采集状态", "采集时间", "采集备注"):
            if extra in headers and extra not in item:
                item[extra] = row.get(extra, "")
        normalized.append(item)
    return [ROW_KEY] + source, normalized


def unpack(path: Path, workdir: Path) -> Path:
    """ZIP 先解压到临时目录；目录原样返回。"""
    if path.is_dir():
        return path
    if path.suffix.lower() == ".zip":
        target = workdir / path.stem
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        with zipfile.ZipFile(path) as archive:
            archive.extractall(target)
        return target
    raise SystemExit("采集包既不是目录也不是 ZIP：{}".format(path))


def find_updated(base: Path) -> Path | None:
    """兼容 ZIP 里多包一层目录的情况。"""
    direct = base / UPDATED
    if direct.exists():
        return direct
    for candidate in base.rglob(UPDATED):
        return candidate
    return None


def detect_collector(rows: list[dict], folder: Path) -> str:
    for row in rows:
        value = (row.get(COLLECTOR) or "").strip()
        if value:
            return value
    name = folder.name
    if name.startswith("export_"):
        return name.split("_")[1]
    return name


def load_package(folder: Path, source: Path) -> dict | None:
    updated = find_updated(folder)
    if updated is None:
        return None
    _, rows = read_csv(updated)
    collector = detect_collector(rows, folder)
    outside_rows: list[dict] = []
    outside_path = updated.parent / OUTSIDE
    if outside_path.exists():
        _, outside_rows = read_csv(outside_path)

    photo_root = updated.parent / PHOTO_DIR
    photos = []
    if photo_root.is_dir():
        photos = sorted(p for p in photo_root.iterdir() if p.is_file())

    return {
        "collector": collector,
        "rows": {str(row.get(ROW_KEY, "")).strip(): row for row in rows},
        "outside": outside_rows,
        "photos": photos,
        # 用「资产清单_更新.csv」的时间判断新旧，比目录时间可靠。
        "mtime": updated.stat().st_mtime,
        "path": source,
    }


def latest_per_collector(packages: list[dict]) -> list[dict]:
    """同一人员代号多次导出只保留最新一次，但同一次导出的分片包必须全部保留。

    只按人员代号去重是错误的：App 端超过 DEFAULT_MAX_RECORDS（500 行）会把一次
    导出拆成「导出_张伟_p01.zip / _p02 / _p03…」，每个分片的「人员代号」都相同，
    按人员代号去重会让除最新那个分片之外的数据全部静默丢失——1616 行台账单人
    采集必然触发。

    区分「两次导出」和「一次导出的两个分片」看导入行号集合：
      - 两次导出都是全量快照，行号集合必然相交 → 旧的整个丢掉；
      - 同一次导出的分片行号互补，互不相交 → 全部保留。
    从新到旧处理，只要和已保留的某一批有交集，就说明它属于更旧的那次导出。
    """
    by_collector: dict[str, list[dict]] = {}
    for package in packages:
        by_collector.setdefault(package["collector"], []).append(package)

    kept: list[dict] = []
    for group in by_collector.values():
        group.sort(key=lambda item: item["mtime"], reverse=True)
        batches: list[set[str]] = []
        for package in group:
            rows = set(package["rows"].keys())
            if any(rows & seen for seen in batches):
                continue
            batches.append(rows)
            kept.append(package)
    return kept


def merge(baseline: list[dict], packages: list[dict]) -> dict:
    final_rows: list[dict] = []
    conflicts: list[dict] = []
    missing: list[dict] = []
    mismatches: list[dict] = []

    collectors = sorted({package["collector"] for package in packages})

    for base_row in baseline:
        key = str(base_row[ROW_KEY])
        merged = dict(base_row)

        per_field: dict[str, list[tuple[str, str]]] = {}
        photo_names: list[str] = []
        collected_flags: list[str] = []
        collected_times: list[str] = []
        remarks: list[str] = []
        row_collectors: list[str] = []

        for package in packages:
            row = package["rows"].get(key)
            if row is None:
                continue
            collector = package["collector"]
            # 行号错位守卫：采集包里的「财政编号」必须和基准清单同一行号的编号一致。
            # 两头对不上说明基准 CSV 的表头行基准和 App 里的不一致（例如用户原始
            # xlsx 带一行大标题，App 的 locateHeaderRow 会跳过它并从 headerRow+1 编号，
            # 而这里对纯 CSV 只能假定第 1 行是表头），继续合并会把采集结果挂到
            # 相邻资产上且毫无提示，比直接报错严重得多。
            base_code = str(base_row.get("财政编号") or "").strip()
            package_code = str(row.get("财政编号") or "").strip()
            if base_code and package_code and base_code != package_code:
                mismatches.append(
                    {
                        ROW_KEY: key,
                        "人员代号": collector,
                        "基准财政编号": base_code,
                        "采集包财政编号": package_code,
                    }
                )
                continue
            for field in EDITABLE_FIELDS:
                value = row.get(field, base_row.get(field, ""))
                # 手机端历史版本可能把缺失值写成空串或字面 "null"，这类值不能
                # 当成「现场把字段改成了空」，否则会把基准清单里的真实值覆盖掉。
                if value is None or value == "" or value == "null":
                    continue
                if value != base_row.get(field, ""):
                    per_field.setdefault(field, []).append((collector, value))

            names = [n for n in (row.get("照片文件名") or "").split(";") if n.strip()]
            for name in names:
                if name not in photo_names:
                    photo_names.append(name)
            if names:
                collected_flags.append("已采集")
                row_collectors.append(collector)
            status = (row.get("采集状态") or "").strip()
            if status == "已采集":
                collected_flags.append(status)
            time_value = (row.get("采集时间") or "").strip()
            if time_value:
                collected_times.append(time_value)
            remark = (row.get("采集备注") or "").strip()
            if remark and remark not in remarks:
                remarks.append(remark)

        for field, submitted in per_field.items():
            distinct = {value for _, value in submitted}
            if len(distinct) == 1:
                merged[field] = next(iter(distinct))
            else:
                # 一行冲突只写一条，把各人提交值并在一起，方便人工裁决。
                summary = ";".join("{}={}".format(collector, value) for collector, value in submitted)
                conflicts.append(
                    {
                        ROW_KEY: key,
                        "财政编号": base_row.get("财政编号", ""),
                        "资产编号": base_row.get("资产编号", ""),
                        "字段名": field,
                        "基准值": base_row.get(field, ""),
                        "提交值": summary,
                    }
                )

        merged["照片文件名"] = ";".join(photo_names)
        merged["采集状态"] = "已采集" if "已采集" in collected_flags else "未采集"
        merged["采集时间"] = min(collected_times) if collected_times else ""
        merged["采集备注"] = " | ".join(remarks)
        merged[COLLECTOR] = ",".join(sorted(set(row_collectors)))

        if merged["采集状态"] != "已采集":
            missing.append(
                {
                    ROW_KEY: key,
                    "财政编号": merged.get("财政编号", ""),
                    "资产编号": merged.get("资产编号", ""),
                    "资产名称": merged.get("资产名称", ""),
                    "使用部门": merged.get("使用部门", ""),
                    "存放地点": merged.get("存放地点", ""),
                }
            )

        final_rows.append(merged)

    outside_summary = []
    for package in packages:
        for row in package["outside"]:
            outside_summary.append(
                {
                    "财政编号": row.get("财政编号", ""),
                    "照片文件名": row.get("照片文件名", ""),
                    "扫码结果": row.get("扫码结果", ""),
                    "拍摄时间": row.get("拍摄时间", ""),
                    "设备标识": row.get("设备标识", ""),
                    COLLECTOR: row.get(COLLECTOR, package["collector"]),
                    "备注": row.get("备注", ""),
                }
            )

    return {
        "rows": final_rows,
        "conflicts": conflicts,
        "missing": missing,
        "outside": outside_summary,
        "mismatches": mismatches,
        "collectors": collectors,
        "packages": packages,
    }


def copy_photos(packages: list[dict], target: Path) -> int:
    copied = 0
    for package in packages:
        collector_dir = target / package["collector"]
        collector_dir.mkdir(parents=True, exist_ok=True)
        for photo in package["photos"]:
            destination = collector_dir / photo.name
            if destination.exists():
                if destination.stat().st_size == photo.stat().st_size:
                    continue
                stem = photo.stem
                suffix = photo.suffix
                counter = 2
                while destination.exists():
                    destination = collector_dir / "{}_{}{}".format(stem, counter, suffix)
                    counter += 1
            shutil.copy2(photo, destination)
            copied += 1
    return copied


def write_report(path: Path, result: dict, photo_count: int, baseline_count: int) -> None:
    lines = [
        "离线采集合并报告",
        "生成时间：{}".format(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        "",
        "基准清单行数：{}".format(baseline_count),
        "参与合并的人员代号：{}".format("、".join(result["collectors"]) or "无"),
        "采集包数量：{}".format(len(result["packages"])),
        "合并输出行数：{}".format(len(result["rows"])),
        "冲突记录数：{}".format(len(result["conflicts"])),
        "漏采行数：{}".format(len(result["missing"])),
        "清单外资产条数：{}".format(len(result["outside"])),
        "行号错位条数：{}".format(len(result["mismatches"])),
        "复制照片数：{}".format(photo_count),
        "",
        "说明：",
        "1. 只读字段始终以基准清单为准，现场只能修改 9 个常用字段。",
        "2. 同一字段多人提交不同值时不自动覆盖，请按「冲突清单.csv」人工裁决。",
        "3. 同一人员代号多次导出，本脚本只取最新一次；同一次导出被拆成的多个分片包"
        "（_p01/_p02…）会全部参与合并；不同人员代号累加合并。",
        "4. 「漏采清单.csv」是没有任何照片的资产，需要补采。",
        "5. 「行号错位清单.csv」不为空说明基准清单的行号基准和采集包对不上"
        "（常见于原始 xlsx 带标题行、却被转成了 CSV 当基准）。"
        "这些行没有合并，请改用 App 导出的「资产清单_更新.csv」作基准后重跑。",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(baseline_path: Path, package_paths: list[Path], out_dir: Path) -> dict:
    if not baseline_path.exists():
        raise SystemExit("找不到基准清单：{}".format(baseline_path))
    out_dir.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="merge_", dir=str(out_dir)))

    try:
        baseline_headers, baseline_rows = load_baseline(baseline_path)
        packages: list[dict] = []
        for path in package_paths:
            folder = unpack(path, workdir)
            package = load_package(folder, path)
            if package is None:
                print("跳过（没有 {}）：{}".format(UPDATED, path), file=sys.stderr)
                continue
            packages.append(package)

        packages = latest_per_collector(packages)
        result = merge(baseline_rows, packages)

        # 输出列顺序 = 基准清单真实表头 + 采集附加列；已在基准里的不重复追加。
        final_headers = list(baseline_headers)
        for extra in ("照片文件名", "采集状态", "采集时间", "采集备注", COLLECTOR):
            if extra not in final_headers:
                final_headers.append(extra)
        write_csv(out_dir / "资产清单_最终.csv", final_headers, result["rows"])
        write_csv(
            out_dir / "冲突清单.csv",
            [ROW_KEY, "财政编号", "资产编号", "字段名", "基准值", "提交值"],
            result["conflicts"],
        )
        write_csv(
            out_dir / "漏采清单.csv",
            [ROW_KEY, "财政编号", "资产编号", "资产名称", "使用部门", "存放地点"],
            result["missing"],
        )
        write_csv(
            out_dir / "清单外资产_汇总.csv",
            ["财政编号", "照片文件名", "扫码结果", "拍摄时间", "设备标识", COLLECTOR, "备注"],
            result["outside"],
        )
        # 只有真的错位才写这个文件，避免每次多出一个空表让人以为是问题。
        if result["mismatches"]:
            write_csv(
                out_dir / "行号错位清单.csv",
                [ROW_KEY, "人员代号", "基准财政编号", "采集包财政编号"],
                result["mismatches"],
            )
            print(
                "警告：{} 行行号错位，基准清单与采集包的行号基准不一致，"
                "这些行未合并。详见「行号错位清单.csv」。".format(len(result["mismatches"])),
                file=sys.stderr,
            )
        photo_count = copy_photos(packages, out_dir / "照片库")
        write_report(out_dir / "合并报告.txt", result, photo_count, len(baseline_rows))
        return result
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="合并多人离线采集包")
    parser.add_argument("--baseline", required=True, help="基准资产清单 CSV")
    parser.add_argument("--packages", nargs="+", required=True, help="采集包目录或 ZIP，可多个")
    parser.add_argument("--out", required=True, help="输出目录")
    args = parser.parse_args(argv)

    result = run(Path(args.baseline), [Path(p) for p in args.packages], Path(args.out))
    print("合并完成：{} 行，冲突 {} 条，漏采 {} 条，清单外 {} 条，行号错位 {} 条".format(
        len(result["rows"]), len(result["conflicts"]), len(result["missing"]),
        len(result["outside"]), len(result["mismatches"])
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
