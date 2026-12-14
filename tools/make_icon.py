#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成「资产盘点汇总工具」的应用图标（tools/assets/app.ico）。

用法：
    python tools/make_icon.py             # 生成默认方案「清单勾选」
    python tools/make_icon.py --variant camera
    python tools/make_icon.py --preview out/_icon   # 另外导出各尺寸预览图供挑选

图标与表格样式同色系（表头深蓝 305496）。Windows 图标需要 256~16 多个尺寸；
16/32 像素下细节会糊，所以小尺寸用简化图形单独绘制，而不是直接缩小大图。
依赖：Pillow。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw
except ImportError:
    sys.exit("缺少 Pillow：请先执行 python -m pip install -r requirements.txt")

SIZES = (256, 128, 64, 48, 32, 16)
ICON_NAME = "app.ico"

BLUE_TOP = (78, 125, 210)
BLUE_BOTTOM = (36, 66, 138)
# 底色主题：v1 与 v2 两个包同时装在手机上时要一眼分得开，除图形不同外底色也换一套。
PALETTES = {
    "blue": ((78, 125, 210), (36, 66, 138)),    # 默认，与表格深蓝同色系
    "teal": ((46, 170, 158), (12, 92, 96)),     # 青绿
    "amber": ((232, 160, 62), (166, 94, 20)),   # 琥珀
}
_BG_TOP, _BG_BOTTOM = PALETTES["blue"]
GREEN = (34, 165, 91)
WHITE = (255, 255, 255)
SHEET_LINE = (186, 199, 226)
SHEET_THUMB = (214, 224, 245)
NAVY = (27, 46, 92)
GRID_LINE = (214, 224, 245)


def _mix(a: tuple[int, ...], b: tuple[int, ...], t: float) -> tuple[int, ...]:
    return tuple(int(a[i] + (b[i] - a[i]) * t + 0.5) for i in range(3))


def background(size: int, radius_ratio: float = 0.22) -> Image.Image:
    """圆角方形渐变底（默认蓝色，可由 --palette 换主题）。"""
    strip = Image.new("RGB", (1, size))
    for y in range(size):
        strip.putpixel((0, y), _mix(_BG_TOP, _BG_BOTTOM, y / max(1, size - 1)))
    gradient = strip.resize((size, size))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=int(size * radius_ratio), fill=255)
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    image.paste(gradient, (0, 0), mask)
    return image


def badge(draw: ImageDraw.ImageDraw, size: int, cx: float, cy: float, r: float) -> None:
    """绿色圆形勾选角标，带白色描边。"""
    cx, cy, r = cx * size, cy * size, r * size
    ring = max(1, r * 0.16)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=WHITE)
    draw.ellipse((cx - r + ring, cy - r + ring, cx + r - ring, cy + r - ring), fill=GREEN)
    width = max(1, int(r * 0.34))
    points = [((cx - r * 0.42) * 1, cy + r * 0.02), (cx - r * 0.12, cy + r * 0.34), (cx + r * 0.44, cy - r * 0.32)]
    draw.line(points, fill=WHITE, width=width, joint="curve")
    for px, py in (points[0], points[-1]):
        draw.ellipse((px - width / 2, py - width / 2, px + width / 2, py + width / 2), fill=WHITE)


def variant_checklist(size: int) -> Image.Image:
    """清单 + 绿色勾：盘点清单被逐项确认。"""
    image = background(size)
    draw = ImageDraw.Draw(image)
    s = size
    if size >= 48:
        draw.rounded_rectangle((0.25 * s, 0.19 * s, 0.79 * s, 0.87 * s), radius=0.07 * s,
                              fill=(16, 30, 70, 110))
        draw.rounded_rectangle((0.21 * s, 0.14 * s, 0.75 * s, 0.84 * s), radius=0.07 * s, fill=WHITE)
        for cy in (0.31, 0.47, 0.63):
            draw.rounded_rectangle((0.28 * s, (cy - 0.055) * s, 0.38 * s, (cy + 0.055) * s),
                                   radius=0.02 * s, fill=SHEET_THUMB)
            draw.rounded_rectangle((0.42 * s, (cy - 0.028) * s, 0.68 * s, (cy + 0.028) * s),
                                   radius=0.028 * s, fill=SHEET_LINE)
        badge(draw, s, 0.73, 0.75, 0.185)
    else:
        draw.rounded_rectangle((0.20 * s, 0.14 * s, 0.72 * s, 0.86 * s), radius=0.14 * s, fill=WHITE)
        badge(draw, s, 0.72, 0.74, 0.27)
    return image


def variant_camera(size: int) -> Image.Image:
    """相机 + 绿色勾：现场拍照留证。"""
    image = background(size)
    draw = ImageDraw.Draw(image)
    s = size
    if size >= 48:
        draw.rounded_rectangle((0.36 * s, 0.20 * s, 0.64 * s, 0.36 * s), radius=0.06 * s, fill=WHITE)
        draw.rounded_rectangle((0.10 * s, 0.30 * s, 0.90 * s, 0.84 * s), radius=0.12 * s, fill=WHITE)
        draw.rounded_rectangle((0.74 * s, 0.37 * s, 0.84 * s, 0.43 * s), radius=0.02 * s, fill=SHEET_THUMB)
        draw.ellipse((0.335 * s, 0.385 * s, 0.665 * s, 0.715 * s), fill=BLUE_BOTTOM)
        draw.ellipse((0.405 * s, 0.455 * s, 0.595 * s, 0.645 * s), fill=(150, 190, 245))
        draw.ellipse((0.435 * s, 0.485 * s, 0.505 * s, 0.555 * s), fill=WHITE)
        badge(draw, s, 0.76, 0.74, 0.17)
    else:
        draw.rounded_rectangle((0.10 * s, 0.30 * s, 0.90 * s, 0.84 * s), radius=0.2 * s, fill=WHITE)
        draw.ellipse((0.34 * s, 0.44 * s, 0.66 * s, 0.76 * s), fill=BLUE_BOTTOM)
        badge(draw, s, 0.74, 0.70, 0.27)
    return image


