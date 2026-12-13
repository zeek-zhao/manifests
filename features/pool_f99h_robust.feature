Feature: F-99h checkout 健壮性、旧版落位迁移与话术（不自动删除）
  背景：用户真机旧版落位（manifests.git 种子 default.xml 在仓库根）跑新版
  checkout.sh 报裸 fatal「manifest not available」。本组场景钉住三类约定：
  结构化报错、增量迁移不删除、话术优先推荐封装脚本。

  @SC-F99H-01
  Scenario: SC-F99H-01 checkout.sh init 前自检清单结构并给结构化报错
    When 检查 checkout.sh 生成模板健壮性
    Then 模板含 cat-file 清单自检 且 原因分析/建议动作 结构化块

  @SC-F99H-02
  Scenario: SC-F99H-02 旧结构清单源运行 checkout.sh 友好退出 rc=3
    When 用旧结构种子运行生成的 checkout.sh
    Then 退出码 3 且输出含 原因分析 与 mirror-sync.sh 建议

  @SC-F99H-03
  Scenario: SC-F99H-03 旧版落位检测为增量迁移且不删除镜像
    When 检查安装器旧版落位迁移块
    Then 迁移提示与保留警告存在且无删除 manifests.git 路径

  @SC-F99H-04
  Scenario: SC-F99H-04 提示话术优先推荐封装脚本
    When 检查安装器提示话术
    Then 话术含 checkout.sh 与 mirror-sync.sh 与 github-proxy-config.sh 推荐

  @SC-F99H-05
  Scenario: SC-F99H-05 列表类临时文件保留不自动删除
    When 检查安装器临时文件处置
    Then trash 保留提示存在且无列表文件 rm 路径
