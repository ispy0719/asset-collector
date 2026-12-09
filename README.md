# 资产盘点扫码器（uni-app x 三端）

离线扫码拍照采集器：导入资产清单（按源表真实表头，二维码可选） → 扫二维码读取财政编号 → 显示并修改常用字段 → 拍照 → 导出 ZIP 并自选发送方式 → 电脑端合并。

覆盖平台：Android、iOS、HarmonyOS NEXT（uni-app x 一套代码）。

## 快速开始（新机器首次）

### 0. 前置依赖

| 用途 | 组件 | 本机实测通过的版本 | 是否必需 |
| --- | --- | --- | --- |
| 静态检查 + 全部测试 | Node.js | v22.23.4（≥ 18） | 必需 |
| 导入 CSV / 标签 / 合并脚本 | Python | 3.13.14（≥ 3.10） | 必需 |
| 编译 uni-app x 工程、产出 HAP | HBuilderX（需带 `launcher-harmony` 插件） | 5.38.2026113003 | 仅构建 App |
| ArkTS 编译与签名 | DevEco Studio + HarmonyOS SDK | 26.0.1.450 / SDK 26.0.1.130（API 26） | 仅构建 App |

HBuilderX 和 DevEco 只决定「能不能出包」，不影响跑测试。只想改逻辑、跑用例，装 Node + Python 就够。

两个工具装好后，脚本靠环境变量找它们（不设就会报「找不到目录」，不再回退到某台机器的写死路径）：

```bash
setx HBUILDERX_HOME "D:\Apps\HBuilderX"
setx DEVECO_HOME    "D:\Program Files\Huawei\DevEco Studio"
```

`launcher-harmony` 不是 HBuilderX 标准版自带，首次执行鸿蒙编译时才会下载；重装 HBuilderX 后要重新装一次：

```bash
"<HBuilderX 安装目录>/cli.exe" installPlugin --name launcher-harmony
```

### 1. 克隆并装依赖

```bash
git clone https://github.com/ispy0719/asset-collector.git
cd asset-collector
npm install

# Python 依赖装进仓库内的虚拟环境，不污染系统 Python
python -m venv .venv
.venv/Scripts/activate           # Windows cmd
# source .venv/Scripts/activate  # Windows bash / Git Bash
# source .venv/bin/activate      # macOS / Linux
python -m pip install -r requirements.txt
```

**`npm run verify` 用的是 PATH 里的 `python`**，所以要先激活 venv 再跑测试；没激活时 `npm run test:py` 会因为缺 `qrcode` / `openpyxl` 报 `ModuleNotFoundError`。不想激活也可以，装到系统 Python 里同样能跑。

`out/`、`node_modules/`、`unpackage/`、`.venv/` 都没有入库，clone 下来是干净的源码树，**所有产物都要本地重新生成**（换机器后 `out/` 里不会有现成的标签图、导入 CSV 和 HAP）。

### 2. 先验证环境

```bash
npm run verify   # 静态检查 + 全部 Vitest + 全部 Python 用例
```

干净检出（还没有 `out/`）时的正常结果（数字仅为示例，会随用例增减变化，以实际输出为准）：

```text
checked 28 .uts, 10 .uvue, failures: 0
Test Files  23 passed | 1 skipped (24)
     Tests  全部通过（少量 skip 为依赖真实台账的用例）
Ran 53 tests ... OK
```

跳过的用例都依赖真实台账（`real-import` 一组、`e2e-merge` 的真实台账套），`out/import/资产清单_导入.csv` 生成后会自动开始跑；22 列无二维码原始台账另有独立的恒跑用例，干净检出也会覆盖。其余用例必须全绿，不全绿就别急着构建，先看报错。

### 3. 生成采集要用的数据

```bash
# 源表 → App 导入用 CSV（跟随源表真实表头；顺带出待补编号 / 重复编号 / 导入报告）
python tools/make_import_csv.py --source "信息资产（新）xlsx(1).xlsx" --out out/import

# 按财政编号批量出二维码标签（含 PDF、核对表、打印进度）
python tools/gen_qrcode_labels.py --source "信息资产（新）xlsx(1).xlsx" --out out/labels
```

