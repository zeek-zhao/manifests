# LOG-20261209-001 — N 系列整改实施与本地验证记录

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261209-001-n-series-remediation-v1.0 |
| 版本 | v1.0 |
| 日期 | 2026-12-09 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | zeek.zhao |
| 状态 | 生效中（执行记录） |
| 依据 | DSN-ci-seven-things.md 附录 C 遗留项 + 用户 N 系列审核裁定（m01935 等） |

## 1. 整改项与落点

| 项 | 内容 | 落点 |
|---|---|---|
| N1 | kit 内置 git-repo.bundle → 本地 mirror → REPO_URL 指本地（repo init 零外网） | `.github/workflows/consumer-kit.yml`（组装步 + config.yaml kit.files + generated 集合）；`tools/consume/pool-installer.sh:218-234`（bundle 展开/复用/回落） |
| N2 | manifest 分片 remote 收口：REMOTE_FETCHES 四原名映射 + `_check_remotes` 门禁 | `tools/consume/pool_manifest_repo.py` |
| N3 | GH_TOKEN 环境变量 → git url insteadOf 改写（私有仓免交互凭据） | `tools/consume/pool-installer.sh` deps 段 |
| N4 | alpu 登记删除（gitee 私有 403） | Excel repos 行删除 + deleted-repos.json=[] |
| N5 | 分发内容新鲜度：周更定时 + 两类人工触发条件成文 | `docs/00-guide/GUIDE-restore-oneclick.md` §1.1（v1.1） |
| N6 | jwe.pub 不进 kit；--key-dir 时可选 pub 指纹前置校验（SKIP/OK/FAIL） | `tools/consume/pool-installer.sh:260-278` `check_key_pair()` |
| N7 | 自有仓分组收敛：groups 只留 public/private；by-topic/by-platform 排除自有仓；生成器孤儿分片自动清理 | `tools/generate/generate_manifests.py`（derive_groups/build_groups/build_render_plan/_remove_orphans） |
| — | 快照命名统一：`config/data/snapshot.json` → `manifests-excel-snapshot.json`（与 pool_config 默认、installer、consumer-kit 同名） | git mv + `.github/workflows/bundle-build.yml` 三处 |

## 2. 验证记录（本地，2026-12-09）

- 生成器：129 仓，`--check` 双跑 rc=0；自有仓 61 个 groups 全为 public/private；桶分布不变 {zeek:20, private:39, mirror-vue:2}；by-topic 0 自有仓；删除 9 个孤儿分片（group-zeek/ai/app/blog/devops + by-topic 退役 4 个）。
- BDD 全套 `python3 -m unittest tests.test_bdd_features` exit 0。
- 安装器演练：tools 组非交互全 PASS；mirror-vue 组 `--key-dir` 三路径 KEYPAIR_SKIP / KEYPAIR_OK（指纹 DER 比对）/ KEYPAIR_FAIL（rc=2 拉取前中止）全验证。
- N1 bundle 分支：kit 含 bundle → 本地 mirror 就绪 + `REPO_URL=file://...` + 提示语更新，实测 OK；bundle 缺失时静默回落外网源。
- 发现并修复：`local keydir="$1" pub="$keydir/…"` 同行展开时 keydir 未绑定（set -u 报 unbound variable）→ 拆分语句；指纹比对改 DER 归一（`openssl pkey -pubout -outform DER`）。
- 本地旧 kit 快照（130 仓、无 mirror-vue）导致 plan 0 仓——根因是快照双名并行（snapshot.json 提交在库 vs manifests-excel-snapshot.json 工具默认），已统一命名收口。

## 3. 遗留

- ~~git-repo.bundle 的 CI 端到端验证~~ 已完成：consumer-kit run 48256328869 success，kit 镜像含 git-repo.bundle（checksums 校验 OK）；本地删 kit 重取后全链路实测通过（bundle→本地 mirror→REPO_URL、KEYPAIR_OK、mirror-vue 还原完成）。
- bundle-build 周更（周一 cron）将自动以新快照命名跑全量；桶数量与基础镜像未变，按 N5 裁定不手动触发。
