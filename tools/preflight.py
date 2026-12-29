#!/usr/bin/env python3
"""本地预检：把能在 Windows 上验证的东西全查一遍，避免第一次 CI 白跑。

只做静态一致性检查，不编译任何 Swift。
跑法：python tools/preflight.py
"""

import plistlib
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

checks: list[tuple[bool, str, str]] = []


def check(ok: bool, name: str, detail: str = "") -> None:
    checks.append((ok, name, detail))


def load_yaml(path: Path):
    try:
        import yaml  # type: ignore
    except ImportError:
        return None
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def main() -> int:
    # --- 1. 文件齐全 ---
    required = [
        "project.yml",
        "Resources/Info.plist",
        ".github/workflows/ios-build.yml",
    ]
    for rel in required:
        check((ROOT / rel).is_file(), f"存在 {rel}")

    sources = sorted((ROOT / "Sources").glob("*.swift"))
    check(len(sources) >= 1, "Sources 至少一个 .swift", f"{len(sources)} 个")

    # --- 2. 语法可解析 ---
    project = load_yaml(ROOT / "project.yml")
    workflow = load_yaml(ROOT / ".github/workflows/ios-build.yml")
    if project is None or workflow is None:
        check(False, "PyYAML 可用，两个 YAML 能解析")
    else:
        check(True, "PyYAML 可用，两个 YAML 能解析")

    try:
        with (ROOT / "Resources/Info.plist").open("rb") as fh:
            plist = plistlib.load(fh)
        check(True, "Info.plist 能解析")
    except Exception as exc:  # noqa: BLE001
        plist = {}
        check(False, "Info.plist 能解析", str(exc))
        ET  # 保持导入被使用

    # --- 3. 工程名 / target / 产物名 三者一致 ---
    if project:
        project_name = project.get("name", "")
        targets = list((project.get("targets") or {}).keys())
        check(bool(project_name), "project.yml 有 name", project_name)
        check(len(targets) == 1, "只有一个 target", ", ".join(targets))

        target_name = targets[0] if targets else ""
        tcfg = (project.get("targets") or {}).get(target_name, {})
        tsettings = ((tcfg.get("settings") or {}).get("base") or {})
        product_name = tsettings.get("PRODUCT_NAME", "")
        bundle_id = tsettings.get("PRODUCT_BUNDLE_IDENTIFIER", "")
        depl = ((project.get("options") or {}).get("deploymentTarget") or {}).get("iOS", "")

        check(product_name == target_name, "PRODUCT_NAME == target",
              f"{product_name} / {target_name}")
        check(bool(re.fullmatch(r"[a-zA-Z0-9.\-]+", bundle_id or "")),
              "bundle id 形态合法", bundle_id)

        raw_wf = (ROOT / ".github/workflows/ios-build.yml").read_text(encoding="utf-8")

        check(f"-project {project_name}.xcodeproj" in raw_wf,
              "workflow 的 xcodeproj 名 == project.yml 的 name",
              f"{project_name}.xcodeproj")
        check(f"-target {target_name}" in raw_wf,
              "workflow 的 -target == project.yml 的 target", target_name)
        check(f"Release-iphoneos/{product_name}.app" in raw_wf,
              "workflow 的 .app 路径 == PRODUCT_NAME",
              f"Release-iphoneos/{product_name}.app")

        # ipa 名在三个地方必须一致：打包、哈希、artifact path
        ipa_names = set(re.findall(r"([A-Za-z0-9_.\-]+\.ipa)", raw_wf))
        check(len(ipa_names) == 1, "workflow 里只出现一个 .ipa 名",
              ", ".join(sorted(ipa_names)))

        check("plutil -replace KSCommit" in raw_wf, "workflow 会写入 KSCommit")
        check('CURRENT_PROJECT_VERSION="$GITHUB_RUN_NUMBER"' in raw_wf,
              "workflow 用 run_number 当构建号")

        # --- 4. plist 与工程设置一致 ---
        if plist:
            check(plist.get("CFBundleIdentifier") == "$(PRODUCT_BUNDLE_IDENTIFIER)",
                  "plist 的 bundle id 走构建设置", str(plist.get("CFBundleIdentifier")))
            check(plist.get("CFBundleExecutable") == "$(EXECUTABLE_NAME)",
                  "plist 的 CFBundleExecutable 走构建设置",
                  str(plist.get("CFBundleExecutable")))
            short = str(plist.get("CFBundleShortVersionString", ""))
            build = str(plist.get("CFBundleVersion", ""))
            check(bool(re.fullmatch(r"\d+(\.\d+)*", short)), "版本号是纯数字", short)

            cpv = str(tsettings.get("CURRENT_PROJECT_VERSION", ""))
            if build == "$(CURRENT_PROJECT_VERSION)":
                check(bool(re.fullmatch(r"\d+", cpv)),
                      "构建号走 CURRENT_PROJECT_VERSION，工程里有数字默认值", cpv)
            else:
                check(bool(re.fullmatch(r"\d+", build)), "构建号是纯数字", build)

            check("KSCommit" in plist,
                  "plist 有 KSCommit（CI 会覆盖成 commit 短哈希）",
                  str(plist.get("KSCommit")))
            check(bool(re.fullmatch(r"\d+(\.\d+)*", str(tsettings.get("MARKETING_VERSION", "")))),
                  "MARKETING_VERSION 是数字串", str(tsettings.get("MARKETING_VERSION")))
            check(str(plist.get("MinimumOSVersion", "")) == str(depl),
                  "plist 最低系统版本 == deploymentTarget",
                  f"{plist.get('MinimumOSVersion')} / {depl}")
            check("UILaunchScreen" in plist, "有 UILaunchScreen（否则上下黑边）")

    # --- 5. 源码层面的低级错误 ---
    mains = 0
    for src in sources:
        text = src.read_text(encoding="utf-8", errors="replace")
        mains += len(re.findall(r"^\s*@main\b", text, re.MULTILINE))
        check("import SwiftUI" in text, f"{src.name} 导入了 SwiftUI")
    check(mains == 1, "全工程恰好一个 @main", f"{mains} 个")

    # 中文写在字符串里没问题，但写在标识符/注释外的裸中文会是语法错，
    # 这里只查最常见的坑：中文全角引号出现在字符串外无法可靠判断，跳过。

    # --- 6. 忽略规则 ---
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ["build/", "*.ipa"]:
        check(pattern in ignore, f".gitignore 忽略 {pattern}")

    # --- 输出 ---
    width = max(len(name) for _, name, _ in checks)
    failed = 0
    for ok, name, detail in checks:
        mark = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        line = f"[{mark}] {name.ljust(width)}"
        if detail:
            line += f"  <- {detail}"
        print(line)

    print(f"\n{len(checks) - failed}/{len(checks)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
