# TSK-20261208-041 — B23-1 P0：pool-installer 交互选组三缺陷修复（菜单缺失/解析源裸崩溃/all 编号）

| 项 | 内容 |
|---|---|
| 文档编号 | TSK-20261208-041 |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 编制 | AI Agent (zeek.zhao) |
| 依据 | B23 交互体验排查（B23 交互链路文档 P0-A/P0-B/P0-C）+ 用户「继续」指令；Stage B=修复落地，Stage C=干净目录交互模拟复验与 Issue 归档 |
| 分支 | pool-mirror-sync-b23 → FF main |
| 所属分支标注 | main（多分支规范） |

## 1. 范围与决策

- 修复 pool-installer.sh 交互选组链路三处 P0：
  - P0-A 交互分支不渲染编号菜单（菜单循环整体位于非交互分支，交互用户面对裸提示词）；
  - P0-B 交互解析单一数据源缺失（菜单序号与解析数据源脱钩，快照不可读时 FileNotFoundError 裸 traceback 直穿 set -euo pipefail）；
  - P0-C 解析无命令替换容错（任何清单异常都以裸 traceback 终止整个安装器）。
- 红测阶段新发现第四缺陷：`all` 展开产出组名，而交互解析器契约是数字编号，必报「无效编号」——一并修复。
- 决策：菜单渲染纯本地（MENU_TSV 已有行数据，零网络）；解析单一数据源 `_GROUPS_SRC`（优先 MENU_TSV 首列=展示序=解析序，回退 .groups.txt）；all 展开为菜单行号（awk NR，名称仅展示）；异常路径人类可读错误+非交互指引+exit 2。

## 2. 验收标准（红→绿）

- BDD 新增 SC-B23-01~06（PTY 伪终端真实驱动安装器）：
  01 交互选组单组全流程 / 02 多组解析与菜单同源 / 03 非法编号重问+回车退出 /
  04 all 仅展开公开组 / 05 删除解析源后报可读错误+非交互指引 / 06 静态断言单一数据源与容错。
- 红态：6/6 复现 P0（`FileNotFoundError: './pool-tools/.groups.txt'`）；绿态：6/6 通过；全量 238 场景 0 fail。
- 非交互回归：--list-only rc=0、--help rc=0、未知参数 rc=2。

## 3. 风险与边界

- ghcr 匿名 token 在测试高频期可能限流（403）——landing 类验证须避开限流窗口重试；不属产品回归。
- PTY 场景每例新建临时目录，bootstrap 菜单构建含 ghcr HEAD 探测，单场景约 20-90s。

## 4. 执行记录（2026-12-08，AI Agent）

1. 红测试落地：features/pool_installer.feature 追加 SC-B23-01~06（@tag=场景 id）；tests/bdd_steps_pool.py 追加 PTY 驱动（pty.fork+select+触发文本计数推进输入、900s 看门狗 SIGKILL、ghcr 不可达 skipTest）与 12 个 step。红态实测 6/6 FAIL，PTY 场景精确复现 P0 崩溃。
2. GREEN 实现（tools/consume/pool-installer.sh 交互分支）：菜单渲染 / `_GROUPS_SRC` 单一数据源 / `if ! SEL_JSON=$(python3 -c …)` 容错（.sel.err + 可读提示 + exit 2）。
3. 首轮绿测 4/6：SC-B23-02 失败为测试断言未剥离「已选」汇总行注记（修 step：`t.split("（")[0]`）；SC-B23-04 失败暴露真产品缺陷——`all → 仅公开组` 展开组名喂给数字解析器报「无效编号」后挂起至 900s 看门狗（修：`awk '$4==0{print NR}'` 展开为菜单行号）。
4. 复测：SC-B23 6/6 绿（111s）；全量 238 场景 0 fail（run=238 fail=0 err=0 skip=0）；非交互回归 --list-only rc=0 / --help rc=0 / 未知参数 rc=2。
5. 遗留：干净目录 PTY 交互 esp 全流程复验因 ghcr 匿名 403 限流推迟至冷却后（Stage C）；--group esp --yes 非交互 landing 复跑同窗口执行。
