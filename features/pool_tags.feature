@M17
功能: 镜像池单一 manifests 镜像与类型+日期双 tag 体系

  @SC-M17-01
  场景: 镜像引用集生成（类型+日期 四引用）
    假如 目标类型 "app" 日期 tag "20261129"
    当 生成镜像引用集
    那么 池日期引用为 "ghcr.io/zeek-zhao/manifests:app-20261129"
    而且 池固定引用为 "ghcr.io/zeek-zhao/manifests:app"
    而且 载荷日期引用为 "ghcr.io/zeek-zhao/manifests:app-meta-20261129"
    而且 载荷固定引用为 "ghcr.io/zeek-zhao/manifests:app-meta"

  @SC-M17-02
  场景: 固定 tag 同步（同 digest 复制引用并推送）
    假如 目标类型 "robot" 日期 tag "20261129"
    当 执行固定标签同步（伪造 ctr-enc）
    那么 ctr 调用序列共 2 步
    而且 首步为 images tag 复制到 "ghcr.io/zeek-zhao/manifests:robot"
    而且 次步为带凭据的 images push 推送 "ghcr.io/zeek-zhao/manifests:robot"

  @SC-M17-03
  场景: 分钟级 tag 缺省值为当日 UTC 日期+时间（v2 方案 A）
    当 检查池构建参数缺省
    那么 缺省 tag 匹配正则 "\d{8}-\d{4}"

  @SC-M17-04
  场景: 双工作流切换日期 tag 体系
    当 检查工作流 tag 逻辑
    那么 bundle-build 使用 date -u +%Y%m%d 生成 tag
    而且 bundle-build 不再使用 run 号默认 tag
    而且 consumer-kit 构建并推送 manifests:kit 固定 tag

  @SC-M17-06
  场景: 还原主流程共享 work 目录（F-26 悬挂引用回归）
    当 检查还原主流程临时目录管理
    那么 main 调用 fetch_repo_tar 时传递共享 work 目录
    而且 main 在 copy 完成后统一清理共享 work

  @SC-M17-07
  场景: 分钟级 tag 自动清理（保留固定与最近三个分钟 tag；遗留日期 tag 一律删除——v2 方案 A）
    假如 组 "app" 的全部 tag ["app", "app-20261129", "app-20261128", "app-20261127", "app-20261120", "app-meta", "app-meta-20261129", "app-meta-20261128", "app-meta-20261127", "app-meta-20261120", "app-20261201-0901", "app-20261201-1035", "app-20261201-1202", "app-20261201-1305", "app-meta-20261201-0901", "app-meta-20261201-1035", "app-meta-20261201-1202", "app-meta-20261201-1305", "qt", "qt-20261129"]
    当 计算过期 tag（保留最近 3 个日期）
    那么 待删集合恰为 ["app-20261120", "app-20261127", "app-20261128", "app-20261129", "app-20261201-0901", "app-meta-20261120", "app-meta-20261127", "app-meta-20261128", "app-meta-20261129", "app-meta-20261201-0901"]
    而且 固定 tag 与其他组不受影响
