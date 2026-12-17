# LOG-20261216-002 · 形态一致三连固化 + demo-enc 一键文档化（v3.6.3）

- 任务：T10（grill 四项定案的 demo 侧两项）。
- 改动：
  - `tools/docker/run-tests.sh`：unpack 阶段新增 `repo-fsck-plain` / `repo-fsck-enc`——落位后对 `plain-mirror|enc-mirror/<owner>/<name>.git` 全部裸仓逐仓跑 `git fsck --full` / `rev-parse HEAD` / `log -1 --oneline`，任一非零即 FAIL，输出逐仓 `OK <name> HEAD=<short>` 行。
  - `tools/docker/demo-entry.sh` 步骤 6：对落位目录 `$MDIR` 全部裸仓同样三连，任一失败 `[FATAL] exit 6`；【DEMO PASS】块新增「完整性 fsck: N 仓 OK（fsck --full + rev-parse + log 三连）」行。
  - `tools/docker/Dockerfile.test`：demo-entry heredoc 内嵌副本逐字同步。
  - `docs/00-guide/GUIDE-main.md` v1.19：§7.1 新增「加密组一键测试（demo-enc）」——`docker run --rm -v "$PWD":/pd -v /var/run/docker.sock:/var/run/docker.sock -e UID_GID="$(id -u):$(id -g)" -e DEMO_GROUP=demo-enc ghcr.io/zeekzhao/manifests:test demo`；落位 enc-mirror、内置 demo 私钥解密、断言集与 demo-plain 完全相同（形态一致口径）、产物验证完可手动删。
  - `features/pool_f100_demo.feature` 新增 SC-F100-T10-01 + `tests/bdd_steps_pool.py` 2 个 step（静态检视钉住三连与 demo-enc 文档）。
- 文件契约：未触碰 tools/consume/*、installer、GUIDE §6.1（由并行代理负责）。
- 验证：213 全量 `bash tools/docker/run-tests.sh`（47→51 PASS：+2 阶段断言 +2 证据断言）；BDD 305 用例 exit 0；demo-enc 一键实跑见 v3.6.3 提交信息附带的 run-tests log（pack/unpack/checkout/fsck 全链 PASS=49）。