`--source` 支持 `.xlsx` 和 `.csv`；写 xlsx 需要 openpyxl，写 csv 只要标准库。

### 4. 出安装包（可选）

```bash
python tools/build_harmony_hap.py            # 一次性构建，产物在 out/harmony-build/，约 13.2 MB 未签名 HAP
```

产物 `out/hap/资产盘点扫码-0.1.0-unsigned.hap`。**未签名装不上真机**。

签名分两步（本机实测可行，勿用 `--sign`）：
1. 在 DevEco Studio 打开 `out/harmony-build/` 工程，用华为账号 + 真机「自动生成签名」，
   证书/私钥/描述文件会落到 `~/.ohos/config/`，工程的 `build-profile.json5` 里会出现 `app.signingConfigs`。
2. 用 DevEco 自带的 `hap-sign-tool.jar` 直签已打包的未签名 HAP（命令行 hvigor 拿不到 DevEco 的解密口令，
   直接跑 `assembleHap` 会在 SignHap 报 11014003）。命令示例、口令解密与 `hdc install` 安装步骤见
   [docs/鸿蒙构建说明.md](docs/鸿蒙构建说明.md) 第五节。

构建原理、模板选择等三个已知坑也都在 [docs/鸿蒙构建说明.md](docs/鸿蒙构建说明.md)。

**Android APK：已本地产出** —— `out/apk/资产盘点扫码-0.1.0.apk`（114 MB）。
包名 `cn.shanghai.xiangshan.assetcollect`、versionCode 100、minSdk 24 / targetSdk 36、
arm64-v8a + armeabi-v7a、自有证书 `out/android/asset-collector.jks`（别名 `assetinventory`）。
装机、启动与功能项尚待在安卓真机确认，必测清单见 **[docs/安卓打包说明.md](docs/安卓打包说明.md)**。

打包走的是离线链路（不需要 DCloud 账号）：
`HBuilderX cli publish app-android --type appResource` 出 Kotlin/资源 →
`tools/build_android_apk.py` 套 DCloud 原生工程模板 + Gradle 编译 + apksigner 校验。
脚本已内置 ABI 精简（剔除 x86，254 MB → 114 MB）、无用依赖裁剪与启动图标替换。

## 目录结构

```text
asset-collector/
  App.uvue  main.uts  pages.json  manifest.json  uni.scss
  core/        纯逻辑，全部可单测，不直接调用 uni.*
    csv.uts             RFC 4180 解析（BOM、引号逗号、引号换行、CRLF）
    sheet-import.uts    按文件内容分派 csv / xls / xlsx，自动跳过标题行找表头
    xlsx.uts            xlsx 解析（共享字符串、内联字符串、日期、稀疏单元格）
    xls.uts             老式 xls 解析（OLE2 复合文档 + BIFF8 记录）
    inflate.uts         DEFLATE 解压（RFC 1951，xlsx 必需）
    zip-read.uts        零依赖 ZIP 只读（中央目录、store/deflate）
    xml.uts             流式 XML 标签扫描与实体解码
    text.uts            换行归一化、Excel 日期序列号、格式串判定
    importer.uts        真实表头列模型、导入行号、空编号/重复编号异常
    matcher.uts         扫码结果提取与财政编号匹配（重复编号返回全部候选）
    fields.uts          只读/可编辑字段规则、变更记录生成
    store.uts           本地状态、人员代号校验、照片与变更追加
    session.uts         页面共享会话与状态序列化
    csv-export.uts      五个导出 CSV（UTF-8 BOM、RFC 4180 转义）
    photos.uts          照片命名与序号递增、图片后缀归一
    photo-save.uts      照片落盘：撞名跳号、批量保存失败回滚
    zip-store.uts       零依赖 ZIP 写入（method 0）与 UTF-8 编解码
    export-package.uts  导出包组装与 500 条自动拆包
    platform.uts        文件/分享/相机接口定义与导出编排
    view-models.uts     首页统计、候选行、记录行、字段行
    records-view.uts    记录筛选、人员代号校验
  platform/
    uni-adapters.uts    uni API → Promise 适配（唯一平台耦合层）
    persist.uts         状态读写与归档
    photo-store.uts     拍照后立即落盘
  pages/ index import scan asset records settings
  components/ AssetField CandidateRow SummaryBar
tools/make_import_csv.py  源表 → App 导入用 CSV（跟随真实表头，二维码可选），另出待补编号/重复编号清单（仅标准库 + openpyxl）
tools/make_sheet_fixtures.py  生成 xls/xlsx/zip 解析用的样本文件（xlwt + openpyxl + 手写 XML）
tools/merge_offline.py  电脑端合并脚本（仅标准库）
tools/export_merge_excel.py  多个导出包 → 校验并合并成带照片缩略图和二维码图片的 Excel 总表（openpyxl + Pillow + qrcode）
tools/export_merge_excel_gui.py  上述工具的图形界面版（tkinter），双击选文件即可，供打包 exe 使用
tools/build_exe.ps1  用 PyInstaller 把图形界面版打包成单文件 exe（其他电脑免装 Python）
tools/make_icon.py  生成应用图标 tools/assets/app.ico（Pillow 绘制；--variant checklist|camera|table 三种方案，改完重跑打包脚本即可换图标）
tools/gen_qrcode_labels.py  按财政编号批量生成二维码标签（qrcode + Pillow，PDF 自写）
tools/build_harmony_hap.py  命令行构建鸿蒙 HAP（编译 → 套模板 → hvigor assembleHap）
tools/verify_qr.mjs         用独立解码器 jsQR 回读二维码图片，核对内容
tests/                  260 个 Vitest 用例 + 53 个 Python 用例 + 1 个 jsdom 核对表用例
docs/                   设计文档、实施计划、使用说明、鸿蒙构建说明
requirements.txt        Python 侧第三方依赖（qrcode / Pillow / openpyxl）
```

