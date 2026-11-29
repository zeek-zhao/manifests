@M19
功能: LFS 双层池（DSN-20261129-001 已批准方案落地）
  作为需要 LFS 内容分发的管理员
  我需要白名单仓的内容对象以独立加密镜像分发
  以便组池维持指针语义的同时按需获取大对象

  @SC-M19-06
  场景: LFS 白名单解析
    假如 白名单文本 "robot:zeek-zhao/frobot.git\n# 注释行\nrobot:t-thanh/autoware2020-course.git"
    当 解析白名单
    那么 得到 [{"group": "robot", "path": "zeek-zhao/frobot.git"}, {"group": "robot", "path": "t-thanh/autoware2020-course.git"}]

  @SC-M19-07
  场景: LFS 对象清单生成与对账
    假如 LFS ls-files 输出 "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2 * 1048576 data/bag.bag\nb2a1f0e9d8c7b6a5f4e3d2c1b0a9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b2a1 - 4096 docs/pointer.bin"
    当 生成 LFS 清单
    那么 清单为 [{"oid": "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2", "size": 1048576, "path": "data/bag.bag"}]
    而且 全部对象对账 通过

  @SC-M19-08
  场景: 还原侧 LFS 对账与回填
    假如 还原文件表 {"data/bag.bag": "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2"}
    当 执行 LFS 对账 校验
    那么 对账结果为 通过 且缺失列表为 []
