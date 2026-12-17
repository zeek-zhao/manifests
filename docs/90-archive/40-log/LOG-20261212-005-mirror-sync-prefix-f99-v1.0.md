# LOG-20261212-005-mirror-sync-prefix-f99-v1.0.md

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261212-005 |
| 关联 | TSK-20261212-003（F-99） |
| 日期 | 2026-12-12 |
| 记录 | AI Agent (zeek.zhao) |

## 交付记录

1. **tools/consume/mirror-sync.sh（新增）**：`bash mirror-sync.sh <mirror根> [repos-only|--images-only] [--groups g1,g2]`（无参=both）。
   - repos：遍历 `*/*.git`（含 manifests.git），`git fetch --prune origin` 只增不减（不删本地分支/引用）；失败收集继续，报告写 `<根>/pool-sync-report.txt`，有 FAIL exit 1；无 origin 时按 manifests/落位布局推导真仓 URL 并注入 GIT_URL_PREFIX。
   - images：读 pool-stats.json（image_ref）/ pool-restore.env（POOL_TAG/GROUPS），skopeo 优先 docker 兜底，digest 记录入报告。
   - `--join git|ghcr <prefix> <url>` 自检模式：prefix_join 防呆（尾斜杠/CF 全 URL/纯主机头自动补 https:///绝对路径/空=原样）；ghcr_ref 主机头替换（GHCR_BASE 默认 ghcr.io，nju 可选）。
   - GIT_URL_PREFIX/GHCR_BASE 环境变量优先，env 文件兜底。
2. **pool-installer.sh**：pool-restore.env 模板新增 `GIT_URL_PREFIX=`（空默认+CF 注释）与 `GHCR_BASE=ghcr.io`（nju 注释）；repo-env.sh 读 prefix 后以动态索引 `GIT_CONFIG_KEY_n=url.<prefix>https://github.com/.insteadOf` 重写全部 github 访问；checkout.sh 真仓回退 `MURL="\${GIT_URL_PREFIX:-}https://github.com/OWNER/manifests.git"`（空时与旧版逐字节一致）；GHCR_BASE 主机头形式自动补 scheme（防呆，不影响既有 mirror 探测）。
3. **kit**：config.yaml kit.files + mirror-sync.sh；tools/build/pool-tools 与 tools/pool-tools 副本同步；pool_kit.py README.txt 增 mirror-sync 用法两行。
4. **BDD**：features/pool_f99_mirror_sync.feature 新增 SC-F99-01（沙箱真 git 裸仓：只增不减/prefix 注入 owner-repo 不变/坏仓 FAIL+exit 1）、SC-F99-02（join 六态逐字 + installer/checkout 断言）；步骤 tests/bdd_steps_f99.py（And→given 注册），test_bdd_features.py _STEPS 注册新模块。旧场景文本零改动；断言仅改指向：bdd_steps_pool.py:802 MURL 断言更新为 `\${GIT_URL_PREFIX:-}` 形态。
5. **文档**：GUIDE-main v1.1 新增 §6（mirror 同步与前缀开关示例）；本文档留档。

## 风险与备注

- GIT_URL_PREFIX 为空时 checkout.sh/repo-env 行为与输出与旧版逐字节一致（BDD 802 断言已随动）。
- insteadOf 重写作用于用户 shell 与 restore-run 全部 github 访问；CF 反代需支持 /api/v3/ 之外的原样路径透传（实测拼接由 SC-F99-01 沙箱自证）。
- 镜像层校验依赖网络可达，digest 失败仅计入报告不阻断 repos 同步（--images-only 时 exit 1）。
