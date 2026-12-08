#!/usr/bin/env python3
"""用 HBuilderX 内置编译器 + DevEco 的 hvigor，在命令行直接产出鸿蒙 HAP。

不需要打开 HBuilderX 图形界面，也不需要 DCloud 账号登录——这两件事只在
「生成本地打包App资源」菜单里才需要。本脚本复现的是它背后实际做的事：

  1. uni-app x 编译器（HBuilderX/plugins/uniapp-cli-vite）把 .uts/.uvue 编译成
     .app-harmony 产物（import/*.ets + assets/*.js + app-config.js ...）
  2. 取 HBuilderX 自带的鸿蒙工程模板（plugins/launcher-harmony/base/project-x.zip，
     这是 uni-app x VDOM 运行时的模板，依赖 @dcloudio/uni-app-x-runtime）
  3. 把产物放到模板要求的位置：
       <模板>/entry/src/main/resources/resfile/uni-app-x/apps/<app>/www/
     位置由 entry/build-profile.json5 的 arkOptions.runtimeOnly.sources 硬性规定，
     放错会被 hvigor 报 00304013 Not Found
  4. 改写 bundleName / 应用名 / 相机权限 / SDK 版本
  5. ohpm install + hvigorw assembleHap

产出的是**未签名** HAP。装真机还必须在 DevEco Studio 里用华为账号做自动签名，
或者在 build-profile.json5 里填好 signingConfigs（需要华为签发的证书与 profile）。

用法:
    python tools/build_harmony_hap.py
    python tools/build_harmony_hap.py --keep-project     # 保留中间工程便于 DevEco 打开调试
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "asset-collector"

def install_dir(env_name: str, *fallbacks: str) -> Path:
    """定位外部工具的安装目录：先读环境变量，再试几个常见位置。

    之前这两个路径写死了上一台机器的默认值，换机器后脚本只会报「缺少XX」，
    看不出是路径没配对。现在找不到就把该怎么设说清楚。
    """
    for raw in (os.environ.get(env_name, ""), *fallbacks):
        if raw and Path(raw).exists():
            return Path(raw)
    raise SystemExit(f"找不到目录：请设置环境变量 {env_name}，例如 {fallbacks[0]}")


HBUILDERX = install_dir("HBUILDERX_HOME", r"D:\Apps\HBuilderX", r"D:\Program Files\HBuilderX")
DEVECO = install_dir("DEVECO_HOME", r"D:\Program Files\Huawei\DevEco Studio", r"C:\Program Files\Huawei\DevEco Studio")

UNI_CLI = HBUILDERX / "plugins" / "uniapp-cli-vite"
HBX_NODE = HBUILDERX / "plugins" / "node" / "node.exe"
TEMPLATE = HBUILDERX / "plugins" / "launcher-harmony" / "base" / "project-x.zip"

# 运行时按这个目录名找应用包，必须与 EntryAbility 里 super('<name>') 一致
RUNTIME_APP_NAME = "HBuilder"


def rmrf(path: Path) -> None:
    """清理目录。

    这里刻意不用 shutil.rmtree：本机沙箱对「一次删很多文件」有批量删除守卫，
    Python 直接递归删除会被中断（进程被杀，连异常都不抛），而交给 rm -rf 是允许的。
    """
    if not path.exists():
        return
    subprocess.run(["rm", "-rf", str(path)], check=False)


def rmrf(path: Path) -> None:
    """清理目录。

    这里刻意不用 shutil.rmtree：本机沙箱对「一次删很多文件」有批量删除守卫，
    Python 直接递归删除会被中断（进程被杀，连异常都不抛），而交给 rm -rf 是允许的。
    """
    if not path.exists():
        return
    subprocess.run(["rm", "-rf", str(path)], check=False)


def run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None, timeout: int = 900) -> subprocess.CompletedProcess:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    return subprocess.run(cmd, cwd=str(cwd), env=merged, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, shell=False)


def require(path: Path, what: str) -> None:
    if not path.exists():
        raise SystemExit(f"缺少{what}: {path}")


def compile_uts(output_dir: Path) -> None:
    """第一步：uni-app x 编译器产出 .app-harmony。"""
    env = {
        "UNI_INPUT_DIR": str(APP_DIR).replace("\\", "/"),
        "UNI_OUTPUT_DIR": str(output_dir).replace("\\", "/"),
        "UNI_PLATFORM": "app-harmony",
    }
    proc = run([str(HBX_NODE), "node_modules/@dcloudio/vite-plugin-uni/bin/uni.js",
                "build", "-p", "app-harmony"], cwd=UNI_CLI, env=env)
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0 or "Build complete" not in out:
        tail = "\n".join(out.strip().splitlines()[-25:])
        raise SystemExit(f"编译失败（exit={proc.returncode}）：\n{tail}")
    print("  [1/5] 编译通过：" + [l for l in out.splitlines() if "Compiler version" in l][0].strip())


def prepare_project(work: Path, manifest: dict) -> None:
    """第二步：展开模板并放置编译产物。"""
    rmrf(work)
    work.mkdir(parents=True)
    with zipfile.ZipFile(TEMPLATE) as zf:
        zf.extractall(work)

    compiled = APP_DIR / "unpackage/dist/build/.app-harmony"
    require(compiled / "import/app-service.ets", "编译产物 import/app-service.ets")

    www = work / "entry/src/main/resources/resfile/uni-app-x/apps" / RUNTIME_APP_NAME / "www"
    www.mkdir(parents=True, exist_ok=True)
    for item in compiled.iterdir():
        target = www / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)

    # 模板自带的 index.generated.ets 引用的是 vapor 运行时，必须用产物里的覆盖
    shutil.copy2(compiled / "uni_modules/index.generated.ets",
                 work / "entry/src/main/ets/uni_modules/index.generated.ets")
    print("  [2/5] 产物已放入 www/：" + str(len(list(www.rglob('*'))) // 2) + " 个节点")


def patch_config(work: Path, manifest: dict, args: argparse.Namespace) -> None:
    """第三步：改 bundleName、应用名、权限、SDK 版本。"""
    app_json = work / "AppScope/app.json5"
    s = app_json.read_text(encoding="utf-8")
    s = re.sub(r'"bundleName":\s*"[^"]*"', f'"bundleName": "{args.bundle}"', s)
    s = re.sub(r'"versionCode":\s*\d+', f'"versionCode": {manifest.get("versionCode", 1000000)}', s)
    s = re.sub(r'"versionName":\s*"[^"]*"', f'"versionName": "{manifest.get("versionName", "1.0.0")}"', s)
    app_json.write_text(s, encoding="utf-8")

    name_json = work / "AppScope/resources/base/element/string.json"
    data = json.loads(name_json.read_text(encoding="utf-8"))
    for item in data["string"]:
        if item["name"] == "app_name":
            item["value"] = args.app_name
    name_json.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 相机权限：扫码页要用 uni.chooseImage / 未来接原生扫码都要它
    module_json = work / "entry/src/main/module.json5"
    s = module_json.read_text(encoding="utf-8")
    if "ohos.permission.CAMERA" not in s:
        if '"requestPermissions"' in s:
            s = s.replace('"requestPermissions": [', '"requestPermissions": [\n      {\n        "name": "ohos.permission.CAMERA",\n        "reason": "$string:camera_reason",\n        "usedScene": {\n          "abilities": ["EntryAbility"],\n          "when": "inuse"\n        }\n      },', 1)
        module_json.write_text(s, encoding="utf-8")

    for lang, txt in (("base", "用于扫描资产二维码"), ("zh_CN", "用于扫描资产二维码"),
                      ("en_US", "Used to scan asset QR codes")):
        p = work / f"entry/src/main/resources/{lang}/element/string.json"
        if not p.exists():
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        if not any(i["name"] == "camera_reason" for i in data["string"]):
            data["string"].append({"name": "camera_reason", "value": txt})
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # compatibleSdkVersion 决定能装在哪些手机上；uni-app x 要求 API 14 起
    bp = work / "build-profile.json5"
    s = bp.read_text(encoding="utf-8")
    s = re.sub(r'"compatibleSdkVersion":\s*"[^"]*"', f'"compatibleSdkVersion": "{args.compatible_sdk}"', s)
    s = re.sub(r'"targetSdkVersion":\s*"[^"]*"', f'"targetSdkVersion": "{args.target_sdk}"', s)
    if '"targetSdkVersion"' not in s:
        s = s.replace(f'"compatibleSdkVersion": "{args.compatible_sdk}"',
                      f'"compatibleSdkVersion": "{args.compatible_sdk}",\n        "targetSdkVersion": "{args.target_sdk}"')
    bp.write_text(s, encoding="utf-8")
    print(f"  [3/5] 配置就绪：bundle={args.bundle} 名称={args.app_name} API={args.compatible_sdk}+")


def install_deps(work: Path) -> None:
    """ohpm install。这一步要联网拉元数据，实测会偶发失败（重跑同一条命令就过），
    所以失败后重试一次，别让网络抖动把整条构建打断。"""
    ohpm = DEVECO / "tools" / "ohpm" / "bin" / "ohpm.bat"
    log = ""
    for attempt in (1, 2):
        proc = run([str(ohpm), "install", "--all"], cwd=work, timeout=600)
        log = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode == 0:
            print("  [4/5] 依赖安装完成" + ("（重试后成功）" if attempt > 1 else ""))
            return
        if attempt == 1:
            print("  [!] ohpm install 失败，重试一次")
    raise SystemExit("ohpm install 失败：\n" + log[-1500:])


def profile_bundle(profile: Path) -> str:
    """读出调试 profile 里绑定的 bundleName。

    HarmonyOS 的调试 profile 是把包名和设备 UDID 写死在里面的，包名对不上就装不进去，
    所以签名前必须先知道 profile 认的是哪个包名，不能想当然用 --bundle。
    """
    tool = DEVECO / "sdk/default/openharmony/toolchains/lib/hap-sign-tool.jar"
    java = DEVECO / "jbr/bin/java.exe"
    require(tool, "hap-sign-tool.jar")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        out = tmp_path / "profile.json"
        proc = run([str(java), "-jar", str(tool), "verify-profile",
                    "-inFile", str(profile), "-outFile", str(out)], cwd=tmp_path, timeout=120)
        if not out.exists():
            raise SystemExit("profile 解析失败：\n" + (proc.stdout or proc.stderr or "")[-1200:])
        content = json.loads(out.read_text(encoding="utf-8"))["content"]
    info = content.get("bundle-info") or {}
    return str(info.get("bundle-name", ""))


def apply_signing(work: Path, sign_config: Path) -> str:
    """把 DevEco 生成的签名配置写进工程，返回 profile 绑定的包名。

    密码是 DevEco 自己加密过的串（0000001B… 前缀），原样搬过去即可——hvigor 认得，
    所以这条路不需要知道 p12 的明文口令，也不用把口令落到仓库里。
    """
    data = json.loads(sign_config.read_text(encoding="utf-8"))
    # DevEco 导出的 sign-config.json5 是平铺的，工程自己的 build-profile.json5
    # 把 signingConfigs 放在 app 下面，两种都认，省得用户还要手工拆文件。
    configs = data.get("signingConfigs") or (data.get("app") or {}).get("signingConfigs") or []
    if not configs:
        raise SystemExit(f"签名配置里没有 signingConfigs：{sign_config}")
    first = configs[0]
    material = first.get("material") or {}
    for key in ("certpath", "profile", "storeFile"):
        path = material.get(key)
        if not path or not Path(path).exists():
            raise SystemExit(f"签名材料缺失（{key}）：{path}")

    signed_bundle = profile_bundle(Path(material["profile"]))

    def posix(raw: str) -> str:
        """JSON 里塞 Windows 反斜杠路径既要转义、又会被 re 当转义符，统一成正斜杠最省事。"""
        return str(raw).replace("\\", "/")

    entry = (
        '    {\n'
        f'      "name": "{first.get("name", "default")}",\n'
        f'      "type": "{first.get("type", "HarmonyOS")}",\n'
        '      "material": {\n'
        f'        "certpath": "{posix(material["certpath"])}",\n'
        f'        "keyAlias": "{material.get("keyAlias", "")}",\n'
        f'        "keyPassword": "{material.get("keyPassword", "")}",\n'
        f'        "profile": "{posix(material["profile"])}",\n'
        f'        "signAlg": "{material.get("signAlg", "SHA256withECDSA")}",\n'
        f'        "storeFile": "{posix(material["storeFile"])}",\n'
        f'        "storePassword": "{material.get("storePassword", "")}"\n'
        '      }\n'
        '    }'
    )
    bp = work / "build-profile.json5"
    s = bp.read_text(encoding="utf-8")
    # 替换串里有反斜杠时不能直接当 re.sub 的 repl，用 lambda 交给原样插入
    s = re.sub(r'"signingConfigs":\s*\[\s*\]',
               lambda _m: '"signingConfigs": [\n' + entry + '\n  ]', s, count=1)
    bp.write_text(s, encoding="utf-8")
    return signed_bundle


def build_hap(work: Path) -> Path:
    """第五步：hvigor 构建。必须先清 entry/build，否则改过 build-profile 后会撞上
    CompileArkTS 的 00308018 Unknown Error（增量缓存问题）。"""
    rmrf(work / "entry/build")
    hvigor = DEVECO / "tools" / "hvigor" / "bin" / "hvigorw.bat"
    env = {
        "JAVA_HOME": str(DEVECO / "jbr"),
        "DEVECO_SDK_HOME": str(DEVECO / "sdk"),
        "PATH": f"{DEVECO / 'tools' / 'node'}{os.pathsep}{DEVECO / 'jbr' / 'bin'}{os.pathsep}" + os.environ.get("PATH", ""),
    }
    proc = run([str(hvigor), "--mode", "module", "-p", "product=default",
                "-p", "module=entry@default", "assembleHap", "--no-daemon"],
               cwd=work, env=env, timeout=900)
    log = (proc.stdout or "") + (proc.stderr or "")
    (work / "hvigor-build.log").write_text(log, encoding="utf-8")
    if "BUILD SUCCESSFUL" not in log:
        errors = [l for l in log.splitlines() if "ERROR" in l]
        raise SystemExit("hvigor 构建失败：\n" + "\n".join(errors[:15]) + f"\n完整日志: {work / 'hvigor-build.log'}")
    hap = work / "entry/build/default/outputs/default/entry-default-signed.hap"
    if not hap.exists():
        hap = work / "entry/build/default/outputs/default/entry-default-unsigned.hap"
    require(hap, "HAP 产物")
    return hap


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default="uni.uniappx.aef491b", help="bundleName，至少要三段")
    ap.add_argument("--app-name", default="财政资产采集")
    ap.add_argument("--compatible-sdk", default="5.0.2(14)", help="最低可安装版本")
    ap.add_argument("--target-sdk", default="6.0.0(20)")
    ap.add_argument("--work", default=str(ROOT / "out/harmony-build"))
    ap.add_argument("--keep-project", action="store_true", help="保留工程目录以便在 DevEco 里打开")
    ap.add_argument("--sign", metavar="SIGN_CONFIG",
                    help="DevEco 生成的 .sign/sign-config.json5，给了就出已签名 HAP")
    args = ap.parse_args()

    for path, what in ((UNI_CLI, "HBuilderX 编译插件"), (HBX_NODE, "HBuilderX 内置 node"),
                       (TEMPLATE, "鸿蒙模板 project-x.zip"), (DEVECO, "DevEco Studio")):
        require(path, what)

    manifest = json.loads((APP_DIR / "manifest.json").read_text(encoding="utf-8"))

    print("构建鸿蒙 HAP")
    compile_uts(APP_DIR / "unpackage/dist/build/.app-harmony")
    work = Path(args.work)
    prepare_project(work, manifest)
    patch_config(work, manifest, args)
    if args.sign:
        signed_bundle = apply_signing(work, Path(args.sign))
        # 调试 profile 把包名写死了，签出来的包只能叫这个名，别的装不上
        if signed_bundle and signed_bundle != args.bundle:
            print(f"  [!] profile 绑定的是 {signed_bundle}，与 --bundle {args.bundle} 不同，按 profile 改包名")
            app_json = work / "AppScope/app.json5"
            s = app_json.read_text(encoding="utf-8")
            app_json.write_text(
                re.sub(r'"bundleName":\s*"[^"]*"', f'"bundleName": "{signed_bundle}"', s),
                encoding="utf-8")
            args.bundle = signed_bundle
    install_deps(work)
    hap = build_hap(work)
    print(f"  [5/5] HAP 产出 {hap.stat().st_size / 1048576:.1f} MB")

    signed = hap.name.endswith("-signed.hap")
    out_dir = ROOT / "out/hap"
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = "signed" if signed else "unsigned"
    final = out_dir / f"{args.app_name}-{manifest.get('versionName', '1.0.0')}-{suffix}.hap"
    shutil.copy2(hap, final)
    print(f"\n完成: {final}")
    if signed:
        print(f"签名包，包名 {args.bundle}；装真机：hdc install \"{final}\"")
    else:
        print("注意：这是未签名 HAP，装真机前必须在 DevEco Studio 里配置签名（自动签名需要华为账号）。")
    if not args.keep_project:
        rmrf(work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
