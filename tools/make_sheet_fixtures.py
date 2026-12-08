#!/usr/bin/env python
"""生成表格解析用的样本文件（xlsx / xls / zip）。

这些样本是 tests/fixtures/sheets 下唯一来源，随时可重新生成：

    .venv/Scripts/python.exe tools/make_sheet_fixtures.py

样本刻意覆盖：中文、共享字符串、内联字符串、数字、负数、小数、日期、
布尔、空单元格、含逗号与引号的文本、含换行的文本，以及 23 列旧模板 / 22 列无二维码原始台账各一张。
"""
from __future__ import annotations

import datetime as dt
import io
import os
import zipfile

import xlwt
from openpyxl import Workbook

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "tests", "fixtures", "sheets")

MIXED_HEADERS = ["名称", "数量", "金额", "日期", "在用", "备注"]
MIXED_ROWS = [
    ["办公桌", 3, 1200.5, dt.date(2024, 3, 15), True, '含逗号,和"引号"'],
    ["椅子", 0, 0, dt.date(2023, 12, 31), False, ""],
    ["长文本", 1234567890123, -99.25, dt.date(1999, 1, 1), True, "第一行\n第二行"],
]

LEDGER_HEADERS = [
    "归属", "资产分类代码", "资产编号", "卡片编号", "财政编号", "二维码",
    "资产名称", "资产分类", "价值类型", "原值（单价）", "估值（单价）",
    "入账日期", "发票日期", "使用状况", "使用年限（月）", "使用部门",
    "管理部门", "存放地点", "数量", "计量单位", "规格型号", "备注", "待报",
]
# 第 2 行故意留空财政编号，第 3 行与第 1 行编号重复，用来验证异常识别。
LEDGER_ROWS = [
    ["财政局", "311", "0001", "C001", "3101010001", "", "办公桌", "家具", "账面",
     1200.5, 1100, dt.date(2020, 6, 1), dt.date(2020, 5, 20), "在用", 60, "办公室", "后勤科",
     "三楼 301", 3, "张", "1.4m", "", ""],
    ["财政局", "311", "0002", "C002", "", "", "办公椅", "家具", "账面",
     380, 350, dt.date(2021, 1, 4), dt.date(2021, 1, 2), "在用", 60, "办公室", "后勤科",
     "三楼 301", 8, "把", "网布", "", ""],
    ["财政局", "311", "0001", "C003", "3101010001", "", "复印机", "设备", "账面",
     9800, 9000, dt.date(2019, 9, 9), dt.date(2019, 9, 1), "闲置", 96, "办公室", "后勤科",
     "一楼库房", 1, "台", "A3 黑白", "待报废", "是"],
]


def write_xlsx(path: str, headers: list[str], rows: list[list[object]]) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "资产"
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    for index, width in enumerate([16] * len(headers), start=1):
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = width
    book.save(path)


def write_xls(path: str, headers: list[str], rows: list[list[object]]) -> None:
    book = xlwt.Workbook(encoding="utf-8")
    sheet = book.add_sheet("资产")
    date_style = xlwt.easyxf(num_format_str="YYYY-MM-DD")
    for col, title in enumerate(headers):
        sheet.write(0, col, title)
    for r, row in enumerate(rows, start=1):
        for c, value in enumerate(row):
            if isinstance(value, dt.date):
                sheet.write(r, c, dt.datetime(value.year, value.month, value.day), date_style)
            elif isinstance(value, bool):
                sheet.write(r, c, value)
            else:
                sheet.write(r, c, value)
    book.save(path)


def write_manual_xlsx(path: str) -> None:
    """手工拼一个最小 xlsx，专门覆盖内联字符串 / 公式字符串 / 布尔 / 错误值。"""
    sheet_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="inlineStr"><is><t>名称</t></is></c>
      <c r="B1" t="inlineStr"><is><t>类型</t></is></c>
      <c r="C1" t="inlineStr"><is><t>值</t></is></c>
    </row>
    <row r="2">
      <c r="A2" t="inlineStr"><is><t>内联字符串</t></is></c>
      <c r="B2" t="str"><v>公式结果</v></c>
      <c r="C2"><v>42</v></c>
    </row>
    <row r="3">
      <c r="A3"><v>跳过 B3</v></c>
      <c r="C3" t="b"><v>1</v></c>
    </row>
    <row r="4">
      <c r="A4" t="inlineStr"><is><t>错误值</t></is></c>
      <c r="B4" t="e"><v>#N/A</v></c>
      <c r="C4"><v>0.5</v></c>
    </row>
  </sheetData>
