@V2
功能: 镜像池 v2 整改——分钟级 tag / 构建期体积采集 / 两步工作流 / 镜像源菜单制（F-99f）

  @SC-V2-01
  场景: ci_matrix tag 归一支持分钟级（v2-A）
    当 归一 tag "tools-20261210-0901"
    那么 归一结果恰为 "tools"
    当 归一 tag "tools-meta-20261210-0901"
    那么 归一结果恰为 "tools"
    当 归一 tag "tools-20261210"
    那么 归一结果恰为 "tools"

  @SC-V2-02
  场景: pool_stats_merge 合并体积（v2-B：重建桶更新、其余沿用）
    假如 既有 stats {"tools": {"size_bytes": 100, "size_mb": 0.1, "updated": "2026-12-01T00:00:00Z"}}
    而且 本轮 SIZE_OK 行 ["SIZE_OK tools 2097152", "SIZE_OK vue 4194304"]
    当 合并 pool-stats
    那么 tools 体积为 2.0 MB
    而且 vue 体积为 4.0 MB
    而且 输出文件为合法 JSON

  @SC-V2-03
  场景: pool_stats_merge 空输入报错退出码 1（不静默写空）
    当 合并 pool-stats 输入为空
    那么 退出码为 1

  @SC-V2-04
  场景: 菜单体积来自 pool-stats（v2-B：有数据显示实测，无数据显示未知不编造 0.0 MB）
    假如 快照含桶 "tools"（1 仓）与 "vue"（1 仓）
    而且 stats 含 "tools"=15.5 无 "vue"
    当 派生选组菜单（带 stats）
    那么 tools 体积显示 "15.5"
    而且 vue 体积显示 "未知"

  @SC-V2-05
  场景: installer env 模板镜像源=菜单选择写入（F-99f 取代 v2-D 自动探测）
    当 检查 installer env 模板
    那么 POOL_GHCR_BASE 注释含 "菜单选择的 GHCR 镜像源"
    而且 restore-run 仅在 POOL_GHCR_BASE 非空时传 --mirror

  @SC-V2-06
  场景: 镜像源菜单制——显式 --mirror 跳过菜单且无探测（F-99f 取代 SC-V2-06 探测分支）
    当 检查 installer 镜像源菜单分支
    那么 installer 不含连通性探测 probe
    而且 MIRROR 非空时跳过菜单直接 GHCR_BASE=mirror 且防呆补 scheme

  @SC-V2-07
  场景: configure-only 含加密桶时配置期询问私钥（v2-C）
    当 检查 installer configure-only 分支
    那么 含 "加密仓检测"
    而且 交互终端下调用 ask 询问私钥目录
    而且 非交互无 key 打印 rc=6 阻断警告

  @SC-V2-08
  场景: bundle-build 采集 SIZE_OK 并由 stats job 落盘提交（v2-B）
    当 检查 bundle-build 工作流 v2 结构
    那么 build-push 步骤 grep "SIZE_OK"
    而且 存在 stats job 且 permissions 含 contents: write
    而且 stats job 提交身份为 "zeek.zhao"
