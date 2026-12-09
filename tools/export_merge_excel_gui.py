#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""资产盘点汇总工具（图形界面版）。

双击运行，选择采集导出的 ZIP 包（可多个），指定输出 xlsx 位置，
点击「开始合并」即可生成带照片缩略图和资产二维码的 Excel。
核心逻辑复用 export_merge_excel.py，本文件只负责界面与线程。

无需 Python 环境：由 PyInstaller 打包成 exe 分发。
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

# 兼容脚本运行与 PyInstaller 打包两种情形
try:
    from export_merge_excel import run as merge_run
except ImportError:  # 打包后同目录
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from export_merge_excel import run as merge_run


def icon_path() -> Path:
    """窗口图标：打包后从临时解包目录取（--add-data 放到 assets/），源码运行时取 tools/assets/。"""
    bundled = Path(getattr(sys, "_MEIPASS", "")) / "assets" / "app.ico"
    if getattr(sys, "_MEIPASS", "") and bundled.exists():
        return bundled
    return Path(__file__).resolve().parent / "assets" / "app.ico"


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("资产盘点汇总工具")
        self.geometry("760x560")
        self.minsize(680, 520)
        self.resizable(True, True)
        # 窗口左上角与任务栏图标（与 exe 文件图标同一张）；延迟再设一次，任务栏才会跟着更新。
        icon = icon_path()
        if icon.exists():
            try:
                self.iconbitmap(str(icon))
                self.after(250, lambda: self.iconbitmap(str(icon)))
            except tk.TclError:
                pass

        self.packages: list[str] = []
        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.worker: threading.Thread | None = None

        self._build_ui()
        self.after(120, self._drain_log)

    # -- 界面 ---------------------------------------------------------------
    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 6}

        header = ttk.Frame(self)
        header.pack(fill="x", **pad)
        ttk.Label(header, text="资产盘点汇总工具",
                  font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w")
        ttk.Label(header, foreground="#666",
                  text="选择采集导出的 ZIP 包，自动校验合并为带照片和二维码的 Excel").pack(anchor="w")

        # 文件选择区
        box = ttk.LabelFrame(self, text="① 选择导出包（可多选，支持 .zip 或已解压目录）")
        box.pack(fill="both", expand=False, **pad)

        list_frame = ttk.Frame(box)
        list_frame.pack(fill="both", expand=True, padx=8, pady=6)
        self.listbox = tk.Listbox(list_frame, height=6, selectmode="extended")
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        btn_row = ttk.Frame(box)
        btn_row.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(btn_row, text="添加 ZIP 文件", command=self.add_zips).pack(side="left")
        ttk.Button(btn_row, text="添加文件夹", command=self.add_folder).pack(side="left", padx=6)
        ttk.Button(btn_row, text="移除选中", command=self.remove_selected).pack(side="left")
        ttk.Button(btn_row, text="清空", command=self.clear_list).pack(side="left", padx=6)

        # 输出区
        out_box = ttk.LabelFrame(self, text="② 输出设置")
        out_box.pack(fill="x", **pad)
        out_row = ttk.Frame(out_box)
        out_row.pack(fill="x", padx=8, pady=8)
        ttk.Label(out_row, text="输出文件：").pack(side="left")
        self.out_var = tk.StringVar()
        ttk.Entry(out_row, textvariable=self.out_var).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(out_row, text="浏览…", command=self.choose_out).pack(side="left")

        # 选项区
        opt_box = ttk.LabelFrame(self, text="③ 选项")
        opt_box.pack(fill="x", **pad)
        opt_row = ttk.Frame(opt_box)
        opt_row.pack(fill="x", padx=8, pady=8)

        ttk.Label(opt_row, text="缩略图边长(px)：").pack(side="left")
        self.photo_var = tk.IntVar(value=120)
        ttk.Spinbox(opt_row, from_=48, to=200, increment=8, width=6,
                    textvariable=self.photo_var).pack(side="left", padx=(0, 14))

        ttk.Label(opt_row, text="二维码边长(px)：").pack(side="left")
        self.qr_var = tk.IntVar(value=72)
        ttk.Spinbox(opt_row, from_=40, to=200, increment=8, width=6,
                    textvariable=self.qr_var).pack(side="left", padx=(0, 14))

        self.export_original_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt_row, text="导出原图(可点击放大)",
                        variable=self.export_original_var).pack(side="left", padx=(0, 14))

        self.qr_all_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt_row, text="所有资产都生成二维码",
                        variable=self.qr_all_var).pack(side="left")

        # 第二批选项：不定期盘点时每个资产保留最近几次照片
        opt_row2 = ttk.Frame(opt_box)
        opt_row2.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Label(opt_row2, text="每个资产保留最近盘点次数：").pack(side="left")
        self.batches_var = tk.IntVar(value=2)
        self.batches_spin = ttk.Spinbox(opt_row2, from_=0, to=20, increment=1, width=6,
                                        textvariable=self.batches_var)
        self.batches_spin.pack(side="left", padx=(0, 6))
        self.keep_old_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt_row2, text="保留全部历史照片",
                        variable=self.keep_old_var,
                        command=self._toggle_batches).pack(side="left")
        ttk.Label(opt_row2, foreground="#888",
                  text="（更早批次照片不放进表格，并删除「原图」里的旧图）").pack(side="left", padx=(6, 0))

        # 操作按钮 + 进度
        action_row = ttk.Frame(self)
        action_row.pack(fill="x", **pad)
        self.start_btn = ttk.Button(action_row, text="开始合并", command=self.start)
        self.start_btn.pack(side="left")
        self.progress = ttk.Progressbar(action_row, mode="indeterminate")
        self.progress.pack(side="left", fill="x", expand=True, padx=10)

        # 日志区
        log_box = ttk.LabelFrame(self, text="运行日志")
        log_box.pack(fill="both", expand=True, **pad)
        self.log_text = tk.Text(log_box, height=8, wrap="word", state="disabled")
        log_scroll = ttk.Scrollbar(log_box, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        log_scroll.pack(side="right", fill="y", pady=8)

    # -- 文件操作 -----------------------------------------------------------
    def add_zips(self) -> None:
        paths = filedialog.askopenfilenames(
            title="选择采集导出包",
            filetypes=[("ZIP 压缩包", "*.zip"), ("所有文件", "*.*")],
        )
        for path in paths:
            if path not in self.packages:
                self.packages.append(path)
                self.listbox.insert("end", path)
        self._auto_out()

    def add_folder(self) -> None:
        path = filedialog.askdirectory(title="选择已解压的导出包目录")
        if path and path not in self.packages:
            self.packages.append(path)
            self.listbox.insert("end", path)
            self._auto_out()

    def remove_selected(self) -> None:
        for index in reversed(self.listbox.curselection()):
            self.listbox.delete(index)
            del self.packages[index]

    def clear_list(self) -> None:
        self.listbox.delete(0, "end")
        self.packages.clear()

    def _auto_out(self) -> None:
        if self.out_var.get().strip() or not self.packages:
            return
        first = Path(self.packages[0])
        base_dir = first.parent if first.is_file() else first
        self.out_var.set(str(base_dir / "资产盘点汇总.xlsx"))

    def choose_out(self) -> None:
        path = filedialog.asksaveasfilename(
            title="保存汇总 Excel",
            defaultextension=".xlsx",
            filetypes=[("Excel 工作簿", "*.xlsx")],
            initialfile="资产盘点汇总.xlsx",
        )
        if path:
            self.out_var.set(path)

    # -- 运行 ---------------------------------------------------------------
    def log(self, message: str) -> None:
        self.log_queue.put(message)

    def _drain_log(self) -> None:
        while True:
            try:
                message = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self.log_text.configure(state="normal")
            self.log_text.insert("end", message + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        self.after(120, self._drain_log)

    def start(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        if not self.packages:
            messagebox.showwarning("提示", "请先添加至少一个导出包。")
            return
        out_path = self.out_var.get().strip()
        if not out_path:
            messagebox.showwarning("提示", "请指定输出 Excel 路径。")
            return
        if not out_path.lower().endswith(".xlsx"):
            out_path += ".xlsx"
            self.out_var.set(out_path)

        photo_size = max(48, min(200, int(self.photo_var.get())))
        qr_size = max(40, min(200, int(self.qr_var.get())))
        qr_for_all = bool(self.qr_all_var.get())
        export_originals = bool(self.export_original_var.get())
        keep_batches = 0 if self.keep_old_var.get() else max(0, int(self.batches_var.get()))

        self.start_btn.configure(state="disabled")
        self.progress.start(12)
        self.log("开始处理，共 {} 个导出包…".format(len(self.packages)))

        self.worker = threading.Thread(
            target=self._work,
            args=(list(self.packages), Path(out_path), photo_size, qr_size,
                  qr_for_all, export_originals, keep_batches),
            daemon=True,
        )
        self.worker.start()

    def _toggle_batches(self) -> None:
        """勾选「保留全部历史照片」时禁用次数输入。"""
        state = "disabled" if self.keep_old_var.get() else "normal"
        self.batches_spin.configure(state=state)

    def _work(self, packages: list[str], out_path: Path, photo_size: int, qr_size: int,
              qr_for_all: bool, export_originals: bool, keep_batches: int) -> None:
        try:
            result = merge_run(
                [Path(p) for p in packages],
                out_path,
                photo_size,
                max_photos=6,
                qr_for_all=qr_for_all,
                qr_size=qr_size,
                export_originals=export_originals,
                keep_batches=keep_batches,
            )
            kinds: dict[str, int] = {}
            for issue in result["issues"]:
                kinds[issue["类型"]] = kinds.get(issue["类型"], 0) + 1
            summary = "、".join("{} {} 条".format(k, v) for k, v in sorted(kinds.items())) or "无"
            photo_count = sum(len(paths) for paths in result["photos"].values())
            self.log("完成：{} 个资产，{} 张照片，{} 条校验问题（{}），{} 条字段冲突".format(
                len(result["keys"]), photo_count, len(result["issues"]),
                summary, len(result["conflicts"])))
            if result.get("dropped_photos"):
                self.log("已按批次裁掉旧照片 {} 张，删除旧原图 {} 个".format(
                    result["dropped_photos"], result.get("removed_originals", 0)))
            self.log("输出文件：{}".format(out_path))
            if export_originals:
                self.log("原图目录：{}".format(out_path.parent / "原图"))
            self._finish(True, "合并完成", "已生成：\n{}\n\n{} 个资产，{} 张照片。".format(
                out_path, len(result["keys"]), photo_count))
        except Exception as exc:
            self.log("出错：{}".format(exc))
            self.log(traceback.format_exc())
            self._finish(False, "处理失败", str(exc))

    def _finish(self, ok: bool, title: str, message: str) -> None:
        def done() -> None:
            self.progress.stop()
            self.start_btn.configure(state="normal")
            if ok:
                messagebox.showinfo(title, message)
                if messagebox.askyesno("打开文件夹", "是否打开输出所在文件夹？"):
                    self._open_folder(Path(self.out_var.get()).parent)
            else:
                messagebox.showerror(title, message)
        self.after(0, done)

    @staticmethod
    def _open_folder(path: Path) -> None:
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]
        except Exception:
            pass


def _selftest(args: list[str]) -> int:
    """无窗口自检：用于验证打包后的 exe 依赖是否完整。

    用法：资产盘点汇总工具.exe --selftest <out.xlsx> <包1.zip> [包2.zip ...]
    成功写 out.xlsx 并返回 0；失败把错误写到同目录 selftest_error.txt 并返回 1。
    """
    out_path = Path(args[0])
    packages = [Path(p) for p in args[1:]]
    error_file = out_path.parent / "selftest_error.txt"
    try:
        result = merge_run(packages, out_path, 120, 6, True, 72, True)
        lines = [
            "自检成功",
            "资产数: {}".format(len(result["keys"])),
            "照片数: {}".format(sum(len(p) for p in result["photos"].values())),
            "校验问题: {}".format(len(result["issues"])),
            "冲突: {}".format(len(result["conflicts"])),
            "输出: {}".format(out_path),
        ]
        (out_path.parent / "selftest_ok.txt").write_text("\n".join(lines), encoding="utf-8")
        return 0
    except Exception:
        error_file.write_text(traceback.format_exc(), encoding="utf-8")
        return 1


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        raise SystemExit(_selftest(sys.argv[2:]))
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
