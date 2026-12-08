#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按“财政编号”批量生成二维码标签。

用法：
    python tools/gen_qrcode_labels.py --source "信息资产（新）xlsx(1).xlsx" --out 输出目录
    python tools/gen_qrcode_labels.py --source 资产.csv --label-size 40x30
    python tools/gen_qrcode_labels.py --source 资产.csv --include-duplicates

产出：
    qr/<财政编号>.png        单张二维码（供预览或交给别人排版）
    标签_打印.pdf            一页一张标签，页面物理尺寸等于标签尺寸
    标签清单.csv             序号/导入行号/财政编号/二维码内容/图片/打印状态
    异常_空编号.csv          财政编号为空的行，不出标签
    异常_重复编号.csv        同一编号出现多行，默认不出标签，需人工确认
    生成报告.txt             数量核对

只依赖 qrcode 和 Pillow；PDF 由本文件内置的最简写入器生成，不依赖 reportlab。
"""

from __future__ import annotations

import argparse
import csv
import datetime as _dt
import math
import sys
import zlib
from pathlib import Path

try:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_Q
except ImportError:  # pragma: no cover
    sys.exit("缺少 qrcode 库：请先执行 python -m pip install qrcode pillow")

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    sys.exit("缺少 Pillow 库：请先执行 python -m pip install qrcode pillow")


MM_PER_INCH = 25.4
PT_PER_INCH = 72.0

CODE_COLUMN = "财政编号"
COLUMN_ROW = "导入行号"


# ---------------------------------------------------------------- 读取数据源


def read_rows(source: Path, sheet: str | None) -> tuple[list[str], list[list[str]]]:
    """读取 xlsx 或 csv，返回 (表头, 数据行)。xlsx 需要 openpyxl。"""
    suffix = source.suffix.lower()
    if suffix in (".csv", ".txt"):
        with source.open("r", encoding="utf-8-sig", newline="") as handle:
            rows = [row for row in csv.reader(handle)]
        rows = [row for row in rows if any(cell.strip() for cell in row)]
        if not rows:
            raise SystemExit(f"文件没有内容：{source}")
        return [cell.strip() for cell in rows[0]], rows[1:]

    if suffix in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError:  # pragma: no cover
            raise SystemExit("读取 xlsx 需要 openpyxl：python -m pip install openpyxl")
        book = openpyxl.load_workbook(source, data_only=True, read_only=True)
        work_sheet = book[sheet] if sheet else book.worksheets[0]
        rows = []
        for row in work_sheet.iter_rows(values_only=True):
            rows.append([normalize_cell(value) for value in row])
        book.close()
        rows = [row for row in rows if any(cell.strip() for cell in row)]
        if not rows:
            raise SystemExit(f"工作表没有内容：{source}")
        return [cell.strip() for cell in rows[0]], rows[1:]

    raise SystemExit(f"不支持的文件类型：{source.suffix}（只支持 .xlsx / .xlsm / .csv）")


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


def locate_column(header: list[str]) -> int:
    if CODE_COLUMN not in header:
        near = [name for name in header if "编号" in name or "编码" in name]
        hint = f"；表里相近的列有：{'、'.join(near)}" if near else ""
        raise SystemExit(f"找不到列「{CODE_COLUMN}」{hint}")
    return header.index(CODE_COLUMN)


# ---------------------------------------------------------------- 归类编号


def classify(rows: list[list[str]], column: int) -> dict[str, list[dict]]:
    """把数据行分成 有效 / 空编号 / 重复编号 三组，导入行号取 Excel 真实行号。"""
    records = []
    for offset, row in enumerate(rows):
        code = row[column].strip() if column < len(row) else ""
        records.append({"row": offset + 2, "code": code, "raw": row})

    counts: dict[str, int] = {}
    for record in records:
        if record["code"]:
            counts[record["code"]] = counts.get(record["code"], 0) + 1

    empty = [record for record in records if not record["code"]]
    duplicated = [record for record in records if record["code"] and counts[record["code"]] > 1]
    unique = [record for record in records if record["code"] and counts[record["code"]] == 1]
    return {"valid": unique, "empty": empty, "duplicated": duplicated, "counts": counts}


def check_code(code: str) -> str | None:
    """返回不可用的原因；可用则返回 None。"""
    if len(code) > 64:
        return f"长度 {len(code)} 超过 64"
    for char in code:
        if ord(char) < 32:
            return "包含控制字符"
    if any(char in code for char in '/\\:*?"<>|'):
        return "包含文件名非法字符"
    return None


# ---------------------------------------------------------------- 二维码矩阵


def build_matrix(code: str) -> list[list[int]]:
    """生成二维码模块矩阵，1 为深色；含 4 模块静区。"""
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_Q, box_size=1, border=4)
    qr.add_data(code)
    qr.make(fit=True)
    return [[1 if cell else 0 for cell in row] for row in qr.get_matrix()]


def scale_pixels(matrix: list[list[int]], target_mm: float, dpi: int,
                 max_mm: float | None = None) -> tuple[int, float]:
    """算出每模块像素数与实际边长（毫米）。

    取整用四舍五入，让二维码尽量占满可用区域；若四舍五入后超过上限，
    再退回下一档整数倍，保证不压到编号文字。
    """
    modules = len(matrix)
    target_dots = target_mm / MM_PER_INCH * dpi
    ceiling = max_mm / MM_PER_INCH * dpi if max_mm else target_dots
    per_module = max(1, int(round(target_dots / modules)))
    while per_module > 1 and modules * per_module > ceiling:
        per_module -= 1
    actual_mm = modules * per_module / dpi * MM_PER_INCH
    return per_module, actual_mm


def packed_rows(matrix: list[list[int]], per_module: int) -> tuple[int, int, bytes]:
    """把矩阵按模块放大并打包成 1 位灰度位图，返回 (宽, 高, 数据)。"""
    modules = len(matrix)
    side = modules * per_module
    stride = (side + 7) // 8
    buffer = bytearray(stride * side)
    for my, row in enumerate(matrix):
        for mx, dark in enumerate(row):
            # 1 位灰度里 1 是白色、0 是黑色；因此只为“浅色模块”置位。
            if dark:
                continue
            for dy in range(per_module):
                y = my * per_module + dy
                base = y * stride
                start = mx * per_module
                for dx in range(per_module):
                    x = start + dx
                    buffer[base + (x >> 3)] |= 0x80 >> (x & 7)
    return side, side, bytes(buffer)


def write_png(path: Path, side: int, data: bytes, dpi: int) -> None:
    image = Image.frombytes("1", (side, side), data)
    image.save(path, format="PNG", dpi=(dpi, dpi))


# ---------------------------------------------------------------- 最简 PDF


class Pdf:
    """够用的 PDF 写入器：1 位灰度图片 + 标准字体文字。"""

    def __init__(self) -> None:
        self.bodies: list[bytes] = []

    def add(self, body: bytes) -> int:
        self.bodies.append(body)
        return len(self.bodies)

    def build(self, catalog: int) -> bytes:
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for index, body in enumerate(self.bodies, start=1):
            offsets.append(len(out))
            out += f"{index} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
        xref_at = len(out)
        total = len(self.bodies) + 1
        out += f"xref\n0 {total}\n".encode("ascii")
        out += b"0000000000 65535 f \n"
        for offset in offsets[1:]:
            out += f"{offset:010d} 00000 n \n".encode("ascii")
        out += (
            f"trailer\n<< /Size {total} /Root {catalog} 0 R >>\nstartxref\n{xref_at}\n%%EOF\n"
        ).encode("ascii")
        return bytes(out)


def pdf_number(value: float) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".")


def pdf_string(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"({escaped})"


def emit_label_pdf(path: Path, labels: list[dict], label_mm: tuple[float, float],
                   dpi: int, margin_mm: float, text_mm: float) -> None:
    width_mm, height_mm = label_mm
    page_w = width_mm / MM_PER_INCH * PT_PER_INCH
    page_h = height_mm / MM_PER_INCH * PT_PER_INCH
    margin = margin_mm / MM_PER_INCH * PT_PER_INCH

    qr_limit = min(width_mm - 2 * margin_mm, height_mm - 2 * margin_mm - text_mm)
    if qr_limit <= 5:
        raise SystemExit(
            f"标签 {width_mm}x{height_mm}mm 太小，放不下二维码与编号；请加大标签尺寸"
        )

    pdf = Pdf()
    font_id = pdf.add(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold "
        b"/Encoding /WinAnsiEncoding >>"
    )
    page_ids: list[int] = []

    for label in labels:
        matrix = build_matrix(label["code"])
        per_module, qr_mm = scale_pixels(matrix, qr_limit, dpi,
                                         max_mm=height_mm - 2 * margin_mm)
        side_px, _, data = packed_rows(matrix, per_module)
        compressed = zlib.compress(data, 6)
        image_id = pdf.add(
            (
                f"<< /Type /XObject /Subtype /Image /Width {side_px} "
                f"/Height {side_px} /ColorSpace /DeviceGray /BitsPerComponent 1 "
                f"/Filter /FlateDecode /Length {len(compressed)} >>\nstream\n"
            ).encode("ascii")
            + compressed
            + b"\nendstream"
        )

        qr_pt = qr_mm / MM_PER_INCH * PT_PER_INCH
        qr_x = (page_w - qr_pt) / 2
        qr_top = page_h - margin
        qr_bottom = qr_top - qr_pt

        band = max(0.0, qr_bottom - margin)
        size = 1.0
        if label["code"] and band > 2:
            usable = page_w - 2 * margin
            size = min(band * 0.8, usable / (0.6 * len(label["code"])))
            size = max(3.5, round(size, 2))
        text_w = 0.6 * size * len(label["code"])
        text_x = max(margin, (page_w - text_w) / 2)
        text_y = max(0.5, margin + (band - 0.72 * size) / 2)

        content = (
            f"q {pdf_number(qr_pt)} 0 0 {pdf_number(qr_pt)} "
            f"{pdf_number(qr_x)} {pdf_number(qr_bottom)} cm /Im0 Do Q\n"
            f"BT /F1 {pdf_number(size)} Tf {pdf_number(text_x)} {pdf_number(text_y)} Td "
            f"{pdf_string(label['code'])} Tj ET\n"
        ).encode("ascii")
        content_id = pdf.add(
            f"<< /Length {len(content)} >>\nstream\n".encode("ascii") + content + b"\nendstream"
        )
        page_ids.append(
            pdf.add(
                (
                    f"<< /Type /Page /Parent {{PAGES}} 0 R "
                    f"/MediaBox [0 0 {pdf_number(page_w)} {pdf_number(page_h)}] "
                    f"/Resources << /XObject << /Im0 {image_id} 0 R >> "
                    f"/Font << /F1 {font_id} 0 R >> >> "
                    f"/Contents {content_id} 0 R >>"
                ).encode("ascii")
            )
        )

    if not page_ids:
        page_ids.append(
            pdf.add(
                (
                    f"<< /Type /Page /Parent {{PAGES}} 0 R "
                    f"/MediaBox [0 0 {pdf_number(page_w)} {pdf_number(page_h)}] "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents 0 0 R >>"
                ).encode("ascii")
            )
        )

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    pages_id = pdf.add(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii"))
    for index, pid in enumerate(page_ids):
        pdf.bodies[pid - 1] = pdf.bodies[pid - 1].replace(b"{PAGES}", str(pages_id).encode("ascii"))
    catalog_id = pdf.add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii"))

    path.write_bytes(pdf.build(catalog_id))


# ---------------------------------------------------------------- 输出清单


FONT_CANDIDATES = [
    Path("C:/Windows/Fonts/consola.ttf"),
    Path("C:/Windows/Fonts/cour.ttf"),
    Path("/System/Library/Fonts/Menlo.ttc"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
]


def load_mono_font(size: int):
    for candidate in FONT_CANDIDATES:
        if candidate.exists():
            try:
                from PIL import ImageFont
                return ImageFont.truetype(str(candidate), size)
            except Exception:
                continue
    from PIL import ImageFont
    return ImageFont.load_default()


def emit_preview(path: Path, labels: list[dict], label_mm: tuple[float, float],
                 dpi: int, margin_mm: float, text_mm: float) -> None:
    """按实际标签尺寸渲染若干张预览图，用于打印前确认版式。"""
    from PIL import ImageDraw

    width_px = int(round(label_mm[0] / MM_PER_INCH * dpi))
    height_px = int(round(label_mm[1] / MM_PER_INCH * dpi))
    margin_px = int(round(margin_mm / MM_PER_INCH * dpi))
    gap = 12

    sheet = Image.new("L", (width_px, (height_px + gap) * len(labels) - gap), 200)
    draw = ImageDraw.Draw(sheet)

    for index, label in enumerate(labels):
        top = index * (height_px + gap)
        draw.rectangle([0, top, width_px - 1, top + height_px - 1], fill=255, outline=150)

        matrix = build_matrix(label["code"])
        qr_limit = min(label_mm[0] - 2 * margin_mm, label_mm[1] - 2 * margin_mm - text_mm)
        per_module, _ = scale_pixels(matrix, qr_limit, dpi, max_mm=label_mm[1] - 2 * margin_mm)
        side_px, _, data = packed_rows(matrix, per_module)
        qr_image = Image.frombytes("1", (side_px, side_px), data).convert("L")
        qr_x = (width_px - side_px) // 2
        sheet.paste(qr_image, (qr_x, top + margin_px))

        remaining = height_px - margin_px * 2 - side_px
        font_px = max(6, int(remaining * 0.62))
        font = load_mono_font(font_px)
        text = label["code"]
        while font_px > 5 and draw.textlength(text, font=font) > width_px - 2 * margin_px:
            font_px -= 1
            font = load_mono_font(font_px)
        text_w = draw.textlength(text, font=font)
        text_y = top + margin_px + side_px + max(0, (remaining - font_px) // 2) - font_px * 0.15
        draw.text(((width_px - text_w) / 2, text_y), text, fill=0, font=font)

    sheet.save(path, format="PNG", dpi=(dpi, dpi))


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def parse_size(text: str) -> tuple[float, float]:
    try:
        width, height = text.lower().replace(" ", "").split("x")
        size = (float(width), float(height))
    except ValueError:
        raise SystemExit(f"标签尺寸格式应为 50x30（单位毫米），收到：{text}")
    if size[0] <= 0 or size[1] <= 0:
        raise SystemExit("标签尺寸必须大于 0")
    return size


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按财政编号批量生成二维码标签")
    parser.add_argument("--source", required=True, help="xlsx 或 csv 路径")
    parser.add_argument("--sheet", default=None, help="工作表名，缺省取第一个")
    parser.add_argument("--out", required=True, help="输出目录")
    parser.add_argument("--label-size", default="50x30", help="标签毫米尺寸，默认 50x30")
    parser.add_argument("--dpi", type=int, default=203, help="打印分辨率，默认 203")
    parser.add_argument("--margin", type=float, default=2.0, help="标签内边距毫米，默认 2")
    parser.add_argument("--text-height", type=float, default=5.0,
                        help="编号文字占用高度毫米，默认 5")
    parser.add_argument("--include-duplicates", action="store_true",
                        help="重复编号也出标签；默认只报告不出")
    parser.add_argument("--limit", type=int, default=0, help="只生成前 N 张，用于试打")
    parser.add_argument("--preview-count", type=int, default=6,
                        help="生成多少张版式预览图，默认 6，0 为不生成")
    parser.add_argument("--dry-run", action="store_true", help="只统计，不生成文件")
    args = parser.parse_args(argv)

    source = Path(args.source).expanduser()
    if not source.exists():
        raise SystemExit(f"找不到文件：{source}")
    out_dir = Path(args.out).expanduser()
    label_mm = parse_size(args.label_size)

    header, rows = read_rows(source, args.sheet)
    column = locate_column(header)
    groups = classify(rows, column)

    usable: list[dict] = []
    rejected: list[list[str]] = []
    for record in groups["valid"]:
        reason = check_code(record["code"])
        if reason:
            rejected.append([str(record["row"]), record["code"], reason])
        else:
            usable.append(record)
    if args.include_duplicates:
        for record in groups["duplicated"]:
            reason = check_code(record["code"])
            if reason:
                rejected.append([str(record["row"]), record["code"], reason])
            else:
                usable.append(record)

    usable.sort(key=lambda item: item["row"])
    if args.limit > 0:
        usable = usable[: args.limit]

    duplicate_groups = sum(1 for count in groups["counts"].values() if count > 1)
    print(f"数据行：{len(rows)}")
    print(f"有效唯一编号：{len(groups['valid'])}")
    print(f"空编号：{len(groups['empty'])}")
    print(f"重复编号：{duplicate_groups} 组，涉及 {len(groups['duplicated'])} 行")
    print(f"本次出标签：{len(usable)} 张")

    if args.dry_run:
        return 0

    qr_dir = out_dir / "qr"
    qr_dir.mkdir(parents=True, exist_ok=True)

    labels: list[dict] = []
    manifest_rows: list[list[str]] = []
    for index, record in enumerate(usable, start=1):
        matrix = build_matrix(record["code"])
        qr_limit = min(label_mm[0] - 2 * args.margin,
                       label_mm[1] - 2 * args.margin - args.text_height)
        per_module, qr_mm = scale_pixels(matrix, qr_limit, args.dpi,
                                         max_mm=label_mm[1] - 2 * args.margin)
        side_px, _, data = packed_rows(matrix, per_module)
        png_name = f"{index:05d}_{record['code']}.png"
        write_png(qr_dir / png_name, side_px, data, args.dpi)
        labels.append({"code": record["code"], "row": record["row"], "qr_mm": qr_mm, "png": png_name})
        manifest_rows.append([
            str(index), str(record["row"]), record["code"], record["code"], png_name, "未打印"
        ])

    emit_label_pdf(out_dir / "标签_打印.pdf", labels, label_mm, args.dpi, args.margin,
                   args.text_height)

    if args.preview_count > 0 and labels:
        emit_preview(out_dir / "标签_预览.png", labels[: args.preview_count], label_mm,
                     args.dpi, args.margin, args.text_height)

    write_csv(out_dir / "标签清单.csv",
              ["序号", COLUMN_ROW, CODE_COLUMN, "二维码内容", "图片文件名", "打印状态"],
              manifest_rows)
    write_csv(out_dir / "异常_空编号.csv",
              [COLUMN_ROW, CODE_COLUMN, "说明"],
              [[str(item["row"]), "", "财政编号为空，未生成标签"] for item in groups["empty"]])
    write_csv(out_dir / "异常_重复编号.csv",
              [COLUMN_ROW, CODE_COLUMN, "出现次数", "是否已出标签", "说明"],
              [[str(item["row"]), item["code"], str(groups["counts"][item["code"]]),
                "是" if args.include_duplicates else "否",
                "同一财政编号对应多行，需人工确认是否同一资产"]
               for item in groups["duplicated"]])
    write_csv(out_dir / "异常_编号不可用.csv", [COLUMN_ROW, CODE_COLUMN, "原因"], rejected)

    qr_sizes = sorted({round(item["qr_mm"], 2) for item in labels})
    report = [
        f"数据源：{source}",
        f"生成时间：{_dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"标签尺寸：{label_mm[0]}x{label_mm[1]} mm，{args.dpi} dpi",
        f"数据行：{len(rows)}",
        f"有效唯一编号：{len(groups['valid'])}",
        f"空编号：{len(groups['empty'])}",
        f"重复编号：{duplicate_groups} 组 / {len(groups['duplicated'])} 行 "
        f"({'已出标签' if args.include_duplicates else '未出标签，见异常_重复编号.csv'})",
        f"编号不可用：{len(rejected)} 行",
        f"本次出标签：{len(labels)} 张",
        f"二维码实际边长：{('、'.join(str(x) for x in qr_sizes) or '无')} mm",
        "",
        "核对方式：标签清单.csv 的序号应与 标签_打印.pdf 的页序一致。",
        "重复编号默认不出标签；确认后可加 --include-duplicates 重跑。",
    ]
    (out_dir / "生成报告.txt").write_text("\n".join(report) + "\n", encoding="utf-8")

    print(f"输出目录：{out_dir}")
    print(f"PDF 页数：{len(labels)}，二维码边长：{qr_sizes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
