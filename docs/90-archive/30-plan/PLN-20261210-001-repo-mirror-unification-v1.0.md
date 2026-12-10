# PLN-20261210-001 repo mirror 布局统一与全离线套件改造 v1.0

| 文档属性 | 内容 |
|---|---|
| 编号 | PLN-20261210-001 |
| 版本 | v1.1 |
| 日期 | 2026-12-10 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（待审） |
| 状态 | 生效（已实施并验证） |

## 1. 背景

用户实测提出两点核心诉求：
1. 本地镜像的使用方式应与 `repo --mirror` 原生习惯一致（`repo init -u <URL>` 确认 manifest → `repo init --mirror` → `repo sync`，目录 A 即镜像，消费直接指向 A）；
2. 全离线可用：repo 基础工具进 kit，清单仓 manifests.git 因高频变更走独立 Docker 镜像按需拉取。

经确认，生产端现有落位布局（`.repo-mirror/.repo/project-objects/<owner>/<repo>.git` 深路径）与上述口径不一致，需改造；旧布局不保留兼容，相关老代码、文档、测试断言一并清除。

## 2. 现状（2026-12-10 基线）

- main `9a6c942`，CI（checks / consumer-kit / kit-image）全绿；BDD 242 全绿
- 已完成清理：死代码 3 项（test_generate_manifests.py、lint_feature.py、2 处死 step）、remediation-verify 并入 checks.yml（dispatch-only）、consumer-kit BDD 门禁收紧为阻断、文档漂移修正 5 处、90-archive 三份过时设计加注记
- 已知待办（P2）：`pool_restore --list` 提示文案绕（--list 依赖 --image）；本地 `.repo-mirror/`（220M v1 落位）待删

## 3. 目标使用口径（改造后唯一姿势）

### 3.1 有网建镜像（-g 分组过滤，repo 原生）
```bash
repo init -u https://github.com/zeek-zhao/manifests.git -b main \
           -m manifests/default.xml -g tools --mirror
repo sync -c -j8        # → <目录>/<owner>/<repo>.git 裸仓
```

### 3.2 离线一键还原（同布局）
```bash
python3 pool_restore.py --group tools --landing-root /mirror-tools
```

### 3.3 消费（--reference 直接指向镜像目录）
```bash
repo init -u <清单URL> -m manifests/default.xml -g tools \
           --reference=/mirror-tools --no-clone-bundle
repo sync -c -j8        # 对象全部取自本地镜像
```

### 3.4 全离线 Docker 套件
| 内容 | 载体 | 频率 |
|---|---|---|
| repo 启动器 + pool-env.sh | kit 镜像（ghcr:kit） | 低频 |
| manifests.git 清单仓 | 新独立镜像 ghcr:manifests-git | 高频（按需拉） |
| 组镜像数据 | ghcr 组池（restore 按组解） | 按组 |

```bash
export MANIFESTS_GIT_DIR=/opt/manifests-git/manifests.git
source /opt/pool-kit/pool-env.sh     # REPO_URL=file://$MANIFESTS_GIT_DIR、REPO_REV=main
python3 pool_restore.py --group tools --landing-root /mirror-tools
repo init -u file://$MANIFESTS_GIT_DIR -m manifests/default.xml \
           -g tools --mirror --reference=/mirror-tools --no-clone-bundle
repo sync -c -j8                     # 全程零网络
```

## 4. 生产端改造清单

| # | 对象 | 改动 |
|---|---|---|
| 1 | `tools/generate/generate_manifests.py` | `<project>` 输出 `groups="组名"` 属性（`-g` 过滤生效）；by-owner/by-platform XML 保留为兼容入口 |
| 2 | `tools/consume/pool_restore.py` | 落位布局改顶层 `<owner>/<repo>.git`；删除 v1 project-objects 写入路径与提示 |
| 3 | `tools/consume/pool_manifest_repo.py` | remotes-local.xml fetch=`file://<落位根>` |
| 4 | `tools/build/pool_build.py`（kit 打包清单）/ `config/config.yaml kit.files` | 追加 repo 启动器、pool-env.sh（manifests.git 不入 kit） |
| 5 | 新 workflow job：manifests-git 镜像 | 构建期 `git clone --mirror` manifests 仓 → 极简镜像；CI 验证 log/default.xml 可读 |
| 6 | `pool_mirror.py` / `accept_restore.py` / `e2e_assert.py` / `e2e_plan.py` / `pool_installer.py` kit_ok | 落位/校验断言同步新布局 |
| 7 | 清除 v1 残留 | project-objects 布局常量/迁移逻辑、旧落位根 `.repo-mirror/`（220M） |

## 5. 文档改造

