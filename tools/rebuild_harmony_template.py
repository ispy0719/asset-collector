#!/usr/bin/env python3
"""从历史鸿蒙工程目录重建 project-x.zip 模板。

HBuilderX 的 launcher-harmony 插件可能丢失，导致 build_harmony_hap.py 报
「缺少鸿蒙模板 project-x.zip」。本脚本从保留下来的历史工程目录提取干净的
工程骨架（排除依赖、构建缓存、旧产物），重新压成脚本期望的模板。

用法：
    python tools/rebuild_harmony_template.py <源工程目录> <输出zip路径>
"""

from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path


# 这些目录不进模板：依赖由 ohpm install 重建，构建缓存/旧产物必须清掉
EXCLUDE_DIRS = {"oh_modules", "build", "www", ".tmp", "node_modules"}
EXCLUDE_FILE_SUFFIX = (".log",)


def should_skip(rel: Path) -> bool:
    parts = rel.parts
    if any(p in EXCLUDE_DIRS for p in parts):
        return True
    return rel.name.endswith(EXCLUDE_FILE_SUFFIX)


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    src = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2]).resolve()
    if not src.is_dir():
        raise SystemExit(f"源工程目录不存在: {src}")
    out.parent.mkdir(parents=True, exist_ok=True)

    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
            root_path = Path(root)
            for name in files:
                full = root_path / name
                rel = full.relative_to(src)
                if should_skip(rel):
                    continue
                try:
                    zf.write(full, rel.as_posix())
                    count += 1
                except OSError as exc:
                    # 极少数超长路径读不了，跳过并在末尾汇总
                    print(f"  [跳过] {rel}: {exc}")
    print(f"模板已生成: {out}")
    print(f"打包文件数: {count}")
    print(f"大小: {out.stat().st_size / 1024 / 1024:.1f} MB")


if __name__ == "__main__":
    main()
