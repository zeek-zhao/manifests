import sys as _bootstrap_sys; from pathlib import Path as _BootstrapPath; _HERE = _BootstrapPath(__file__).resolve().parent; _CHAINS = ("common", "generate", "sync", "build", "consume"); _TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir() if p.is_dir() and p.name not in ('pool-tools', '__pycache__')]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT; import pool_config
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
  # 方式 B：repo 多仓工作流（F-96：manifest 直指真仓，本地 XML 清单已退役）
  # 初次/更新统一（组参数 -g 来自安装器累积的 pool-groups.txt；--reference 走本地对象优先）：
  bash $HOME/mirror/checkout.sh <目标目录>
  # 日常增量同步（F-99）：git 裸镜像 fetch 只增不减 + 镜像层可达校验
  bash mirror-sync.sh $HOME/mirror            # --repos-only / --images-only 可选
  # 更新代码（F-99b/e）：mirror-sync 后重跑 checkout.sh——repo sync 按 manifest 钉的新
  # revision 挪动工作区，sync 完成自动切到默认分支（dest-branch → origin/HEAD →
  # main/master，逐仓报 ahead/behind），之后 git pull 直接可用；
  # 开发也可 repo start <branch> [--all] 建分支后正常 git pull。
  # GitHub 代理（F-99e，替代 GIT_URL_PREFIX）：受限网络时
  #   bash github-proxy-config.sh set <代理主机> <代理key>   # 写全局 insteadOf（5 域）
  #   bash github-proxy-config.sh status / unset            # 查看（key 掩码）/ 撤销
  # 等价手工：repo init -u https://github.com/zeek-zhao/manifests.git -b main \
  #   -m manifests/default.xml -g <组列表> --reference=$HOME/mirror/ --no-clone-bundle && repo sync -j4

FAQ：
Q1  提示"位于加密层，需 --key"？
A1  该仓属私有分桶，向管理员索取 JWE 私钥后加 --key-dir <私钥目录> 再执行。
Q2  是否需要 GitHub 令牌（PAT）？
A2  还原与拉取默认匿名、不需要 PAT；私有仓（如 manifests.git）mirror-sync fetch 需认证时，
    在 pool-restore.env 设 GH_PAT=<token>（仅 fetch 时临时注入，不写裸仓 config 不落盘）。
Q3  mirror-sync 某仓 FAIL？
A3  FAIL 行带真实 fetch stderr 摘要，按报错处理：认证/超时类设 GH_PAT（私有仓）或
    bash github-proxy-config.sh set <代理主机> <代理key>（写全局 insteadOf 走代理）后
    重跑；镜像源由安装器启动菜单选择（F-99f：1=ghcr.io 直连默认，2~6=国内代理源），
    后期切换编辑 pool-restore.env 的 GHCR_BASE 即可。
    origin 缺失的落位仓由 manifests XML 映射兜底注入；登记表不在候选位置时 --stats 显式指定。
Q4  checkout.sh 报 manifest not available / repo init 失败？
A4  checkout.sh 会输出「原因分析 + 建议动作」块（F-99h）：多为旧版落位清单结构不一致
    （default.xml 在仓库根）→ 重跑安装器更新落位产物（不删除既有镜像），或
    bash <mirror根>/mirror-sync.sh 刷新 manifests.git 后重跑；网络类先
    bash github-proxy-config.sh set。清单镜像与种子不会被自动删除；
    列表类临时文件保留在 pool-tools/.trash/（可手动清理）。
Q5  提示/话术还是旧文案？
A5  本地工具包是旧版且探测链路失效：bash pool-installer.sh --force 无条件重取 :kit
    （更新落盘后自动重启进新版安装器）；完全离线时用 --offline 跳过远端探测直接复用
    本地工具包与已落位镜像/裸仓（与 --force 互斥）。
    推荐一律走封装脚本：更新镜像 bash <mirror根>/mirror-sync.sh、检出/更新工作区
    bash <mirror根>/checkout.sh <工作区>（自动切分支）、代理 bash github-proxy-config.sh set。

完整文档：manifests 仓库 docs/00-guide/GUIDE-main.md
"""
def render_readme(groups, date_tag=""):
    lines = ["  组镜像（%s）      仓库数   private" % pool_config.IMAGE_REPO,
             "  " + "-" * 58]
    for g in sorted(groups):
        info = groups[g]; lines.append("  manifests:%-14s %3d 个仓库（含 %d 个 private）" % (g, info["repos"], info.get("private", 0))); lines.append("  manifests:%-14s （历史日期 tag：%s-<YYYYMMDD>）" % (g + "-meta", g))
    lines.append(""); lines.append(""); lines.append("  共 %d 个镜像桶（+ 对应 -meta 载荷镜像与 :kit 本套件）。" % len(groups))
    lines.append("  每组/每仓镜像均为全量 mirror（D8 不浅克隆）；单仓 >%dGB 构建即报错 rc=10，"
                 "需在 Excel image 列人工指定 big-<仓名> 例外桶（B20/R08）。"
                 % int(pool_config.REPO_MAX_GB))
    lines.append("  各组内包含哪些仓库：还原或落位后见 pools-manifest.json；"); lines.append("  或离线查询 mirror-manifest.txt（pool_mirror 落位时生成）。"); return HEADER.format(manifest_section="\n".join(lines), image_repo=pool_config.IMAGE_REPO)