| 文档 | 改动 |
|---|---|
| `docs/00-guide/GUIDE-repo-download-sync.md` | 主用法改 §3.1/§3.3；收录 init→init --mirror→sync 三步原理；删 `--reference=$PWD/.repo-mirror/.repo/project-objects` 深路径姿势 |
| `docs/00-guide/GUIDE-restore-oneclick.md` | 落位结构改新布局；新增「全离线 Docker 套件」一章（§3.4） |
| `docs/00-guide/GUIDE-config-reference.md` / `README.md` | 落位路径条目、凭证口径（私有仓有网直拉需 netrc）同步 |
| `docs/00-guide/GUIDE-excel-to-manifest.md` | 补 groups 属性与 `-g` 过滤说明 |

## 6. 测试用例（验收基线）

| 层 | 用例 | 状态 |
|---|---|---|
| A 离线只读 | TC1 restore 自检；TC2 ci_matrix plan（含 GROUPS/TAG_IN 覆写与非法值负例）；TC3 生成闭环；TC4 pool_cleanup history | TC1 已过 |
| B 还原/镜像 | TC5 真实 ghcr 小桶（tools 3 仓）还原+幂等；TC6 加密桶走 BDD 假镜像链（TC6b 真实加密桶可选）；TC7 mirror 三步（init→init --mirror→sync）；TC8 pool_mirror 落位+XML 幂等；TC9 消费工作树拉单仓 | 待跑 |
| C 真实只读 | TC10 `--list-tags` 枚举交叉验证；TC11 kit_pull --digest | 待跑 |
| D 编排 | TC12 orchestrator plan/apply/verify 幂等 | 待跑 |
| E 全离线 | TC13a kit 内 repo 启动器+MANIFESTS_GIT_DIR 可配；TC13b manifests-git 镜像清单仓完整；TC13c 全离线零网络 sync 链 | 改造后新增 |
| 另 | `--reference` 消费实测：验证 `.git/objects/alternates` 指向镜像、零网络下载（版本兼容实测兜底） | TC7/13 内嵌 |

失败即停、不自动跨层；全程无 ghcr 写操作。

## 7. 实施顺序与提交切分

| 阶段 | 内容 | commit |
|---|---|---|
| 1 | 生产核心：#1#2#3（布局+groups 属性） | commit 1 |
| 1.5 | kit 打包扩展 + manifests-git 镜像（#4#5） | commit 1（或独立） |
| 2 | 断言/周边同步 + BDD 场景增删（#6#7） | commit 1 |
| 3 | 文档重写（§5） | commit 2 |
| 4 | 本地清理（.repo-mirror/）+ 验证门 + 按需修复 | commit 3（如有） |

**验证门（全过才算完）**：BDD 全套 OK；手工实跑 A→C 全离线链（TC13c）；`ci_matrix plan`/生成闭环/md 内链/YAML 校验；CI 三工作流全绿；CLI 测试用例 TC1-TC13 按新口径过一遍。

## 8. 风险与对策

| 风险 | 对策 |
|---|---|
| 老版本 repo 对 reference 识别差异 | TC 实测 alternates 兜底，不凭版本记忆断言 |
| `-g` 过滤与 include 结构冲突 | 阶段 1 完成立即真实 repo init -g 验证再继续 |
| 私有仓有网直拉需凭证 | 文档保留 ~/.netrc 口径（README 既有） |
| manifests.git 快照漂移 | kit/pool-env 固定 RE_REV=打包时点，离线套件=快照语义，文档注明 |
| 改造波及面大 | BDD 先改先红逐场景过；分 commit 可回滚 |

## 9. 待用户拍板项

1. 本方案批准开工（v3 已三轮确认：mirror 布局统一 + kit/manifests-git 镜像拆分）；
2. 旧落位根 `.repo-mirror/` 直接删（已倾向删除）；
3. TC6b（真实加密桶 mirror-vue 2 仓真实还原）是否纳入（需 jwe 私钥确认）。

## 10. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-10 | 首版（汇总三轮方案讨论 v1→v3 与执行计划终稿） |
| v1.1 | 2026-12-10 | 实施完成：用户批准（开工+删 .repo-mirror+TC6b 不做）。落地 commit 48d2fa1/d5325c8/d733253/4f596b6/8833e9f/a178607。验证门全过：BDD 242 OK；CI checks/kit-image/consumer-kit 全绿；TC13b/c 实链（manifests-git 镜像→repo init -g tools --mirror→零网络 sync）；TC5 真实 ghcr 还原（tools 4 仓，顶层布局）；消费 --reference 借用成立（alternates 命中还原产物）；TC10 枚举 100 tags；TC11 kit_pull --digest OK。实施新增发现并修复：①repo <include> 相对清单仓根解析——default.xml include 需 manifests/ 前缀（存量 bug，远端 init 此前从未跑通）；②repo --mirror 为无值 flag；③还原落位 projects/ 前缀与 --reference 不匹配——改顶层 <owner>/<repo>.git 并补 <rel>.git 兼容符号链接（repo 解析 reference/<name>.git 双 .git 路径）|
