@M19
功能: 消费文档 mirror 流程重构与全量组清单
  作为镜像池消费者
  我需要 kit 内 README 与 manifests 仓库文档围绕 mirror 流程一致且完整
  以便离线环境按单一路径完成清单查询、还原、落位与使用

  @SC-M19-01
  场景: kit README 生成器输出镜像清单与 mirror 主线
    假如 组清单数据 {"app": {"repos": 3, "private": 1}, "smoke": {"repos": 6, "private": 4}}
    当 渲染 kit README
    那么 README 含 "可用镜像清单" 且组 app 行含 "3 个仓库（含 1 个 private）"
    而且 README 含 "pool_mirror.py" 且含 "pool_restore.py"
    而且 README 含 "git clone file://" 且含 "repo init -u"
    而且 README 不含 "manifests-pool-"

  @SC-M19-02
  场景: kit workflow 动态查询组清单
    当 检查 consumer-kit workflow 文本
    那么 含 "tags/list" 且含 "config.yaml" 且含 "可用镜像清单"

  @SC-M19-03
  场景: manifest 使用手册移除直接下载教程
    当 检查 manifest-usage-guide 文本
    那么 不含 "gh repo clone" 且不含 "git clone https://github.com"
    而且 含 "镜像池" 且含 "pool_mirror"

  @SC-M19-04
  场景: pool-consume 手册与 kit README 引用一致（B5 活跃文档）
    当 检查 pool-consume 手册文本
    那么 含 "--dry-run" 且含 "一键还原" 且不含 "manifests-pool-"

  @SC-M19-05
  场景: 组清单覆盖快照全集
    假如 快照组全集 ["embedded", "linux", "log", "openharmony", "other", "private", "qt", "rk-bsp", "rk-docs", "robot-auto", "robot-ros", "tools", "vue", "zeek"]
    当 读取组清单文件
    那么 组集合与快照全集一致

  @SC-B5-01
  场景: B5 活跃文档恰 7 份且归档完整（B5.1/B5.2）
    那么 docs 活跃文档恰 7 份且各在册
    而且 归档目录含 catalog 且仅保留最新任务书（B20/R15 归档精简）

  @SC-B5-02
  场景: B5 一键还原文档含镜像拉取指引且无旧名残留且含三示例（B5.1）
    那么 一键还原文档无禁用词且含三个填写示例

  @SC-B5-03
  场景: B5 活跃文档清除旧结论（B5.3）
    那么 活跃文档无 flat 与 --repos 与按组分镜像旧结论