## 本地验证

依赖安装见上文「快速开始」，这里只列命令：

```bash
npm run verify    # 静态检查 + 全部测试
npm run check     # 19 个 .uts 按 TS 解析、10 个 .uvue 脚本块解析、view 标签配对、路由文件存在
npm test          # 186 个用例（干净检出时 176 通过 + 10 个依赖真实台账的跳过）
npm run test:py   # 53 个用例（合并脚本 13 + 标签生成 29 + 导入文件生成 11）
npm run test:all  # 两个测试套件
npm run verify:qr -- out/labels                              # 回读二维码
npm run test:checklist -- out/labels/打印核对表.html          # jsdom 验证核对表交互
```

跨语言接缝（App 导出包 → Python 合并）有两套用例，同一组断言、同一套代码，只是基线数据不同：

| 套 | 基线 | 何时跑 |
| --- | --- | --- |
| 合成基线 | `tests/fixtures/assets-source.csv`（4 行，含空编号与一组重号） | 恒跑，干净检出也有覆盖 |
| 真实台账 | `out/import/资产清单_导入.csv`（1616 行） | 文件存在时自动跑，钉住 1616 行 / 1613 条漏采 |

合成基线那套的期望值全部从基线文件行数推算，不写死数字；写死数字只留在真实台账那套里当回归钉子。所以干净检出时它能验完整条链路，而不会因为数字对不上误报。

## 导入文件（采集前必做）

```bash
python tools/make_import_csv.py --source "<源表路径>/信息资产（新）.xlsx" --out out/import
```

产出 `out/import/资产清单_导入.csv`（表头跟随源表真实列：22 列无二维码的原始台账直接可用，不补列、不重排；UTF-8 BOM、RFC 4180）加三份清单：`待补编号.csv`、`重复编号.csv`、`导入报告.txt`。只有「财政编号」是必需列，缺「二维码」不再报错。

这份 CSV 同时是 App 的导入源和合并脚本的 `--baseline`，两边行号才对得上。脚本会回读自己写出的文件做校验（表头、行数、每行列数、BOM），校验不过直接以非 0 退出。

## 二维码标签

```bash
# 一次出整份 PDF
python tools/gen_qrcode_labels.py --source "<源表路径>/信息资产（新）.xlsx" --out out/labels

# 每 200 张一批，适合标签机分批打印
python tools/gen_qrcode_labels.py --source "..." --out out/labels --batch-size 200
```

