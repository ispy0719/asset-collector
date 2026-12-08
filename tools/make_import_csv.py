"""把源资产表（xlsx / csv）转成 App 可直接导入的 23 列 UTF-8 CSV。

同时产出两份给人工处理的清单：
- 待补编号.csv：财政编号为空，无法生成标签、也无法扫码匹配的资产
- 重复编号.csv：同一财政编号出现在多行，扫码后需要人工选择

用法：
    python tools/make_import_csv.py --source "信息资产（新）xlsx(1).xlsx" --out out/import

只依赖标准库 + openpyxl（仅读 xlsx 时需要）。
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import hashlib
import sys
from pathlib import Path

# 与 asset-collector/core/importer.uts 的 REQUIRED_COLUMNS 必须逐字一致。
REQUIRED_COLUMNS = [
    "归属",
    "资产分类代码",
    "资产编号",
    "卡片编号",
    "财政编号",
    "二维码",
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

CODE_COLUMN = "财政编号"
IMPORT_NAME = "资产清单_导入.csv"
EMPTY_NAME = "待补编号.csv"
DUP_NAME = "重复编号.csv"
REPORT_NAME = "导入报告.txt"

EMPTY_HEADER = ["导入行号", "资产编号", "卡片编号", "资产名称", "使用部门", "存放地点", "原值（单价）"]
DUP_HEADER = ["财政编号", "出现次数", "导入行号", "资产编号", "资产名称", "使用部门", "存放地点"]


def normalize_cell(value: object) -> str:
    """把单元格转成干净文本，避免长数字被写成 3.10101e+23。"""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return repr(value)
    if isinstance(value, _dt.datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, _dt.date):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()


def read_source(source: Path, sheet: str | None) -> tuple[list[str], list[list[str]], str]:
    """读取 xlsx 或 csv，返回 (表头, 数据行, 数据源描述)。"""
    suffix = source.suffix.lower()
    if suffix in (".csv", ".txt"):
        with source.open("r", encoding="utf-8-sig", newline="") as handle:
            raw = [row for row in csv.reader(handle)]
        raw = [row for row in raw if any(cell.strip() for cell in row)]
        if not raw:
            raise SystemExit(f"文件没有内容：{source}")
        return [c.strip() for c in raw[0]], raw[1:], "CSV"

    if suffix in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError:  # pragma: no cover
            raise SystemExit("读取 xlsx 需要 openpyxl：python -m pip install openpyxl")
        book = openpyxl.load_workbook(source, data_only=True, read_only=True)
        work_sheet = book[sheet] if sheet else book.worksheets[0]
        rows: list[list[str]] = []
        for row in work_sheet.iter_rows(values_only=True):
            rows.append([normalize_cell(v) for v in row])
        sheet_title = work_sheet.title
        book.close()
        rows = [row for row in rows if any(cell.strip() for cell in row)]
        if not rows:
            raise SystemExit(f"工作表没有内容：{source}")
        return [c.strip() for c in rows[0]], rows[1:], f"xlsx 工作表「{sheet_title}」"

    raise SystemExit(f"不支持的文件类型：{source.suffix}（只支持 .xlsx / .xlsm / .csv）")


def map_columns(headers: list[str]) -> tuple[list[int], list[str], list[str]]:
    """按列名定位，返回 (索引表, 缺失列, 源表多余列)。"""
    index: list[int] = []
    missing: list[str] = []
    for name in REQUIRED_COLUMNS:
        pos = headers.index(name) if name in headers else -1
        index.append(pos)
        if pos < 0:
            missing.append(name)
    extra = [h for h in headers if h and h not in REQUIRED_COLUMNS]
    return index, missing, extra


def build_rows(index: list[int], rows: list[list[str]]) -> list[list[str]]:
    """按 REQUIRED_COLUMNS 的顺序取列，缺的单元格补空串。"""
    out: list[list[str]] = []
    for row in rows:
        cells: list[str] = []
        for pos in index:
            if pos < 0 or pos >= len(row):
                cells.append("")
            else:
                cells.append(row[pos])
        out.append(cells)
    return out


def classify(rows: list[list[str]]) -> dict:
    """统计空编号与重复编号，行号按 Excel 习惯从 2 开始。"""
    code_pos = REQUIRED_COLUMNS.index(CODE_COLUMN)
    asset_pos = REQUIRED_COLUMNS.index("资产编号")
    name_pos = REQUIRED_COLUMNS.index("资产名称")
    dept_pos = REQUIRED_COLUMNS.index("使用部门")
    place_pos = REQUIRED_COLUMNS.index("存放地点")
    card_pos = REQUIRED_COLUMNS.index("卡片编号")
    price_pos = REQUIRED_COLUMNS.index("原值（单价）")

    empty: list[list[str]] = []
    groups: dict[str, list[int]] = {}
    for i, row in enumerate(rows):
        import_row = i + 2
        code = row[code_pos].strip()
        if not code:
            empty.append([str(import_row), row[asset_pos], row[card_pos],
                          row[name_pos], row[dept_pos], row[place_pos], row[price_pos]])
            continue
        groups.setdefault(code, []).append(import_row)

    duplicates = {code: positions for code, positions in groups.items() if len(positions) > 1}
    valid_rows = len(rows) - len(empty)
    distinct = len(groups)

    dup_table: list[list[str]] = []
    for code, positions in duplicates.items():
        first = positions[0] - 2
        dup_table.append([code, str(len(positions)), "、".join(str(p) for p in positions),
                          rows[first][asset_pos], rows[first][name_pos],
                          rows[first][dept_pos], rows[first][place_pos]])

    return {
        "total": len(rows),
        "valid_rows": valid_rows,
        "empty": empty,
        "distinct": distinct,
        "duplicates": duplicates,
        "dup_table": dup_table,
    }


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    """UTF-8 带 BOM + RFC 4180 引号规则，App 与 Excel 都能正确读。"""
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(header)
        writer.writerows(rows)


def verify_written(path: Path, expected_rows: int) -> list[str]:
    """回读产出文件，逐条核对，返回问题列表（空 = 通过）。"""
    problems: list[str] = []
    raw = path.read_bytes()
    if not raw.startswith(b"\xef\xbb\xbf"):
        problems.append("文件缺少 UTF-8 BOM")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        table = list(csv.reader(handle))
    if not table:
        return problems + ["文件为空"]
    if table[0] != REQUIRED_COLUMNS:
        problems.append(f"表头不符：{table[0]}")
    if len(table) - 1 != expected_rows:
        problems.append(f"数据行数 {len(table) - 1} ≠ 预期 {expected_rows}")
    for i, row in enumerate(table[1:], start=2):
        if len(row) != len(REQUIRED_COLUMNS):
            problems.append(f"第 {i} 行有 {len(row)} 列")
            break
    return problems


def run(source: Path, out_dir: Path, sheet: str | None) -> int:
    headers, rows, source_desc = read_source(source, sheet)
    index, missing, extra = map_columns(headers)
    if missing:
        print("源表缺少必需列：" + "、".join(missing), file=sys.stderr)
        print(f"源表实际表头（{len(headers)} 列）：" + "、".join(headers), file=sys.stderr)
        return 2

    aligned = build_rows(index, rows)
    stats = classify(aligned)

    out_dir.mkdir(parents=True, exist_ok=True)
    import_path = out_dir / IMPORT_NAME
    write_csv(import_path, REQUIRED_COLUMNS, aligned)
    write_csv(out_dir / EMPTY_NAME, EMPTY_HEADER, stats["empty"])
    if stats["dup_table"]:
        write_csv(out_dir / DUP_NAME, DUP_HEADER, stats["dup_table"])

    problems = verify_written(import_path, stats["total"])
    digest = hashlib.sha256(import_path.read_bytes()).hexdigest()[:16]

    report = [
        "资产表导入文件生成报告",
        "=" * 34,
        f"源文件：{source}",
        f"数据源：{source_desc}",
        f"输出目录：{out_dir.resolve()}",
        "",
        f"数据行数：{stats['total']}",
        f"有效财政编号行：{stats['valid_rows']}",
        f"去重后编号数：{stats['distinct']}（可生成标签 / 可扫码匹配）",
        f"财政编号为空：{len(stats['empty'])} 行 → {EMPTY_NAME}",
        f"重复编号：{len(stats['duplicates'])} 组 {sum(len(v) for v in stats['duplicates'].values())} 行"
        f" → {DUP_NAME if stats['dup_table'] else '（无）'}",
        "",
        f"列数：{len(REQUIRED_COLUMNS)}",
        f"源表多余列：{'、'.join(extra) if extra else '无'}",
        f"产出文件：{IMPORT_NAME}（UTF-8 BOM，RFC 4180）",
        f"文件大小：{import_path.stat().st_size} 字节",
        f"SHA256 前 16 位：{digest}",
        "",
        "回读校验：" + ("通过" if not problems else "未通过"),
    ]
    for item in problems:
        report.append("  - " + item)
    report += [
        "",
        "下一步：",
        "1. 把 资产清单_导入.csv 传到手机，在 App 首页「导入资产表」选择该文件。",
        f"2. {EMPTY_NAME} 交给使用部门补财政编号，补齐后重跑本脚本。",
        f"3. {DUP_NAME} 人工确认是重复登记还是编号写错，确认后再决定是否出重号标签。",
        "4. 电脑端合并时 --baseline 也指向这份 资产清单_导入.csv，保证行号对齐。",
    ]
    (out_dir / REPORT_NAME).write_text("\n".join(report) + "\n", encoding="utf-8")

    print("\n".join(report))
    return 0 if not problems else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 App 可直接导入的 23 列资产 CSV")
    parser.add_argument("--source", required=True, help="源 xlsx / csv 路径")
    parser.add_argument("--out", default="out/import", help="输出目录，默认 out/import")
    parser.add_argument("--sheet", default=None, help="xlsx 工作表名，默认第一个")
    args = parser.parse_args(argv)

    source = Path(args.source)
    if not source.exists():
        print(f"找不到源文件：{source}", file=sys.stderr)
        return 2
    return run(source, Path(args.out), args.sheet)


if __name__ == "__main__":
    raise SystemExit(main())
