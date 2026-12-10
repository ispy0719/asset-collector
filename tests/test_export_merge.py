# -*- coding: utf-8 -*-
"""汇总工具（export_merge_excel）的关键行为测试。

覆盖两个真实踩过的坑：
1. 旧包 CSV 表头重复（两列「导入行号」、尾部重复一套采集列），不能整行错位；
2. 采集时间混着老版本 UTC 与新版本本地时间，输出必须统一本地时间且只留最近一次。
"""

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tools.export_merge_excel as exporter  # noqa: E402


class ReadCsvCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_duplicated_headers_take_last_non_empty_value(self):
        """旧版 App 导出过 35 列表头：开头两列都叫「导入行号」，尾部又追加一套采集列。"""
        path = self.root / "资产清单_更新.csv"
        header = [
            "导入行号", "导入行号", "财政编号", "资产名称",
            "采集状态", "采集时间", "人员代号",
            "照片文件名", "采集状态", "采集时间", "人员代号",
        ]
        # 前一套采集列是空壳，真实值在尾部那一套
        row = ["675", "675", "3101010001", "路由器", "未采集", "", "XXK-mr",
               "", "已采集", "2026-12-09 22:00", "A1"]
        path.write_text(",".join(header) + "\n" + ",".join(row) + "\n", encoding="utf-8-sig")

        headers, rows = exporter.read_csv(path)
        self.assertEqual(headers, [
            "导入行号", "财政编号", "资产名称", "采集状态", "采集时间", "人员代号", "照片文件名",
        ])
        self.assertEqual(rows[0]["导入行号"], "675")
        self.assertEqual(rows[0]["财政编号"], "3101010001")
        self.assertEqual(rows[0]["采集状态"], "已采集")
        self.assertEqual(rows[0]["采集时间"], "2026-12-09 22:00")
        self.assertEqual(rows[0]["人员代号"], "A1")

    def test_blank_rows_are_skipped(self):
        path = self.root / "t.csv"
        path.write_text("导入行号,财政编号\n2,3101010001\n,\n", encoding="utf-8-sig")
        _headers, rows = exporter.read_csv(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["导入行号"], "2")


class TimeFormatCase(unittest.TestCase):
    def test_utc_becomes_local(self):
        expected = (
            datetime(2026, 12, 9, 4, 9, 2, tzinfo=timezone.utc)
            .astimezone()
            .replace(tzinfo=None)
            .strftime("%Y-%m-%d %H:%M:%S")
        )
        self.assertEqual(exporter.format_local_time("2026-12-09T04:09:02.178Z"), expected)

    def test_local_string_is_preserved(self):
        self.assertEqual(
            exporter.format_local_time("2026-12-09 22:00:20"),
            "2026-12-09 22:00:20",
        )

    def test_unparsable_text_is_returned_as_is(self):
        self.assertEqual(exporter.format_local_time("现场记录"), "现场记录")


def make_package(source_name, rows, headers=None):
    headers = headers or list(rows[0].keys())
    return {
        "source": Path(source_name),
        "folder": Path("."),
        "headers": headers,
        "rows": rows,
        "relations": [],
        "anomalies": [],
        "outside": [],
        "changes": [],
        "photos": {},
        "collectors": [],
        "mtime": 0,
        "stamp": "",
    }


class MergeTimeCase(unittest.TestCase):
    def test_latest_time_wins_and_is_localized(self):
        """同一资产两个包：老包写 UTC、新包写本地时间，最终只留最近一次且格式统一。"""
        old = make_package("资产采集_A_20261209_1217.zip", [{
            "导入行号": "797", "财政编号": "TY2021000094", "资产编号": "06-71",
            "采集状态": "已采集", "采集时间": "2026-12-09T04:09:02.178Z", "人员代号": "A",
        }])
        new = make_package("资产采集_B_20261209_2201.zip", [{
            "导入行号": "797", "财政编号": "TY2021000094", "资产编号": "06-71",
            "采集状态": "已采集", "采集时间": "2026-12-10 22:00:20", "人员代号": "B",
        }])

        result = exporter.merge([old, new])
        value = result["rows"]["797"][exporter.TIME_COL]
        self.assertNotIn(";", value)
        self.assertNotIn("T", value)
        self.assertNotIn("Z", value)
        self.assertEqual(value, "2026-12-10 22:00:20")