产出：`标签_打印.pdf`（或 `批次/批次_0001-0200.pdf` 等）、`qr/*.png`、`标签清单.csv`（含打印状态/时间/批次）、`打印核对表.html`、`打印进度.txt`、三个异常清单、`标签_预览.png`、`生成报告.txt`。

- 二维码内容 = 财政编号原值，与标签上印的编号一致。
- 空编号不出标签；重复编号默认不出标签，只列清单待人工确认，确认后加 `--include-duplicates` 重跑。
- 试打用 `--limit 10`；换标签纸用 `--label-size 40x30`。

打印进度（避免重复打印或漏打）：

```bash
python tools/gen_qrcode_labels.py --out out/labels --mark-printed 1-200 --batch-label 批次_0001-0200
python tools/gen_qrcode_labels.py --out out/labels --unmark 1-200      # 打错了撤销
python tools/gen_qrcode_labels.py --out out/labels --status            # 只看进度
python tools/gen_qrcode_labels.py --source "..." --out out/labels --only-unprinted --batch-size 200
```

- 分批文件按**序号区间**命名，剩余批次不会和已打批次重名。
- 进度按**导入行号**保存在 `标签清单.csv` 里，重新生成不会丢。
- `--only-unprinted` 只出剩余标签，序号仍从 1 起算，不会跳号。
- `打印核对表.html` 可离线勾选、筛选、搜索，导出 `已打印序号.csv` 后直接丢给 `--mark-printed`。

合并脚本样例（使用仓库内合成数据，不含真实资产）：

```bash
python tools/merge_offline.py \
  --baseline tests/fixtures/assets-source.csv \
  --packages tests/fixtures/packages \
  --out tests/fixtures/merge_out
```

导出包一键转 Excel（多个 ZIP 校验合并，照片缩略图可点击看原图、二维码可扫）：

```bash
python tools/export_merge_excel.py \
  --packages 采集包1.zip 采集包2.zip \
  --out out/资产盘点汇总.xlsx
# 只给已采集的资产生成二维码：追加 --qr-only-collected
# 调整缩略图尺寸：--photo-size 120 --qr-size 80 --max-photos 8
# 不导出原图/不加图片超链接：追加 --no-originals
```

输出工作簿：`资产总表`（原列 +「照片」缩略图列 +「资产二维码」可扫图片列）、`校验报告`（空/重复编号、扫码不符、照片缺失、包间差异）、`冲突明细`、`清单外资产`、`变更记录`。合并取并集，字段冲突按最新包采用值并逐项标记，不静默覆盖。

表格样式：列宽按内容自动计算（取 95% 分位，个别超长值折行；`规格型号`、`备注` 等自由文本列上限 45，其余 30）；微软雅黑 10 号、深蓝表头、隔行浅色底纹、细边框；「已采集」绿色加粗，财政编号为空标浅红底；行高按实际内容定——有照片/二维码的行按图片高度，纯文字行按折行数（约 20 磅起），不再整表留大片空白；隐藏网格线、横向打印、表头逐页重复。

照片查看：表格里是该资产的缩略图横条（边长 `--photo-size` 可调），**点照片格即打开 `原图/` 文件夹看高清原图**。原图自动导出到 `--out` 同目录的 `原图/`（相对路径超链接，整个文件夹拷走仍可用）；不需要此功能加 `--no-originals`。

图片是**「放置在单元格中」的单元格图片**（rich value），不是浮动图片：筛选、隐藏行、排序时图片都跟着单元格一起走，不会出现「筛出 2 条却叠着一堆二维码」的情况。需要 Excel 365 / WPS 12 及以上；更老的版本会显示空白。想改回浮动图片可加 `--float-images`。

不定期盘点的照片控制：每个资产默认只保留**最近 2 次盘点**的照片（`--keep-batches`，0 为全部保留），连拍（相邻间隔 < `--batch-gap` 分钟，默认 30）算同一批不会被拆散；更早批次的照片不放进表格，并从 `原图/` 里删除（只删本工具产出的图片，原始 ZIP 不动）。`照片文件名` 列不再显示，照片以缩略图呈现。

