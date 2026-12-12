# -*- coding: utf-8 -*-
"""pool_installer.py — 独立交付安装器纯逻辑库（TSK-20261129-022）。"""

# --- toolchain layering bootstrap: 分层后裸名 import 兼容（仓库内多目录 / kit 扁平双布局）---
import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
# 仓库布局下排除 kit 抽取目录 pool-tools（旧版模块会遮蔽 tools/common 权威源）
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
# --- end bootstrap ---
# D4：默认镜像站从 config.yaml lists.proxy_candidates() 派生（单一来源），不再写死。
try:
    import pool_config as _pc
    _PCS = _pc.proxy_candidates()
    DEFAULT_MIRROR_FIRST = _PCS[0][0] if _PCS else "ghcr.nju.edu.cn"
except Exception:  # 离线 kit 场景无 config.yaml 时回退
    DEFAULT_MIRROR_FIRST = "ghcr.nju.edu.cn"

def parse_mirrors(text):
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split(None, 1)
        out.append((parts[0], parts[1] if len(parts) > 1 else ""))
    return out

def rewrite_image(mirror, image_ref):
    if not mirror:
        return image_ref
    return image_ref.replace("ghcr.io/", mirror + "/", 1)

def rewrite_api(mirror, api_url):
    if not mirror:
        return api_url
    return api_url.replace("https://ghcr.io", "https://" + mirror, 1)

def build_display(pools_man):
    group = pools_man.get("group", "")
    rows = []
    for r in pools_man.get("repos", []):
        purpose = r.get("purpose") or "（用途未登记）"
        rows.append(("%s / %s / %s" % (group, r["name"], purpose), r["name"], bool(r.get("encrypted"))))
    return rows

def parse_selection(spec, names, default_all=True):
    spec = (spec or "").strip()
    if not spec:
        return (list(names) if default_all else []), None
    picked = set()
    for tok in spec.replace("，", ",").replace(" ", ",").split(","):
        tok = tok.strip()
        if not tok:
            continue
        if "-" in tok:
            a, b = tok.split("-", 1)
            if not (a.isdigit() and b.isdigit()):
                return None, "ERR:编号「%s」非法（应为数字或范围 a-b，可选 1-%d）" % (tok, len(names))
            a_i, b_i = int(a), int(b)
            if a_i < 1 or b_i > len(names) or a_i > b_i:
                return None, "ERR:编号「%s」越界（可选 1-%d）" % (tok, len(names))
            for i in range(a_i, b_i + 1):
                picked.add(i)
        else:
            if not tok.isdigit():
                return None, "ERR:编号「%s」非数字（可选 1-%d）" % (tok, len(names))
            i = int(tok)
            if i == 0:
                return None, "ERR:编号「%s」不是有效仓序号（仓序号从 1 开始，可选 1-%d）" % (tok, len(names))
            if i > len(names):
                return None, "ERR:编号「%s」越界（可选 1-%d）" % (tok, len(names))
            picked.add(i)
    return [names[i - 1] for i in sorted(picked)], None

def key_notice(selected, encrypted_names):
    enc = [n for n in selected if n in set(encrypted_names)]
    if not enc:
        return ""
    return ("所选包含加密仓：%s\n"
            "【凭证一 / JWE 私钥】用于还原 ghcr 加密镜像层：需要 jwe.key（PKCS8），"
            "分发渠道=管理者的备份仓库（地址由管理者提供），取得后存放 ./pool-tools/jwe.key（权限 600）。\n"
            "【凭证二 / GitHub PAT】仅用于拉私有包、克隆 manifest 仓与回推代码，与 JWE 私钥不同、不可互换；"
            "公开仓两者都不需要。" % "、".join(enc))

def parse_listing(text):
    out = []
    for line in (text or "").splitlines():
        if not line.startswith("  - "):
            continue
        name = line[4:].split(" / ")[0].strip()
        if name:
            out.append(name)
    return out

