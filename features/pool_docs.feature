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
    那么 含 "tags/list" 且含 "pool-groups.txt" 且含 "可用镜像清单"

  @SC-M19-03
  场景: manifest 使用手册移除直接下载教程
    当 检查 manifest-usage-guide 文本
    那么 不含 "gh repo clone" 且不含 "git clone https://github.com"
    而且 含 "镜像池" 且含 "pool_mirror"

  @SC-M19-04
  场景: pool-consume 手册与 kit README 引用一致
    当 检查 pool-consume 手册文本
    那么 含 "manifests:<组>" 且含 "可用镜像清单" 且不含 "manifests-pool-"

  @SC-M19-05
  场景: 组清单覆盖快照全集
    假如 快照组全集 ["ai", "app", "blog", "devops", "esp", "linux", "log", "openharmony", "qt", "raspberrypi", "rk", "robot", "smoke", "tools", "vue"]
    当 读取组清单文件
    那么 组集合与快照全集一致
