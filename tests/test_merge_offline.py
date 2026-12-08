# -*- coding: utf-8 -*-
"""离线合并脚本的单元测试，只依赖标准库。"""

import csv
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tools.merge_offline as merge_offline  # noqa: E402

UPDATED_HEADERS = [
    "导入行号",
    "财政编号",
    "资产编号",
    "资产名称",
    "使用部门",
    "存放地点",
    "备注",
    "照片文件名",
    "采集状态",
    "采集时间",
    "采集备注",
    "人员代号",
]

BASELINE_ROWS = [
    {"导入行号": 2, "财政编号": "3101010001", "资产编号": "ZC-001", "资产名称": "台式机", "使用部门": "信息科", "存放地点": "三楼"},
    {"导入行号": 3, "财政编号": "3101010002", "资产编号": "ZC-002", "资产名称": "打印机", "使用部门": "信息科", "存放地点": "二楼"},
    {"导入行号": 4, "财政编号": "3101010003", "资产编号": "ZC-003", "资产名称": "办公桌", "使用部门": "财务科", "存放地点": "四楼"},
]


def write_csv(path, headers, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in headers})


def read_rows(path):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def build_package(root, collector, rows, photos=(), outside=None, mtime=None):
    """在 root/export_{collector}_{stamp} 下造一个采集包。"""
    folder = root / "export_{}_20261208_1200".format(collector)
    write_csv(folder / "资产清单_更新.csv", UPDATED_HEADERS, rows)
    photo_dir = folder / "photos"
    photo_dir.mkdir(parents=True, exist_ok=True)
    for name, content in photos:
        (photo_dir / name).write_bytes(content)
    if outside:
        write_csv(
            folder / "清单外资产.csv",
            ["财政编号", "照片文件名", "扫码结果", "拍摄时间", "设备标识", "人员代号", "备注"],
            outside,
        )
    if mtime is not None:
        os.utime(folder / "资产清单_更新.csv", (mtime, mtime))
    return folder


class MergeTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.baseline = self.root / "baseline.csv"
        write_csv(self.baseline, list(BASELINE_ROWS[0].keys()), BASELINE_ROWS)
        self.out = self.root / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def run_merge(self, packages):
        return merge_offline.run(self.baseline, list(packages), self.out)

    def package_row(self, collector, import_row, photos=1, **fields):
        row = {
            "导入行号": import_row,
            "财政编号": next(r["财政编号"] for r in BASELINE_ROWS if r["导入行号"] == import_row),
            "资产编号": next(r["资产编号"] for r in BASELINE_ROWS if r["导入行号"] == import_row),
            "资产名称": next(r["资产名称"] for r in BASELINE_ROWS if r["导入行号"] == import_row),
            "使用部门": next(r["使用部门"] for r in BASELINE_ROWS if r["导入行号"] == import_row),
            "存放地点": next(r["存放地点"] for r in BASELINE_ROWS if r["导入行号"] == import_row),
            "照片文件名": "",
            "采集状态": "已采集" if photos else "未采集",
            "采集时间": "2026-12-08T10:00:00+08:00" if photos else "",
            "人员代号": collector,
        }
        row.update(fields)
        if photos:
            row["照片文件名"] = "{}_01.jpg".format(row["财政编号"])
        return row

    def test_different_fields_from_two_collectors_are_merged(self):
        a = build_package(self.root, "A", [self.package_row("A", 2, 存放地点="三楼东")])
        b = build_package(self.root, "B", [self.package_row("B", 2, 使用部门="后勤科")])
        result = self.run_merge([a, b])

        final = {row["导入行号"]: row for row in read_rows(self.out / "资产清单_最终.csv")}
        self.assertEqual(final["2"]["存放地点"], "三楼东")
        self.assertEqual(final["2"]["使用部门"], "后勤科")
        self.assertEqual(result["conflicts"], [])

    def test_same_field_with_different_values_becomes_one_conflict(self):
        a = build_package(self.root, "A", [self.package_row("A", 2, 存放地点="三楼东")])
        b = build_package(self.root, "B", [self.package_row("B", 2, 存放地点="三楼西")])
        result = self.run_merge([a, b])

        conflicts = read_rows(self.out / "冲突清单.csv")
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["字段名"], "存放地点")
        self.assertEqual(conflicts[0]["基准值"], "三楼")
        self.assertIn("A=三楼东", conflicts[0]["提交值"])
        self.assertIn("B=三楼西", conflicts[0]["提交值"])

        final = {row["导入行号"]: row for row in read_rows(self.out / "资产清单_最终.csv")}
        self.assertEqual(final["2"]["存放地点"], "三楼", "冲突时不应自动覆盖")

    def test_same_value_from_two_collectors_is_not_a_conflict(self):
        a = build_package(self.root, "A", [self.package_row("A", 2, 存放地点="三楼东")])
        b = build_package(self.root, "B", [self.package_row("B", 2, 存放地点="三楼东")])
        result = self.run_merge([a, b])
        self.assertEqual(result["conflicts"], [])
        final = {row["导入行号"]: row for row in read_rows(self.out / "资产清单_最终.csv")}
        self.assertEqual(final["2"]["存放地点"], "三楼东")

    def test_row_without_any_collection_goes_to_missing(self):
        a = build_package(self.root, "A", [self.package_row("A", 2)])
        self.run_merge([a])
        missing = read_rows(self.out / "漏采清单.csv")
        rows = {row["导入行号"] for row in missing}
        self.assertEqual(rows, {"3", "4"})

    def test_row_with_changes_but_no_photo_still_counts_as_missing(self):
        a = build_package(self.root, "A", [self.package_row("A", 3, photos=0, 存放地点="二楼北")])
        self.run_merge([a])
        missing = read_rows(self.out / "漏采清单.csv")
        self.assertIn("3", {row["导入行号"] for row in missing})

    def test_outside_assets_are_summarised(self):
        outside = [
            {
                "财政编号": "9999999999",
                "照片文件名": "9999999999_01.jpg",
                "扫码结果": "9999999999",
                "拍摄时间": "2026-12-08T11:00:00+08:00",
                "设备标识": "",
                "人员代号": "A",
                "备注": "清单外资产",
            }
        ]
        a = build_package(self.root, "A", [self.package_row("A", 2)], outside=outside)
        self.run_merge([a])
        summary = read_rows(self.out / "清单外资产_汇总.csv")
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary[0]["财政编号"], "9999999999")

    def test_latest_package_wins_for_the_same_collector(self):
        old = build_package(self.root, "A", [self.package_row("A", 2, 存放地点="旧位置")], mtime=1000)
        new = build_package(
            self.root / "second",
            "A",
            [self.package_row("A", 2, 存放地点="新位置")],
            mtime=2000,
        )
        self.run_merge([old, new])
        final = {row["导入行号"]: row for row in read_rows(self.out / "资产清单_最终.csv")}
        self.assertEqual(final["2"]["存放地点"], "新位置")

    def test_photos_from_both_collectors_are_kept(self):
        a = build_package(self.root, "A", [self.package_row("A", 2)], photos=[("3101010001_01.jpg", b"aaa")])
        b = build_package(
            self.root,
            "B",
            [self.package_row("B", 2, 存放地点="三楼东")],
            photos=[("3101010001_01.jpg", b"bbb")],
        )
        self.run_merge([a, b])
        self.assertTrue((self.out / "照片库" / "A" / "3101010001_01.jpg").exists())
        self.assertTrue((self.out / "照片库" / "B" / "3101010001_01.jpg").exists())
        self.assertEqual((self.out / "照片库" / "A" / "3101010001_01.jpg").read_bytes(), b"aaa")
        self.assertEqual((self.out / "照片库" / "B" / "3101010001_01.jpg").read_bytes(), b"bbb")

    def test_photo_names_from_multiple_collectors_are_joined(self):
        a = build_package(
            self.root,
            "A",
            [self.package_row("A", 2, photos=0, 照片文件名="a1.jpg", 采集状态="已采集")],
            photos=[("a1.jpg", b"a")],
        )
        b = build_package(
            self.root,
            "B",
            [self.package_row("B", 2, photos=0, 照片文件名="b1.jpg", 存放地点="三楼东", 采集状态="已采集")],
            photos=[("b1.jpg", b"b")],
        )
        self.run_merge([a, b])
        final = {row["导入行号"]: row for row in read_rows(self.out / "资产清单_最终.csv")}
        self.assertEqual(final["2"]["照片文件名"].split(";"), ["a1.jpg", "b1.jpg"])
        self.assertEqual(final["2"]["采集状态"], "已采集")

    def test_zip_packages_are_supported(self):
        folder = build_package(self.root, "A", [self.package_row("A", 2)], photos=[("x.jpg", b"x")])
        archive = self.root / "pkg_a.zip"
        with zipfile.ZipFile(archive, "w") as handle:
            for path in folder.rglob("*"):
                if path.is_file():
                    handle.write(path, path.relative_to(folder))
        result = self.run_merge([archive])
        self.assertEqual(len(result["rows"]), 3)
        self.assertTrue((self.out / "照片库" / "A" / "x.jpg").exists())

    def test_report_and_all_outputs_exist(self):
        a = build_package(self.root, "A", [self.package_row("A", 2)], photos=[("a.jpg", b"a")])
        self.run_merge([a])
        for name in ["资产清单_最终.csv", "冲突清单.csv", "漏采清单.csv", "清单外资产_汇总.csv", "合并报告.txt"]:
            self.assertTrue((self.out / name).exists(), name)
        self.assertTrue((self.out / "照片库").is_dir())
        report = (self.out / "合并报告.txt").read_text(encoding="utf-8")
        self.assertIn("基准清单行数：3", report)


class BaselineTestCase(unittest.TestCase):
    def test_baseline_without_row_numbers_is_numbered_from_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "baseline.csv"
            write_csv(path, ["财政编号", "资产名称"], [{"财政编号": "1", "资产名称": "a"}, {"财政编号": "2", "资产名称": "b"}])
            _, rows = merge_offline.load_baseline(path)
            self.assertEqual([row["导入行号"] for row in rows], ["2", "3"])

    def test_baseline_with_row_numbers_keeps_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "baseline.csv"
            write_csv(path, ["导入行号", "财政编号"], [{"导入行号": "81", "财政编号": "1"}])
            _, rows = merge_offline.load_baseline(path)
            self.assertEqual(rows[0]["导入行号"], "81")


if __name__ == "__main__":
    unittest.main()
