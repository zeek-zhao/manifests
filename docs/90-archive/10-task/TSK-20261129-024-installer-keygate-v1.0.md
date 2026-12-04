# TSK-20261129-024 安装器密钥环节（key.txt 放置+unbound 兜底）

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261129-024 |
| 版本 | v1.0（2026-11-29） |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 用户（M25 指令） |
| 状态 | 执行中 |
| 分支 | image-pool-ghcr |

## 1. 问题（实测）

`bash <(curl -sL …pool-installer.sh)` 在 [1/6] 自检后报 `/proc/self/fd/11: line 27: JWE_KEY: unbound variable` 退出——脚本 `set -u` 下 `$JWE_KEY` 引用无默认值兜底。

## 2. 需求（用户 M25 四点）

1. 交互提示用户放置 key.txt，**明确放置路径**（定为 `$TOOLS_DIR/key.txt`，兼容 jwe.key 命名），等待用户确认；
2. 用户新窗口放置后回 yes，脚本**重新检查**存在性；
3. 通过→继续；不通过→**明确失败原因+重试入口**，且全程不触发 unbound variable（JWE_KEY 等变量默认值兜底）；
4. 任务书→BDD 红灯→转绿。

## 3. 方案

- 脚本头部统一兜底声明段（`JWE_KEY="${JWE_KEY:-}"` 等），全文件禁止裸 `$JWE_KEY` 引用（BDD 静态扫描）。
- 密钥段改 `key_ready()`（-f jwe.key 或 -f key.txt）+ 等待循环：yes 重检（失败打印原因，3 次后转「仅公开仓模式」不中断）/ skip 跳过 / q 退出。

## 4. 验收

SC-M25-01~04 全绿（53→57 场景）；`set -u` 干跑无 unbound 报错；--yes 路径回归；CI 双绿。
