#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pool_kit —— 消费套件 README 生成器（mirror 流程主线）。

单一事实源：consumer-kit.yml 在构建 kit 时调用 render_readme()，
动态注入「可用镜像清单」（ghcr tags/list + pools-manifest 统计），
保证 kit 内说明与 ghcr 实际产物一致。
"""
# --- toolchain layering bootstrap: 分层后裸名 import 兼容（仓库内多目录 / kit 扁平双布局）---
import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir()]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
# --- end bootstrap ---
from pathlib import Path

import pool_config

HEADER = """manifests 镜像池消费套件（离线工作流 · mirror 主线）
======================================================
前提：python3.10+（纯标准库）；还原 private 仓库需 JWE 私钥（管理员离线分发）。

一、解包本套件
  docker pull ghcr.io/zeek-zhao/manifests:kit
  docker create --name kit ghcr.io/zeek-zhao/manifests:kit
  docker cp kit:/kit ./pool-kit && docker rm kit
  cd pool-kit && sha256sum -c checksums.txt

二、可用镜像清单（本套件构建时自 ghcr 实时查询）
{manifest_section}

三、还原仓库内容（mirror 流程 · 组镜像内为裸仓本体）
  # public 仓（明文层）无需 --key/--decoder
  python3 pool_restore.py \\
    --image ghcr.io/zeek-zhao/manifests:<组> \\
    --meta  ghcr.io/zeek-zhao/manifests:<组>-meta \\
    --repo <仓库名> [--key <私钥> --decoder ./ctd-decoder] --out restore/
  预期：RESTORE_OK <仓库> -> restore/pools/<组>/<仓库>.tar（sha256 … 对账一致）
  要取历史版本：把 <组> 换成日期 tag <组>-<YYYYMMDD>（保留策略=固定+最近 3 个日期）。

四、镜像仓库落位（mirror 流程 · 推荐，得到可直接使用的裸仓）
  # 方式 1（推荐）：复用第三步还原产物，零二次下载
  python3 pool_mirror.py --from-restore restore/<组> --mirror-root ~/mirror --flat
  # 方式 2：在线直落（跳过还原，从池拉取；--repos 可选子集，缺省全组）
  python3 pool_mirror.py \\
    --image ghcr.io/zeek-zhao/manifests:<组> \\
    --meta  ghcr.io/zeek-zhao/manifests:<组>-meta \\
    [--repos 仓1,仓2] --key <私钥> --decoder ./ctd-decoder \\
    --mirror-root ~/mirror [--flat] [--fresh]
  预期：MIRROR_OK <仓> -> ~/mirror/<仓>.git；已落位且 HEAD 一致 → SKIP_MIRROR（不重复下载）；
        生成 mirror-manifest.txt 与 pool-manifest.xml（remote fetch 指向本地路径）。
        方式 1 为移动语义：还原目录 projects/ 移空，裸仓仅 mirror 目录一份。

五、落位后的使用（离线消费终点）
  # 方式 A：直接使用裸仓
  git clone file://$HOME/mirror/<仓>.git
  # 方式 B：repo 多仓工作流（清单已生成在 mirror 目录）
  repo init -u file://$HOME/mirror/pool-manifest.xml -m pool-manifest.xml
  repo sync --local-only            # 全部从本地落位区取，不出网
  # LFS 仓：指针在组池内；对象内容走 <组>-<仓>-lfs 内容镜像（管理员按需构建），
  #   还原后按 lfs-manifest.json 对账回填：python3 pool_restore.py --lfs …

FAQ：
Q1  docker pull ghcr.io/zeek-zhao/manifests:<组> 报
    "failed to get stream processor for ...encrypted"？
A1  预期行为。组镜像含加密层，docker daemon 无法解包属安全机制正常工作。
    还原/落位一律走本套件 pool_restore.py / pool_mirror.py（ghcr HTTP API
    直拉层 blob 本地解密，不依赖 daemon）；仅 :kit 镜像可 docker pull + cp。

Q2  --repo 报"位于加密层，还原需 --key"？
A2  该仓属 private 组（加密层），向管理员索取 JWE 私钥后加
    --key <私钥> --decoder ./ctd-decoder 再执行。

完整文档：manifests 仓库 docs/00-guide/GUIDE-20261204-005-encrypted-restore-quick-v1.0.md
"""


def render_readme(groups, date_tag=""):
    """groups: {组名: {"repos": N, "private": M}}；返回完整 README 文本。"""
    lines = ["  组镜像（ghcr.io/zeek-zhao/manifests）      仓库数   private",
             "  " + "-" * 58]
    for g in sorted(groups):
        info = groups[g]
        lines.append("  manifests:%-14s %3d 个仓库（含 %d 个 private）" % (g, info["repos"], info.get("private", 0)))
        lines.append("  manifests:%-14s （历史日期 tag：%s-<YYYYMMDD>）" % (g + "-meta", g))
    lines.append("")
    lines.append("")
    lines.append("  大仓独立镜像（D3，浅仓：仅 default 分支当前版本）：")
    big = pool_config.big_repos()  # config.yaml lists.big_repos（原 pool-big-whitelist.txt）
    if big:
        for ln in big:
            g, _, rp = str(ln).partition(":")
            pure = rp.rsplit("/", 1)[-1].replace(".git", "")
            lines.append("  manifests:%-14s 浅仓本体（shallow，无需解密）" % ("%s-%s-big" % (g, pure)))
    else:
        lines.append("  （暂无）")
    lines.append("")
    lines.append("  共 %d 个组镜像（+ 对应 -meta 载荷镜像与 :kit 本套件）。" % len(groups))
    lines.append("  各组内包含哪些仓库：还原或落位后见 pools-manifest.json；")
    lines.append("  或离线查询 mirror-manifest.txt（pool_mirror 落位时生成，--flat 布局）。")
    return HEADER.format(manifest_section="\n".join(lines))
