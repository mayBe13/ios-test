#!/usr/bin/env python3
"""校验下载到的未签名 IPA，确认它是真的、是给 iPhone 的、是这次 CI 的包。

跑法：
    python tools/verify_ipa.py IOSTest-unsigned.ipa
    python tools/verify_ipa.py IOSTest-unsigned.ipa --commit a394baa
    python tools/verify_ipa.py IOSTest-unsigned.ipa --sha256 <Release 附件里的那个值>

检查项：
  1. 结构：Payload/IOSTest.app/{IOSTest, Info.plist} 都在
  2. Info.plist 关键字段：bundle id、KSCommit（不是 dev）、CFBundleVersion（纯数字）、MinimumOSVersion
  3. 可执行文件是真 Mach-O，且架构含 arm64（不是给模拟器的 x86_64）
  4. 可选：KSCommit 与期望的 commit 短哈希一致，防止拿错包
  5. 可选：文件 sha256 与期望一致，防止下载被截断成半截包
"""

import argparse
import hashlib
import plistlib
import struct
import sys
import zipfile
from pathlib import Path

EXPECT_BUNDLE_ID = "com.truhc.iostest"
EXPECT_MIN_OS = "16.0"

CPU_TYPE_ARM64 = 0x0100000C
CPU_TYPE_X86_64 = 0x01000007

MH_MAGIC = 0xFEEDFACE
MH_MAGIC_64 = 0xFEEDFACF
FAT_MAGIC = 0xCAFEBABE
FAT_MAGIC_64 = 0xCAFEBABF

results: list[tuple[bool, str, str]] = []


def check(ok: bool, name: str, detail: str = "") -> None:
    results.append((ok, name, detail))


def macho_arches(data: bytes) -> list[int]:
    """返回 Mach-O 里出现的 CPU 类型列表（thinned 或 fat 都支持）。"""
    if len(data) < 8:
        return []
    magic_be = struct.unpack(">I", data[0:4])[0]
    magic_le = struct.unpack("<I", data[0:4])[0]

    if magic_be in (FAT_MAGIC, FAT_MAGIC_64):
        nfat = struct.unpack(">I", data[4:8])[0]
        arches = []
        for i in range(nfat):
            off = 8 + i * 20
            cputype = struct.unpack(">i", data[off:off + 4])[0]
            arches.append(cputype & 0xFFFFFFFF)
        return arches

    if magic_le in (MH_MAGIC, MH_MAGIC_64) or magic_be in (MH_MAGIC, MH_MAGIC_64):
        endian = "<" if magic_le in (MH_MAGIC, MH_MAGIC_64) else ">"
        cputype = struct.unpack(endian + "i", data[4:8])[0]
        return [cputype & 0xFFFFFFFF]

    return []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ipa", nargs="?", default="IOSTest-unsigned.ipa")
    ap.add_argument("--commit", default=None, help="期望的 commit 短哈希")
    ap.add_argument("--build", default=None, help="期望的构建号")
    ap.add_argument("--sha256", default=None, help="期望的 sha256（Release 附件 .sha256 里那个）")
    args = ap.parse_args()

    path = Path(args.ipa)
    if not path.is_file():
        print(f"找不到 {path}")
        return 1

    size = path.stat().st_size
    print(f"文件: {path.name}  {size:,} 字节")

    # 先比哈希：下载被截断/半截是最常见的事故，zip 检查反而可能碰巧能开
    if args.sha256:
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        ok = actual.lower() == args.sha256.strip().lower()
        check(ok, "sha256 与期望一致（下载完整）", f"{actual[:16]}… vs {args.sha256[:16]}…")
        if not ok:
            print(f"[FAIL] 哈希不符：实际 {actual}，期望 {args.sha256} —— 重新下载，不要用半截文件")
            return 1

    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        check(False, "IPA 是合法 zip")
        print("\n[FAIL] 不是合法 zip，下载多半没完成")
        return 1
    check(True, "IPA 是合法 zip")

    names = set(zf.namelist())
    app_dir = "Payload/IOSTest.app/"
    check(app_dir + "Info.plist" in names, "有 Payload/IOSTest.app/Info.plist")
    check(app_dir + "IOSTest" in names, "有 Payload/IOSTest.app/IOSTest")
    if app_dir + "Info.plist" not in names or app_dir + "IOSTest" not in names:
        for ok, name, detail in results:
            print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        return 1

    info = plistlib.loads(zf.read(app_dir + "Info.plist"))
    exe = zf.read(app_dir + "IOSTest")

    bid = info.get("CFBundleIdentifier")
    commit = str(info.get("KSCommit"))
    build = str(info.get("CFBundleVersion"))
    min_os = str(info.get("MinimumOSVersion"))

    check(bid == EXPECT_BUNDLE_ID, "bundle id 正确", str(bid))
    check(commit != "dev" and len(commit) >= 7 and all(c in "0123456789abcdef" for c in commit[:7]),
          "KSCommit 是真实短哈希", commit)
    check(build.isdigit(), "CFBundleVersion 是纯数字", build)
    check(min_os == EXPECT_MIN_OS, f"最低系统版本是 {EXPECT_MIN_OS}", min_os)
    check(info.get("CFBundleExecutable") == "IOSTest", "CFBundleExecutable 指向 IOSTest",
          str(info.get("CFBundleExecutable")))
    check(info.get("UIFileSharingEnabled") is True, "开了文件共享（能在「文件」App 里看沙盒）")

    arches = macho_arches(exe)
    named = {CPU_TYPE_ARM64: "arm64", CPU_TYPE_X86_64: "x86_64"}
    arch_txt = ", ".join(named.get(a, hex(a)) for a in arches) or "未识别"
    check(CPU_TYPE_ARM64 in arches, "可执行文件含 arm64", f"{arch_txt} / {len(exe):,} 字节")
    check(CPU_TYPE_X86_64 not in arches, "没有混进 x86_64（那是模拟器包）", arch_txt)

    if args.commit:
        check(commit.startswith(args.commit[:7]) or args.commit[:7] == commit[:7],
              "KSCommit 与期望 commit 一致", f"{commit} vs {args.commit[:7]}")
    if args.build:
        check(build == args.build, "构建号与期望一致", f"{build} vs {args.build}")

    width = max(len(n) for _, n, _ in results)
    failed = 0
    for ok, name, detail in results:
        if not ok:
            failed += 1
        line = f"[{'PASS' if ok else 'FAIL'}] {name.ljust(width)}"
        if detail:
            line += f"  <- {detail}"
        print(line)

    print(f"\n{len(results) - failed}/{len(results)} 通过")
    if failed:
        return 1

    print(f"\n结论：这是 commit {commit[:7]}、build {build} 的真 iPhone 包，可以拿去签名装机。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
