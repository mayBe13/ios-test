#!/usr/bin/env python3
"""本地预检：把能在 Windows 上验证的东西全查一遍，避免第一次 CI 白跑。

只做静态一致性检查，不编译任何 Swift。支持的形态是「一个仓库里多个 app」：
每个 app 一个 target、源码在 Sources/<Target>/、plist 单独一份、在 workflow 的
matrix 里有一行。新 app 用 tools/new_app.py 生成，三处会同时写好，这里负责核对
三处没走偏。

跑法：python tools/preflight.py
"""

import plistlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = Path(".github/workflows/ios-build.yml")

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
    for rel in ["project.yml", str(WORKFLOW), ".gitignore"]:
        check((ROOT / rel).is_file(), f"存在 {rel}")

    project = load_yaml(ROOT / "project.yml")
    workflow = load_yaml(ROOT / WORKFLOW)
    check(project is not None and workflow is not None,
          "PyYAML 可用，两个 YAML 能解析")

    raw_wf = (ROOT / WORKFLOW).read_text(encoding="utf-8") if (ROOT / WORKFLOW).is_file() else ""

    if not project or not workflow:
        return report()

    project_name = project.get("name", "")
    targets = project.get("targets") or {}
    depl = ((project.get("options") or {}).get("deploymentTarget") or {}).get("iOS", "")

    check(bool(project_name), "project.yml 有 name", project_name)
    check(len(targets) >= 1, "至少一个 target", ", ".join(targets))

    # --- 2. workflow 的 matrix 与 project.yml 的 target 一一对应 ---
    include = ((((workflow.get("jobs") or {}).get("build") or {})
                .get("strategy") or {}).get("matrix") or {}).get("include") or []
    m_targets = [str(e.get("target", "")) for e in include if isinstance(e, dict)]
    check(sorted(m_targets) == sorted(targets),
          "workflow matrix 与 project.yml 的 target 一一对应",
          f"matrix: {', '.join(m_targets) or '(空)'} / targets: {', '.join(targets)}")

    check(f"-project \"$PROJ\"" in raw_wf and f"PROJ: {project_name}.xcodeproj" in raw_wf,
          "workflow 的 xcodeproj 名 == project.yml 的 name", f"{project_name}.xcodeproj")

    # --- 3. 逐个 target 查设置、plist、源码 ---
    for tname, tcfg in targets.items():
        tname = str(tname)
        tsettings = ((tcfg or {}).get("settings") or {}).get("base") or {}
        product = tsettings.get("PRODUCT_NAME", "")
        bundle = tsettings.get("PRODUCT_BUNDLE_IDENTIFIER", "")
        plist_rel = tsettings.get("INFOPLIST_FILE", "")

        check(product == tname, f"[{tname}] PRODUCT_NAME == target", f"{product} / {tname}")
        check(bool(re.fullmatch(r"com\.truhc\.[a-z0-9]+", bundle or "")),
              f"[{tname}] bundle id 形态合法", bundle)

        entry = next((e for e in include if str(e.get("target", "")) == tname), None)
        if entry is None:
            check(False, f"[{tname}] workflow matrix 里有这一行")
        else:
            check(str(entry.get("bundle_id", "")) == bundle,
                  f"[{tname}] matrix 的 bundle_id 与 project.yml 一致",
                  f"{entry.get('bundle_id')} / {bundle}")

        # 源码目录：自己一份，且恰好一个 @main
        src_paths = [s.get("path") for s in (tcfg.get("sources") or []) if isinstance(s, dict)]
        check(len(src_paths) == 1 and src_paths[0] == f"Sources/{tname}",
              f"[{tname}] 源码目录是 Sources/{tname}", ", ".join(str(p) for p in src_paths))
        swift = sorted((ROOT / f"Sources/{tname}").glob("*.swift"))
        check(len(swift) >= 1, f"[{tname}] 有 .swift 源码", f"{len(swift)} 个")
        mains = sum(len(re.findall(r"^\s*@main\b", s.read_text(encoding="utf-8", errors="replace"),
                                    re.MULTILINE)) for s in swift)
        check(mains == 1, f"[{tname}] 这个 target 恰好一个 @main", f"{mains} 个")
        imports = [s.name for s in swift
                   if "import SwiftUI" in s.read_text(encoding="utf-8", errors="replace")]
        check(bool(imports), f"[{tname}] 有文件导入 SwiftUI", ", ".join(imports))

        # plist
        plist_file = ROOT / plist_rel if plist_rel else None
        check(bool(plist_rel) and plist_file.is_file(),
              f"[{tname}] INFOPLIST_FILE 存在", str(plist_rel))
        if not (plist_file and plist_file.is_file()):
            continue
        try:
            with plist_file.open("rb") as fh:
                plist = plistlib.load(fh)
        except Exception as exc:  # noqa: BLE001
            check(False, f"[{tname}] plist 能解析", str(exc))
            continue
        check(True, f"[{tname}] plist 能解析")

        check(plist.get("CFBundleIdentifier") == "$(PRODUCT_BUNDLE_IDENTIFIER)",
              f"[{tname}] plist 的 bundle id 走构建设置", str(plist.get("CFBundleIdentifier")))
        check(plist.get("CFBundleExecutable") == "$(EXECUTABLE_NAME)",
              f"[{tname}] plist 的 CFBundleExecutable 走构建设置",
              str(plist.get("CFBundleExecutable")))
        check(plist.get("KSCommit") == "$(KSCOMMIT)",
              f"[{tname}] plist 的 KSCommit 走 KSCOMMIT 构建设置",
              str(plist.get("KSCommit")))
        check(str(plist.get("MinimumOSVersion", "")) == str(depl),
              f"[{tname}] plist 最低系统版本 == deploymentTarget",
              f"{plist.get('MinimumOSVersion')} / {depl}")
        check(bool(re.fullmatch(r"\d+(\.\d+)*", str(plist.get("CFBundleShortVersionString", "")))),
              f"[{tname}] 版本号是纯数字", str(plist.get("CFBundleShortVersionString")))
        build = str(plist.get("CFBundleVersion", ""))
        if build == "$(CURRENT_PROJECT_VERSION)":
            cpv = str(tsettings.get("CURRENT_PROJECT_VERSION", ""))
            check(bool(re.fullmatch(r"\d+", cpv)),
                  f"[{tname}] 构建号走 CURRENT_PROJECT_VERSION，工程里有数字默认值", cpv)
        else:
            check(bool(re.fullmatch(r"\d+", build)),
                  f"[{tname}] 构建号是纯数字（但没走 CURRENT_PROJECT_VERSION）", build)
        check(bool(re.fullmatch(r"\d+(\.\d+)*", str(tsettings.get("MARKETING_VERSION", "")))),
              f"[{tname}] MARKETING_VERSION 是数字串", str(tsettings.get("MARKETING_VERSION")))
        check("UILaunchScreen" in plist, f"[{tname}] 有 UILaunchScreen（否则上下黑边）")

    # --- 4. workflow 的注入与命名 ---
    check("KSCOMMIT=" in raw_wf, "workflow 用 KSCOMMIT= 注入构建标识（不改共享 plist）")
    check('CURRENT_PROJECT_VERSION="$GITHUB_RUN_NUMBER"' in raw_wf,
          "workflow 用 run_number 当构建号")
    check('APP="build/Release-iphoneos/$TARGET.app"' in raw_wf,
          "workflow 的 .app 路径用 $TARGET")
    check('IPA: ${{ matrix.target }}-unsigned.ipa' in raw_wf,
          "workflow 的 IPA 名由 target 派生（${{ matrix.target }}-unsigned.ipa）")
    check(raw_wf.count('"$IPA"') + raw_wf.count('"$IPA.sha256"') >= 3,
          "workflow 里打包/哈希/发布都用 $IPA", f"{raw_wf.count('$IPA')} 处引用")

    # 连推多个提交时会排队等 macOS runner；concurrency 让同一个 target 只跑最新的。
    # group 里不带 matrix.target 的话，多个 app 的 job 会互相取消（只剩一个出包）。
    conc = (((workflow.get("jobs") or {}).get("build") or {}).get("concurrency") or {})
    group = str(conc.get("group", ""))
    check("matrix.target" in group,
          "workflow concurrency 的 group 里带 matrix.target（否则多 app 互相取消）",
          group or "(没配 concurrency)")

    # --- 5. 忽略规则 ---
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ["build/", "*.ipa"]:
        check(pattern in ignore, f".gitignore 忽略 {pattern}")

    return report()


def report() -> int:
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
