功能: 消费链 P0 回归（线上镜像尾层 locked.xml 抢占清单层）
  作为消费者
  我需要还原工具从最后一层往前找 pools-manifest.json
  以避免 P1-6 加 locked.xml 后清单层读取打空（一键脚本仓库清单恒为 0）

  @SC-M36-01
  场景: 层倒序迭代先尾层 locked 再清单层
    假如 构造尾层 locked.xml 清单在倒数第二层的镜像层夹具
    那么 层倒序迭代先命中 locked.xml 再命中清单层

  @SC-M36-02
  场景: 尾层被抢占仍能定位清单并还原公开仓
    假如 构造尾层 locked.xml 清单在倒数第二层的镜像层夹具
    当 用尾层被抢占的镜像运行 fetch_repo_tar 定位清单
    那么 清单定位成功且命中 DBoS-Desktop

  @SC-M36-03
  场景: installer 去 docker 硬依赖走 registry-API 兜底
    那么 installer 无 docker 时走 registry-API 解 kit 兜底
