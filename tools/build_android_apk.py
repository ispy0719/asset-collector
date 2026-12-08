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
import os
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
APPLICATION_ID = "uni.uniappx.aef491b"
APP_NAME = "财政资产采集"
VERSION_NAME = "0.1.0"
VERSION_CODE = "100"
KEYSTORE_NAME = "asset-collector.jks"
KEY_ALIAS = "assetcollector"
KEY_PASS = "assetcollector"  # 本地测试证书，勿用于正式发布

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

    def _ignore(dirpath: str, names: list[str]) -> set[str]:
        rel = Path(dirpath).resolve().relative_to(root)
        return {n for n in names if (rel / n) in SKIP_IN_TEMPLATE}

    return _ignore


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


def prepare(env: BuildEnv) -> Path:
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
    print(f"[1/6] 复制 SDK 模板 -> {build_root}")
    for name in ("SDK", "plugins", "uniappxnativepackage"):
        copy_fresh(env.sdk_root / name, build_root / name,
                   skip_demo=(name == "uniappxnativepackage"))
    tpl = build_root / "uniappxnativepackage"

    print(f"[2/6] 放入应用资源（{APPID}，{len(kt_files)} 个 .kt）")
    apps = tpl / "uniappx" / "src" / "main" / "assets" / "apps"
    apps.mkdir(parents=True, exist_ok=True)
    shutil.copytree(appid_dir, apps / APPID)

    java = tpl / "uniappx" / "src" / "main" / "java"
    shutil.copytree(kt_src, java)

    print("[3/6] 改 applicationId / 版本号 / 签名配置")
    gradle = tpl / "app" / "build.gradle"
    replace(gradle, 'applicationId "com.example.uniappx_native_package"',
            f'applicationId "{APPLICATION_ID}"')
    replace(gradle, "        versionCode 1\n", f"        versionCode {VERSION_CODE}\n")
    replace(gradle, '        versionName "1.0"\n', f'        versionName "{VERSION_NAME}"\n')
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

    print("[5/6] 生成测试签名证书 + local.properties")
    keystore = build_root / KEYSTORE_NAME
    keytool = env.jdk / "bin" / "keytool.exe"
    if not keytool.exists():
        raise SystemExit(f"找不到 keytool: {keytool}")
    if not keystore.exists():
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
    tpl = prepare(env)
    if not args.prepare_only:
        build(env, tpl, args.allow_unsigned)
    else:
        print(f"工程已就绪: {tpl}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
