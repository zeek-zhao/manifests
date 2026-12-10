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
# 仓库布局下排除 kit 抽取目录 pool-tools（旧版模块会遮蔽 tools/common 权威源）
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
# --- end bootstrap ---
import pool_config

HEADER = """manifests 离线消费套件（plan → apply → verify 一键还原）
======================================================
前提：python3.10+（纯标准库）；还原私有仓库需 JWE 私钥（管理员离线分发）。

一、解包本套件
  # 用随套件分发的 kit_pull.py 拉取并解包（curl/python3 即可）
  python3 kit_pull.py {image_repo}:kit ./pool-kit
  cd pool-kit && sha256sum -c checksums.txt
  # 或运行 pool-installer.sh 一键完成选组/计划/还原/落位

二、可用镜像清单（本套件构建时生成，按桶列出）
{manifest_section}

三、先出计划（零下载）
  bash pool-installer.sh --dry-run --group robot,vue
  # 输出：组数/仓数/所需分桶与体积/是否需私钥/落位目录；确认后再执行

四、还原与落位（零交互、可重放、可续跑）
  bash pool-installer.sh --group esp --yes [--key-dir ~/.secrets]
  # 业务逻辑在 pool_orchestrator.py：plan → apply（按 image 路由逐桶落位，
  # PoolState 命中跳过）→ verify（落位覆盖计划，缺漏即失败）。
  # 编排内部调用 pool_restore.py（解密+sha256 对账）与 pool_mirror.py（落位）。
  # 真身落 <mirror-root>/<owner>/<repo>.git（PLN-20261210-001 顶层布局）。

五、落位后使用（离线消费终点）
  # 方式 A：直接使用裸仓
  git clone file://$HOME/mirror/<owner>/<仓>.git
  # 方式 B：repo 多仓工作流（本地清单已生成在 mirror 根目录）
  repo init -u {image_repo}:<清单> -m default-local.xml --no-clone-bundle
  repo sync --local-only            # 全部从本地落位区取，不出网
  # ② 更新：repo init -u file://$HOME/mirror/default-local.xml -m default-local.xml && repo sync
  # ③ 初次：repo init -u <公开清单> --reference=$HOME/mirror && repo sync --local-only --no-clone-bundle

FAQ：
Q1  提示"位于加密层，需 --key"？
A1  该仓属私有分桶，向管理员索取 JWE 私钥后加 --key-dir <私钥目录> 再执行。
Q2  是否需要 GitHub 令牌（PAT）？
A2  还原与拉取默认匿名、不需要 PAT；仅在回推代码或克隆远端清单时按 GitHub 惯例注入。

完整文档：manifests 仓库 docs/00-guide/GUIDE-restore-oneclick.md
"""



def render_readme(groups, date_tag=""):
    """groups: {组名: {"repos": N, "private": M}}；返回完整 README 文本。"""
    lines = ["  组镜像（%s）      仓库数   private" % pool_config.IMAGE_REPO,
             "  " + "-" * 58]
    for g in sorted(groups):
        info = groups[g]
        lines.append("  manifests:%-14s %3d 个仓库（含 %d 个 private）" % (g, info["repos"], info.get("private", 0)))
        lines.append("  manifests:%-14s （历史日期 tag：%s-<YYYYMMDD>）" % (g + "-meta", g))
    lines.append("")
    lines.append("")
    lines.append("  共 %d 个镜像桶（+ 对应 -meta 载荷镜像与 :kit 本套件）。" % len(groups))
    lines.append("  每组/每仓镜像均为全量 mirror（D8 不浅克隆）；单仓 >%dGB 构建即报错 rc=10，"
                 "需在 Excel image 列人工指定 big-<仓名> 例外桶（B20/R08）。"
                 % int(pool_config.REPO_MAX_GB))
    lines.append("  各组内包含哪些仓库：还原或落位后见 pools-manifest.json；")
    lines.append("  或离线查询 mirror-manifest.txt（pool_mirror 落位时生成）。")
    return HEADER.format(manifest_section="\n".join(lines), image_repo=pool_config.IMAGE_REPO)
