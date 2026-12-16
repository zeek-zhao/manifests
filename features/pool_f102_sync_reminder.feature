Feature: F-102 consume 侧——安装器 7 天未同步提醒（只提醒不代跑）与 mirror-sync 两轮幂等

  背景：用户多日未刷新镜像时，installer 应提示但不代跑（mirror-sync 手动触发
  是唯一正式同步入口）；mirror-sync 对同一落位根重复运行必须幂等（OK/SKIP/FAIL
  计数一致、无 FAIL 时重复运行仍无 FAIL）。

  @SC-F102-01
  Scenario: SC-F102-01 安装器 7 天未同步提醒（mtime 超阈值提示、阈值内/无报告不提示、不代跑）
    Given 沙箱镜像根含 pool-sync-report.txt 与安装器 7 天提醒块
    When 报告 mtime 改为 9 天前并运行提醒块
    Then 提示行出现且建议 mirror-sync.sh --repos-only 且不代跑
    When 报告 mtime 改为刚刚并运行提醒块
    Then 提示行不出现
    When 报告删除并运行提醒块
    Then 提示行不出现

  @SC-F102-02
  Scenario: SC-F102-02 mirror-sync 两轮幂等（计数一致且第二轮无 FAIL）
    Given 沙箱落位根含单可达仓（无坏 origin）
    When 连跑两轮 mirror-sync.sh --repos-only
    Then 两轮 OK/SKIP/FAIL 计数一致且第二轮无 FAIL 且均成功
