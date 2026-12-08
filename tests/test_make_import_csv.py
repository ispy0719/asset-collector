"""导入 CSV 生成脚本的单元测试。

覆盖两种源表：23 列旧模板（带二维码）与 22 列无二维码的原始台账。
二维码现在是可选列，缺它不再报错；只有缺「财政编号」才拒绝。
"""

import contextlib
import csv
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tools.make_import_csv as mk  # noqa: E402

# 23 列旧模板（已知列全集）
HEADER = list(mk.REQUIRED_COLUMNS)
# 22 列原始台账：没有「二维码」列，末列「待报」全空
HEADER_22 = [h for h in HEADER if h != "二维码"]

DEFAULTS = {
    "归属": "本单位",
    "资产分类代码": "2030101",
    "资产编号": "A0001",
    "卡片编号": "C0001",
    "财政编号": "3101010001",
    "二维码": "",
    "资产名称": "台式计算机",
    "资产分类": "计算机设备",
    "价值类型": "固定资产",
    "原值（单价）": "4500",
    "估值（单价）": "",
    "入账日期": "2021-06-01",
    "发票日期": "",
    "使用状况": "在用",
    "使用年限（月）": "60",
    "使用部门": "信息科",
    "管理部门": "总务科",
    "存放地点": "信息机房",
    "数量": "1",
    "计量单位": "台",
    "规格型号": "ThinkCentre M720",
    "备注": "",
    "待报": "",
    "自定义列": "",
}


def make_row(header, **overrides) -> list:
    """按给定真实表头生成一行，默认值可被覆盖。"""
    base = dict(DEFAULTS)
    base.update(overrides)
    return [base.get(name, "") for name in header]


def write_xlsx(path: Path, header, rows) -> None:
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "资产"
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    book.save(path)


