功能: B9 修复补真（真实 executor / 尾层清单 / verify 磁盘 / kit 缓存）

  @SC-B9-18
场景: SC-B9-18 不打桩 kit_executor_factory 覆盖 P0-1/P0-2 崩溃面
    当 真实 kit_executor_factory 用假镜像脚本执行
    那么 executor 无 NameError 且脚本与 cwd 均为 resolve 绝对路径

  @SC-B9-19
场景: SC-B9-19 尾层 locked.xml 抢占仍能读到 pools-manifest
    假如 尾层为 locked.xml 的构造镜像各层 blob
    当 _get_pools_man 从尾层 locked.xml 镜像读清单
    那么 清单从倒数第二层读到而非尾层

  @SC-B9-20
场景: SC-B9-20 verify 真 stat 磁盘（已落位）
    假如 verify 真磁盘校验夹具 含一个 bare 仓落位
    当 verify 对当前磁盘判定
    那么 verify 磁盘模式判定符合预期

  @SC-B9-21
场景: SC-B9-21 verify 真 stat 磁盘（删落位目录报缺）
    假如 verify 真磁盘校验夹具 含一个 bare 仓落位
    而且 预期 verify 报缺失
    当 手工删除落位目录后 verify 重判
    那么 verify 磁盘模式判定符合预期