打包成 EXE（其他 Windows 电脑双击即用，无需装 Python）：

```bash
powershell -ExecutionPolicy Bypass -File tools/build_exe.ps1
# 默认用 D:\Python313\python.exe；换解释器：-Python "C:\path\to\python.exe"
# 产物：out/资产盘点汇总工具.exe（单文件约 21 MB）
```

图形界面版双击打开后：添加 ZIP → 选输出位置 → 调缩略图/二维码尺寸 → 开始合并，日志区实时显示进度。exe 内已含 `--selftest` 自检模式，可用 `资产盘点汇总工具.exe --selftest out.xlsx 包1.zip 包2.zip` 无人值守验证打包结果。

## 已验证

- CSV 解析：BOM、引号内逗号/换行、CRLF、末尾空行、空单元格不 trim。
- 导入：按源表真实表头建列模型（22 列无二维码的原始台账直接可用）、导入行号从 2 起算、空编号与重复编号统计、只强制「财政编号」。
- 字段：14 个只读 + 9 个可编辑，改回原值不产生变更记录，只读字段写入报错。
- 照片命名：唯一编号 `编号_01.jpg`，重复编号追加资产编号或行号，序号不复用；磁盘已有同名文件时跳号，绝不覆盖。
- 一行可存多张照片（拍照 1 张 + 相册最多 9 张），详情页缩略图可全屏预览、可单张删除重拍；删光退回未采集。
- ZIP：手工写出的包能被 Python `zipfile.testzip()` 通过，二进制字节一致，中文文件名正常。
- 导出包：5 个 CSV + 照片；501 条采集自动拆成 500/1 两包，各包只带自己的行与照片。
- 导出发送：先全部落盘再让用户选通道（文件分享 / 文字分享 / 其他应用打开 / 复制路径 / 仅保存）；微信没出现在文件分享面板时仍有可用通道，ZIP 始终留在手机里可重试。
- 合并脚本：不同字段合并、同字段冲突不覆盖、同值不冲突、无照片记漏采、清单外汇总、同人取最新包、双人照片分目录不覆盖、支持 ZIP 包。
- 真实基准清单端到端：用 `信息资产（新）xlsx(1).xlsx` 导出的 1616 行 CSV 跑过合并，输出 1616 行、列数按基准清单真实表头追加采集列，列序未错位；22 列无二维码台账另有恒跑用例。
- 导入文件生成：真实表 1616 行 → 1254 条有效编号、去重 1247 个、空编号 362 行、重复 6 组 13 行，与标签脚本统计逐项一致；回读校验通过。
- 真实文件导入回归：把生成的 `资产清单_导入.csv` 直接喂给 App 的 `parseCsv` + `buildImport`，1616 行全部导入、每行字段数等于真实表头列数、异常统计与标签脚本一致、首行行号 2、末行 1617。
- 跨语言全链路演练：用 App 自己的 `buildExportPackages` 把真数据打成 ZIP（含 3 张照片、1 处字段修改），交给 `merge_offline.py` 合并 → 1616 行、3 条已采集、修改值落到正确行、1613 条进漏采清单、照片落到 `照片库/A`、行号与导入行号一致。这条链路不再靠人工假设。
- 导出包转 Excel：真实两份导出包（`资产采集_XXK-mr_20261209_1217/1218.zip`）跑 `export_merge_excel.py` → 1616 行 30 列、照片 4 张落到导入行号 675/797、二维码 1254 张（有编号的资产各一张），jsQR 回读二维码内容与财政编号一致；校验报告抓出空编号 724 条、重复编号 12 条。
- 照片点击放大：缩略图 120×120、原图 3000×4000 导出到 `原图/`（4 张共 9.3 MB）；drawing XML 注入 4 条 `hlinkClick` 外部链接，逐条指向对应原图相对路径（如 `原图/675_TY2017000056_01.jpg`），Excel/WPS 单击缩略图即可打开原图；文件可被 openpyxl 正常回读、XML 解析通过。
- EXE 打包：用 D:\Python313（PyInstaller 6.22）打单文件窗口版 `out/资产盘点汇总工具.exe`（约 21 MB）；双击弹窗正常、标题与按钮齐全；`--selftest` 模式跑真实两包 → 1616 资产、4 张照片、1258 张图片、原图导出、736 条校验问题，与直接跑 Python 完全一致，证明打包后依赖链完整、其他电脑免装 Python 可用。
- 盘点批次保留：构造同一资产三次盘点（11-01 两张、11-15 两张、12-09 三张）验证 → 只留最近两批 5 张、裁掉第一批 2 张且连拍不拆散；原图目录塞入旧图后重跑自动删除 1 个旧图、保留非图片文件；真实两包输出列数 30→29（去掉「照片文件名」列），照片与二维码图片完整。UI 新增「每个资产保留最近盘点次数」+「保留全部历史照片」开关，exe 已重打包并入自检通过。
- 静态检查：19 个 `.uts`、10 个 `.uvue` 脚本块全部可解析，`<view>` 标签配对，`pages.json` 声明的 6 个页面都存在。（这只能挡住低级语法错误，不等于 HBuilderX 编译通过。）
- 二维码标签：真实表 1616 行 → 1241 张标签，与表内统计一致（空 362、重复 6 组 13 行、编号不可用 0）；1241 张 PNG 用独立解码器 jsQR 逐张回读，内容与清单 100% 一致；PDF 每页 MediaBox 等于 50×30mm，内嵌图像字节与二维码矩阵一致，xref 偏移逐项校验通过；二维码实际边长 20.65–21.77mm（模块按 4 舍 5 入取整，避免取整丢格导致偏小）。
- 打印进度：按 200 张一批拆成 7 个批次共 1241 页；回填 1-200 后进度 16.1%、下一张 201；再跑 `--only-unprinted` 输出 1041 页且首页就是第 201 张、不含已打的第 1 张；重新生成不覆盖已打印状态；`--limit` 与 `--only-unprinted` 都不改序号。
- 核对表交互：jsdom 真实执行页面脚本，1241 行渲染、勾选写 localStorage、只看未打印、按编号搜索定位、批量标记、计数同步全部通过。

