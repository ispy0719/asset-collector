"""二维码标签生成脚本的单元测试与结构自检。"""

import re
import sys
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tools.gen_qrcode_labels as gen  # noqa: E402


class MatrixTest(unittest.TestCase):
    def test_matrix_has_quiet_zone_and_odd_size(self):
        matrix = gen.build_matrix("3101010001")
        size = len(matrix)
        self.assertEqual(size % 4, 1, "含 4 模块静区的矩阵边长应为 4n+1")
        self.assertGreaterEqual(size, 21 + 8)
        self.assertTrue(all(cell == 0 for cell in matrix[0]))
        self.assertTrue(all(cell == 0 for cell in matrix[-1]))

    def test_three_finder_patterns_are_present(self):
        matrix = gen.build_matrix("3101010001")
        border = 4
        size = len(matrix)

        def finder(top, left):
            for dy in range(7):
                for dx in range(7):
                    edge = dy in (0, 6) or dx in (0, 6)
                    core = 2 <= dy <= 4 and 2 <= dx <= 4
                    expected = 1 if (edge or core) else 0
                    if matrix[top + dy][left + dx] != expected:
                        return False
            return True

        self.assertTrue(finder(border, border), "左上缺少定位图形")
        self.assertTrue(finder(border, size - border - 7), "右上缺少定位图形")
        self.assertTrue(finder(size - border - 7, border), "左下缺少定位图形")

    def test_timing_pattern_alternates(self):
        matrix = gen.build_matrix("3101010001")
        offset = 4
        symbol = len(matrix) - 2 * offset
        span = symbol - 2 * 8
        expected = [1 if index % 2 == 0 else 0 for index in range(span)]
        row = matrix[offset + 6][offset + 8: offset + 8 + span]
        column = [matrix[offset + 8 + index][offset + 6] for index in range(span)]
        self.assertEqual(row, expected, "水平定时图形不交替")
        self.assertEqual(column, expected, "垂直定时图形不交替")

    def test_long_code_still_encodes(self):
        code = "310101XXXXXXXX0001ABCDEF"
        matrix = gen.build_matrix(code)
        self.assertGreater(len(matrix), 21 + 8 - 1)
        self.assertEqual(len(matrix) % 4, 1)

    def test_packed_rows_matches_module_scale(self):
        matrix = gen.build_matrix("3101010001")
        side, _, data = gen.packed_rows(matrix, 3)
        self.assertEqual(side, len(matrix) * 3)
        stride = (side + 7) // 8
        self.assertEqual(len(data), stride * side)

    def test_polarity_is_black_on_white(self):
        """1 位灰度里 1 是白色：静区必须是白，定位方块中心必须是黑。"""
        matrix = gen.build_matrix("3101010001")
        per_module = 1
        side, _, data = gen.packed_rows(matrix, per_module)
        stride = (side + 7) // 8

        def pixel(x, y):
            return (data[y * stride + (x >> 3)] >> (7 - (x & 7))) & 1

        self.assertEqual(pixel(0, 0), 1, "静区应为白色")
        self.assertEqual(pixel(len(matrix) - 1, len(matrix) - 1), 1, "静区应为白色")
        self.assertEqual(pixel(4 + 3, 4 + 3), 0, "定位方块中心应为黑色")
        self.assertEqual(pixel(4 + 0, 4 + 0), 0, "定位方块边框应为黑色")


class ScaleTest(unittest.TestCase):
    def test_size_is_rounded_up_not_down(self):
        matrix = gen.build_matrix("3101010001")
        per_module, millimetres = gen.scale_pixels(matrix, 21.0, 203, max_mm=26.0)
        self.assertGreater(millimetres, 20.0, "二维码边长应达到 2cm 以上")
        self.assertLessEqual(millimetres, 26.0)

    def test_never_exceeds_ceiling(self):
        matrix = gen.build_matrix("3101010001")
        _, millimetres = gen.scale_pixels(matrix, 40.0, 203, max_mm=22.0)
        self.assertLessEqual(millimetres, 22.0)


class CodeRuleTest(unittest.TestCase):
    def test_rejects_path_and_control_characters(self):
        self.assertIsNotNone(gen.check_code("3101/0100"))
        self.assertIsNotNone(gen.check_code("3101\n0100"))
        self.assertIsNotNone(gen.check_code("x" * 65))
        self.assertIsNone(gen.check_code("3101010001"))

    def test_classify_counts_empty_and_duplicates(self):
        header = ["财政编号", "资产名称"]
        rows = [
            ["3101010001", "甲"],
            ["", "乙"],
            ["3101010009", "丙"],
            ["3101010009", "丁"],
        ]
        groups = gen.classify(rows, 0)
        self.assertEqual([item["row"] for item in groups["valid"]], [2])
        self.assertEqual([item["row"] for item in groups["empty"]], [3])
        self.assertEqual([item["row"] for item in groups["duplicated"]], [4, 5])
        self.assertEqual(groups["counts"]["3101010009"], 2)

    def test_import_row_numbers_are_excel_rows(self):
        groups = gen.classify([["3101010001"]], 0)
        self.assertEqual(groups["valid"][0]["row"], 2)


