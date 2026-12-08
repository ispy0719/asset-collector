"""导入 CSV 生成脚本的单元测试。"""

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

HEADER = list(mk.REQUIRED_COLUMNS)


def write_xlsx(path: Path, header, rows) -> None:
    import openpyxl

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "资产"
    sheet.append(header)
    for row in rows:
        sheet.append(row)
    book.save(path)


def make_row(**overrides) -> list:
    """按 REQUIRED_COLUMNS 生成一行，默认值可被覆盖。"""
    base = {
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
    }
    base.update(overrides)
    return [base[name] for name in mk.REQUIRED_COLUMNS]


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

    def test_writes_23_columns_in_required_order(self):
        source = self.root / "资产.xlsx"
        write_xlsx(source, HEADER, [make_row()])
        code = mk.run(source, self.out, None)
        self.assertEqual(code, 0)

        with (self.out / mk.IMPORT_NAME).open("r", encoding="utf-8-sig", newline="") as handle:
            table = list(csv.reader(handle))
        self.assertEqual(table[0], mk.REQUIRED_COLUMNS)
        self.assertEqual(len(table), 2)
        self.assertEqual(table[1][HEADER.index("财政编号")], "3101010001")

    def test_reordered_source_header_maps_by_name(self):
        source = self.root / "乱序.xlsx"
        order = list(reversed(HEADER))
        row = list(reversed(make_row()))
        write_xlsx(source, order, [row])
        self.assertEqual(mk.run(source, self.out, None), 0)

        with (self.out / mk.IMPORT_NAME).open("r", encoding="utf-8-sig", newline="") as handle:
            table = list(csv.reader(handle))
        self.assertEqual(table[0], mk.REQUIRED_COLUMNS)
        self.assertEqual(table[1][HEADER.index("财政编号")], "3101010001")
        self.assertEqual(table[1][HEADER.index("资产名称")], "台式计算机")

    def test_missing_column_fails_loudly(self):
        source = self.root / "缺列.xlsx"
        header = [h for h in HEADER if h != "二维码"]
        write_xlsx(source, header, [make_row()[: len(header)]])
        self.assertEqual(mk.run(source, self.out, None), 2)
        self.assertFalse((self.out / mk.IMPORT_NAME).exists())

    def test_empty_codes_listed_with_excel_row_numbers(self):
        source = self.root / "空编号.xlsx"
        write_xlsx(source, HEADER, [
            make_row(**{"财政编号": "3101010001"}),
            make_row(**{"财政编号": "  ", "资产编号": "A0002", "资产名称": "打印机"}),
            make_row(**{"财政编号": "3101010003", "资产编号": "A0003"}),
        ])
        self.assertEqual(mk.run(source, self.out, None), 0)

        with (self.out / mk.EMPTY_NAME).open("r", encoding="utf-8-sig", newline="") as handle:
            table = list(csv.reader(handle))
        self.assertEqual(table[0], mk.EMPTY_HEADER)
        self.assertEqual(len(table), 2)
        self.assertEqual(table[1][0], "3")
        self.assertEqual(table[1][1], "A0002")
        self.assertEqual(table[1][3], "打印机")

    def test_duplicate_codes_grouped(self):
        source = self.root / "重复.xlsx"
        write_xlsx(source, HEADER, [
            make_row(**{"财政编号": "3101010001", "资产编号": "A0001"}),
            make_row(**{"财政编号": "3101010001", "资产编号": "A0002"}),
            make_row(**{"财政编号": "3101010001", "资产编号": "A0003"}),
            make_row(**{"财政编号": "3101010004", "资产编号": "A0004"}),
        ])
        self.assertEqual(mk.run(source, self.out, None), 0)

        with (self.out / mk.DUP_NAME).open("r", encoding="utf-8-sig", newline="") as handle:
            table = list(csv.reader(handle))
        self.assertEqual(table[0], mk.DUP_HEADER)
        self.assertEqual(len(table), 2)
        self.assertEqual(table[1][0], "3101010001")
        self.assertEqual(table[1][1], "3")
        self.assertEqual(table[1][2], "2、3、4")

    def test_no_duplicates_means_no_duplicate_file(self):
        source = self.root / "唯一.xlsx"
        write_xlsx(source, HEADER, [make_row(**{"财政编号": "3101010001"})])
        self.assertEqual(mk.run(source, self.out, None), 0)
        self.assertFalse((self.out / mk.DUP_NAME).exists())

    def test_commas_and_quotes_survive_round_trip(self):
        # xlsx 会把单元格里的 \r\n 归一成 \n\n，所以这条用 CSV 源文件验证转义。
        source = self.root / "特殊字符.csv"
        mk.write_csv(source, HEADER, [
            make_row(**{"资产名称": '笔记本, "测试" 版', "备注": "换行\r\n第二行"}),
        ])
        self.assertEqual(mk.run(source, self.out, None), 0)

        with (self.out / mk.IMPORT_NAME).open("r", encoding="utf-8-sig", newline="") as handle:
            table = list(csv.reader(handle))
        self.assertEqual(table[1][HEADER.index("资产名称")], '笔记本, "测试" 版')
        self.assertEqual(table[1][HEADER.index("备注")], "换行\r\n第二行")

    def test_output_has_bom(self):
        source = self.root / "bom.xlsx"
        write_xlsx(source, HEADER, [make_row()])
        self.assertEqual(mk.run(source, self.out, None), 0)
        self.assertTrue((self.out / mk.IMPORT_NAME).read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_report_records_counts(self):
        source = self.root / "报告.xlsx"
        write_xlsx(source, HEADER, [
            make_row(**{"财政编号": "3101010001"}),
            make_row(**{"财政编号": ""}),
            make_row(**{"财政编号": "3101010001"}),
        ])
        self.assertEqual(mk.run(source, self.out, None), 0)
        text = (self.out / mk.REPORT_NAME).read_text(encoding="utf-8")
        self.assertIn("数据行数：3", text)
        self.assertIn("有效财政编号行：2", text)
        self.assertIn("去重后编号数：1", text)
        self.assertIn("财政编号为空：1 行", text)
        self.assertIn("回读校验：通过", text)

    def test_verify_detects_header_mismatch(self):
        victim = self.root / "坏文件.csv"
        mk.write_csv(victim, ["错的列"], [])
        problems = mk.verify_written(victim, 0)
        self.assertTrue(any("表头不符" in p for p in problems))

    def test_float_cells_do_not_become_scientific(self):
        self.assertEqual(mk.normalize_cell(3101010001.0), "3101010001")
        self.assertEqual(mk.normalize_cell(None), "")
        self.assertEqual(mk.normalize_cell(0.5), "0.5")


if __name__ == "__main__":
    unittest.main()