## 构建状态

已实测的和没跑过的一律分开写，不把没跑过的当成能用的。

| 目标 | 状态 | 依据 / 阻塞点 |
| --- | --- | --- |
| 鸿蒙 HAP（未签名） | ✅ 已产出 | `out/hap/资产盘点扫码-0.1.0-unsigned.hap`，13.5 MB，88 条目，含 xls/xlsx 导入模块，bundleName `uni.uniappx.aef491b`，minAPI 14 / targetAPI 20，权限 CAMERA + INTERNET |
| 鸿蒙 HAP（已签名） | ✅ 已产出并校验 | `out/hap/资产盘点扫码-0.1.0-signed.hap`，13.6 MB。`hap-sign-tool.jar` 直签，`verify-app` 通过：摘要校验 true、权限签名成功、证书链有效（调试证书有效期 14 天）。安装：`hdc install "out/hap/资产盘点扫码-0.1.0-signed.hap"` |
| uni-app x 编译 | ✅ 通过 | HBuilderX 5.38 编译器 VDOM 模式，产物 import `@dcloudio/uni-app-x-runtime`，套 `project-x.zip` 模板 |
| 鸿蒙真机安装 | ✅ 已验证 | 已签名包装进 ALN-AL10（OpenHarmony 7.0.0.111 / API 26）并正常启动。当前签名包用 `hap-sign-tool.jar` 直签，见 [docs/鸿蒙构建说明.md](docs/鸿蒙构建说明.md) 第五节 |
| 扫码 / 拍照 / 导出发送 | ⚠️ 部分验证 | 生成 ZIP、手动编号查资产均已通过；系统分享面板在鸿蒙上不显示微信（已改为多通道发送，待真机复验）；扫码要真二维码、拍照要按快门，需人工过一次 |
| Android APK | ✅ 已产出、待真机验证 | `out/apk/资产盘点扫码-0.1.1-signed.apk`（113.9 MB，versionCode 101）。离线打包：**HBuilderX 5.38 编译器**（装在 `D:\Apps\HBuilderX538`，升级器已禁用）+ `tools/build_android_apk.py` 走 DCloud 5.38 SDK 模板 Gradle 构建，apksigner 校验签名与自有证书一致（SHA-256 `2dfc004e...`）。首版 0.1.0 用 5.39 编译器、运行时为 5.38，真机上打开即闪退；已定位为编译产物与运行时版本错配并改用 5.38 重编 |
| iOS IPA | ❌ 无法产出 | Windows 环境 + 无 Apple 证书，需 macOS 或云打包 |

