Feature: F-99j 工具包强制更新/离线复用/自更新链
  背景：旧 kit + 南大源组合下 digest 探测必失败（无 /token 端点），安装器静默
  复用旧 kit 导致「新装没生效」。本组场景钉住：--force 入口、探测失败可见提示、
  更新后 exec 重启单次性、--offline 复用与互斥、checkout.sh 运行时不再出现 F-97 字样。

  @SC-F99J-01
  Scenario: SC-F99J-01 force 与 offline 互斥
    When 以 --force --offline 运行安装器
    Then 退出码 2 且提示互斥

  @SC-F99J-02
  Scenario: SC-F99J-02 探测失败不静默（沿用本地 kit 提示 + force 入口）
    When 检查安装器探测失败分支文案
    Then 沿用提示含 --force 或改 ghcr.io 直连 且非静默输出

  @SC-F99J-03
  Scenario: SC-F99J-03 kit 更新后 exec 重启且去掉 --force（防死循环）
    When 检查安装器 exec 重启块
    Then 重启命令指向新 pool-tools 且原参数剔除 --force

  @SC-F99J-04
  Scenario: SC-F99J-04 offline 缺本地工具包时明确报错
    When 以 --offline 运行安装器且无工具包
    Then 退出码 3 且提示先联网运行一次

  @SC-F99J-05
  Scenario: SC-F99J-05 checkout.sh 运行时输出不再含 F-97 字样
    When 检查 checkout.sh 模板与安装器 echo 行
    Then 无任何 echo 输出行含 F-97
