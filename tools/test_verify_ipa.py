#!/usr/bin/env python3
"""验证「验证器」：给 verify_ipa.py 喂几个故意做坏的 IPA，确认它真的会拦。

一个只会对好包说 PASS 的校验脚本没有价值——它必须对坏包说 FAIL。
这里不依赖任何真实 IPA，全部在临时目录里现场拼出来：

  1. 好包      → 应该 exit 0
  2. x86_64 包 → 应该 exit 1（那是模拟器包，装不上真机）
  3. 截断的包  → 应该 exit 1（下载没完成）
  4. 缺 Info.plist → 应该 exit 1

跑法：python tools/test_verify_ipa.py
"""

import plistlib
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERIFIER = ROOT / "tools" / "verify_ipa.py"

CPU_ARM64 = 0x0100000C
CPU_X86_64 = 0x01000007
MH_MAGIC_64 = 0xFEEDFACF


def macho(cputype: int) -> bytes:
    """拼一个足够骗过头部检查的 64 位 Mach-O。"""
    header = struct.pack("<IiiIIIII", MH_MAGIC_64, cputype, 0, 2, 0, 0, 0, 0)
    return header + b"\x00" * 4096


def plist_bytes(commit="bd492ad", build="6") -> bytes:
    import io

    info = {
        "CFBundleIdentifier": "com.truhc.iostest",
        "CFBundleExecutable": "IOSTest",
        "CFBundleVersion": build,
        "CFBundleShortVersionString": "1.0",
        "KSCommit": commit,
        "MinimumOSVersion": "16.0",
        "UIFileSharingEnabled": True,
    }
    buf = io.BytesIO()
    plistlib.dump(info, buf)
    return buf.getvalue()


def build_ipa(path: Path, cputype=CPU_ARM64, with_plist=True, commit="bd492ad", build="6") -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Payload/IOSTest.app/IOSTest", macho(cputype))
        if with_plist:
            z.writestr("Payload/IOSTest.app/Info.plist", plist_bytes(commit, build))


def run(path: Path) -> tuple[int, str]:
    p = subprocess.run(
        [sys.executable, str(VERIFIER), str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return p.returncode, p.stdout


def main() -> int:
    cases: list[tuple[str, Path, int]] = []
    tmp = Path(tempfile.mkdtemp(prefix="verify_ipa_test_"))

    good = tmp / "good.ipa"
    build_ipa(good)
    cases.append(("好包（arm64，真值齐全）", good, 0))

    sim = tmp / "sim.ipa"
    build_ipa(sim, cputype=CPU_X86_64)
    cases.append(("模拟器包（x86_64）", sim, 1))

    truncated = tmp / "truncated.ipa"
    build_ipa(truncated)
    truncated.write_bytes(truncated.read_bytes()[:200])
    cases.append(("截断的包（下载没完成）", truncated, 1))

    noplist = tmp / "noplist.ipa"
    build_ipa(noplist, with_plist=False)
    cases.append(("缺 Info.plist", noplist, 1))

    dev = tmp / "dev.ipa"
    build_ipa(dev, commit="dev")
    cases.append(("KSCommit 还是 dev", dev, 1))

    failed = 0
    for name, path, expect in cases:
        code, out = run(path)
        ok = code == expect
        if not ok:
            failed += 1
        print(f"[{'PASS' if ok else 'FAIL'}] {name:<28} expect_exit={expect} got={code}")
        if not ok:
            print("      输出片段: " + " / ".join(out.strip().splitlines()[-3:]))

    print(f"\n{len(cases) - failed}/{len(cases)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