class CollectorColumnCase(unittest.TestCase):
    """旧版 App 无条件写人员代号；汇总时必须按采集状态兜底清空。"""

    def test_uncollected_rows_lose_collector_but_collected_keep_it(self):
        pkg = make_package("资产采集_A_20261209_1217.zip", [
            {
                "导入行号": "675", "财政编号": "TY0000675", "资产编号": "06-1",
                "采集状态": "未采集", "采集时间": "", "人员代号": "XXK-mr",
            },
            {
                "导入行号": "797", "财政编号": "TY0000797", "资产编号": "06-2",
                "采集状态": "已采集", "采集时间": "2026-12-09 22:00:20", "人员代号": "XXK-mr",
            },
        ])
        result = exporter.merge([pkg])
        self.assertEqual(result["rows"]["675"].get("人员代号"), "")
        self.assertEqual(result["rows"]["797"].get("人员代号"), "XXK-mr")


class RepeatCollectionCase(unittest.TestCase):
    """人员代号必须跟随最近有效采集时间，而不是导出包在列表中的顺序。"""

    @staticmethod
    def row(code, asset_code, stamp, collector):
        return {
            "导入行号": "797", "财政编号": code, "资产编号": asset_code,
            "资产名称": "投影仪", "采集状态": "已采集", "采集时间": stamp,
            "人员代号": collector,
        }

    def test_latest_collection_time_decides_collector_regardless_package_order(self):
        older = make_package("资产采集_xxkmr_20261210_130000.zip", [
            self.row("TY0000797", "06-2", "2026-12-10 09:00:00", "xxk-mr"),
        ])
        newer = make_package("资产采集_A1_20261210_090000.zip", [
            self.row("TY0000797", "06-2", "2026-12-10 11:00:00", "A1"),
        ])
        # xxk-mr 包排在后面（旧逻辑会覆盖成 xxk-mr），但采集时间更早。
        for packages in ([newer, older], [older, newer]):
            result = exporter.merge(packages)
            self.assertEqual(result["rows"]["797"].get("人员代号"), "A1")
            self.assertEqual(result["rows"]["797"].get(exporter.TIME_COL), "2026-12-10 11:00:00")

    def test_same_time_uses_newest_export_stamp(self):
        older_file = make_package("资产采集_A1_20261210_080000.zip", [
            self.row("TY0000797", "06-2", "2026-12-10 11:00:00", "A1"),
        ])
        newer_file = make_package("资产采集_xxkmr_20261210_120000.zip", [
            self.row("TY0000797", "06-2", "2026-12-10 11:00:00", "xxk-mr"),
        ])

        result = exporter.merge([older_file, newer_file])
        self.assertEqual(result["rows"]["797"].get("人员代号"), "xxk-mr")

    def test_uncollected_old_row_does_not_create_collection_event(self):
        pkg = make_package("资产采集_xxkmr_20261210_130000.zip", [
            {
                "导入行号": "675", "财政编号": "TY0000675", "资产编号": "06-1",
                "采集状态": "未采集", "采集时间": "", "人员代号": "xxk-mr",
            },
        ])
        result = exporter.merge([pkg])
        self.assertEqual(result["rows"]["675"].get("人员代号"), "")
        self.assertEqual(result.get("repeat_collections"), [])

    def test_mixed_utc_and_local_times_keep_newest_collector(self):
        old_utc = make_package("资产采集_A1_20261209_1217.zip", [
            self.row("TY0000797", "06-2", "2026-12-09T04:09:02.178Z", "A1"),
        ])
        new_local = make_package("资产采集_xxkmr_20261209_2201.zip", [
            self.row("TY0000797", "06-2", "2026-12-09 22:00:20", "xxk-mr"),
        ])

        result = exporter.merge([new_local, old_utc])
        self.assertEqual(result["rows"]["797"].get("人员代号"), "xxk-mr")
        self.assertEqual(result["rows"]["797"].get(exporter.TIME_COL), "2026-12-09 22:00:20")

    def test_unparsable_time_falls_back_to_newest_export_package(self):
        older = make_package("资产采集_A1_20261210_080000.zip", [
            self.row("TY0000797", "06-2", "现场记录", "A1"),
        ])
        newer = make_package("资产采集_xxkmr_20261210_120000.zip", [
            self.row("TY0000797", "06-2", "现场记录", "xxk-mr"),
        ])

        result = exporter.merge([older, newer])
        self.assertEqual(result["rows"]["797"].get("人员代号"), "xxk-mr")
        self.assertEqual(result["rows"]["797"].get(exporter.TIME_COL), "现场记录")

    def test_uncollected_package_cannot_revive_stale_collector(self):
        older = make_package("资产采集_A1_20261210_080000.zip", [
            self.row("TY0000797", "06-2", "现场记录", "A1"),
        ])
        stale_newer = make_package("资产采集_xxkmr_20261210_120000.zip", [{
            "导入行号": "797", "财政编号": "TY0000797", "资产编号": "06-2",
            "资产名称": "投影仪", "采集状态": "未采集", "采集时间": "",
            "人员代号": "xxk-mr",
        }])

        result = exporter.merge([older, stale_newer])
        self.assertEqual(result["rows"]["797"].get("人员代号"), "A1")


