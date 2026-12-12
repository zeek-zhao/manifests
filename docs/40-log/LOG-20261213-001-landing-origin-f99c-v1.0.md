# LOG-20261213-001-landing-origin-f99c-v1.0.md

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261213-001 |
| 关联 | TSK-20261212-003（F-99c） |
| 日期 | 2026-12-13 |
| 记录 | AI Agent (zeek.zhao) |

## 交付记录

真机重跑 mirror-sync 仍大量 SKIP「无 origin 无 xml」：这批仓是 gitee 双源仓（真 URL 形如 https://gitee.com/weidongshan/pico-micropython.git），不在 manifests XML，XML 兜底是死路。用户裁定只做源头治本 A：**落位时写死 origin**（B/C/D 方案砍掉）。

1. **tools/consume/pool_mirror.py**：新增 `--origin-urls <json 文件>`（origin→真源 URL 映射）与 `origin_urls_of(repositories)`（快照派生，与 pool_build.repo_url 同口径：host_of(platform)+origin，单段 origin 补 OWNER 前缀，缺 .git 补齐；pool_build 导入失败时内联同逻辑兜底）。落位 done/reused 两条路径统一经 `_ensure_origin(dest, url)` 注入：`git remote add origin <真URL>`，幂等——已有 origin 不动（存量修复不加独立 bootstrap，落位流程再经过即补写）。
2. **tools/consume/pool_orchestrator.py（kit_executor_factory）**：由快照 repositories 派生映射写入 `<landing-root>/.origin-urls.json`，并随每次 pool_mirror 调用传 `--origin-urls`；映射生成失败仅告警不阻断（退回旧行为）。
3. **mirror-sync.sh 不改**：origin 现成后现有「已有 origin 只 fetch」逻辑自然 OK；XML 兜底保留作兜底。
4. **BDD**：features/pool_f99c_landing_origin.feature 新增 SC-F99C-01（离线沙箱 --from-restore 零下载：gitee 仓 origin=gitee URL / github 仓 origin=github URL；删 origin 模拟存量重跑 PoolState 复用补写且 remote 唯一；insteadOf 重写 gitee/github 到本地 bare 后 mirror-sync fetch OK 无 SKIP）；tests/bdd_steps_f99c.py 新步骤模块（test_bdd_features._STEPS 注册）。
5. **文档**：GUIDE-main §6.1 补「落位裸仓自带 origin（gitee 双源仓 origin 为 gitee URL）+ 存量补写」，变更记录 v1.3。

## 验证

- 全量 BDD 263/263 OK（262 旧 + SC-F99C-01；仓库根 PYTHONPATH=tests）。
- checkout.sh 生成物与 installer CLI 交互零改动；旧断言零改动。

## 风险与备注

- 池产物（pools-manifest.json）本身不含 platform，真源 URL 来自 kit 快照（manifests-excel-snapshot.json）派生——快照与池镜像若版本错位，以快照为准（与 plan 路由同源，风险与既有一致）。
- pool_mirror 独立 CLI 不带 --origin-urls 时行为与旧版一致（不注入）。
- yoctoproject 单段 origin 与 github 单段 origin 同口径补 OWNER 前缀（与构建侧 repo_url 完全一致，fetch URL 与同步源相同）。
