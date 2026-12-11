# LOG-20261211-002-packages-single-package-migration-v1.0.md — Packages 单包收敛（方案 B）执行日志

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261211-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-11 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（方案 B 裁定） |
| 状态 | 已完成 |

## 1. 背景与裁定

Packages 存在 4 包：`manifests`（池本体）、`manifests/testenv`（6 版本）、
`manifests/kit`（67 版本）、`manifests-git`（8 版本）。用户裁定方案 B：
三旧包迁移并入 `manifests` 单包后删除，镜像命名/新增/删除统一走
`docs/00-guide/GUIDE-image-governance.md` 治理；安装器菜单增加镜像名与可见性展示。

## 2. 迁移与改造（已完成）

1. docker（PAT 登录）迁移并重打：`manifests:testenv`(+`testenv-<hash12>`×2)、
   `manifests:kit`(+`kit-20261211-0405`)、`manifests:git`(+`git-20261211-0405`)，
   image ID 与源比对一致；
2. 工作流改造：base-testenv.yml / kit-image.yml / release-pool.yml 全部改为
   `ghcr.io/$GITHUB_REPOSITORY` 双 tag（稳定别名+分钟版本）；
3. prune：`pool_build.py::extra_stale_tags` 支持 kit/git 分钟 tag（keep=3）与
   testenv 内容指纹 tag（永不 prune）；
4. stats/菜单：pool_stats_merge 写 `image_ref`+`visibility`（匿名探测）；
   pool_installer 菜单 TSV 扩 6 列，交互/非交互界面新增「可见性 + 镜像名」展示；
5. 治理文档 GUIDE-image-governance.md v1.0 落地；B5 活跃文档门禁 7→8。

## 3. 过程问题与修复

| 问题 | 处置 |
|---|---|
| BDD 全量首跑超时假象 | 根因=新 :kit 镜像触发各 PTY 场景真实重拉（~3min）；非回归 |
| SC-B23-01 rc=8（GIT_CONFIG_KEY_1 missing） | 真 P0：`GIT_CONFIG_KEY_1/VALUE_1` 只赋值未 export，GH_TOKEN 场景清单仓提交必败；已在 consume/pool-tools 双副本补 export |
| SC-B23-04 展开「含非公开组」 | 菜单新列布局致测试 tail 匹配失效；改取行尾最后一 token 判「公开组」 |
| kit-image CI `write_package: denied` | `manifests` 包由 PAT 推送创建，仓库未获 GITHUB_TOKEN 的 Actions 写权限；kit-image/base-testenv 登录改用 `secrets.GH_PAT`（与 bundle-build/release-pool 同口径） |

## 4. 旧包删除（已核对清单后执行）

- manifests/testenv：6 版本（testenv-ae6e0a80d8dc/testenv、testenv-4094ea4bcad5 及 4 个历史版本）→ 已删；
- manifests/kit：67 版本（latest/20261208/09/10 及 63 个历史构建版本）→ 已删；
- manifests-git：8 版本（main/main-20261210 及 6 个历史版本）→ 已删；
- 复核：GET packages → manifests=200，三旧包=404。

## 5. 结果

- 提交 439a8fa（迁移+菜单+prune+P0 修复），全量 BDD 252/252 OK；
- kit-image 修复提交随本 LOG 同批推送，dispatch 验证见 §6。

## 6. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-12-11 | 首版 |