class RepeatCollectionOverviewCase(unittest.TestCase):
    """总览需要展示重复采集次数与逐条采集人员/时间明细。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def row(stamp, collector):
        return {
            "导入行号": "797", "财政编号": "TY0000797", "资产编号": "06-2",
            "资产名称": "投影仪", "采集状态": "已采集", "采集时间": stamp,
            "人员代号": collector,
        }

    def test_merge_and_overview_show_repeat_details(self):
        packages = [
            make_package("资产采集_xxkmr_20261210_090000.zip", [
                self.row("2026-12-10 09:00:00", "xxk-mr"),
            ]),
            make_package("资产采集_A1_20261210_110000.zip", [
                self.row("2026-12-10 11:00:00", "A1"),
            ]),
            make_package("资产采集_xxkmr_20261210_130000.zip", [
                self.row("2026-12-10 13:00:00", "xxk-mr"),
            ]),
        ]

        result = exporter.merge(packages)
        repeats = result.get("repeat_collections")
        self.assertEqual(len(repeats), 1)
        self.assertEqual(repeats[0]["导入行号"], "797")
        self.assertEqual(repeats[0]["采集次数"], 3)
        self.assertEqual(repeats[0]["最终采用人员代号"], "xxk-mr")
        self.assertIn("xxk-mr 2026-12-10 09:00:00", repeats[0]["采集记录"])
        self.assertIn("A1 2026-12-10 11:00:00", repeats[0]["采集记录"])
        self.assertIn("xxk-mr 2026-12-10 13:00:00", repeats[0]["采集记录"])
        self.assertLess(
            repeats[0]["采集记录"].index("xxk-mr 2026-12-10 09:00:00"),
            repeats[0]["采集记录"].index("A1 2026-12-10 11:00:00"),
        )

        same_time = exporter.merge([
            make_package("资产采集_A1_20261210_080000.zip", [
                self.row("2026-12-10 11:00:00", "A1"),
            ]),
            make_package("资产采集_B2_20261210_090000.zip", [
                self.row("2026-12-10 11:00:00", "B2"),
            ]),
            make_package("资产采集_xxkmr_20261210_130000.zip", [
                self.row("2026-12-10 13:00:00", "xxk-mr"),
            ]),
        ])["repeat_collections"]
        self.assertEqual(len(same_time), 1)
        self.assertEqual(same_time[0]["采集次数"], 2)
        self.assertIn("A1 2026-12-10 11:00:00", same_time[0]["采集记录"])
        self.assertIn("B2 2026-12-10 11:00:00", same_time[0]["采集记录"])

        out = self.root / "汇总.xlsx"
        exporter.write_excel(result, [], out, 48, 1, False, 48, None)
        import openpyxl

        wb = openpyxl.load_workbook(out)
        ws = wb["总览"]
        values = [str(cell.value) for row in ws.iter_rows() for cell in row if cell.value is not None]
        self.assertTrue(any("重复采集资产数" in value for value in values))
        self.assertTrue(any("重复采集次数合计" in value for value in values))
        self.assertTrue(any("重复采集明细" in value for value in values))
        self.assertTrue(any("最终采用人员代号" in value for value in values))

        header_row = next(
            row for row in ws.iter_rows()
            if any(cell.value == "采集记录（按时间顺序）" for cell in row)
        )
        record_col = next(cell.column for cell in header_row
                          if cell.value == "采集记录（按时间顺序）")
        record = ws.cell(header_row[0].row + 1, record_col).value
        self.assertIn("xxk-mr 2026-12-10 09:00:00", str(record))
        self.assertIn("A1 2026-12-10 11:00:00", str(record))
        self.assertIn("xxk-mr 2026-12-10 13:00:00", str(record))

        def value_in_column(header_text, row_offset=1):
            header_cells = next(
                row for row in ws.iter_rows() if any(cell.value == header_text for cell in row)
            )
            col = next(cell.column for cell in header_cells if cell.value == header_text)
            return ws.cell(header_cells[0].row + row_offset, col).value

        self.assertEqual(value_in_column("最终采用人员代号"), "xxk-mr")
        self.assertEqual(value_in_column("最终采集时间"), "2026-12-10 13:00:00")
        self.assertEqual(
            wb["资产总表"]["G2"].value, value_in_column("最终采用人员代号")
        )
        self.assertEqual(
            wb["资产总表"]["F2"].value, value_in_column("最终采集时间")
        )
        self.assertEqual(wb.sheetnames, [
            "总览", "资产总表", "校验报告", "冲突明细", "清单外资产", "变更记录",
        ])


class DuplicatePhotoCase(unittest.TestCase):
    """重拍会覆盖同名文件，合并时必须留拍摄时间更新的那一份。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def photo(self, folder, content):
        path = self.root / folder / "TY001_01.jpg"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def package(self, name, path, stamp):
        pkg = make_package(name, [{
            "导入行号": "2",
            "财政编号": "TY001",
            "资产编号": "ZC-1",
            "采集状态": "已采集",
            "采集时间": stamp,
            "采集备注": "",
            "人员代号": "A",
            "照片文件名": path.name,
        }])
        pkg["photos"] = {path.name.lower(): path}
        pkg["relations"] = [{
            "导入行号": "2",
            "财政编号": "TY001",
            "照片文件名": path.name,
            "拍摄时间": stamp,
            "扫码结果": "",
        }]
        return pkg

    def test_newest_capture_wins_regardless_of_package_order(self):
        old_file = self.photo("old", b"old")
        new_file = self.photo("new", b"new")
        old = self.package("资产采集_A_20261209_1217.zip", old_file, "2026-12-09T04:09:02.178Z")
        new = self.package("资产采集_B_20261209_2201.zip", new_file, "2026-12-09 22:00:00")

        for order in ([old, new], [new, old]):
            result = exporter.merge(order)
            kept = result["photos"]["2"]
            self.assertEqual(len(kept), 1)
            self.assertEqual(kept[0].read_bytes(), b"new")