def snapshot_group_listing(snapshot_path, group):
    import json
    from pathlib import Path as _Path
    try:
        data = json.loads(_Path(snapshot_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = []
    for r in data.get("repositories", []):
        if (str(r.get("image") or "").strip()) != group:
            continue
        full = str(r.get("name") or "").strip()
        pure = full.rsplit("/", 1)[-1]
        if pure.endswith(".git"):
            pure = pure[:-4]
        if not pure:
            continue
        purpose = str(r.get("purpose") or "").strip() or "（用途未登记）"
        enc = "加密" if str(r.get("仓库属性", "")).strip() == "private" else "明文"
        rows.append("  - %s / %s / %s" % (pure, purpose, enc))
    return rows

def snapshot_groups(snapshot_path):
    import json
    from pathlib import Path as _Path
    try:
        data = json.loads(_Path(snapshot_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    groups = set()
    for r in data.get("repositories", []):
        for g in (r.get("groups") or []):
            gs = str(g).strip()
            if gs:
                groups.add(gs)
    return sorted(groups)

def _snapshot_retired(snapshot_path):
    import json
    from pathlib import Path as _Path
    try:
        data = json.loads(_Path(snapshot_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    retired = {str(x).strip() for x in ((data.get("config") or {}).get("retired_images") or []) if str(x).strip()}
    if not retired:
        try:
            from pool_config import retired_images as _ri
            retired = set(_ri())
        except Exception:
            retired = {"smoke", "ai", "app", "blog", "devops"}
    return retired

def snapshot_active_buckets(snapshot_path):
    import json
    from pathlib import Path as _Path
    retired = _snapshot_retired(snapshot_path)
    try:
        data = json.loads(_Path(snapshot_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], retired
    buckets = {}
    for r in data.get("repositories", []):
        img = str(r.get("image") or "").strip()
        if img and img not in retired:
            buckets[img] = buckets.get(img, 0) + 1
    return sorted(buckets), retired

def load_pool_stats(stats_path):
    import json
    from pathlib import Path as _Path
    try:
        data = json.loads(_Path(stats_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for g, v in (data or {}).items():
        if isinstance(v, dict) and isinstance(v.get("size_mb"), (int, float)):
            out[g] = float(v["size_mb"])
    return out

def snapshot_group_menu(snapshot_path, stats_path=None):
    import json
    from pathlib import Path as _Path
    retired = _snapshot_retired(snapshot_path)
    try:
        data = json.loads(_Path(snapshot_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    stats = load_pool_stats(stats_path) if stats_path else {}
    buckets = {}
    for r in data.get("repositories", []):
        img = str(r.get("image") or "").strip()
        if img:
            buckets[img] = buckets.get(img, 0) + 1
    menu = {}
    for r in data.get("repositories", []):
        # B17/D4：菜单计数与还原单元一致——桶（image 列）维度，而非 groups 维度
        # （选组=拉该桶分片；分片只含 image==组名 的仓。zeek 组 groups 口径 62 仓、
        #  桶口径 21 仓，菜单必须显示 21 才与实际还原对得上）。
        g = str(r.get("image") or "").strip()
        if not g or g in retired:
            continue
        private = str(r.get("仓库属性", "")).strip() == "private"
        item = menu.setdefault(g, {"repos": 0, "size_mb": stats.get(g, 0.0)
                                   if isinstance(stats.get(g), (int, float)) else 0.0,
                                   "private": 0,
                                   "image_ref": "", "visibility": "unknown"})
        try:
            from pool_config import IMAGE_REPO as _irepo
        except Exception:
            _irepo = "ghcr.io/zeek/manifests"
        if isinstance(stats.get(g), dict):
            item["image_ref"] = stats[g].get("image_ref") or "%s:%s" % (_irepo, g)
            item["visibility"] = stats[g].get("visibility", "unknown")
        else:
            item["image_ref"] = "%s:%s" % (_irepo, g)
        item["repos"] += 1
        if private:
            item["private"] += 1
    return menu

def group_menu(listing):
    if isinstance(listing, dict):
        return ["%d) %s（%d 仓）" % (i, g, len(v)) for i, (g, v) in enumerate(listing.items(), 1)]
    return ["1) owner（%d 仓）" % len(listing)]

def probe_key_dir(candidates, exists_flags):
    for cand, ok in zip(candidates, exists_flags):
        if ok:
            return cand
    return None

def parse_group_selection(spec, groups):
    tokens = (spec or "").replace("，", " ").split()
    if not tokens:
        if not groups:
            return [], ""
        return [groups[0]], ""
    # T3：owner 已并入普通编号，不再有特殊 0；0 视为越界编号，由下方范围校验统一拒绝。
    picked = []
    for tok in tokens:
        if not tok.isdigit():
            return None, "无效编号「%s」（请输入数字编号，空格分隔）" % tok
        idx = int(tok)
        if idx < 1 or idx > len(groups):
            return None, "编号 %d 越界（可选范围 1-%d）" % (idx, len(groups))
        name = groups[idx - 1].split("\t")[0].strip()
        if name not in picked:
            picked.append(name)
    return picked, ""
