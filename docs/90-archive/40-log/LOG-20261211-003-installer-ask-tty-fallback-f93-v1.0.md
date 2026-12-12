# LOG-20261211-003 安装器私钥交互 /dev/tty 兜底与加密组判定同源（F-93）

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261211-003 |
| 版本 | v1.0 |
| 日期 | 2026-12-11 |
| 编制 | AI Agent (zeek.zhao) |
| 关联任务 | TSK：pool-installer 私钥强制化（F-92 后续用户实测反馈） |
| 状态 | 已完成 |

## 1. 用户实测反馈（2026-12-11 21:57）

- 反馈①：plan 输出「是否需要私钥: 是（含私有仓，一次询问 key）」后**始终没有出现交互询问**。
- 反馈②（承接 TSK-20261210-010）：要求修复并增加测试 case。

## 2. 根因

1. **交互丢失**：ask() 一刀切 `[ ! -t 0 ] → rc=2`。用户在 IDE 内嵌终端/管道包装（stdin 非终端但进程仍有控制终端 /dev/tty）下运行时直接报错退出，交互无从发生。
2. **静默不询问**：主流程加密组判定只看 `.list-<g>.txt` 且 `grep -q " / 加密$"`（带行尾锚），与 plan 的 need_key（快照派生，pool_orchestrator）不同源——清单缺失或行尾有空白时 `_NEED_KEY=0`，出现「计划说需要私钥却静默不问」。

## 3. 修复（tools/consume/pool-installer.sh）

1. ask() 三分支：stdin 是终端 → 原样 `read -rp`；stdin 非终端但 `exec 3<>/dev/tty` 成功 → 回退 /dev/tty 真实交互（提示语手动 `printf >&2`，因 bash 在 stdin 非终端时抑制 read -p 输出）；完全无控制终端 → rc=2 显式报错。注意不能用 `[ -r /dev/tty ]` 探测——无控制终端时权限检查通过但 open 返回 ENXIO，read 直接 EOF 误入「友好退出」分支，必须真打开验证。
2. 主流程 `_NEED_KEY` 判定加快照派生兜底（snapshot_group_listing，与 configure-only 段同源），判定模式统一为宽松 `grep -q "/ 加密"`（去行尾锚）。

## 4. 测试（tests/bdd_steps_pool.py + features/pool_build.feature）

- SC-F93-01：pty.fork 子进程 stdin 显式接 /dev/null（非终端）+ 控制终端为 pty，断言 ask 经 /dev/tty 交互回传输入。驱动以「提示可见或 1.5s 定时」双触发（实测提示可见性在部分 pty/缓冲组合下偶发静默，不能只依赖提示触发）。
- SC-F93-02：源级断言主流程判定含快照兜底（snapshot_group_listing ≥2 处）+ 无带行尾锚旧判定残留。
- SC-F93-03：start_new_session 断开控制终端 + stdin=DEVNULL，断言 rc=2 且报错含 /dev/tty 说明。
- SC-T01-02 同步改 start_new_session（否则在开发者真终端下会挂起）。
- 本地验证：F93-01/02/03 + T01-02 三轮连跑 12/12 PASS（T01-02 偶发 rc=5 为 ghcr 瞬时不可达，与本次改动无关，CI 内复验）。

## 5. 遗留

- SC-T01-02/F93 系列在无 ghcr 出网环境会先被预检 rc=5 阻断（预检在询问之前），本地复跑时注意区分。
