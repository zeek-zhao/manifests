# LOG-20261214-002 桶缓存与下载透明化 F-99m

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261214-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-14 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao（lead 指令，用户确认实施） |
| 状态 | 完成 |

## 1. 背景与目标

真机使用反馈三类痛点：同源重跑仍整桶重下载（无缓存）、kit/桶更新无确认直接覆盖、下载过程黑盒（无 URL/体积/进度）。F-99m 逐项修复，行为锚不变（对外 CLI/生成物语义零变化）。

## 2. 改动清单

| 文件 | 改动 |
|---|---|
| tools/consume/pool_restore.py | ① http_blob 下载透明化：DL_START（label+URL+续传偏移）/大文件 64MiB 步进百分比/小文件 10s 心跳/DL_DONE（MiB+耗时）；② fetch_repo_tar 增 cache_dir 形参：entry 匹配后按 sha256 读 `.bucket-cache/<桶>/<sha32>.tar`（CACHE_HIT 零大层下载；损坏 WARN 回退），sha256 对账通过后原子写缓存（CACHE_STORE），fresh=True 跳读但仍写 |
| tools/consume/pool_mirror.py | ① `--yes` 参数 + 桶更新交互询问（已有落位+交互 tty+非 fresh 时问一次，回车=Y；n=沿用并提示 --fresh）；② cache 命中预检（SKIP 之外的抓取路径）→ `桶缓存命中 N 仓` 统计行；③ `.bucket-cache` 存在时输出体积与「不自动清理，手动 rm -rf」说明；④ fetch 调用按 inspect.signature 兼容无 cache_dir 的旧 fake（bdd_steps_pool 不动） |
| tools/consume/pool_orchestrator.py | bucket_cache_summary() + render_plan_text 桶缓存统计行（无缓存不加行）；kit_executor_factory/run 增 yes 透传 `--yes` |
| tools/consume/pool-installer.sh | ① kit 更新交互询问 [Y/n]（默认 Y 保留原文案「缓存版本过旧，已更新到…」，n=沿用本地+提示 --force；--yes/非 tty 自动更新）；② orchestrator run 拼 `--yes`；③ manifests.git fetch 显式 DL_START/DL_DONE 行，失败 hint 用「可配置仓库镜像前缀」（不含 GIT_URL_PREFIX 字样，保 SC-F99-02 F-99e 钉住） |
| features/pool_f99m_bucket_cache.feature + tests/bdd_steps_f99m.py | SC-F99M-01~10 新增（进程内 fake registry，不入网） |
| docs | GUIDE v1.10（§6.1 桶缓存说明）、TSK-003 v1.9 变更行 |

## 3. 验证

- 全量 BDD：`python3 -m unittest discover -s tests -p test_bdd_features.py` → **Ran 297 tests, OK**（287 旧 + 10 新；含退役名门禁 OK）。
- 过程修复：pool_mirror 桶回执 `_bucket_name` UnboundLocalError（原实现依赖缓存目录存在才赋值，M34/M35 全红）→ 赋值提为无条件；installer 失败 hint 文案撞 SC-F99-02「installer 无 GIT_URL_PREFIX」钉住 → 改「可配置仓库镜像前缀」。
- pool-tools/ 打包副本已同步（gitignore，不入库）。

## 4. 风险与备注

- 桶缓存命中仍会发起 ghcr_token/http_json/尾层小请求（仅大 blob 跳过）；「零网络下载」指大层。
- 缓存目录永不自动删除（SC-F99M-05 源码级钉住 rmtree/unlink/rm -rf 不指向 .bucket-cache）。
- `--yes` 语义：安装器非交互路径（--yes/非 tty）kit 更新不再询问；pool_mirror 桶更新默认更新不提问。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-14 | 首版：F-99m 六项改动与验证记录（BDD 297 OK） |
