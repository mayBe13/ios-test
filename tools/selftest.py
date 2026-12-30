#!/usr/bin/env python3
r"""本机全绿自测：把散着的几个自检一口气跑完，一条命令给结论。

跑法：
    python tools/selftest.py            # 跑全部
    python tools/selftest.py --ipa ..\IOSTest-unsigned.ipa --commit <短哈希> --build <N>
                                       # 另外再验一遍手上的 IPA（可选）

包含：
  1. preflight      —— 多 target 的配置一致性（project.yml / plist / workflow matrix）
  2. structcheck    —— Swift 括号、三引号、import
  3. test_verify_ipa—— 用 5 个合成坏包证 verify_ipa 抓得住问题
  4. check_result --selftest —— 重签判定逻辑四条反例
  5. （可选）verify_ipa 验真包

这些都不编译 Swift、不联网，纯本机。CI 能编过与否还得看 Actions。
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"


def run(argv: list[str]) -> tuple[bool, str]:
    proc = subprocess.run([sys.executable, *argv], capture_output=True, text=True)
    tail = [line for line in proc.stdout.strip().splitlines() if line.strip()]
    last = tail[-1] if tail else (proc.stderr.strip().splitlines() or [""])[-1]
    return proc.returncode == 0, last


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ipa", default="", help="额外验一个 IPA 文件")
    ap.add_argument("--commit", default="", help="该 IPA 的期望 commit 短哈希")
    ap.add_argument("--build", default="", help="该 IPA 的期望构建号")
    ap.add_argument("--sha256", default="", help="该 IPA 的期望哈希（抄 .sha256 附件）")
    args = ap.parse_args()

    jobs: list[tuple[str, list[str]]] = [
        ("preflight（配置一致性）", [str(TOOLS / "preflight.py")]),
        ("structcheck（Swift 结构）", [str(TOOLS / "structcheck.py")]),
        ("verify_ipa 反例集", [str(TOOLS / "test_verify_ipa.py")]),
        ("check_result 反例集", [str(TOOLS / "check_result.py"), "--selftest"]),
    ]

    if args.ipa:
        extra = [str(TOOLS / "verify_ipa.py"), args.ipa]
        for flag, val in (("--sha256", args.sha256), ("--commit", args.commit), ("--build", args.build)):
            if val:
                extra += [flag, val]
        jobs.append(("verify_ipa 验真包", extra))

    width = max(len(name) for name, _ in jobs)
    failed: list[tuple[str, list[str]]] = []
    for name, argv in jobs:
        ok, tail = run(argv)
        if not ok:
            failed.append((name, argv))
        print(f"[{'PASS' if ok else 'FAIL'}] {name.ljust(width)}  <- {tail}")

    print(f"\n{len(jobs) - len(failed)}/{len(jobs)} 项全绿" if not failed else f"\n{len(failed)} 项失败")
    for name, argv in failed:
        print(f"\n--- {name} 输出 ---")
        print(subprocess.run([sys.executable, *argv], capture_output=True, text=True).stdout)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
