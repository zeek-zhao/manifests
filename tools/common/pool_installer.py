#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pool_installer.py — 独立交付安装器纯逻辑库（TSK-20261129-022）。

bash 壳（pool-installer.sh）负责环境自检/registry API 解 kit/交互菜单；
本模块提供可测试的纯函数：代理列表解析与 URL 改写、展示清单组装、
勾选解析（含默认全选）、密钥提示文案。全部标准库，无网络调用。
"""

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
    """解析代理列表：非注释非空行 `前缀 说明` → [(prefix, desc)]，保持文件顺序。"""
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split(None, 1)
        out.append((parts[0], parts[1] if len(parts) > 1 else ""))
    return out


def rewrite_image(mirror, image_ref):
    """镜像引用地址改写：ghcr.io/owner/name:tag → mirror/owner/name:tag（registry API/collect 复用）。"""
    if not mirror:
        return image_ref
    return image_ref.replace("ghcr.io/", mirror + "/", 1)


def rewrite_api(mirror, api_url):
    """ghcr API/blob 地址改写：https://ghcr.io/v2/... → https://mirror/v2/...。"""
    if not mirror:
        return api_url
    return api_url.replace("https://ghcr.io", "https://" + mirror, 1)


def build_display(pools_man):
    """组装展示清单：[(行文本, name, encrypted)]；行=组 / 仓 / 用途。"""
    group = pools_man.get("group", "")
    rows = []
    for r in pools_man.get("repos", []):
        purpose = r.get("purpose") or "（用途未登记）"
        rows.append(("%s / %s / %s" % (group, r["name"], purpose), r["name"], bool(r.get("encrypted"))))
    return rows


def parse_selection(spec, names, default_all=True):
    """勾选解析：空串=默认全选（default_all）；否则按 1 起始序号（支持逗号/范围 a-b）。

    返回 (选中名列表或 None, 错误信息)；越界/非数字/0 序号显式报错带 token，绝不静默丢弃（M33/F-52）。
    """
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
    """加密仓密钥提示文案：JWE 私钥与 GitHub PAT 分层说明（K-5）。

    - JWE 私钥：仅用于还原 ghcr 加密镜像层，分发渠道=管理者备份仓库。
    - GitHub PAT：仅用于 owner 模式拉私有包、克隆 manifest / 回推代码，二者不可互换。
    """
    enc = [n for n in selected if n in set(encrypted_names)]
    if not enc:
        return ""
    return ("所选包含加密仓：%s\n"
            "【凭证一 / JWE 私钥】用于还原 ghcr 加密镜像层：需要 jwe.key（PKCS8），"
            "分发渠道=管理者的备份仓库（地址由管理者提供），取得后存放 ./pool-tools/jwe.key（权限 600）。\n"
            "【凭证二 / GitHub PAT】仅用于拉私有包、克隆 manifest 仓与回推代码，与 JWE 私钥不同、不可互换；"
            "公开仓两者都不需要。" % "、".join(enc))


def parse_owner_xml(xml_text):
    """Q1/T5：从 by-owner/<owner>.xml 提取仓纯名白名单（去 .git 后缀）。

    XML 来自快照 name 列（owner/repo.git），是 owner 仓名的权威源；owner 模式据此
    过滤逐组 --list，绕开线上 pools-manifest origin 字段缺失导致的 36 vs 62 漏匹配。
    纯函数、标准库，便于 BDD 覆盖。
    """
    import xml.etree.ElementTree as ET
    out = []
    try:
        root = ET.fromstring(xml_text or "")
    except ET.ParseError:
        return out
    for proj in root.iter("project"):
        name = (proj.get("name") or "").strip()
        if "/" not in name:
            continue
        pure = name.rsplit("/", 1)[1]
        if pure.endswith(".git"):
            pure = pure[:-4]
        if pure:
            out.append(pure)
    return out