</worksheet>
"""
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>
"""
    root_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>
"""
    workbook = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="手工表" sheetId="1" r:id="rId1"/></sheets>
</workbook>
"""
    workbook_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
</Relationships>
"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def write_shared_xlsx(path: str) -> None:
    """共享字符串（t="s"）的样本：openpyxl 一律写内联字符串，所以这条路径要手写。"""
    shared_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="5" uniqueCount="5">
  <si><t>名称</t></si>
  <si><t>备注</t></si>
  <si><t>数量</t></si>
  <si><t>办公桌</t></si>
  <si><t xml:space="preserve">带 &amp; 和 &lt; 符号，还有前导空格 </t></si>
</sst>
"""
    sheet_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="s"><v>0</v></c>
      <c r="B1" t="s"><v>1</v></c>
      <c r="C1" t="s"><v>2</v></c>
    </row>
    <row r="2">
      <c r="A2" t="s"><v>3</v></c>
      <c r="B2" t="s"><v>4</v></c>
      <c r="C2"><v>7</v></c>
    </row>
  </sheetData>
</worksheet>
"""
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>
</Types>
"""
    root_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>
"""
    workbook = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="共享表" sheetId="1" r:id="rId1"/></sheets>
</workbook>
"""
    workbook_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>
</Relationships>
"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/sharedStrings.xml", shared_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def write_big_xls(path: str) -> None:
    """行数足够多、Workbook 流超过 4096 字节的老式 xls（走常规 FAT 而不是 miniFAT）。"""
    book = xlwt.Workbook(encoding="utf-8")
    sheet = book.add_sheet("资产")
    date_style = xlwt.easyxf(num_format_str="YYYY-MM-DD")
    for col, title in enumerate(LEDGER_HEADERS):
        sheet.write(0, col, title)
    for index in range(1, 121):
        row = LEDGER_ROWS[(index - 1) % len(LEDGER_ROWS)]
        for col, value in enumerate(row):
            if isinstance(value, dt.date):
                sheet.write(index, col, dt.datetime(value.year, value.month, value.day), date_style)
            elif isinstance(value, bool):
                sheet.write(index, col, value)
            elif isinstance(value, str) and col == 4:
                # 编号加行号，避免重复；保留第 2 行空编号的特征
                sheet.write(index, col, value if index % 10 == 2 else value + str(index))
            else:
                sheet.write(index, col, value)
    book.save(path)


def write_edge_xlsx(path: str) -> None:
    """边界写法：`<si/>` 空共享串、越界索引、带空格的 `<c ... />`、t="d" 日期、1904 系统。"""
    shared_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="3" uniqueCount="3">
  <si/>
  <si><t>甲</t></si>
  <si><t>乙</t></si>
</sst>
"""
    sheet_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="s"><v>0</v></c>
      <c r="B1" t="s"><v>1</v></c>
      <c r="C1" t="s"><v>9</v></c>
      <c r="D1" />
      <c r="E1" t="d"><v>2024-03-15T00:00:00</v></c>
      <c r="F1" t="d"><v>2024-03-15T13:45:00</v></c>
      <c r="G1" t="s"><v>2</v></c>
      <c r="H1" s="1"><v>100</v></c>
    </row>
    <row r="2">
      <c r="A2"><v>7</v></c>
      <c r="B2"><v>0.5</v></c>
    </row>
  </sheetData>
</worksheet>
"""
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>
"""
    styles_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <cellXfs count="2">
    <xf numFmtId="0"/>
    <xf numFmtId="14"/>
  </cellXfs>
</styleSheet>
"""
    root_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>
"""
    workbook = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <workbookPr date1904="1"/>
  <sheets><sheet name="边界" sheetId="1" r:id="rId1"/></sheets>