class CellImageCase(unittest.TestCase):
    """图片要写进单元格（Place in Cell），不能是浮动图片。

    浮动图片不随行隐藏：表格一筛选，隐藏行上的二维码就被挤到可见区域重叠成一坨。
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def make_workbook(self) -> Path:
        """造一个只有两行的最小工作簿，两个目标格都带样式。"""
        import openpyxl
        from openpyxl.styles import Alignment

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "资产总表"
        ws.append(["导入行号", "资产二维码"])
        ws.append(["675", None])
        ws.append(["797", None])
        for row in (2, 3):
            ws.cell(row, 2).alignment = Alignment(horizontal="center", vertical="center")
        path = self.root / "sample.xlsx"
        wb.save(path)
        return path

    @staticmethod
    def png(color: str) -> bytes:
        import io

        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (8, 8), color).save(buffer, format="PNG")
        return buffer.getvalue()

    def test_cells_point_at_rich_value(self):
        import re
        import zipfile

        path = self.make_workbook()
        exporter.apply_cell_images(path, [
            {"sheet": "资产总表", "row": 2, "col": 2, "data": self.png("red")},
            {"sheet": "资产总表", "row": 3, "col": 2, "data": self.png("blue")},
        ])

        with zipfile.ZipFile(path) as archive:
            sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
            names = set(archive.namelist())
            metadata = archive.read("xl/metadata.xml").decode("utf-8")
            rels = archive.read("xl/richData/richValueRel.xml").decode("utf-8")

        self.assertEqual(re.findall(r'vm="(\d+)"', sheet), ["1", "2"])
        self.assertIn('t="e"', sheet)          # 占位必须标记为错误类型，Excel 才知道去查 rich value
        self.assertNotIn("drawing", " ".join(names))  # 不允许再出现浮动图片
        self.assertEqual(metadata.count("<xlrd:rvb "), 2)
        self.assertEqual(rels.count("<rel "), 2)
        self.assertIn("xl/media/cellimage1.png", names)

        import openpyxl

        reopened = openpyxl.load_workbook(path)  # 结构损坏会直接抛异常
        self.assertEqual(reopened["资产总表"].max_row, 3)

    def test_missing_cell_is_skipped_not_guessed(self):
        """目标格不存在时宁可漏一张图，也不能插错位置把整行列错位。"""
        import zipfile

        path = self.make_workbook()
        exporter.apply_cell_images(path, [
            {"sheet": "资产总表", "row": 99, "col": 2, "data": self.png("red")},
        ])
        with zipfile.ZipFile(path) as archive:
            sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
        self.assertNotIn('vm="', sheet)

    def test_mark_cell_image_keeps_style(self):
        xml = '<row r="2"><c r="AC2" s="17"/><c r="AD2" s="3"/></row>'
        marked = exporter.mark_cell_image(xml, "AC2", 5)
        self.assertEqual(
            marked, '<row r="2"><c r="AC2" s="17" t="e" vm="5"><v>#VALUE!</v></c><c r="AD2" s="3"/></row>')
        self.assertIsNone(exporter.mark_cell_image(xml, "ZZ9", 1))

    def test_compose_strip_keeps_one_row(self):
        from PIL import Image

        single = self.png("red")
        self.assertIs(exporter.compose_strip([single], 8), single)

        import io

        strip = exporter.compose_strip([self.png("red"), self.png("green"), self.png("blue")], 8)
        with Image.open(io.BytesIO(strip)) as image:
            self.assertEqual(image.size, (8 * 3 + 2 * 2, 8))


if __name__ == "__main__":
    unittest.main()
