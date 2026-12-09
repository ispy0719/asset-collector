# 打包「资产盘点汇总工具」为单文件 Windows EXE
# 用法：在项目根目录执行  powershell -ExecutionPolicy Bypass -File tools/build_exe.ps1
# 前置：需要一个带 tkinter / openpyxl / Pillow / qrcode / PyInstaller 的完整 Python。
#   默认用 D:\Python313\python.exe，可用 -Python 参数覆盖。

param(
    [string]$Python = "D:\Python313\python.exe"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path $Python)) {
    Write-Error "找不到 Python：$Python（用 -Python 指定完整解释器路径）"
}

Write-Host "使用 Python：$Python"
& $Python -c "import tkinter, openpyxl, PIL, qrcode, PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Error "该 Python 缺少依赖，请先安装：python -m pip install openpyxl Pillow qrcode pyinstaller"
}

$dist = "out/exe/release"
$icon = "tools/assets/app.ico"
if (-not (Test-Path $icon)) {
    Write-Error "缺少图标 $icon（先执行：python tools/make_icon.py）"
}
# --add-data 的来源路径按 spec 所在目录解析，必须用绝对路径。
$iconAbs = (Resolve-Path $icon).Path
Write-Host "开始打包到 $dist ..."
& $Python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name "资产盘点汇总工具" `
    --icon $iconAbs `
    --add-data "$iconAbs;assets" `
    --distpath $dist `
    --workpath "out/exe/build" `
    --specpath "out/exe" `
    --hidden-import openpyxl --hidden-import openpyxl.cell._writer `
    --hidden-import qrcode --hidden-import qrcode.image.pil `
    --hidden-import PIL._tkinter_finder `
    --collect-submodules openpyxl `
    --collect-submodules qrcode `
    "tools/export_merge_excel_gui.py"

if ($LASTEXITCODE -ne 0) {
    Write-Error "打包失败"
}

$exe = Join-Path $dist "资产盘点汇总工具.exe"
Copy-Item $exe "out/资产盘点汇总工具.exe" -Force
Write-Host ""
Write-Host "打包完成：$(Resolve-Path 'out/资产盘点汇总工具.exe')"
Write-Host "可直接拷贝这个 exe 到其他 Windows 电脑双击使用（无需安装 Python）。"