编译期踩到的坑已经修完并有记录（`.uvue` 只支持 class 选择器不支持 `page {}`、bundleName 必须三段、编译产物必须放 `resfile/uni-app-x/apps/HBuilder/www/`、改过 `build-profile.json5` 后必须删 `entry/build`），细节见 `docs/鸿蒙构建说明.md`。

Android 真机检查可用 `tools/device_check.ps1`：手机插 USB 并允许调试后运行
`powershell -ExecutionPolicy Bypass -File tools\device_check.ps1`，自动逐台打印型号/安卓版本/ABI、
装包、启动、截首屏、抓 logcat，证据存 `out\device-test\<序列号>\`。

装上真机后仍要看的三件事：
1. uvue 组件的运行时行为：`v-model`、`:disabled`、`@click.stop`、`switch @change` 的事件载荷在真机上的实际表现（编译通过不等于行为正确）。
2. 鸿蒙上的 `chooseFile` 能否正常拿到 CSV 路径 —— Android 只回 `tempFiles[].path`、`extension` 过滤仅鸿蒙生效，这两条差异代码已兼容，但没真机验证过。
3. 拍照落盘与大图 ZIP 打包在低端机上的耗时和内存表现。

### 已按官方文档核对并修正的平台接口

查的是 uni-app x 官方 API 文档（doc.dcloud.net.cn/uni-app-x），不是凭记忆：

| 接口 | 文档结论 | 代码处置 |
| --- | --- | --- |
| `uni.getFileSystemManager()` | app 端可用，部分方法（`access`/`readFile`/`writeFile`/`unlink`）标注 HarmonyOS 起 HBuilderX 4.51 | 继续使用；无鸿蒙专属分支 |
| `readFile` 返回 `data` | 类型是 `string \| ArrayBuffer`（Android 4.31 / iOS 4.61 起支持二进制），不传 `encoding` 才返回 ArrayBuffer | 回调按联合类型接收，读后 `as ArrayBuffer` 转字节数组 |
| `uni.shareWithSystem({ type:'file', filePaths })` | 支持 Android 4.33 / iOS 4.33 / **HarmonyOS 4.61** | 鸿蒙分享要求 HBuilderX ≥ 4.61；低于此版本需升级 |
| 分享取消错误码 `1310600` | 官方错误码表：1310600 取消分享，1310606 文件不存在 | 取消转成 `SHARE_CANCELLED:` 前缀（可重试、不报错），其余按失败上报并保留 ZIP |
| `uni.chooseFile` | Android 4.51 / iOS 4.61 / HarmonyOS 4.61；**Android 不返回 `tempFilePaths`**，只能读 `tempFiles[].path`；`extension` 后缀过滤**仅 Harmony 生效** | 两种返回都读，谁有值用谁；选完再自己校验 `.csv` 后缀，非 CSV 直接提示 |
| `uni.env.USER_DATA_PATH` | 存在，即应用沙箱「用户文件目录（files）」 | 作为 `sandboxRoot()` 使用 |

上一版代码有三处真实缺陷，已修并有测试覆盖：用户取消分享被当成导出失败（现在区分取消与失败）；安卓上 `tempFilePaths` 为空导致“没有拿到文件路径”（现在回退到 `tempFiles[].path`）；鸿蒙系统分享面板里微信不接收 zip 文件（现在改为导出后自选多通道发送，压缩包保持 ZIP、不换 RAR）。

## 数据与隐私

- 全部数据只写 App 沙箱，不联网、不上传、不接微信 SDK。
- 导出的 ZIP 由用户自己选择通道发送（系统分享 / 文字 / 其他应用打开 / 复制路径）；电脑端合并脚本只在本地读写。
- 仓库内 `tests/fixtures` 全部是合成数据，未包含真实资产清单。
