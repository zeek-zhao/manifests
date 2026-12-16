# LOG-20261216-002-sync-reminder-idempotent-f102

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261216-002 |
| 版本 | v1.0 |
| 日期 | 2026-12-16 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待定 |
| 状态 | 生效中 |
| 关联 | F-102（grill 四项定案之 consume 侧两项）；LOG-20261216-001 |

## 1. 背景与任务

F-102 consume 侧两项：①安装器启动检测已有 mirror 根时，读 `<mirror根>/pool-sync-report.txt` mtime 超 7 天（604800s）打印一行同步建议（只提醒不代跑）；②BDD 新增 7 天提醒场景与 mirror-sync 两轮幂等场景。文件契约：只动 tools/consume/pool-installer.sh、features、tests、GUIDE §6.1、LOG。

## 2. 实施内容

1. `tools/consume/pool-installer.sh`：落位根标记检查之后新增 7 天提醒块——`pool-sync-report.txt` 存在且 `date +%s - stat mtime > 604800` 时打印「提示: 镜像上次同步为 <日期>（超过 7 天），建议先执行: bash <mirror根>/mirror-sync.sh --repos-only」；报告不存在（首次落位）不提醒；块内无任何 sync 执行调用（BDD 断言钉住）。
2. `tests/bdd_steps_f102.py`（新增）+ `features/pool_f102_sync_reminder.feature`（新增，2 场景）：
   - SC-F102-01：提取安装器提醒块在沙箱运行——mtime 9 天前→提示行出现（含 --repos-only 建议、无 sync 执行痕迹）；mtime 刚刚→无提示；报告删除→无提示。
   - SC-F102-02：沙箱单可达仓（真 origin URL + insteadOf 重写，同 F-99 夹具模式）连跑两轮 mirror-sync --repos-only——两轮 rc 均 0、OK/SKIP/FAIL 计数一致、第二轮无 FAIL。
3. `tests/test_bdd_features.py` `_STEPS` 追加 `bdd_steps_f102`。
4. GUIDE-main §6.1（v1.19）：mirror-sync 定位声明 + WSL 两轮验收命令示例（`<mirror根>` 泛化路径）。

## 3. 验证

- `bash -n` OK；全量 BDD 仓库根 exit 0（306 存量 + 2 新增 = 308 场景无回归——此前 308 计数含失败重跑，本轮全绿）。
- 真实加密组级验证与 ghcr tag 清理按定案挂起未做。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-16 | 首版：F-102 7 天提醒 + 两轮幂等 BDD 实施记录 |
