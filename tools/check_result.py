#!/usr/bin/env python3
"""把手机 App 里「复制」出来的那段文本，判成明确的 PASS / FAIL。

App 的复制内容长这样（顺序固定）：

    bundle: com.truhc.iostest
    build: bd492ad · build 6
    版本: 1.0 (6)
    描述文件到期: 2027-01-05 12:00
    描述文件剩余: 7 天 3 小时
    启动次数: 3
    首次运行: 2026-12-29T06:50:11Z
    IDFV: A1B2C3D4 (未变)
    设备: iPhone · iOS 26.2
    沙盒: /var/mobile/Containers/...
    记录:
    2026-12-29T06:51:02Z  第 1 次启动

两种用法：

  1. 首次装机，只看这一份是否装对
       python tools/check_result.py first.txt

  2. 重签前后各存一份，判断「数据到底丢没丢」
       python tools/check_result.py --before before.txt --after after.txt

判定依据（README 里那三条）：
  · first-run.txt 的首次运行时间：覆盖安装不变，卸载重装会变
  · IDFV：本厂商 App 全卸干净才变
  · 记录列表和启动次数：覆盖安装应继续累加/保留
  · 描述文件到期时间：重签应该往后跳（至少不倒退）
"""

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

EXPECT_BUNDLE = "com.truhc.iostest"


def parse(text: str) -> dict:
    """把复制文本解析成字段字典。宽松匹配，允许前后有杂行。"""
    out: dict = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("bundle:"):
            out["bundle"] = line.split(":", 1)[1].strip()
        elif line.startswith("build:"):
            out["build_raw"] = line.split(":", 1)[1].strip()
        elif line.startswith("版本:"):
            out["version_raw"] = line.split(":", 1)[1].strip()
        elif line.startswith("描述文件到期:"):
            out["expiry"] = line.split(":", 1)[1].strip()
        elif line.startswith("描述文件剩余:"):
            out["remain"] = line.split(":", 1)[1].strip()
        elif line.startswith("启动次数:"):
            out["launch"] = int(re.sub(r"\D", "", line.split(":", 1)[1]) or 0)
        elif line.startswith("首次运行:"):
            out["first_run"] = line.split(":", 1)[1].strip()
        elif line.startswith("IDFV:"):
            body = line.split(":", 1)[1].strip()
            m = re.match(r"([0-9A-Fa-f\-]+)\s*(?:\((.*)\))?", body)
            if m:
                out["idfv"] = m.group(1)
                out["idfv_state"] = (m.group(2) or "").strip()
        elif line.startswith("设备:"):
            out["device"] = line.split(":", 1)[1].strip()
        elif line.startswith("沙盒:"):
            out["sandbox"] = line.split(":", 1)[1].strip()
        elif line == "记录:":
            out["records"] = []

    # 记录行：形如 "2026-12-29T06:51:02Z  第 1 次启动"
    in_records = False
    for raw in text.splitlines():
        line = raw.strip()
        if line == "记录:":
            in_records = True
            continue
        if in_records and re.match(r"^\d{4}-\d{2}-\d{2}T", line):
            out.setdefault("records", []).append(line)

    build_raw = out.get("build_raw", "")
    m = re.match(r"([0-9a-f]{7,40})\s*·\s*build\s*(\d+)", build_raw)
    if m:
        out["commit"] = m.group(1)
        out["build"] = m.group(2)
    return out


def parse_when(text: str):
    """把 'yyyy-MM-dd HH:mm' 或 ISO8601 解析成 datetime；解析不出返回 None。"""
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text.strip(), fmt)
        except ValueError:
            continue
    return None


def judge_single(d: dict) -> list[tuple[bool, str, str]]:
    res = []
    res.append((d.get("bundle") == EXPECT_BUNDLE, "bundle id 对", str(d.get("bundle"))))
    res.append(("commit" in d, "build 行能解析出 commit · build N", str(d.get("build_raw"))))
    res.append((bool(d.get("first_run", "").startswith("20")), "有首次运行时间", str(d.get("first_run"))))
    res.append((d.get("launch", 0) >= 1, "启动次数已累加", str(d.get("launch"))))
    res.append((len(d.get("idfv", "")) >= 8, "IDFV 已取到", str(d.get("idfv"))))
    res.append((d.get("device", "").startswith("iPhone"), "跑在 iPhone 上", str(d.get("device"))))
    res.append((parse_when(d.get("expiry", "")) is not None,
                "有描述文件到期时间（说明是用你的 Apple ID 签的）",
                str(d.get("expiry"))))
    return res


