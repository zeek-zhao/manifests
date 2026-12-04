# TSK-20261204-036 一键脚本与数据源统一整改（v1.0）

| 文档属性 | 内容 |
|---|---|
| 编号 | TSK-20261204-036 |
| 版本 | v1.0 |
| 日期 | 2026-12-04 |
| 基线 | main @ ab57f93 |
| 状态 | 已完成（全量门禁绿，待合入 main） |

## 1. 来源与范围

飞书文档《manifests 一键脚本优化 + 数据源统一 · AI 执行提示词总单》，分「已确认整改任务」（T1 + O1~O10）与「开放问题」（Q1~Q5）。用户拍板：**Q1 复用 by-owner XML / Q3+Q4 docker 内容全删 / 全量自检后推送 main**；Q2、Q5 按文档建议执行（--repos 仅非交互、kit 本批不扩并行）。

## 2. 执行项

### T1 kit 拉取/解包提速 + 去双份
- 删除 `pool-installer.sh` 内嵌 `kit_pull_registry()` 全量解包 heredoc（原整层 `.read()` 入内存）。
- 新增极简 `kit_bootstrap()`：首次引导仅从 OCI 层提取 `kit_pull.py` 单文件；全量解包统一调用 `kit_pull.py`（流式写盘，单一实现）。
- `kit_pull.py` 加 OCI layer `sha256` digest 预校验（防镜像站缓存污染/传输截断），修正 `repo_path` 去 host 前缀。
- KIT_FILES 权威源收敛到 `config.yaml kit.files`。

### O1 pool_scan.py 归位
- `tools/consume/pool_scan.py` → `tools/build/pool_scan.py`（构建期门禁归构建链）。
- 同步 `group-pool.yml` paths 与调用路径、README、DSN-002、BDD 断言。

### O2 / O5 环境口径与缓存
- installer 镜像名 `IMAGE`/`PULL_REF` 从 `pool_config.IMAGE_REPO` 派生；代理候选从 `pool_config.proxy_candidates()` 读，删除内联写死数组与 owner/host 字面量；回推 URL owner 从 env/IMAGE 派生。
- `pool_config.proxy_candidates()` 内置离线 kit 兜底默认（env 覆写仍只在 pool_config）。
- installer 每次启动清理 `.groups.txt`/`.list-*.txt` 等陈旧缓存，杜绝 stale 读取。

### T2/T3/T4/T5 + Q1/Q2 交互流程
- **Q1/T5**：owner 仓名权威源改为 `by-owner/<owner>.xml`（与快照 name 列同源，62 仓），绕开线上 pools-manifest origin 字段缺失导致的 36 vs 62 漏匹配。XML 随 kit 分发（`config.yaml kit.owner_xml` + consumer-kit cp/checksums/Dockerfile）；`pool_installer.parse_owner_xml()` 纯函数解析白名单，逐组清单按白名单过滤 name。
- **Q2/T2**：交互流程彻底不做逐仓勾选，选组后整组还原；`--repos` 子集仅非交互（`--yes`）生效，新增 `REPOS_CLI` 保存命令行值。
- **T3**：owner 仍为菜单编号 0（单独输入），但不再进入逐仓勾选。
- **T4**：owner 模式不再强制索取 GitHub PAT（公开仓匿名可拉、私有仓加密层只需 JWE 私钥；PAT 仅回推用，可 env 注入）。

### O3/O4/O8/O9 复核
- 上轮 D1~D5 已完成（kit_pull IMAGE_REPO 派生、pool_kit 模板 IMAGE_REPO 渲染、文档路径迁移、nju 写死移除），本轮确认无残留。

### O6 5 组未发布诊断与门禁
- 诊断：esp/openharmony/raspberrypi 含 gitee 仓、rk 全 gitlab；根因为 `stage_fetch` 曾对所有平台误注入 GitHub PAT（D3 已修按平台注入）。
- 配置新增 `lists.unpublished_groups`（esp/log/openharmony/raspberrypi/rk，显式登记待发布）。
- `ci_matrix.py verify-images`：校验每组「有镜像（PUBLISHED_GROUPS env）或显式 unpublished」，意外缺失即非零码；接入 `group-pool.yml` plan job（registry tags/list 产出已发布组）。

### O7/Q3 e2e / Q4 去 docker
- `e2e-smoke.yml` 删 docker present/absent matrix，只留单条无 docker 基准全链。
- 手册/README/GUIDE-005/008/pool_kit.py README 模板连“无需 docker”反向表述一并删除，只讲脚本怎么填；FAQ 重排。保留 OCI media type（`vnd.docker.distribution`）与示例仓名（`sample/docker-sample`）等技术必要字样。
- 版本治理：GUIDE-005 v1.1→v1.2、GUIDE-008 v1.7→v1.8（三处一致 + 全局引用 + BDD 断言同步）。

## 3. 验证

全量门禁全绿：py_compile、bash -n、BDD **111**（较基线 +4）、生成器单测 5、generate --check、validate 132 仓、snapshot-sync、md-links、catalog-to-md、ci_matrix plan 15 组、verify-groups、verify-images、pool_kit render、kit 扁平分发 import 兼容、全部 workflow YAML 语法。

## 4. BDD 新增场景

- SC-M37-01 owner 仓名白名单从 by-owner XML 解析
- SC-M37-02 owner 流程按 Q1/Q2/T4 收敛
- SC-M37-03/04 O6 镜像发布门禁（通过 / 拦截意外缺失）
