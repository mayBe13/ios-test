#!/usr/bin/env python3
"""给仓库加一个新 app 的骨架：源码、plist、project.yml target、workflow matrix 行，
四件事一次写全，再跑一遍预检。

用法：
    python tools/new_app.py Note com.truhc.note --display "笔记"

生成的 app 只依赖「能重建的数据」：设置存 UserDefaults，沙盒里写的东西可以一键清空。
等你确认重签是覆盖安装之后，再往里加"存了就不该丢"的东西。

注意配额：免费 Apple ID 同时只能装 3 个 App（SideStore 占 1 个），
安装时才会占用 App ID 名额，所以多建几个 target 本身不花钱，装几个才是关键。
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

APP_SWIFT = """import SwiftUI

@main
struct {name}App: App {{
    var body: some Scene {{
        WindowGroup {{
            ContentView()
        }}
    }}
}}
"""

CONTENT_SWIFT = '''import SwiftUI

/// 新 app 的起点。规矩只有一条：
/// 第一版别把「存了就不该丢」的东西当既成事实——重签是不是覆盖安装还没验证。
/// 所以这里设置走 UserDefaults（丢了重设），沙盒文件可以一键清空。
struct ContentView: View {
    @AppStorage("launchCount") private var launchCount = 0

    private var buildLine: String {
        let commit = Bundle.main.object(forInfoDictionaryKey: "KSCommit") as? String ?? "dev"
        let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "?"
        return "\\(commit) · build \\(build)"
    }

    var body: some View {
        NavigationStack {
            List {
                Section("构建") {
                    LabeledContent("名称", value: Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? "?")
                    LabeledContent("标识", value: buildLine)
                    LabeledContent("bundle", value: Bundle.main.bundleIdentifier ?? "?")
                }
                Section("运行") {
                    LabeledContent("启动次数", value: "\\(launchCount)")
                    LabeledContent("沙盒", value: NSHomeDirectory())
                        .textSelection(.enabled)
                }
                Section {
                    Button("复制诊断") {
                        UIPasteboard.general.string = [
                            "bundle: \\(Bundle.main.bundleIdentifier ?? "?")",
                            "build: \\(buildLine)",
                            "启动次数: \\(launchCount)",
                            "沙盒: \\(NSHomeDirectory())"
                        ].joined(separator: "\\n")
                    }
                }
            }
            .navigationTitle("__DISPLAY__")
            .onAppear { launchCount += 1 }
        }
    }
}
'''

PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
\t<key>CFBundleDevelopmentRegion</key>
\t<string>en</string>
\t<key>CFBundleExecutable</key>
\t<string>$(EXECUTABLE_NAME)</string>
\t<key>CFBundleIdentifier</key>
\t<string>$(PRODUCT_BUNDLE_IDENTIFIER)</string>
\t<key>CFBundleInfoDictionaryVersion</key>
\t<string>6.0</string>
\t<key>CFBundleName</key>
\t<string>$(PRODUCT_NAME)</string>
\t<key>CFBundleDisplayName</key>
\t<string>{display}</string>
\t<key>CFBundlePackageType</key>
\t<string>APPL</string>
\t<key>CFBundleShortVersionString</key>
\t<string>1.0</string>
\t<key>CFBundleVersion</key>
\t<string>$(CURRENT_PROJECT_VERSION)</string>
\t<key>KSCommit</key>
\t<string>$(KSCOMMIT)</string>
\t<key>LSRequiresIPhoneOS</key>
\t<true/>
\t<key>MinimumOSVersion</key>
\t<string>16.0</string>
\t<key>UIRequiredDeviceCapabilities</key>
\t<array>
\t\t<string>arm64</string>
\t</array>
\t<key>UISupportedInterfaceOrientations</key>
\t<array>
\t\t<string>UIInterfaceOrientationPortrait</string>
\t</array>
\t<key>UILaunchScreen</key>
\t<dict/>
\t<key>UIFileSharingEnabled</key>
\t<true/>
\t<key>LSSupportsOpeningDocumentsInPlace</key>
\t<true/>
</dict>
</plist>
"""

