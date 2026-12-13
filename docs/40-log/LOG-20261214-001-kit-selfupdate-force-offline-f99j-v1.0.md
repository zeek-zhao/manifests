# LOG-20261214-001 工具包自更新链与离线复用 F-99j

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261214-001 |
| 日期 | 2026-12-14 |
| 编制 | AI Agent (zeek.zhao) |
| 关联 | TSK-20261212-003 v1.8；F-99g（LOG-20261213-004）；F-99h（LOG-20261213-005） |
| 状态 | 生效中 |

## 1. 现象与根因

用户真机「新装没生效」排查（F-99i，只读）结论：安装器自更新链在拉透代理源上断裂。

- 主因：安装器用**本地旧 kit** 的 `kit_pull.py` 探测远端 `:kit` digest；
  ghcr.nju.edu.cn 等无 `/token` 端点（F-99g 前的旧 kit_pull 硬编码先取 token）→
  探测失败 → remote digest 为空且本地已有 `.kit-digest` → **静默复用旧 kit**
  （该分支原为空实现）→ 新版永远拉不下来。
- 次因：即使更新成功，本次进程仍运行旧脚本（需手动重跑第二次才见新话术）。
- 视觉叠加：checkout.sh 模板残留 3 处运行时 `echo` 带 F-97 字样，输出像旧版。
- ghcr.io 与南大的 `:kit` digest 实测一致（南大不滞后），排除镜像源滞后因素。

## 2. 修复（六项）

1. **--force**：无条件重拉 `:kit`，绕过 digest 比对（原 FORCE 变量已有此语义，
   本轮补齐 help 文案与入口说明）。
2. **探测失败不静默**：remote digest 为空且本地有 `.kit-digest` 时打印
   「无法比对远端 digest（镜像源网络/token 问题），本次沿用本地 kit <短digest>；
   要强制更新请 --force 或改 ghcr.io 直连」（stderr 可见）。
3. **自更新 exec 重启**：kit 更新落盘后立即
   `exec bash "$TOOLS_DIR/pool-installer.sh" <原参数去掉 --force>`
   （INSTALLER_ARGV 保存原始参数；重启后 digest 已一致不再触发重取，防死循环；
   exec 失败兜底提示「工具包已更新，请重跑一次安装器」）。
   联调修正：重启参数追加 `--registry-base "$GHCR_BASE"`——run2 是 ghcr 发布的
   kit 拷贝（可能为旧版，无本迭代代码），会重跑 [2/5] 镜像源交互菜单；
   --registry-base 是新旧安装器都有的稳定 flag（显式指定即跳过菜单），
   由此保证重启单次性且交互序列不变（SC-B23-01 PTY 全流程 26.9s 通过验证）。
4. **checkout.sh 文案净化**：3 处运行时 echo 去 F-97 字样（组名净化提示 /
   清单源提示 / 落位完成提示）；SC-F99J-05 钉住「无任何 echo 行含 F-97」。
5. **--offline**：跳过远端 digest 探测、`:kit` 重取、清单镜像 fetch 与旧种子
   真仓刷新，直接复用本地工具包与已落位镜像/裸仓；缺关键文件时 rc=3 提示
   「请先联网运行一次」；与 --force 互斥（rc=2）。
6. **文档**：GUIDE v1.9 §6.1（--force/--offline 用法 + 永不删除明示 + FAQ
   「还是旧文案→--force」）、README.txt §四 + Q5、TSK v1.8。

## 3. 验证

- 新增 `features/pool_f99j_ops.feature` SC-F99J-01~05 +
  `tests/bdd_steps_f99j.py`（互斥 rc=2、探测失败文案、exec 重启块、offline
  缺包 rc=3、F-97 echo 钉住），全量 BDD 通过（结果见提交报告）。
- 真机 213 tmp 复测：旧 kit + 南大源 → `--force` 拉到新 kit 并 exec 重启进新版；
  `--offline` 禁网可复用落位继续走通（结论见交付报告）。

## 4. 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-14 | 首版：F-99j 六项修复与验证记录 |
