#!/usr/bin/env python3
"""P2-1：Markdown 文档内链校验——扫描 README 与 docs/**/*.md 中引用的 docs/ 相对路径，验证文件存在。

退出码：0=全部可达；1=存在断链（打印 `<md>:<行> -> <路径>`）。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINK_RE = re.compile(r"`?(docs/[A-Za-z0-9._/\-]+\.(?:md|xml|xlsx|json))`?")


def iter_docs():
    yield ROOT / "README.md"
    yield from sorted((ROOT / "docs").rglob("*.md"))


def main() -> int:
    broken = []
    for md in iter_docs():
        if not md.is_file():
            continue
        for no, line in enumerate(md.read_text(encoding="utf-8").splitlines(), 1):
            if "<!-- mdlinks:ignore" in line:  # 前缀豁免，可带注释文本
                continue  # 行级豁免：历史 commit message 等不可改写记录
            work = re.sub(r"https?://\S+", " ", line)  # URL 里的路径段不算内链
            for m in LINK_RE.finditer(work):
                target = ROOT / m.group(1)
                if not target.exists():
                    broken.append("%s:%d -> %s" % (md.relative_to(ROOT), no, m.group(1)))
    for b in broken:
        print("断链:", b)
    if broken:
        print("共 %d 处断链" % len(broken))
        return 1
    print("md 内链校验 OK（README + docs/**/*.md）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