TARGET_BLOCK = """  {name}:
    type: application
    platform: iOS
    sources:
      - path: Sources/{name}
    settings:
      base:
        PRODUCT_BUNDLE_IDENTIFIER: {bundle}
        PRODUCT_NAME: {name}
        CURRENT_PROJECT_VERSION: 1
        MARKETING_VERSION: "1.0"
        INFOPLIST_FILE: Resources/{name}/Info.plist
        GENERATE_INFOPLIST_FILE: NO
        TARGETED_DEVICE_FAMILY: "1,2"
        CODE_SIGNING_ALLOWED: NO
        CODE_SIGNING_REQUIRED: NO
        CODE_SIGN_IDENTITY: ""
        DEVELOPMENT_TEAM: ""
        ONLY_ACTIVE_ARCH: NO
"""

MATRIX_BLOCK = """          - target: {name}
            bundle_id: {bundle}
"""


def fail(msg: str) -> None:
    print(f"✗ {msg}")
    sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name", help="target 名，PascalCase，例如 Note")
    ap.add_argument("bundle", help="bundle id，例如 com.truhc.note")
    ap.add_argument("--display", default="", help="桌面显示名，默认同 target 名")
    args = ap.parse_args()

    name = args.name
    bundle = args.bundle
    display = args.display or name

    if not re.fullmatch(r"[A-Z][A-Za-z0-9]*", name):
        fail(f"target 名要用 PascalCase（字母数字、首字母大写）：{name}")
    if not re.fullmatch(r"com\.truhc\.[a-z0-9]+", bundle):
        fail(f"bundle id 要形如 com.truhc.xxx：{bundle}")

    src_dir = ROOT / "Sources" / name
    res_dir = ROOT / "Resources" / name
    if src_dir.exists() or res_dir.exists():
        fail(f"Sources/{name} 或 Resources/{name} 已存在，换个名字")

    proj_file = ROOT / "project.yml"
    wf_file = ROOT / ".github/workflows/ios-build.yml"
    proj = proj_file.read_text(encoding="utf-8")
    wf = wf_file.read_text(encoding="utf-8")

    if f"\n  {name}:" in proj:
        fail(f"project.yml 里已经有 {name} 这个 target")

    anchor = "    # --- 新 target 加在这一行之前 ---"
    if anchor not in proj:
        fail("project.yml 里找不到插入锚点，先确认文件没被改乱")

    mf_anchor = "          - target: IOSTest\n            bundle_id: com.truhc.iostest\n"
    if mf_anchor not in wf:
        fail("workflow 里找不到 matrix 锚点（IOSTest 那一行）")

    src_dir.mkdir(parents=True)
    res_dir.mkdir(parents=True)
    (src_dir / f"{name}App.swift").write_text(APP_SWIFT.format(name=name), encoding="utf-8")
    (src_dir / "ContentView.swift").write_text(CONTENT_SWIFT.replace("__DISPLAY__", display),
                                              encoding="utf-8")
    (res_dir / "Info.plist").write_text(PLIST.format(display=display), encoding="utf-8")

    proj = proj.replace(anchor, TARGET_BLOCK.format(name=name, bundle=bundle) + anchor)
    proj_file.write_text(proj, encoding="utf-8")

    # matrix 插在 IOSTest 那两行之后
    wf = wf.replace(mf_anchor, mf_anchor + MATRIX_BLOCK.format(name=name, bundle=bundle))
    wf_file.write_text(wf, encoding="utf-8")

    print(f"✓ 生成 Sources/{name}/（{name}App.swift, ContentView.swift）")
    print(f"✓ 生成 Resources/{name}/Info.plist（显示名：{display}）")
    print(f"✓ project.yml 加了 target {name}（{bundle}）")
    print("✓ workflow matrix 加了对应一行")

    print("\n跑预检自检：")
    rc = subprocess.call([sys.executable, str(ROOT / "tools" / "preflight.py")])
    if rc != 0:
        print("\n预检没过，先修再 push。")
        return rc
    print(f"\n下一步：git add -A && git commit -m \"{name}: 骨架\" && git push")
    print(f"CI 会自动按 matrix 出 {name}-unsigned.ipa。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
