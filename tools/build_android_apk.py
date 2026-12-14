#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
uni-app x (VDOM 模式) Android 离线打包：从 DCloud 官方 SDK 模板产出可安装 APK。

前置条件（脚本会检查，不自动安装）：
  1. HBuilderX 5.38 与离线 SDK 版本一致（SDK 目录含 uniappxnativepackage）。
  2. 已用 CLI 生成本地打包资源：
       cli.exe publish app-android --type appResource --project <uni-app x 工程>
     产物在 <工程>/unpackage/resources/app-android/。
  3. JDK 17、Android SDK（platforms/android-36、build-tools/36.x）。

流程（每次都往一个全新的 --out 目录里从 SDK 干净复制，避免二次替换命中数不符）：
  复制 SDK/ + plugins/ + uniappxnativepackage/ -> <out>/android-build/
  （复制时直接跳过模板自带的 demo 应用与 demo Kotlin，不删任何东西）
  放入 assets/apps/<appid> 与 uniappx/src/main/java 下的 Kotlin 源码
  改 applicationId / version / DCLOUD_UNI_APPID / 启动 Activity / app_name / 权限
  生成测试签名证书，写 local.properties，执行 :app:assembleRelease
  apksigner 校验签名后把 APK 复制到 out/apk/

所有外部工具路径都可用命令行参数覆盖，默认落在 D 盘（用户约定）。
仅用于本地测试签名；正式发布请换成自己的证书与密码。
"""

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

if sys.platform == "win32":
    # 控制台是 GBK，日志文件按 UTF-8 更通用：混着用会把「复制」这类中文写成
    # GBK 字节，之后用 UTF-8 打开日志就是乱码，排查时容易误判成脚本崩了。
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(
                encoding="gbk" if _stream.isatty() else "utf-8",
                errors="replace",
                line_buffering=True,
            )
        except Exception:
            pass

DEFAULT_SDK = Path(r"D:\Apps\DCloud\uni-app-x-SDK-5.38")
DEFAULT_JDK = Path(r"D:\Apps\jdk-17")
DEFAULT_ANDROID_SDK = Path(r"D:\Apps\Android\Sdk")
DEFAULT_GRADLE_HOME = Path(r"D:\Apps\Gradle\user-home")
GRADLE_VERSION = "8.14.3"
DEFAULT_GRADLE_DIST = Path(r"D:\Apps\Gradle\gradle-8.14.3")
GRADLE_ZIP_URL = "https://mirrors.cloud.tencent.com/gradle/gradle-8.14.3-bin.zip"

APPID = "__UNI__AEF491B"
# 身份项允许用环境变量覆盖，变量名与 v2 仓库保持一致（ASSET_*），两个仓库同一套习惯：
#   ASSET_APPLICATION_ID / ASSET_APP_NAME / ASSET_VERSION_CODE
# 出「v1 独立版」与 v2 并存时用：ASSET_APPLICATION_ID=...assetcollect.v1
#   ASSET_APP_NAME=资产盘点v1 ASSET_VERSION_CODE=201
# 注意：VERSION_NAME 不能这样改——脚本会校验它和 core/version.uts、manifest.json 三处一致。
APPLICATION_ID = os.environ.get("ASSET_APPLICATION_ID", "cn.shanghai.xiangshan.assetcollect")
APP_NAME = os.environ.get("ASSET_APP_NAME", "资产盘点扫码")
VERSION_NAME = "0.3.5"
VERSION_CODE = os.environ.get("ASSET_VERSION_CODE", "125")
# 默认只打真机需要的两个 ABI；环境变量 ANDROID_ABIS 可覆盖（逗号分隔），
# 排查问题时用 ANDROID_ABIS=x86_64 打模拟器包。
_ABIS = [a.strip() for a in os.environ.get("ANDROID_ABIS", "arm64-v8a,armeabi-v7a").split(",") if a.strip()]
ABI_FILTERS_LITERAL = ", ".join(f"'{a}'" for a in _ABIS)
KEYSTORE_NAME = "asset-collector.jks"
KEY_ALIAS = "assetinventory"
# 正式签名证书在 out/android/asset-collector.jks，口令存放在同目录 .certpass。
# 口令不进版本库（out/ 已 gitignore）；读不到时退回本地测试口令。
_OWN_KEYSTORE = Path(__file__).resolve().parent.parent / "out" / "android" / KEYSTORE_NAME
_CERTPASS_FILE = _OWN_KEYSTORE.parent / ".certpass"
KEY_PASS = (_CERTPASS_FILE.read_text(encoding="utf-8").strip()
            if _CERTPASS_FILE.exists() else "assetcollector")

# Gradle 官方 bin 包约 130 MB，小于这个数一定是没下完整
GRADLE_MIN_BYTES = 64 * 1024 * 1024


@dataclass
class BuildEnv:
    """一次构建用到的全部路径，集中传入，避免函数里散落硬编码常量。"""

    sdk_root: Path
    project: Path
    out: Path
    jdk: Path
    android_sdk: Path
    gradle_dist: Path
    gradle_home: Path


def replace(path: Path, old: str, new: str, expected: int = 1) -> None:
    """按原文件换行符做精确替换，命中数不符直接报错，避免静默改坏。"""
    raw = path.read_bytes()
    nl = "\r\n" if b"\r\n" in raw else "\n"
    text = raw.decode("utf-8")
    o = old.replace("\n", nl)
    n = new.replace("\n", nl)
    count = text.count(o)
    if count != expected:
        raise SystemExit(
            f"替换失败 {path}: 期望 {expected} 处，实际 {count} 处\n  片段: {old[:80]!r}"
        )
    path.write_bytes(text.replace(o, n).encode("utf-8"))


# SDK 模板里自带的 demo 应用资源与 demo Kotlin，构建前必须让位给真实产物。
# 做法是「复制时就不带它们」，而不是复制完再删——本机沙箱对单次 >50 个文件的
# 批量删除有硬守卫（SAFE_DELETE_BULK_CONFIRM_REQUIRED），一旦命中会直接杀掉
# 整个进程、连异常都不抛，日志里只剩一行守卫提示，极难排查。
SKIP_IN_TEMPLATE = (
    Path("uniappx/src/main/assets/apps"),
    Path("uniappx/src/main/java"),
)


def _skip_template_demo(root: Path):
    """给 copytree 用的 ignore：跳过模板 demo 资源，从源头避免删目录。"""
    base = Path(root).resolve()  # copytree 传进来的 dirpath 是绝对路径，根基必须同样 resolve

    def _ignore(dirpath: str, names: list[str]) -> set[str]:
        rel = Path(dirpath).resolve().relative_to(base)
        return {n for n in names if (rel / n) in SKIP_IN_TEMPLATE}

    return _ignore


# 本项目用不到的 SDK：推送（getui）、直播播放器（qiniu）、地图（amap）、内存检测。
# ads-lite 不能删：SDK/libs 里的 uniad-hw-release.aar 引用了 hiad_* 资源，
# 删掉会直接 AAPT 报「resource dimen/hiad_18_dp not found」。
TRIM_MARKERS = (
    "com.getui:gtc-dcloud",
    "com.getui:gtsdk",
    "com.qiniu:qplayer2-core",
    "com.squareup.leakcanary",
    "com.amap.api:3dmap-location-search",
)

# Android 各密度启动图标的目标边长
ICON_SIZES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}


def trim_dependencies(gradle: Path) -> None:
    """删掉 build.gradle 里本项目用不到的 implementation 行。

    注意：LeakCanary 不只在 app/build.gradle 里，SDK 的 uniappx 模块也声明了它。
    漏掉任何一处，release 包启动时都会被它的 ContentProvider 主动抛
    `java.lang.Error: LeakCanary in non-debuggable build` 直接闪退。
    """
    if not gradle.exists():
        return
    lines = gradle.read_text(encoding="utf-8").splitlines(keepends=True)
    kept: list[str] = []
    dropped: list[str] = []
    for line in lines:
        if any(marker in line for marker in TRIM_MARKERS):
            dropped.append(line.strip())
            continue
        kept.append(line)
    if not dropped:
        return
    gradle.write_text("".join(kept), encoding="utf-8")
    print("    精简无用依赖 {} 条".format(len(dropped)))
    for item in dropped:
        print("      -", item[:70])


def replace_launcher_icons(res: Path) -> None:
    """把 SDK 模板自带的 DCloud 图标换成本项目的清单勾选图标。

    模板的 8.0+ 自适应图标是矢量 XML（前景靠 drawable 路径），改路径不如
    直接删掉 XML 让系统回退到按密度提供的位图，效果稳定。
    """
    from PIL import Image, ImageDraw

    source_path = Path(__file__).resolve().parent / "assets" / "app.ico"
    if not source_path.exists():
        raise SystemExit("缺少图标源 {}（先执行 tools/make_icon.py）".format(source_path))
    base_icon = Image.open(source_path).convert("RGBA")

    for density, size in ICON_SIZES.items():
        target_dir = res / "mipmap-{}".format(density)
        target_dir.mkdir(parents=True, exist_ok=True)
        square = base_icon.resize((size, size), Image.LANCZOS)
        square.save(target_dir / "ic_launcher.webp", format="WEBP", lossless=True)

        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
        rounded = square.copy()
        rounded.putalpha(mask)
        rounded.save(target_dir / "ic_launcher_round.webp", format="WEBP", lossless=True)

    for name in ("ic_launcher.xml", "ic_launcher_round.xml"):
        stale = res / "mipmap-anydpi-v26" / name
        if stale.exists():
            stale.unlink()
    print("    已替换启动图标（{} 个密度）".format(len(ICON_SIZES)))


def copy_fresh(src: Path, dst: Path, skip_demo: bool = False) -> None:
    """把 src 复制到 dst；dst 已存在直接报错，绝不在这里删目录。

    要求全新目录看起来麻烦，但比「悄悄删掉上一轮产物、然后被沙箱杀掉」可靠：
    上一轮改过的 build.gradle 留在原处会让后面的精确替换命中数不符，
    报错信息反而会误导到「替换失败」上。
    """
    if dst.exists():
        raise SystemExit(
            f"目录已存在: {dst}\n请换一个全新的 --out 目录（本脚本不做批量删除，"
            "旧目录需要你自己清理）"
        )
    if skip_demo:
        shutil.copytree(src, dst, ignore=_skip_template_demo(src))
    else:
        shutil.copytree(src, dst)


def sync_tree(src: Path, dst: Path) -> int:
    """把 src 同步到 dst：内容有变才覆盖，src 里已删的文件从 dst 删掉。

    复用模式必须用它而不是 rmtree + copytree：整目录重建会让时间戳全变，
    Kotlin 增量编译直接退化成全量，4 分钟的构建里有一大半是这么白花的。
    返回实际写入的文件数。
    """
    written = 0
    src_files = {p.relative_to(src) for p in src.rglob("*") if p.is_file()}
    for rel in src_files:
        target = dst / rel
        source = src / rel
        if target.exists() and target.stat().st_size == source.stat().st_size:
            # 尺寸相同再比内容，避免为几 MB 的二进制每次都读一遍
            if target.read_bytes() == source.read_bytes():
                continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        written += 1
    if dst.exists():
        for existing in list(dst.rglob("*")):
            if existing.is_file() and existing.relative_to(dst) not in src_files:
                existing.unlink()
    return written


def prepare(env: BuildEnv, reuse: bool = False) -> Path:
    """准备可编译的 Gradle 工程。

    reuse=True 时复用同一 --out 目录里已有的工程：保留各级 build/ 缓存，只把
    「会被脚本改写」的源文件恢复成 SDK 原样再重新应用一次改动，让 Gradle 走增量。
    一次全新构建约 6 分钟，绝大多数时间花在 600+ 个 task 上；改一两个页面时
    增量只要 1~2 分钟，真机联调非常需要这一点。
    """
    tpl_src = env.sdk_root / "uniappxnativepackage"
    for required in (tpl_src / "app" / "build.gradle", env.sdk_root / "SDK" / "libs", env.sdk_root / "plugins"):
        if not required.exists():
            raise SystemExit(f"SDK 不完整，缺少: {required}")

    resource = env.project / "unpackage" / "resources" / "app-android"
    appid_dir = resource / APPID
    kt_src = resource / "uniappx" / "app-android" / "src"
    if not appid_dir.is_dir() or not kt_src.is_dir():
        raise SystemExit(
            f"缺少本地打包资源: {resource}\n"
            "请先执行: cli.exe publish app-android --type appResource --project <工程>"
        )
    kt_files = list(kt_src.rglob("*.kt"))
    if not kt_files:
        raise SystemExit(f"生成的 Kotlin 源码为空: {kt_src}")

    build_root = env.out / "android-build"
    build_root.mkdir(parents=True, exist_ok=True)
    tpl = build_root / "uniappxnativepackage"

    if reuse:
        if not tpl.is_dir():
            raise SystemExit(f"--reuse 找不到已有工程: {tpl}\n去掉 --reuse 先做一次完整构建")
        print(f"[1/6] 复用现有工程 -> {tpl}")
        # 还原被脚本改写过的文件，否则下面的精确替换会因为「已经改过」而报错
        shutil.copy2(tpl_src / "app" / "build.gradle", tpl / "app" / "build.gradle")
        shutil.copy2(tpl_src / "uniappx" / "build.gradle", tpl / "uniappx" / "build.gradle")
        shutil.copy2(tpl_src / "gradle.properties", tpl / "gradle.properties")
        shutil.copy2(tpl_src / "app" / "src" / "main" / "AndroidManifest.xml",
                     tpl / "app" / "src" / "main" / "AndroidManifest.xml")
        shutil.copy2(tpl_src / "app" / "src" / "main" / "res" / "values" / "strings.xml",
                     tpl / "app" / "src" / "main" / "res" / "values" / "strings.xml")
        shutil.copy2(tpl_src / "uniappx" / "src" / "main" / "AndroidManifest.xml",
                     tpl / "uniappx" / "src" / "main" / "AndroidManifest.xml")
    else:
        print(f"[1/6] 复制 SDK 模板 -> {build_root}")
        for name in ("SDK", "plugins", "uniappxnativepackage"):
            copy_fresh(env.sdk_root / name, build_root / name,
                       skip_demo=(name == "uniappxnativepackage"))

    print(f"[2/6] 放入应用资源（{APPID}，{len(kt_files)} 个 .kt）")
    apps = tpl / "uniappx" / "src" / "main" / "assets" / "apps"
    apps.mkdir(parents=True, exist_ok=True)
    java = tpl / "uniappx" / "src" / "main" / "java"
    if reuse:
        app_changed = sync_tree(appid_dir, apps / APPID)
        kt_changed = sync_tree(kt_src, java)
        print(f"    增量同步：资源 {app_changed} 个、Kotlin {kt_changed} 个文件有变化")
    else:
        if (apps / APPID).exists():
            shutil.rmtree(apps / APPID)
        shutil.copytree(appid_dir, apps / APPID)
        if java.exists():
            shutil.rmtree(java)
        shutil.copytree(kt_src, java)

    print("[3/6] 改 applicationId / 版本号 / 签名配置")
    gradle = tpl / "app" / "build.gradle"
    replace(gradle, 'applicationId "com.example.uniappx_native_package"',
            f'applicationId "{APPLICATION_ID}"')
    # namespace 必须跟着 applicationId 走，否则 BuildConfig 会生成在模板默认包
    # com.example.uniappx_native_package 下。uni-app x 运行时的 UTSEasyCom 组件
    # 注册表是按 `Class.forName(context.getPackageName() + ".BuildConfig")` 找的
    # （app-runtime 里 io.dcloud.px.b3），找不到就静默跳过全部注册——表现就是
    # <camera> 变成一个什么都不做的空元素（黑屏、@initdone/@error 都不回调）、
    # uni.scanCode 点了没反应。这个坑只有真机能暴露，编译器不报错。
    replace(gradle, "namespace 'com.example.uniappx_native_package'",
            f"namespace '{APPLICATION_ID}'")
    # 模板自带的示例 MainActivity 在旧包名下、且引用旧包名的 R；启动页已经换成
    # io.dcloud.uniapp.UniAppActivity，它已无用，留着只会编译报错。
    sample_activity = tpl / "app" / "src" / "main" / "java" / "com" / "example" / "uniappx_native_package"
    if sample_activity.exists():
        shutil.rmtree(sample_activity)
    replace(gradle, "        versionCode 1\n", f"        versionCode {VERSION_CODE}\n")
    # ABI 只留真机需要的两个。SDK 模板默认把 x86/x86_64 也打进去，
    # 这两套是模拟器用的，实测白占 78 MB（254 MB -> 114 MB 的主要来源）。
    replace(
        gradle,
        '        versionName "1.0"\n',
        f'        versionName "{VERSION_NAME}"\n'
        "\n"
        "        ndk {\n"
        f"            abiFilters {ABI_FILTERS_LITERAL}\n"
        "        }\n",
    )
    # keystore 生成在 <out>/android-build/ 下，而这段 gradle 脚本位于
    # <out>/android-build/uniappxnativepackage/app/build.gradle；相对 app/ 目录
    # 要退两级才能到 android-build/。写成 ../ 会指向 uniappxnativepackage/，
    # Gradle 找不到证书直接构建失败（三模型评审一致指出的阻断项）。
    replace(
        gradle,
        "android {\n    namespace",
        "android {\n"
        "    signingConfigs {\n"
        "        release {\n"
        f'            storeFile file("../../{KEYSTORE_NAME}")\n'
        f'            storePassword "{KEY_PASS}"\n'
        f'            keyAlias "{KEY_ALIAS}"\n'
        f'            keyPassword "{KEY_PASS}"\n'
        "        }\n"
        "    }\n"
        "    namespace",
    )
    replace(gradle, "        release {\n            minifyEnabled false",
            "        release {\n            signingConfig signingConfigs.release\n            minifyEnabled false")

    print("[4/6] 改 AppID / 启动页 / 应用名 / 权限 / Gradle 内存")
    replace(tpl / "uniappx" / "src" / "main" / "AndroidManifest.xml",
            "__UNI__HelloUniAppX", APPID)

    app_manifest = tpl / "app" / "src" / "main" / "AndroidManifest.xml"
    replace(
        app_manifest,
        '        <activity\n'
        '            android:name=".MainActivity"\n'
        '            android:exported="true"\n'
        '            android:label="@string/app_name"\n'
        '            android:theme="@style/Theme.Uniappxnativepackage">\n'
        '            <intent-filter>\n'
        '                <action android:name="android.intent.action.MAIN" />\n'
        '\n'
        '                <category android:name="android.intent.category.LAUNCHER" />\n'
        '            </intent-filter>\n'
        '        </activity>',
        '        <activity\n'
        '            android:name="io.dcloud.uniapp.UniAppActivity"\n'
        '            android:exported="true"\n'
        '            android:label="@string/app_name"\n'
        '            android:theme="@style/UniAppX.Activity.DefaultTheme"\n'
        '            android:configChanges="orientation|keyboard|keyboardHidden|smallestScreenSize|screenLayout|screenSize|mcc|mnc|fontScale|navigation|uiMode"\n'
        '            android:windowSoftInputMode="adjustResize"\n'
        '            tools:replace="android:exported,android:theme,android:configChanges,android:windowSoftInputMode,android:label">\n'
        '            <intent-filter>\n'
        '                <action android:name="android.intent.action.MAIN" />\n'
        '\n'
        '                <category android:name="android.intent.category.LAUNCHER" />\n'
        '            </intent-filter>\n'
        '        </activity>',
    )
    # 旧存储权限不再带 maxSdkVersion：uniappx 模块的 manifest 也声明了同名权限，
    # maxSdkVersion 不一致会让 manifest merger 直接报冲突。用 tools:node="replace"
    # 让 app 模块的声明胜出，同时兼容 minSdk 24 的旧设备读相册。
    replace(
        app_manifest,
        "    <application\n",
        '    <uses-permission android:name="android.permission.CAMERA" />\n'
        '    <uses-permission android:name="android.permission.INTERNET" />\n'
        '    <uses-permission android:name="android.permission.READ_MEDIA_IMAGES" />\n'
        '    <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" tools:node="replace" />\n'
        '    <uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE" tools:node="replace" />\n'
        "    <application\n",
    )
    replace(tpl / "app" / "src" / "main" / "res" / "values" / "strings.xml",
            "uni-app x-Native", APP_NAME)
    replace(tpl / "gradle.properties", "org.gradle.jvmargs=-Xmx2048m",
            "org.gradle.jvmargs=-Xmx4096m")

    print("[5/6] 准备签名证书 + local.properties")
    keystore = build_root / KEYSTORE_NAME
    keytool = env.jdk / "bin" / "keytool.exe"
    if not keytool.exists():
        raise SystemExit(f"找不到 keytool: {keytool}")
    if _OWN_KEYSTORE.exists():
        # 用自有正式证书，保证以后能覆盖升级
        shutil.copy2(_OWN_KEYSTORE, keystore)
        print(f"    使用自有证书 {_OWN_KEYSTORE}（别名 {KEY_ALIAS}）")
    elif not keystore.exists():
        print("    未找到自有证书，生成本地测试证书（仅调试用，不能用于升级发布）")
        subprocess.run(
            [
                str(keytool), "-genkeypair", "-v",
                "-keystore", str(keystore),
                "-alias", KEY_ALIAS,
                "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
                "-storepass", KEY_PASS, "-keypass", KEY_PASS,
                "-dname", "CN=AssetCollector, OU=Dev, O=Local, L=CN, ST=CN, C=CN",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    # local.properties 里只有 ASCII 路径，utf-8 与 Gradle 读取用的 ISO-8859-1 等价
    (tpl / "local.properties").write_text(
        "sdk.dir=" + str(env.android_sdk).replace("\\", "/") + "\n", encoding="utf-8"
    )

    print("[5.5/6] 精简依赖 + 替换启动图标")
    trim_dependencies(gradle)
    trim_dependencies(tpl / "uniappx" / "build.gradle")
    replace_launcher_icons(tpl / "app" / "src" / "main" / "res")

    return tpl


def ensure_gradle(env: BuildEnv) -> Path:
    """
    DCloud 的 SDK 模板只给了 gradle-wrapper.properties，没带 gradle-wrapper.jar，
    gradlew 会报 ClassNotFoundException: GradleWrapperMain。
    这里直接用完整 Gradle 发行包构建（版本与 wrapper 声明一致：8.14.3），
    不存在时自动从腾讯镜像下载解压，保证脚本可独立复现。
    """
    bat = env.gradle_dist / "bin" / "gradle.bat"
    if bat.exists():
        return bat

    zip_path = env.gradle_dist.parent / "downloads" / f"gradle-{GRADLE_VERSION}-bin.zip"
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if not zip_path.exists() or zip_path.stat().st_size < GRADLE_MIN_BYTES:
        print(f"下载 Gradle {GRADLE_VERSION} -> {zip_path}")
        # urlretrieve 没有 timeout 参数，用全局 socket 超时兜住卡死的连接
        socket.setdefaulttimeout(120)
        import urllib.request
        urllib.request.urlretrieve(GRADLE_ZIP_URL, zip_path)
    if zip_path.stat().st_size < GRADLE_MIN_BYTES:
        raise SystemExit(f"Gradle 发行包下载不完整: {zip_path}")
    if not zipfile.is_zipfile(zip_path):
        raise SystemExit(f"Gradle 发行包不是合法 zip: {zip_path}")

    print(f"解压 Gradle -> {env.gradle_dist.parent}")
    dest = env.gradle_dist.parent.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        if bad:
            raise SystemExit(f"Gradle 发行包 CRC 校验失败: {bad}")
        # 防 zip slip：压缩包里任何条目都不能逃出目标目录
        for info in zf.infolist():
            target = (dest / info.filename).resolve()
            if target != dest and not str(target).startswith(str(dest) + os.sep):
                raise SystemExit(f"Gradle 发行包含越界路径: {info.filename}")
        zf.extractall(dest)
    if not bat.exists():
        raise SystemExit(f"解压后找不到 {bat}")
    return bat


def verify_apk(env: BuildEnv, apk: Path, allow_unsigned: bool) -> bool:
    """只有 apksigner 校验通过的 APK 才配叫 signed.apk。

    默认要求校验必须通过：签名坏了还把包叫 signed，装到真机上只会得到
    「解析包错误」，比构建失败更难排查。确实要先出包时用 --allow-unsigned 放行。
    """
    tools = env.android_sdk / "build-tools"
    apksigner = None
    if tools.is_dir():
        candidates = sorted(
            (p / "apksigner.bat" for p in tools.iterdir() if (p / "apksigner.bat").exists()),
            reverse=True,
        )
        if candidates:
            apksigner = candidates[0]
    if apksigner is None:
        message = f"找不到 apksigner.bat（{tools}），无法校验签名"
        if not allow_unsigned:
            raise SystemExit(message + "；确认要出未校验的包请加 --allow-unsigned")
        print("  [!] " + message + "，按 --allow-unsigned 继续")
        return False
    # apksigner.bat 自己也要 JAVA_HOME：脚本只给 gradle 子进程设过这个变量，
    # 不在这里补一份就会得到「ERROR: JAVA_HOME is not set」，看起来像签名坏了，
    # 实际只是校验工具没跑起来。
    tool_env = dict(os.environ)
    tool_env["JAVA_HOME"] = str(env.jdk)
    tool_env["PATH"] = str(env.jdk / "bin") + os.pathsep + tool_env.get("PATH", "")
    proc = subprocess.run(
        f'"{apksigner}" verify --verbose "{apk}"',
        shell=True, capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=tool_env,
    )
    if proc.returncode == 0:
        print("  apksigner verify：签名有效")
        return True
    detail = ((proc.stdout or "") + (proc.stderr or ""))[-800:]
    if not allow_unsigned:
        raise SystemExit(
            "apksigner verify 未通过：\n" + detail + "\n确认要出未校验的包请加 --allow-unsigned"
        )
    print("  [!] apksigner verify 未通过，按 --allow-unsigned 继续：\n" + detail)
    return False


def assert_no_leakcanary(apk: Path) -> None:
    """产物兜底：合并后的清单里只要还残留 leakcanary 组件，release 包必然秒退。

    2026-12-09 真机实测：0.1.0 / 0.1.1 装上一点就闪退，logcat 栈顶是
    `java.lang.Error: LeakCanary in non-debuggable build`
    （leakcanary.internal.MainProcessAppWatcherInstaller.onCreate 经 ContentProvider 触发）。
    根因是 SDK 的 uniappx 模块单独声明了该依赖，只改 app/build.gradle 拦不住。
    """
    with zipfile.ZipFile(apk) as z:
        manifest = z.read("AndroidManifest.xml")
    if b"leakcanary" in manifest.lower():
        raise SystemExit(
            "产物里仍含 leakcanary 组件（release 包会启动即崩）。"
            "检查 app/build.gradle 与 uniappx/build.gradle 两处依赖。"
        )
    print("  产物自检：清单中无 leakcanary 组件")


def assert_version_consistent(project: Path) -> None:
    """版本号三处必须一致，否则「关于」页显示的版本会和装上的包对不上。

    2026-12-09 真机实测：0.1.4 的包里「关于」还写着 0.1.0，因为
    core/version.uts 是独立常量，升级时容易漏改。
    """
    version_file = project / "core" / "version.uts"
    manifest = project / "manifest.json"
    text = version_file.read_text(encoding="utf-8")
    match = re.search(r"APP_VERSION:\s*string\s*=\s*'([^']+)'", text)
    if match is None:
        raise SystemExit(f"读不到版本常量: {version_file}")
    app_version = match.group(1)
    manifest_version = json.loads(manifest.read_text(encoding="utf-8"))["versionName"]
    problems = []
    if app_version != VERSION_NAME:
        problems.append(f"core/version.uts={app_version}")
    if manifest_version != VERSION_NAME:
        problems.append(f"manifest.json={manifest_version}")
    if problems:
        raise SystemExit(
            f"版本号不一致：脚本 VERSION_NAME={VERSION_NAME}，但 " + "、".join(problems)
        )
    print(f"  版本自检：{VERSION_NAME} 三处一致")


def build(env: BuildEnv, tpl: Path, allow_unsigned: bool) -> Path:
    gradle_bat = ensure_gradle(env)
    # 模板 settings.gradle 里 include 了 20+ 个 demo 模块；直接 assembleRelease
    # 会把它们全构建一遍（慢且容易被 demo 缺资源拖垮）。限定 :app 只构建
    # 应用模块及其真实依赖链。
    print("[6/6] Gradle :app:assembleRelease（首次会下载 Maven 依赖，可能较久）")
    env_map = os.environ.copy()
    env_map["JAVA_HOME"] = str(env.jdk)
    env_map["ANDROID_HOME"] = str(env.android_sdk)
    env_map["ANDROID_SDK_ROOT"] = str(env.android_sdk)
    env_map["GRADLE_USER_HOME"] = str(env.gradle_home)
    env_map["GRADLE_HOME"] = str(env.gradle_dist)
    env.gradle_home.mkdir(parents=True, exist_ok=True)
    # Windows 的 .bat 必须经 cmd 解释。用 shell=True + 给脚本路径加引号，
    # 避开 "cmd /c + 含空格路径" 的经典引号陷阱，也不用手拼参数列表。
    cmdline = f'"{gradle_bat}" :app:assembleRelease --no-daemon --stacktrace'
    subprocess.run(cmdline, cwd=tpl, env=env_map, check=True, shell=True)

    apk = tpl / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk"
    if not apk.exists():
        raise SystemExit(f"构建结束但没找到 APK: {apk}")
    signed = verify_apk(env, apk, allow_unsigned)
    assert_no_leakcanary(apk)
    apk_dir = env.out / "apk"
    apk_dir.mkdir(parents=True, exist_ok=True)
    suffix = "signed" if signed else "release"
    target = apk_dir / f"{APP_NAME}-{VERSION_NAME}-{suffix}.apk"
    shutil.copy2(apk, target)
    print(f"APK -> {target} ({target.stat().st_size / 1024 / 1024:.1f} MB)")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sdk-root", type=Path, default=DEFAULT_SDK, help="DCloud 离线 SDK 解压根目录")
    parser.add_argument("--project", type=Path, default=None, help="uni-app x 工程目录（含 manifest.json）")
    parser.add_argument("--out", type=Path, default=None, help="构建产物根目录")
    parser.add_argument("--jdk", type=Path, default=DEFAULT_JDK, help="JDK 17 根目录")
    parser.add_argument("--android-sdk", type=Path, default=DEFAULT_ANDROID_SDK, help="Android SDK 根目录")
    parser.add_argument("--gradle-dist", type=Path, default=DEFAULT_GRADLE_DIST, help="完整 Gradle 发行包目录")
    parser.add_argument("--gradle-home", type=Path, default=DEFAULT_GRADLE_HOME, help="GRADLE_USER_HOME")
    parser.add_argument("--prepare-only", action="store_true", help="只准备工程，不执行 Gradle 构建")
    parser.add_argument("--allow-unsigned", action="store_true",
                        help="apksigner 校验失败/缺失时仍然产出 APK（产物命名为 release.apk）")
    parser.add_argument("--reuse", action="store_true",
                        help="复用 --out 里已有的 Gradle 工程做增量构建（改一两个页面时快很多）")
    args = parser.parse_args()

    here = Path(__file__).resolve().parent.parent
    env = BuildEnv(
        sdk_root=args.sdk_root,
        project=args.project or (here / "asset-collector"),
        out=args.out or (here / "out"),
        jdk=args.jdk,
        android_sdk=args.android_sdk,
        gradle_dist=args.gradle_dist,
        gradle_home=args.gradle_home,
    )
    assert_version_consistent(env.project)
    tpl = prepare(env, reuse=args.reuse)
    if not args.prepare_only:
        build(env, tpl, args.allow_unsigned)
    else:
        print(f"工程已就绪: {tpl}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
