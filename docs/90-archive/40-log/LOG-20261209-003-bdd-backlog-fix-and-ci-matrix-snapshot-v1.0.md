# LOG-20261209-003 BDD 存量红修复与 ci_matrix 快照路径修复 v1.0

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261209-003 |
| 版本 | v1.0 |
| 日期 | 2026-12-09 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待定 |
| 状态 | 生效中 |

## 1. 背景

cleanup-20261208 重构（group-pool.yml 等退役、快照改名 manifests-excel-snapshot.json、清单仓布局调整）后，BDD 套件存在 28 个存量红（13 ERROR + 15 FAIL），均为测试引用过时产物名/旧布局所致，与功能回归无关。

## 2. 修复内容

### 2.1 BDD 存量红（tests/ + features/，不触碰 tools/config/.github/manifests）

由 bdd-fix 子代理执行，修复清单（根因→改法）：

- 过时工作流引用（B10-08/M17-04/B14-05/B16-02/03/04/M16-05/M16-11/M21-05/07/B16-07/B16-12/M35-10）：改读七件事后现名载体（checks.yml、bundle-build.yml、base-testenv.yml、kit-image.yml、excel-personal-sync.yml、restore.yml 周巡检等）。
- 退役桶口径（B13-01/B14-01/B14-02）：剔除 retired 桶（esp/linux/log/openharmony/other/private/qt/raspberrypi/rk/robot/tools/vue）后再断言 drift/PENDING。
- 清单仓新布局（B10-01/B13-11）：default.xml 内联四原名 https remote + include 分片，remotes/remotes-local.xml 收 file:// 绝对路径，按消费侧实际布局重写断言。
- 文档白名单（B5-02）：加入 DSN-ci-seven-things.md、GUIDE-git-push-cn.md 等新文档。
- 禁用词误命中（M21-08）：一键还原已改镜像拉取路线，改验镜像指引就位 + 旧容器化迁移残留不得回流。
- 快照改名（M32-06/M37-03）：改进程内调用生产 plan()/verify-postpush main()。
- 移除场景 1 个：SC-R13-2（pool-e2e.yml L4 容器链退役，pool_b21.feature 原位留注释，待 L4 链有新载体时重建）。未删除其他场景、未弱化断言。

结果：242 tests，OK，rc=0。

### 2.2 生产 bug 主线修复（tools/generate/ci_matrix.py）

ci_matrix.py `_snapshot_repos()`（:39）与 `verify_groups()`（:95）默认快照路径仍指旧名 `config/data/snapshot.json`，仓库根直接调用/子进程调用时读不到快照→矩阵为空。修复：默认路径改指 `config/data/manifests-excel-snapshot.json`。验证：`python3 tools/generate/ci_matrix.py plan` 输出完整矩阵（14 镜像）+ 当日 tag。

### 2.3 垫片拆除（tests/bdd_steps_pool.py）

主线修复后按备案移除 tests 顶部快照路径垫片（_patch_ci_matrix 整段）与 verify-postpush 步骤的 _snapshot_images/_snapshot_image_enc mock，套件复跑 OK。

## 3. 附带操作（同轮）

- 分支清理：仓库收敛至唯一 `main`（feat/ci-seven-things 已并入后删；docs/ci-full-suite 5 份独有文档先归档合并进 main `e536647` 后删；ci/excel-generate-local-sync 为本地独有 WF0 简单版 CI，已被取代后强删，恢复点 commit `3917358`）。

## 4. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-09 | 首版 |
