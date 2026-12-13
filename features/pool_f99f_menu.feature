Feature: F-99f GHCR 镜像源菜单制与 checkout-branch 查找序
  取消「自动探测直连可用即自动选择」（直连连通但质量差时不可靠）；
  启动列编号菜单 1=ghcr.io 直连（默认）2~6=常用国内代理源，结果写回 pool-restore.env
  的 GHCR_BASE 持久化（下次运行菜单默认=上次选择）；脚本不再做连通性探测。
  checkout-branch.sh 查找序：checkout.sh 同目录 → 同目录 pool-tools/ → kit 工具目录
  （生成期绝对路径）→ 都没有才提示并列出已查路径。

  @SC-F99F-01
  Scenario: 菜单默认回车=直连且非法输入落默认
    当 运行 GHCR 镜像源菜单 输入 ""
    那么 菜单显示 6 个候选且首项标注 回车=默认
    而且 所选镜像源为 https://ghcr.io
    而且 菜单输出含 "当前模式: ghcr.io"
    当 运行 GHCR 镜像源菜单 输入 "99\nabc\n"
    那么 非法输入重问一次后落默认 "https://ghcr.io"

  @SC-F99F-02
  Scenario: SC-F99F-02 选 3 切换 DaoCloud 且记忆上次选择
    当 运行 GHCR 镜像源菜单 输入 "3"
    那么 所选镜像源为 https://ghcr.m.daocloud.io
    而且 菜单输出含 "当前模式: ghcr.m.daocloud.io"
    当 已有 pool-restore.env GHCR_BASE "https://ghcr.m.daocloud.io" 再运行菜单 输入 ""
    那么 首选标记 上次选择 且所选镜像源为 "https://ghcr.m.daocloud.io"

  @SC-F99F-03
  Scenario: SC-F99F-03 选择持久化写回 pool-restore.env 模板
    当 检查 installer env 模板
    那么 POOL_GHCR_BASE 注释含 "菜单选择的 GHCR 镜像源"
    而且 模板 GHCR_BASE 行透传菜单结果

  @SC-F99F-04
  Scenario: SC-F99F-04 checkout-branch 查找序兜底并列出已查路径
    当 检查 checkout.sh 生成模板
    那么 查找序含 同目录/pool-tools/kit工具目录 且失败提示列已查路径

  @SC-F99F-05
  Scenario: SC-F99F-05 显式 --mirror 跳过菜单且无连通性探测
    当 检查 installer 镜像源菜单分支
    那么 installer 不含连通性探测 probe
    而且 MIRROR 非空时跳过菜单直接 GHCR_BASE=mirror 且防呆补 scheme
