# LOG-20261216-003-generate-7col-f103c-v1.0

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261216-003 |
| 版本 | v1.0 |
| 日期 | 2026-12-16 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待定 |
| 状态 | 生效中 |
| 关联 | F-103c（F-103 脚本链适配；F-103a xlsx 重构见 f8ddb2e/fc7724e）；DSN REF-20261215-002 |

## 1. 范围

F-103a（config/data/manifests.xlsx 7 列重构）已由用户审过并合并（f8ddb2e）。本轮 = 脚本链与门禁适配 7 列口径（groups 双轨制：自有仓 public/private、外部仓 topic；image/topic/groups_manual/仓库属性/标签分类/purpose/note 列退役）。

## 2. 实施

1. **generate_manifests.py 整体重写**：REPO_COLUMNS 七列；image 列/derive_image/derive_groups/writeback/--bucket-report/--size-overrides 退役；data_gate 校验 groups 值域（OWNER∈{public,private}，全表∈12 值域）+ name/path/branch 原有规则；project_name() 对 yoctoproject/ 前缀剥离（fetch=git.yoctoproject.org 拼 name）；build_render_plan 只出 `manifests/include/group-<groups>.xml`（by-topic/by-platform/by-owner/by-language 不再生成），_remove_orphans 扩展清理 manifests/generated 整目录；SNAPSHOT_REPO_ORDER 七列。
2. **validate_manifests_xlsx.py 重写**：七列结构/值域/唯一性校验；动态统计重建改挂 groups（COUNTIF C 列）与平台分布；GroupsDomain 命名区域替代 TagCategories；字段说明/README 行七列口径。
3. **池链路 image→groups 改口径**：pool_config.py（_bucket_of/_repo_is_private/image_encryption_map，含过渡兼容：旧快照 image 列与列表 groups 的回退读取，P3 清理）；pool_installer.py（桶菜单/统计/组清单）；pool_build.py（load_group/load_image/_entry_from_row，purpose←description）；pool_scan.py（priv_names）；pool_orchestrator.py（_is_private/plan/route_images）；pool_manifest_repo.py（组过滤）；check_snapshot_sync.py（退役泄漏检查读 groups）。
4. **support.py（autofill/统计重建）**：FILL 列 仓库属性→groups；动态统计 HEADERS/DOCS 去 标签分类/仓库属性 列（C=groups），分布公式 COUNTIF C 列，public/private 图数据源同挂 C 列。
5. **门禁**：checks.yml 归属审计块改 groups 单值口径。
6. **BDD 适配（字段级，场景文本未动）**：bdd_steps_pool.py B16 两步骤实现体改 groups 口径（image 桶退役语义）；其余合成快照夹具经 pool_config 过渡兼容层保持原语义。
7. **生成产物刷新**：manifests-excel-snapshot.json 重生成；manifests/* 全量重建（default.xml 含 12 组 include；generated/by-* 孤儿清除）；docs/90-archive/catalog.md 重渲染。
8. **GUIDE v1.20**：§1 数据源七列口径说明。

## 3. 验证

- py_compile 全部改动文件 OK；validate 123 仓/4 平台零错误；`generate_manifests.py --excel --check` 通过（含 B20/R15 一致性）；catalog.md 重渲染成功。
- 全量 BDD（308 场景）仓库根 exit 0 无回归。
- checks.yml 归属审计逻辑本地等价运行通过（41 private 收敛、明文零混入）。
- tools/docker/fixtures 与 demo 链路不依赖 Excel 列（fixture 为静态 XML、加密显式 age），未改动；demo-enc 改真私有仓方案按批示挂起。

## 4. 遗留与风险

- pool_config._bucket_of/_repo_is_private 保留旧字段回退（兼容 BDD 合成夹具与在途旧快照），P3 步骤瘦身时一并移除。
- pool_build.py pools-manifest 的 repos[] 仍带 purpose/image 字段名（值=description/groups），消费端 pool_mirror 依赖该字段名，字段重命名挂 P3。
- CI excel-sync（K5/autofill）首次跑新表时按 groups 刷新自有行可见性。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-16 | 首版：F-103c 脚本链 7 列适配实施记录 |