def read_out_csv(path: Path) -> list[list[str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.reader(handle))


class ImportCsvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.out = self.root / "import"
        # run() 会打印报告，测试里静音，避免刷屏。
        self.quiet = contextlib.redirect_stdout(io.StringIO())
        self.quiet.__enter__()

    def tearDown(self):
        self.quiet.__exit__(None, None, None)
        self.tmp.cleanup()

    def test_writes_source_header_unchanged_23col(self):
        source = self.root / "资产.xlsx"
        write_xlsx(source, HEADER, [make_row(HEADER)])
        self.assertEqual(mk.run(source, self.out, None), 0)

        table = read_out_csv(self.out / mk.IMPORT_NAME)
        self.assertEqual(table[0], HEADER)
        self.assertEqual(len(table), 2)
        self.assertEqual(table[1][HEADER.index("财政编号")], "3101010001")

    def test_22_column_source_without_qrcode_imports(self):
        """回归用户原始台账：22 列、没有二维码列，必须能直接导入。"""
        source = self.root / "原始台账.xlsx"
        write_xlsx(source, HEADER_22, [make_row(HEADER_22)])
        self.assertEqual(mk.run(source, self.out, None), 0)

        table = read_out_csv(self.out / mk.IMPORT_NAME)
        self.assertEqual(len(table[0]), 22)
        self.assertEqual(table[0], HEADER_22)
        self.assertNotIn("二维码", table[0])
        self.assertEqual(table[1][HEADER_22.index("财政编号")], "3101010001")
        self.assertEqual(table[1][HEADER_22.index("资产名称")], "台式计算机")

    def test_missing_core_fiscal_code_column_fails_loudly(self):
        """只有「财政编号」是必需列；删掉它才拒绝，且不留半成品文件。"""
        source = self.root / "缺核心列.xlsx"
        header = [h for h in HEADER_22 if h != "财政编号"]
        write_xlsx(source, header, [make_row(header)])
        self.assertEqual(mk.run(source, self.out, None), 2)
        self.assertFalse((self.out / mk.IMPORT_NAME).exists())

    def test_custom_columns_are_preserved(self):
        """源表自带的自定义列要原样带进导入文件，不补列也不丢列。"""
        header = HEADER_22 + ["自定义列"]
        source = self.root / "自定义列.xlsx"
        write_xlsx(source, header, [make_row(header, **{"自定义列": "重点资产"})])
        self.assertEqual(mk.run(source, self.out, None), 0)

        table = read_out_csv(self.out / mk.IMPORT_NAME)
        self.assertEqual(table[0], header)
        self.assertEqual(table[1][header.index("自定义列")], "重点资产")

    def test_reordered_source_header_keeps_source_order(self):
        source = self.root / "乱序.xlsx"
        order = list(reversed(HEADER))
        write_xlsx(source, order, [make_row(order)])
        self.assertEqual(mk.run(source, self.out, None), 0)

        table = read_out_csv(self.out / mk.IMPORT_NAME)
        self.assertEqual(table[0], order)
        self.assertEqual(table[1][order.index("财政编号")], "3101010001")
        self.assertEqual(table[1][order.index("资产名称")], "台式计算机")

    def test_empty_codes_listed_with_excel_row_numbers(self):
        source = self.root / "空编号.xlsx"
        write_xlsx(source, HEADER, [
            make_row(HEADER, **{"财政编号": "3101010001"}),
            make_row(HEADER, **{"财政编号": "  ", "资产编号": "A0002", "资产名称": "打印机"}),
            make_row(HEADER, **{"财政编号": "3101010003", "资产编号": "A0003"}),
        ])
        self.assertEqual(mk.run(source, self.out, None), 0)

        table = read_out_csv(self.out / mk.EMPTY_NAME)
        self.assertEqual(table[0], mk.EMPTY_HEADER)
        self.assertEqual(len(table), 2)
        self.assertEqual(table[1][0], "3")
        self.assertEqual(table[1][1], "A0002")
        self.assertEqual(table[1][3], "打印机")

    def test_duplicate_codes_grouped(self):
        source = self.root / "重复.xlsx"
        write_xlsx(source, HEADER, [
            make_row(HEADER, **{"财政编号": "3101010001", "资产编号": "A0001"}),
            make_row(HEADER, **{"财政编号": "3101010001", "资产编号": "A0002"}),
            make_row(HEADER, **{"财政编号": "3101010001", "资产编号": "A0003"}),
            make_row(HEADER, **{"财政编号": "3101010004", "资产编号": "A0004"}),
        ])
        self.assertEqual(mk.run(source, self.out, None), 0)

        table = read_out_csv(self.out / mk.DUP_NAME)
        self.assertEqual(table[0], mk.DUP_HEADER)
        self.assertEqual(len(table), 2)
        self.assertEqual(table[1][0], "3101010001")
        self.assertEqual(table[1][1], "3")
        self.assertEqual(table[1][2], "2、3、4")

    def test_no_duplicates_means_no_duplicate_file(self):
        source = self.root / "唯一.xlsx"
        write_xlsx(source, HEADER, [make_row(HEADER, **{"财政编号": "3101010001"})])
        self.assertEqual(mk.run(source, self.out, None), 0)
        self.assertFalse((self.out / mk.DUP_NAME).exists())

    def test_commas_and_quotes_survive_round_trip(self):
        # xlsx 会把单元格里的 \r\n 归一成 \n\n，所以这条用 CSV 源文件验证转义。
        source = self.root / "特殊字符.csv"
        mk.write_csv(source, HEADER, [
            make_row(HEADER, **{"资产名称": '笔记本, "测试" 版', "备注": "换行\r\n第二行"}),
        ])
        self.assertEqual(mk.run(source, self.out, None), 0)

        table = read_out_csv(self.out / mk.IMPORT_NAME)
        self.assertEqual(table[1][HEADER.index("资产名称")], '笔记本, "测试" 版')
        self.assertEqual(table[1][HEADER.index("备注")], "换行\r\n第二行")

    def test_output_has_bom(self):
        source = self.root / "bom.xlsx"
        write_xlsx(source, HEADER, [make_row(HEADER)])
        self.assertEqual(mk.run(source, self.out, None), 0)
        self.assertTrue((self.out / mk.IMPORT_NAME).read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_report_records_counts(self):
        source = self.root / "报告.xlsx"
        write_xlsx(source, HEADER, [
            make_row(HEADER, **{"财政编号": "3101010001"}),
            make_row(HEADER, **{"财政编号": ""}),
            make_row(HEADER, **{"财政编号": "3101010001"}),
        ])
        self.assertEqual(mk.run(source, self.out, None), 0)
        text = (self.out / mk.REPORT_NAME).read_text(encoding="utf-8")
        self.assertIn("数据行数：3", text)
        self.assertIn("有效财政编号行：2", text)
        self.assertIn("去重后编号数：1", text)
        self.assertIn("财政编号为空：1 行", text)
        self.assertIn("回读校验：通过", text)

    def test_report_records_real_column_count_not_hardcoded(self):
        """报告里的列数要跟随源表真实表头，不再写死 23。"""
        source = self.root / "22列报告.xlsx"
        write_xlsx(source, HEADER_22, [make_row(HEADER_22)])
        self.assertEqual(mk.run(source, self.out, None), 0)
        text = (self.out / mk.REPORT_NAME).read_text(encoding="utf-8")
        self.assertIn("列数：22", text)
        self.assertIn("含二维码列：否", text)

    def test_verify_detects_header_mismatch(self):
        victim = self.root / "坏文件.csv"
        mk.write_csv(victim, ["错的列"], [])
        problems = mk.verify_written(victim, 0, HEADER)
        self.assertTrue(any("表头不符" in p for p in problems))

    def test_float_cells_do_not_become_scientific(self):
        self.assertEqual(mk.normalize_cell(3101010001.0), "3101010001")
        self.assertEqual(mk.normalize_cell(None), "")
        self.assertEqual(mk.normalize_cell(0.5), "0.5")


if __name__ == "__main__":
    unittest.main()