def variant_table(size: int) -> Image.Image:
    """表格 + 二维码：汇总表与资产标签。"""
    image = background(size)
    draw = ImageDraw.Draw(image)
    s = size
    if size >= 48:
        draw.rounded_rectangle((0.14 * s, 0.16 * s, 0.86 * s, 0.84 * s), radius=0.08 * s, fill=WHITE)
        draw.rounded_rectangle((0.14 * s, 0.16 * s, 0.86 * s, 0.36 * s), radius=0.08 * s, fill=SHEET_THUMB)
        draw.rectangle((0.14 * s, 0.28 * s, 0.86 * s, 0.36 * s), fill=SHEET_THUMB)
        for cy in (0.46, 0.58, 0.70):
            draw.rectangle((0.20 * s, (cy - 0.03) * s, 0.46 * s, (cy + 0.03) * s), fill=GRID_LINE)
            draw.rectangle((0.52 * s, (cy - 0.03) * s, 0.80 * s, (cy + 0.03) * s), fill=GRID_LINE)
        draw.rounded_rectangle((0.54 * s, 0.52 * s, 0.90 * s, 0.88 * s), radius=0.05 * s,
                              fill=WHITE)
        draw.rounded_rectangle((0.58 * s, 0.56 * s, 0.86 * s, 0.84 * s), radius=0.03 * s, fill=NAVY)
        for fx, fy in ((0.605, 0.585), (0.735, 0.585), (0.605, 0.715)):
            draw.rectangle((fx * s, fy * s, (fx + 0.08) * s, (fy + 0.08) * s), fill=WHITE)
            draw.rectangle(((fx + 0.025) * s, (fy + 0.025) * s, (fx + 0.055) * s, (fy + 0.055) * s), fill=NAVY)
    else:
        draw.rounded_rectangle((0.12 * s, 0.14 * s, 0.88 * s, 0.86 * s), radius=0.16 * s, fill=WHITE)
        draw.rounded_rectangle((0.48 * s, 0.50 * s, 0.90 * s, 0.92 * s), radius=0.12 * s, fill=NAVY)
        draw.rectangle((0.58 * s, 0.60 * s, 0.80 * s, 0.82 * s), fill=WHITE)
        draw.rectangle((0.64 * s, 0.66 * s, 0.74 * s, 0.76 * s), fill=NAVY)
    return image


VARIANTS = {
    "checklist": ("清单勾选", variant_checklist),
    "camera": ("相机留证", variant_camera),
    "table": ("表格二维码", variant_table),
}

# Android 启动图标各密度尺寸（像素），名称与 manifest 里 icons.android 的键一致。
ANDROID_DENSITIES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def render(variant: str) -> dict[int, Image.Image]:
    draw = VARIANTS[variant][1]
    images: dict[int, Image.Image] = {}
    for size in SIZES:
        # 大图先按 4 倍绘制再缩小，边缘更平滑；小尺寸本身就是简化图形，直接绘制。
        if size >= 64:
            images[size] = draw(size * 4).resize((size, size), Image.LANCZOS)
        else:
            images[size] = draw(size)
    return images


def export_android(variant: str, target_dir: Path) -> list[Path]:
    """导出 Android 启动图标（各密度 PNG），供云打包读取。"""
    draw = VARIANTS[variant][1]
    target_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for density, size in ANDROID_DENSITIES.items():
        image = draw(size * 4).resize((size, size), Image.LANCZOS)
        path = target_dir / "icon-{}.png".format(size)
        image.save(path, format="PNG")
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成应用图标")
    parser.add_argument("--variant", choices=sorted(VARIANTS), default="checklist")
    parser.add_argument("--palette", choices=sorted(PALETTES), default="blue",
                        help="底色主题，v1 用 teal 以便和 v2 的蓝底区分")
    parser.add_argument("--preview", help="把各尺寸预览图导出到此目录")
    parser.add_argument("--android-out", help="额外导出 Android 启动图标（各密度 PNG）到此目录")
    args = parser.parse_args(argv)

    global _BG_TOP, _BG_BOTTOM
    _BG_TOP, _BG_BOTTOM = PALETTES[args.palette]

    assets = Path(__file__).resolve().parent / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    images = render(args.variant)
    ordered = [images[size] for size in SIZES]
    target = assets / ICON_NAME
    ordered[0].save(target, format="ICO", sizes=[(size, size) for size in SIZES],
                     append_images=ordered[1:])
    print("图标已生成：{}".format(target))

    if args.android_out:
        for path in export_android(args.variant, Path(args.android_out)):
            print("Android 图标：{}".format(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
