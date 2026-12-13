Feature: F-99e github-proxy-config（insteadOf 代理）+ GIT_URL_PREFIX 下线 + sync 即分支（TSK-20261212-003）

  Background: GIT_URL_PREFIX 双前缀机制并存易混淆，用户裁定整体下线：
  git URL 永不改写，代理/直连统一由 github-proxy-config.sh 写全局
  insteadOf；repo sync 目标是分支时 checkout.sh 自动切上，不再手动
  二次调用 checkout-branch.sh。

  @SC-F99E-01
  Scenario: github-proxy-config.sh set/unset/status——5 条全局 insteadOf 且 key 掩码
    Given 隔离 HOME 沙箱（GITHUB_PROXY_HOST/GITHUB_PROXY_KEY 环境变量注入）
    When 运行 github-proxy-config.sh set（env 变量传参）
    Then 全局 git config 出现 5 条 insteadOf（gh/api/raw gist/raw codeload 五域）
    And status 输出掩码 key 且不出现明文 KEY
    When 运行 github-proxy-config.sh unset
    Then 全局 insteadOf 全部撤销且 status 回到未配置

  @SC-F99E-02
  Scenario: GIT_URL_PREFIX 全链路下线——mirror-sync/installer/repo-env/checkout.sh 无残留
    Then mirror-sync.sh 不再含 prefix_join/GIT_URL_PREFIX（URL 永不改写）
    And installer env 模板无 GIT_URL_PREFIX 字段（旧 env 残留字段读时忽略）
    And repo-env.sh 生成段无前缀 insteadOf 拼装（仅 GH_TOKEN 认证注入保留）
    And checkout.sh MURL 为纯真仓 URL（无前缀变量拼接）
