#!/usr/bin/env python3
"""Swift 源文件结构自检（不编译，只查最容易犯的错）。

查三件事：
  1. 花括号 / 圆括号是否配平（先剥掉注释）
  2. 三引号字符串 ``` 的个数是否为偶数
  3. 每个文件是否有 import

递归扫 Sources/ 下所有 .swift（多 app 时每个 target 一个子目录）。
跑法：python tools/structcheck.py
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "Sources"


def strip_comments(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    src = re.sub(r"//[^\n]*", "", src)
    return src


def main() -> int:
    files = sorted(SOURCES.rglob("*.swift"))
    if not files:
        print("找不到 .swift")
        return 1

    failed = 0
    for path in files:
        raw = path.read_text(encoding="utf-8", errors="replace")
        body = strip_comments(raw)

        braces = body.count("{") - body.count("}")
        parens = body.count("(") - body.count(")")
        brackets = body.count("[") - body.count("]")
        triples = body.count('\"\"\"')
        imports = len(re.findall(r"^\s*import\s+\w+", raw, re.MULTILINE))

        ok = braces == 0 and parens == 0 and brackets == 0 and triples % 2 == 0 and imports > 0
        if not ok:
            failed += 1

        rel = path.relative_to(SOURCES).as_posix()
        print(
            f"[{'PASS' if ok else 'FAIL'}] {rel:<34} "
            f"brace={braces:+d} paren={parens:+d} bracket={brackets:+d} "
            f"triple={triples} import={imports} lines={raw.count(chr(10)) + 1}"
        )

    print(f"\n{len(files) - failed}/{len(files)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