</workbook>
"""
    workbook_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>
</Relationships>
"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/sharedStrings.xml", shared_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def write_reordered_xlsx(path: str) -> None:
    """第一张逻辑表指向 sheet3.xml，验证不按文件名编号选表。"""
    def sheet_xml(text: str) -> str:
        return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>{text}</t></is></c></row></sheetData>
</worksheet>
"""

    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/worksheets/sheet3.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>
"""
    root_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>
"""
    # 逻辑第一个是 rId2（sheet3.xml），文件里却还有编号更小的 sheet1.xml
    workbook = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="主表" sheetId="3" r:id="rId2"/>
    <sheet name="旧表" sheetId="1" r:id="rId1"/>
  </sheets>
</workbook>
"""
    workbook_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet3.xml"/>
</Relationships>
"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml("旧表内容"))
        zf.writestr("xl/worksheets/sheet3.xml", sheet_xml("主表内容"))


def write_continue_xls(path: str) -> None:
    """共享字符串足够多，逼出 SST 的 CONTINUE 记录（跨段要重读编码标志）。"""
    book = xlwt.Workbook(encoding="utf-8")
    sheet = book.add_sheet("大表")
    sheet.write(0, 0, "编号")
    sheet.write(0, 1, "名称")
    for index in range(1, 401):
        sheet.write(index, 0, "C%04d" % index)
        sheet.write(index, 1, "资产名称第%d号，含中文与数字%d" % (index, index * 7))
    book.save(path)


def write_zip(path: str) -> None:
    """store 与 deflate 混合的压缩包，验证 zip 读取的两条路径。"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(zipfile.ZipInfo("stored.txt"), "原样存储".encode("utf-8"))
        zf.writestr("deflated.txt", ("压缩条目" * 500).encode("utf-8"), zipfile.ZIP_DEFLATED)
        zf.writestr("nested/dir/file.txt", b"abc", zipfile.ZIP_DEFLATED)


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    # 22 列无二维码的原始台账：末列「待报」全空，用来回归「原始文件必须支持上传」
    # 以及全空末列不会把表头探测截断。
    qr_pos = LEDGER_HEADERS.index("二维码")
    headers_22 = [h for h in LEDGER_HEADERS if h != "二维码"]
    rows_22 = [[v for i, v in enumerate(row) if i != qr_pos] for row in LEDGER_ROWS]
    # 真实原始台账的末列「待报」通常整列是空的。这里强制清空末列，才真的回归
    # 「全空末列不会把表头探测截断」——照抄原行数据时末列有值，等于没测到。
    for row in rows_22:
        if row:
            row[-1] = ""
    write_xlsx(os.path.join(OUT, "mixed.xlsx"), MIXED_HEADERS, MIXED_ROWS)
    write_xlsx(os.path.join(OUT, "ledger.xlsx"), LEDGER_HEADERS, LEDGER_ROWS)
    write_xlsx(os.path.join(OUT, "ledger-22col.xlsx"), headers_22, rows_22)
    write_xls(os.path.join(OUT, "mixed.xls"), MIXED_HEADERS, MIXED_ROWS)
    write_xls(os.path.join(OUT, "ledger.xls"), LEDGER_HEADERS, LEDGER_ROWS)
    write_xls(os.path.join(OUT, "ledger-22col.xls"), headers_22, rows_22)
    write_big_xls(os.path.join(OUT, "big.xls"))
    write_manual_xlsx(os.path.join(OUT, "manual-inline.xlsx"))
    write_shared_xlsx(os.path.join(OUT, "manual-shared.xlsx"))
    write_edge_xlsx(os.path.join(OUT, "edge.xlsx"))
    write_reordered_xlsx(os.path.join(OUT, "reordered.xlsx"))
    write_continue_xls(os.path.join(OUT, "continue.xls"))
    write_zip(os.path.join(OUT, "sample.zip"))
    for name in sorted(os.listdir(OUT)):
        print(name, os.path.getsize(os.path.join(OUT, name)))


if __name__ == "__main__":
    main()