def parse_listing(text):
    """解析 --list 输出（仓行='  - 仓名 / 用途 / 加密'）→ [仓名…]，保序。"""
    out = []
    for line in (text or "").splitlines():
        if not line.startswith("  - "):
            continue
        name = line[4:].split(" / ")[0].strip()
        if name:
            out.append(name)
    return out


def snapshot_group_listing(snapshot_path, group):
    """T7：从本地快照派生某组的 --list 兼容文本（消除逐组 registry API）。

    B17/F-77：过滤口径与还原单元统一为桶（image==group）。groups 口径会把多组
    私有仓（groups 含 linux 等）混进公开桶清单，行尾「加密」误触发 _NEED_KEY，
    --yes 无 key 时 rc=6 误阻断纯明文组合。
    name 为 owner/repo.git → 取纯仓名（去 host/owner/.git）；
    encrypted 口径与构建期一致（仓库属性==private）。返回与 pool_restore --list 同格式的行列表：
      '  - 纯仓名 / 用途 / 加密|明文'
    组不存在或快照不可读 → 返回 []。纯函数、标准库，便于离线 kit 与 BDD 覆盖。
    """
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
    """B7-2：从快照派生组全集（菜单来源，不再以 registry tag 当组清单）。

    仅统计 repositories[].groups 实际出现的组（含 zeek/other）；按字母序返回。
    快照不可读 → 返回 []（installer 回退 config.yaml lists.groups）。
    """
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
    """B18/P0-1：退役名单——优先快照 config.retired_images（单一源链
    config.yaml → 快照），缺失时回退 pool_config.retired_images()。"""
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
    """B18/P0-1：可选桶集合（唯一口径）=快照 image 桶集合 − retired − 桶维 0 仓。

    返回 (buckets 字母序列表, retired 集合)。快照不可读 → ([], retired)。
    选组=选可还原桶：菜单、编号映射、合法性校验、并集清单全部以这份集合为准
    （红线 7：不新增第二份组/桶数据源，一切以 Excel 快照为准）。"""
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
    """v2-B：读 pool-stats.json（构建期体积采集）→ {组: size_mb}；不可读 → {}。"""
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
    """B10/[4/5]：从快照派生选组菜单数据。

    返回 {group: {"repos": 仓数, "size_mb": 体积, "private": 含私有仓数}}。
    v2-B：体积 = pool-stats.json（构建期 ghcr 实测压缩口径）；未重建桶沿用旧数据；
    无数据 → 0.0（菜单层显示「未知」，不编造）。
    快照不可读 → {}（installer 回退只显示仓数）。

    B17/D4：菜单只展示「可还原」的组——退役组（config.retired_images，如
    smoke/ai/app/blog/devops）与桶维度 0 仓的组（仓已全部并入其它桶）一律剔除；
    否则用户选了必以 rc=1「缺桶阻断」收场（红线 4：阻断但不该让它被选出来）。
    retired 名单优先读快照 config（单一源链 config.yaml → 快照），缺失时回退
    pool_config.retired_images()。
    """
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
    """组编号菜单：'N) 组（M 仓）'，顺序与 listing 键序一致。"""
    if isinstance(listing, dict):
        return ["%d) %s（%d 仓）" % (i, g, len(v)) for i, (g, v) in enumerate(listing.items(), 1)]
    return ["1) owner（%d 仓）" % len(listing)]


def probe_key_dir(candidates, exists_flags):
    """按顺序返回首个存在的 key 目录；都不存在返回 None。只读引用，不复制。"""
    for cand, ok in zip(candidates, exists_flags):
        if ok:
            return cand
    return None


def parse_group_selection(spec, groups):
    """解析组多选（空格分隔编号）→ (选中组名列表, 错误信息)。

    spec 为空 → 默认选第 1 组。任何 token 非数字或越界 → (None, 原因)。
    """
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
        name = groups[idx - 1]
        if name not in picked:
            picked.append(name)
    return picked, ""
