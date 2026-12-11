# GUIDE-image-governance.md — 镜像注册表治理规范（命名/新增/删除）

| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-image-governance |
| 版本 | v1.0 |
| 日期 | 2026-12-11 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（方案 B 裁定：三包迁移收敛单包） |
| 状态 | 生效中 |

## 1. 适用范围

`ghcr.io/zeek-zhao` 下的 **全部容器镜像**（GitHub Packages → Container packages）。
本仓（manifests）产生的镜像一律收敛到 **单一包 `manifests`**；2026-12-11 已将
`manifests/testenv`、`manifests/kit`、`manifests-git` 三个旧包迁入并删除（方案 B）。

## 2. 命名规范（强制）

1. **单包原则**：所有镜像只允许存在于 `manifests` 包内，镜像引用格式
   `ghcr.io/zeek-zhao/manifests:<tag>`。
2. **tag 双结构**：`<名>[-meta][-<版本>]`
   - `<名>`：全小写、短横线分词，与 `config/config.yaml` 桶/组件名一致
     （如 `tools`、`vue`、`rk-bsp`、`git`、`kit`、`testenv`）；
   - `-meta`：加密桶的元数据明文镜像专用后缀；
   - `<版本>`：分钟级 `YYYYMMDD-HHMM`（UTC）。
3. **稳定别名**：每个镜像必须有固定别名（如 `manifests:tools`、`manifests:kit`），
   始终指向最新版本；消费者一律优先用稳定别名。
4. **例外（内容指纹 tag）**：缓存型基础镜像（如 `testenv-<hash12>`，hash=Dockerfile
   内容指纹）不用分钟 tag——指纹不变即复用不重建；指纹 tag 永不参与 prune。
5. **非镜像内容**：git bundle（清单仓快照）由 `manifests:git` 镜像内嵌承载，
   不再建独立包。

## 3. 现行镜像登记表

| 稳定别名 | 版本 tag | 产出工作流 | keep | 用途 |
|---|---|---|---|---|
| `manifests:<桶>`（14 桶） | `<桶>[-meta]-<YYYYMMDD-HHMM>` | bundle-build.yml | 3 | 还原池本体（private 桶 JWE 加密） |
| `manifests:kit-full` | `kit-full-<YYYYMMDD-HHMM>` | kit-image.yml | 3 | runnable 全量镜像（FROM testenv，含 pip 依赖）；**不得占用 `:kit` 别名** |
| `manifests:kit` | `kit-<YYYYMMDD>` | consumer-kit.yml | 3 | bootstrap 工具链（FROM scratch，`kit/` 顶层布局，kit_pull.py 唯一兼容格式） |
| `manifests:git` | `git-<YYYYMMDD-HHMM>` | release-pool.yml (manifests-git job) | 3 | 清单仓 git bundle 载体（离线还原） |
| `manifests:testenv` | `testenv-<hash12>` | base-testenv.yml | 指纹（不 prune） | kit 构建基础镜像（缓存） |

## 4. 新增镜像流程（走本文档）

1. 在 §3 登记表加行：稳定别名、版本策略、产出工作流、keep 数、用途；
2. 代码：产出工作流按 §2 命名推送（稳定别名 + 版本 tag 双 tag）；
3. prune：`pool_build.py::extra_stale_tags` 白名单补新 stem（分钟 tag keep=3）；
4. BDD：菜单/CI 相关用例同步；CI 全绿后合并。

## 5. 删除镜像/包流程（走本文档）

1. **依赖排查先行**：`grep -r <包名/镜像名> .github/ tools/ docs/` 列出全部消费方；
   有活跃消费方的一律先改造再删除；
2. 删除清单列出全部版本，报用户核对确认；
3. API 删除（`DELETE /users/{owner}/packages/container/{package}`，逐版本或整包）；
4. 迁移场景：先拉旧镜像 → 按新命名重打 → 推 `manifests` 包 → **image ID/digest
   比对一致** → 再删旧包；
5. 清理代码残留（工作流引用、脚本、文档、BDD），全量 BDD + CI 绿后收口。

## 6. 可见性口径

- 可见性是 **包级** 属性（ghcr 不支持 tag 级）；`manifests` 包当前 **public**
  （匿名拉取实测可通）；`private` 桶的私密性由 **JWE 加密层** 承载，不依赖包可见性；
- 菜单展示的 `public/private` 来自 `pool-stats.json` 的 `visibility` 字段
  （pool_stats_merge 构建期匿名探测写入）；探测失败显示「未知」，不编造。

## 7. 历史记录

| 日期 | 变更 |
|---|---|
| 2026-12-11 | v1.0 首版：方案 B 三包迁移（testenv/kit/git 并入 manifests），删除 manifests/testenv（6 版本）、manifests/kit（67 版本）、manifests-git（8 版本） |
