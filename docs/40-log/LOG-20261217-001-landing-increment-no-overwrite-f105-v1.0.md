# LOG-20261217-001-landing-increment-no-overwrite-f105-v1.0

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261217-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-17 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待审 |
| 状态 | 已冻结（T1-T3 完成，F-105 T4 归档） |
| 关联 | TSK-20261212-003（F-105 T3） |

## 1. 缺陷与根因

用户真机观察：先选 public 组落位，再选 private 组时先选组产物被覆盖/丢失，且出现两个平行顶层目录。

复现定位（覆盖点清单）：
- `tools/docker/demo-entry.sh:25-26`：组→目录映射 `plain-mirror` / `enc-mirror` 两个平行顶层（用户所见现象主因，归 F-105 T2 打包链改造统一为单一 `mirror/` 顶层）；
- `tools/docker/run-tests.sh:121`：`rm -rf /w/plain-mirror /w/enc-mirror`；`run-tests.sh:171`：`rm -rf "/w/ws-$grp"`（按组删除重建）——同归 T2 领地；
- `tools/consume/pool_mirror.py`：`_place_one` 在已存在 dest 且 HEAD 不匹配（或条目无 head）时 `shutil.rmtree(dest)` 重建——**同仓跨组/重跑时的真覆盖点**，本轮修复。

## 2. 修复（本分支 fix/landing-increment）

`tools/consume/pool_mirror.py`（离线 `--from-restore` 与在线两条路径同等处理）：
- 已存在 dest 且非 `--fresh`：HEAD 相同（或条目无 head）→ `reused` 复用不触碰；HEAD 不同 → **SKIP_KEEP**：已落位内容原样保留，输出提示「如需更新请 --fresh」，本轮不覆盖；
- 仅显式 `--fresh` 保留原覆盖更新语义（SC-F105-02 钉住）。

## 3. 验收

- 新增 `features/pool_f105_landing.feature`（SC-F105-01/02）+ `tests/bdd_steps_f105_landing.py`：三连选 public→private→重跑，仓 A HEAD/文件 sha256 指纹/mtime 三连不变断言；`--fresh` 显式覆盖路径。
- 全量 BDD 314+2=316 用例：2 新场景直跑 PASS；其余 314 中 3 例（SC-F95-03/B16-07/B23-01）因 213 网络抖动（github clone RPC failed/HTTP2 framing）与大流量下载中途被杀首跑失败，网络恢复后单独重跑 **3/3 PASS**（flaky 复证，非代码问题）。

## 4. 边界

- T2 领地（tools/docker 布局/清理行）不在本分支修改，覆盖点清单已移交 lead 集成时统一处理。
- 变更记录：v1.0 首版。