def judge_resign(before: dict, after: dict) -> list[tuple[bool, str, str]]:
    res = []
    res.append((after.get("build") != before.get("build"),
                "构建号变了（确实换了新包）",
                f"{before.get('build')} -> {after.get('build')}"))
    res.append((before.get("first_run") == after.get("first_run") and bool(after.get("first_run")),
                "首次运行时间没变（沙盒没被清）",
                f"{after.get('first_run')}"))
    res.append((before.get("idfv") == after.get("idfv"),
                "IDFV 没变（不是卸载重装）",
                f"{after.get('idfv')}"))
    res.append((after.get("launch", 0) > before.get("launch", 0),
                "启动次数继续累加",
                f"{before.get('launch')} -> {after.get('launch')}"))
    res.append((len(after.get("records", [])) >= len(before.get("records", [])),
                "记录没变少（重签前为空时只比数量）",
                f"{len(before.get('records', []))} -> {len(after.get('records', []))}"))
    b_exp = parse_when(before.get("expiry", ""))
    a_exp = parse_when(after.get("expiry", ""))
    if b_exp is not None and a_exp is not None:
        if a_exp > b_exp:
            name = "描述文件到期时间往后跳了（重签真的生效）"
        elif a_exp == b_exp:
            name = "到期时间没变（同一天内重签属正常，没倒退就行）"
        else:
            name = "描述文件到期时间倒退了（签成了更旧的描述文件）"
        res.append((a_exp >= b_exp, name, f"{after.get('expiry')} 之前是 {before.get('expiry')}"))
    return res


def show(title: str, rows: list[tuple[bool, str, str]]) -> bool:
    print(f"\n== {title} ==")
    width = max(len(n) for _, n, _ in rows)
    ok_all = True
    for ok, name, detail in rows:
        ok_all = ok_all and ok
        line = f"[{'PASS' if ok else 'FAIL'}] {name.ljust(width)}"
        if detail:
            line += f"  <- {detail}"
        print(line)
    return ok_all


SAMPLE_FIRST = """bundle: com.truhc.iostest
build: bd492ad · build 6
版本: 1.0 (6)
描述文件到期: 2027-01-05 12:00
描述文件剩余: 7 天 3 小时
启动次数: 1
首次运行: 2026-12-29T06:50:11Z
IDFV: A1B2C3D4 (未变)
设备: iPhone · iOS 26.2
沙盒: /var/mobile/Containers/Data/Application/ABC/Documents
记录:
"""


def selftest() -> int:
    """用合成样本证明判定逻辑抓得住典型错，也不误杀正常情况。"""
    before = SAMPLE_FIRST
    after_ok = SAMPLE_FIRST.replace("build 6", "build 7").replace("(6)", "(7)") \
        .replace("启动次数: 1", "启动次数: 3") \
        .replace("2027-01-05 12:00", "2027-01-12 12:00") \
        .replace("记录:\n", "记录:\n2026-12-29T06:51:02Z  第 1 次启动\n2026-12-29T06:52:10Z  第 2 次启动\n")
    after_wiped = after_ok.replace("2026-12-29T06:50:11Z", "2026-12-30T01:00:00Z").replace("A1B2C3D4", "FFFF9999")
    # 签成了更旧的描述文件：到期时间倒退，等于 7 天倒计时没重置
    after_back = after_ok.replace("2027-01-12 12:00", "2026-12-20 12:00")
    # 同一天内重签：到期时间一模一样，这是正常情况，不该判失败
    after_same = after_ok.replace("2027-01-12 12:00", "2027-01-05 12:00")

    b, a_ok, a_bad = parse(before), parse(after_ok), parse(after_wiped)
    a_back, a_same = parse(after_back), parse(after_same)

    ok1 = all(r[0] for r in judge_resign(b, a_ok))
    ok2 = not all(r[0] for r in judge_resign(b, a_bad))
    ok3 = not all(r[0] for r in judge_resign(b, a_back))
    ok4 = all(r[0] for r in judge_resign(b, a_same))
    print(f"[{'PASS' if ok1 else 'FAIL'}] 覆盖安装、到期时间往后跳 -> PASS")
    print(f"[{'PASS' if ok2 else 'FAIL'}] 被卸载重装（首次运行/IDFV 都变）-> FAIL")
    print(f"[{'PASS' if ok3 else 'FAIL'}] 到期时间倒退（签了更旧的描述文件）-> FAIL")
    print(f"[{'PASS' if ok4 else 'FAIL'}] 同一天重签、到期时间相同 -> PASS（不该误杀）")
    return 0 if (ok1 and ok2 and ok3 and ok4) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", nargs="?", help="单份快照文本")
    ap.add_argument("--before", help="重签前的快照")
    ap.add_argument("--after", help="重签后的快照")
    ap.add_argument("--selftest", action="store_true", help="跑合成样本自测")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    if args.before and args.after:
        b = parse(Path(args.before).read_text(encoding="utf-8-sig", errors="replace"))
        a = parse(Path(args.after).read_text(encoding="utf-8-sig", errors="replace"))
        single_ok = show("重签后这份本身", judge_single(a))
        resign_ok = show("重签前后对比", judge_resign(b, a))
        print("\n结论：" + ("数据没丢，重签是覆盖安装 ✅" if (single_ok and resign_ok) else "有问题，看上面 FAIL 行 ❌"))
        return 0 if (single_ok and resign_ok) else 1

    if args.file:
        d = parse(Path(args.file).read_text(encoding="utf-8-sig", errors="replace"))
        ok = show("装机单份快照", judge_single(d))
        print("\n结论：" + ("装对了，第一条判定标准过 ✅" if ok else "有字段不对，看上面 FAIL ❌"))
        return 0 if ok else 1

    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