class PdfTest(unittest.TestCase):
    def setUp(self):
        self.out = ROOT / "tests" / ".tmp" / "pdf_case"
        self.out.mkdir(parents=True, exist_ok=True)

    def build(self, codes, size=(50.0, 30.0)):
        labels = [{"code": code, "row": index + 2, "qr_mm": 0, "png": ""}
                  for index, code in enumerate(codes)]
        path = self.out / "标签_打印.pdf"
        gen.emit_label_pdf(path, labels, size, 203, 2.0, 5.0)
        return path.read_bytes(), labels

    def test_page_count_and_media_box(self):
        data, labels = self.build(["3101010001", "310101XXXX0001", "3101010009"])
        self.assertIn(b"/Count " + str(len(labels)).encode(), data)
        widths = re.findall(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", data)
        self.assertEqual(len(widths), len(labels))
        width_pt = float(widths[0][0])
        height_pt = float(widths[0][1])
        self.assertAlmostEqual(width_pt, 50.0 / 25.4 * 72, places=2)
        self.assertAlmostEqual(height_pt, 30.0 / 25.4 * 72, places=2)

    def test_embedded_image_matches_matrix_bytes(self):
        data, labels = self.build(["3101010001"])
        matrix = gen.build_matrix(labels[0]["code"])
        per_module, _ = gen.scale_pixels(matrix, 21.0, 203, max_mm=26.0)
        _, _, expected = gen.packed_rows(matrix, per_module)
        streams = []
        for chunk in re.findall(rb"stream\n(.*?)\nendstream", data, re.S):
            try:
                streams.append(zlib.decompress(chunk))
            except zlib.error:
                continue
        self.assertTrue(streams, "PDF 中没有可解压的图像流")
        self.assertIn(expected, streams, "PDF 内嵌图像与二维码矩阵不一致")

    def test_code_text_is_written(self):
        data, _ = self.build(["3101010001"])
        self.assertIn(b"(3101010001) Tj", data)

    def test_too_small_label_is_rejected(self):
        with self.assertRaises(SystemExit):
            self.build(["3101010001"], size=(20.0, 12.0))

    def test_xref_offsets_point_at_object_headers(self):
        data, _ = self.build(["3101010001", "3101010009"])
        start = int(re.search(rb"startxref\n(\d+)", data).group(1))
        self.assertTrue(data[start:start + 4] == b"xref", "startxref 未指向 xref 表")
        header = data[start:start + 200].split(b"\n")
        count = int(header[1].split()[1])
        for index, line in enumerate(header[3:3 + count - 1], start=1):
            offset = int(line.split()[0])
            expected = f"{index} 0 obj".encode()
            self.assertEqual(data[offset:offset + len(expected)], expected,
                             f"对象 {index} 的 xref 偏移不正确")


class ProgressTest(unittest.TestCase):
    """打印进度：分批、回填、只出未打印。"""

    def setUp(self):
        self.out = ROOT / "tests" / ".tmp" / "progress"
        if self.out.exists():
            for item in sorted(self.out.rglob("*"), reverse=True):
                item.unlink() if item.is_file() else item.rmdir()
        self.out.mkdir(parents=True, exist_ok=True)
        self.source = ROOT / "tests" / "fixtures" / "assets-source.csv"

    def generate(self, *extra):
        return gen.main(["--source", str(self.source), "--out", str(self.out),
                         "--include-duplicates", *extra])

    def test_sequence_spec_ranges(self):
        rows = [{"序号": str(index)} for index in range(1, 11)]
        self.assertEqual(gen.parse_seq_spec("1-3,5", rows), [1, 2, 3, 5])
        self.assertEqual(gen.parse_seq_spec("5-3", rows), [3, 4, 5])
        self.assertEqual(gen.parse_seq_spec("2,2,2", rows), [2])
        with self.assertRaises(SystemExit):
            gen.parse_seq_spec("11", rows)

    def test_sequence_spec_from_csv(self):
        rows = [{"序号": str(index)} for index in range(1, 6)]
        csv_path = self.out / "已打印序号.csv"
        csv_path.write_text("序号\r\n2\r\n4\r\n", encoding="utf-8-sig")
        self.assertEqual(gen.parse_seq_spec(str(csv_path), rows), [2, 4])

    def test_batches_split_with_sequence_range_names(self):
        self.generate("--batch-size", "2")
        batches = sorted((self.out / "批次").glob("*.pdf"))
        self.assertEqual([item.name for item in batches],
                         ["批次_0001-0002.pdf", "批次_0003-0003.pdf"])
        self.assertIn(b"/Count 2", batches[0].read_bytes())
        self.assertIn(b"/Count 1", batches[1].read_bytes())
        self.assertFalse((self.out / "标签_打印.pdf").exists(), "分批时不应同时留整份 PDF")

    def test_mark_printed_updates_manifest(self):
        self.generate()
        gen.main(["--out", str(self.out), "--mark-printed", "1-2", "--batch-label", "批次01"])
        rows = gen.read_manifest(self.out)
        self.assertEqual([row["打印状态"] for row in rows], ["已打印", "已打印", "未打印"])
        self.assertEqual(rows[0]["批次"], "批次01")
        self.assertTrue(rows[0]["打印时间"])

    def test_mark_is_idempotent_and_keeps_other_rows(self):
        self.generate()
        gen.main(["--out", str(self.out), "--mark-printed", "2"])
        gen.main(["--out", str(self.out), "--mark-printed", "2"])
        rows = gen.read_manifest(self.out)
        self.assertEqual(sum(1 for row in rows if row["打印状态"] == "已打印"), 1)

    def test_unmark_clears_stamp(self):
        self.generate()
        gen.main(["--out", str(self.out), "--mark-printed", "1"])
        gen.main(["--out", str(self.out), "--unmark", "1"])
        row = gen.read_manifest(self.out)[0]
        self.assertEqual(row["打印状态"], "未打印")
        self.assertEqual(row["打印时间"], "")

    def test_progress_survives_regeneration(self):
        self.generate()
        gen.main(["--out", str(self.out), "--mark-printed", "1"])
        self.generate()
        rows = gen.read_manifest(self.out)
        self.assertEqual(rows[0]["打印状态"], "已打印", "重新生成不应丢失打印进度")

    def test_only_unprinted_outputs_remaining_and_keeps_sequence(self):
        self.generate()
        gen.main(["--out", str(self.out), "--mark-printed", "1-2"])
        self.generate("--only-unprinted")
        pdf = (self.out / "标签_打印_剩余.pdf").read_bytes()
        self.assertIn(b"/Count 1", pdf)
        rows = gen.read_manifest(self.out)
        self.assertEqual(len(rows), 3, "清单仍应保留全部标签")
        self.assertEqual(rows[2]["序号"], "3")
        self.assertIn(b"(" + rows[2]["财政编号"].encode() + b") Tj", pdf)
        self.assertFalse((self.out / "标签_打印.pdf").exists(), "剩下未打印时不应留整份 PDF")

    def test_limit_does_not_renumber(self):
        self.generate("--limit", "1")
        pdf = (self.out / "标签_打印.pdf").read_bytes()
        self.assertIn(b"/Count 1", pdf)
        rows = gen.read_manifest(self.out)
        self.assertEqual([row["序号"] for row in rows], ["1", "2", "3"])

    def test_checklist_html_contains_codes_and_progress(self):
        self.generate()
        html = (self.out / "打印核对表.html").read_text(encoding="utf-8")
        for row in gen.read_manifest(self.out):
            self.assertIn(row["财政编号"], html)
        self.assertIn("导出已打印序号 CSV", html)
        self.assertIn("mark-printed", html)

    def test_status_mode_needs_no_source(self):
        self.generate()
        code = gen.main(["--out", str(self.out), "--status"])
        self.assertEqual(code, 0)
        self.assertTrue((self.out / "打印进度.txt").exists())


class EndToEndTest(unittest.TestCase):
    def test_fixture_produces_expected_files(self):
        out = ROOT / "tests" / ".tmp" / "labels_e2e"
        code = gen.main([
            "--source", str(ROOT / "tests" / "fixtures" / "assets-source.csv"),
            "--out", str(out), "--label-size", "50x30",
        ])
        self.assertEqual(code, 0)
        for name in ["标签_打印.pdf", "标签清单.csv", "异常_空编号.csv",
                     "异常_重复编号.csv", "异常_编号不可用.csv", "生成报告.txt"]:
            self.assertTrue((out / name).exists(), f"缺少 {name}")
        manifest = (out / "标签清单.csv").read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(len(manifest), 2, "1 行表头 + 1 张标签")
        self.assertIn("3101010001", manifest[1])
        self.assertEqual(len(list((out / "qr").iterdir())), 1)

    def test_include_duplicates_adds_labels(self):
        out = ROOT / "tests" / ".tmp" / "labels_dup"
        gen.main([
            "--source", str(ROOT / "tests" / "fixtures" / "assets-source.csv"),
            "--out", str(out), "--include-duplicates",
        ])
        manifest = (out / "标签清单.csv").read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(len(manifest), 4, "1 行表头 + 3 张标签")


if __name__ == "__main__":
    unittest.main()
