#!/usr/bin/env python3
# TSK-20261210-009 D3：CONTAINERS.md 渲染（release-pool.yml stats 步）
# 数据源：仓库快照 config/data/manifests-excel-snapshot.json（桶/仓/体积/加密唯一权威源）
#       + ghcr tag 全集（pool_restore.py --list-tags 产物文件，验证发布状态）。
# 用法: render_containers_md.py --snapshot <json> --published-tags <txt> --out CONTAINERS.md
import argparse, collections, datetime, json, sys
from pathlib import Path

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--published-tags", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--owner", default="")
    a = ap.parse_args()
    snap = json.load(open(a.snapshot, encoding="utf-8"))
    repos = snap.get("repositories", [])
    tags = set()
    for line in Path(a.published_tags).read_text(encoding="utf-8").splitlines():
        t = line.strip()
        if t:
            tags.add(t)
    today = datetime.date.today().strftime("%Y%m%d")
    buckets = collections.defaultdict(lambda: {"n": 0, "gb": 0.0, "enc": 0, "purposes": []})
    for r in repos:
        img = r.get("image")
        if not img:
            continue
        b = buckets[img]
        b["n"] += 1
        b["gb"] += float(r.get("size_mb") or 0) / 1024.0
        if r.get("仓库属性") == "private":
            b["enc"] += 1
        if r.get("purpose"):
            b["purposes"].append(r["purpose"])
    lines = [
        "# CONTAINERS.md — 镜像池容器清单",
        "",
        "生成时间: %s ｜ 数据源: 仓库快照（%d 仓）+ ghcr tag 实测" % (
            datetime.datetime.now().strftime("%Y-%m-%d %H:%M UTC"), len(repos)),
        "",
        "| 桶 | 仓数 | 加密仓 | 体积(GB) | 当日tag | 还原命令 |",
        "|---|---|---|---|---|---|",
    ]
    ok_all = True
    for img in sorted(buckets):
        b = buckets[img]
        base = "%s/%s" % (a.owner, img) if a.owner else img
        day_tag = "%s-%s" % (img, today)
        pub = "✅" if day_tag in tags else "❌未发布"
        if day_tag not in tags:
            ok_all = False
        restore = ("encrypted（restore-run.sh，需 jwe.key）" if b["enc"] else "明文直拉")
        lines.append("| %s | %d | %d | %.1f | %s | %s |" % (img, b["n"], b["enc"], b["gb"], pub, restore))
    lines += [
        "",
        "总计: %d 桶 ｜ %.1f GB ｜ 加密仓 %d" % (
            len(buckets), sum(b["gb"] for b in buckets.values()),
            sum(b["enc"] for b in buckets.values())),
        "",
        "还原: 交互 `pool-installer.sh`（首次）→ 编辑 pool-restore.env → `restore-run.sh <env>`（批量）；",
        "离线清单: manifests:git 镜像 + pool-env.sh（GUIDE-restore-oneclick §7）。",
    ]
    Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("CONTAINERS.md: %d 桶, 全部当日tag已发布=%s" % (len(buckets), ok_all))
    return 0 if ok_all else 1  # 非零=有桶未发布（供编排告警，不阻断 manifests:git）

if __name__ == "__main__":
    sys.exit(main())
