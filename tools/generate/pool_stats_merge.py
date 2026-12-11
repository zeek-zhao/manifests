#!/usr/bin/env python3
"""pool_stats_merge.py — v2 方案 B：构建期采集体积 → config/data/pool-stats.json。

输入：SIZE_OK <组> <字节> 行文件（bundle-build build-push 步骤逐桶采集）。
逻辑：与仓库既有 pool-stats.json 合并（未重建桶沿用旧数据——缓存语义），
每条记录 {repos?, size_bytes, size_mb, updated}；size_mb 保留 1 位小数。
失败（缺输入/解析空）退出码 1——CI 红提示排查，不静默写空。
"""
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


def merge(sizes_file, stats_path):
    lines = [l.strip() for l in Path(sizes_file).read_text(
        encoding="utf-8").splitlines() if l.strip()]
    if not lines:
        print("错误：体积输入为空（%s 无 SIZE_OK 行）" % sizes_file, file=sys.stderr)
        return 1
    stats = {}
    p = Path(stats_path)
    if p.is_file():
        try:
            stats = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            print("警告：既有 %s 解析失败（%s），按空重建" % (p, e), file=sys.stderr)
            stats = {}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # v2 迁移（GUIDE-image-governance §3）：菜单展示列——镜像名 + 包级可见性。
    # 可见性是 ghcr 包级属性（全部桶同包 manifests），匿名探测一次：200=public、404=private、
    # 网络失败=unknown（CI 直连 ghcr 正常；离线场景菜单显示「未知」不编造）。
    owner = "zeek"
    try:
        import pool_config
        owner = getattr(pool_config, "OWNER", owner)
    except Exception:
        pass
    visibility = "unknown"
    try:
        import urllib.request
        tok = json.load(urllib.request.urlopen(
            "https://ghcr.io/token?service=ghcr.io&scope=repository:%s/manifests:pull"
            % owner, timeout=10))["token"]
        req = urllib.request.Request("https://ghcr.io/v2/%s/manifests/tags/list?n=1"
                                     % owner, headers={"Authorization": "Bearer %s" % tok})
        urllib.request.urlopen(req, timeout=10)
        visibility = "public"
    except urllib.error.HTTPError as e:
        visibility = "private" if e.code in (401, 403, 404) else "unknown"
    except Exception:
        visibility = "unknown"
    for l in lines:
        parts = l.split()
        if len(parts) != 3 or parts[0] != "SIZE_OK":
            print("警告：跳过异常行 %r" % l, file=sys.stderr)
            continue
        _, group, b = parts
        try:
            nbytes = int(b)
        except ValueError:
            print("警告：跳过非数字体积 %r" % l, file=sys.stderr)
            continue
        stats[group] = {"size_bytes": nbytes, "size_mb": round(nbytes / 1048576, 1),
                        "image_ref": "ghcr.io/%s/manifests:%s" % (owner, group),
                        "visibility": visibility,
                        "updated": now}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(stats, ensure_ascii=False, indent=2,
                            sort_keys=True) + "\n", encoding="utf-8")
    print("POOL_STATS_OK %s：%d 桶（本次更新 %d）" % (p, len(stats), len(lines)))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("用法: pool_stats_merge.py <sizes.txt> <config/data/pool-stats.json>",
              file=sys.stderr)
        sys.exit(2)
    sys.exit(merge(sys.argv[1], sys.argv[2]))
