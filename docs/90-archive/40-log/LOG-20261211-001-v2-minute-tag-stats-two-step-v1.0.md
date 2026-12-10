# LOG-20261211-001 — v2 整改：分钟级 tag / 构建期体积采集 / 两步工作流 / 镜像源探测

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261211-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-11 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待审核 |
| 状态 | 待 CI 验证 |

## 1. 背景与目标

用户裁定（2026-12-11）：接入 v2 方案 A/B/C/D——
- A：池构建 tag 升级分钟级 `<桶>[-meta]-<YYYYMMDD>-<HHMM>`（同日多轮构建不再互相覆盖，保留最近 3 个 + 稳定 tag；遗留 8 位日期 tag 一律清理）；
- B：构建期采集 ghcr 实测压缩体积 → `config/data/pool-stats.json` → installer 选组菜单显示真实体积（无数据显示「未知」，不编造 0.0 MB）；
- C：`--configure-only` 两步工作流完善——含加密桶时配置期询问 JWE 私钥，生成后可直接 `restore-run.sh <env>`，无需手工编辑；
- D：镜像源语义修正——`POOL_GHCR_BASE` 留空=执行期自动探测直连/代理；显式指定镜像站探测不可用即 rc=5 明确报错（防 docker.1ms.run 等不代理 ghcr 包 API 的站点误导，rc=5「镜像缺失」曾误导排查）。

## 2. 代码变更

| 文件 | 变更 |
|---|---|
| `tools/build/pool_build.py` | DEFAULT_TAG `%Y%m%d-%H%M`；tags_to_prune 重写（分钟 keep3+遗留日期全删）；新增 manifest_size（index 展开 config+layers 求和）；stage_push 输出 `SIZE_OK <桶> <字节>` |
| `tools/generate/pool_stats_merge.py` | 新增：SIZE_OK 行与既有 stats 合并（未重建桶沿用旧数据）；空输入 rc=1 不静默写空 |
| `tools/generate/ci_matrix.py` | _tag_to_image 支持分钟级剥离 |
| `tools/build/pool_cleanup.py` | retired 清理正则兼容分钟级 |
| `.github/workflows/bundle-build.yml` | TAG 分钟级；build-push 采集 SIZE_OK→artifact pool-sizes；新增 stats job（合并→以 zeek.zhao 仓库局部身份提交回 main） |
| `.github/workflows/consumer-kit.yml` / `config/config.yaml` | kit 打包附带 pool-stats.json（optional，缺失告警不红） |
| `tools/common/pool_installer.py` | load_pool_stats；snapshot_group_menu(stats_path)；B17/F-77 桶口径过滤 |
| `tools/consume/pool-installer.sh` | 菜单实测体积/未知显示；env 模板注释更新（POOL_TAG 稳定 tag 语义、GHCR_BASE 留空自动探测）；[2/5] 显式 MIRROR 探测不可用 rc=5；直连模式清残留 MIRROR；configure-only 加密桶配置期询问私钥（交互 ask 校验密钥对；非交互警告 rc=6 阻断口径） |
| `config/data/pool-stats.json` | 新增：14 桶 ghcr 实测压缩体积种子（匿名 token 链路采集） |
| `tests/bdd_steps_pool.py` / `features/pool_tags.feature` / `features/pool_v2.feature` | M17-03/07 升级分钟级口径；新增 SC-V2-01..08 八场景 |

## 3. 测试基线修复（遗留红全消，252/252 OK）

本轮跑全量 BDD 发现 HEAD 即有 6 红 8 错（CI 门禁 `| head -1` 吞掉退出码而长期被掩盖），逐项定位修复：
1. **tools/pool-tools 旧 kit 抽取副本遮蔽权威模块**（根因）：`pool_config.py` 的分层 bootstrap 把 `tools/pool-tools` 注入 sys.path，旧版 retired 名单（缺 esp/raspberrypi/rk/robot/mirror-vue）覆盖 tools/common，引发 B13-01/B13-11/B14-02/M19-05 等连锁漂移误判。处置：本地副本移出仓库（`/home/jenkins/zeek_work/pool-tools-localtest.bak`，未跟踪产物）；tests 路径注入显式排除 `pool-tools`。
2. **快照 retired 名单落后 TSK-009**：config/data/manifests-excel-snapshot.json config.retired_images 同步为 config.yaml 现值（单一源链快照侧补齐）。
3. **B13-11 陈旧夹具**（esp 已退役）：verify_images 夹具改 embedded/linux/esp32。
4. **CI 门禁吞错**：checks.yml 缩略分支 `python3 -m unittest ... | head -1` 使退出码恒 0——已在既有发现清单（本次未改 workflow，待后续整改项）。

## 4. 文档

- GUIDE-restore-oneclick v1.5：菜单实测体积、两步直跑、镜像源 rc=5 语义、分钟级 tag 说明。

## 5. 待办 / 验证

- dispatch bundle-build 全链验证（stats job 首轮落盘、consumer-kit 附带 pool-stats）。
- CI 门禁 `| head -1` 吞退出码问题待单独整改（P1）。
