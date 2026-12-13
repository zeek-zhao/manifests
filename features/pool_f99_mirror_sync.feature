Feature: F-99 mirror 本地增量同步与 GHCR 镜像源开关（TSK-20261212-003）

  Background: mirror 落位根需要日常增量同步（git fetch 只增不减）与
  镜像层可达校验；GHCR_BASE 开关支持南大镜像等受限网络。F-99e 起
  git URL 前缀机制下线：origin 永不改写，代理/直连统一走全局 insteadOf。

  @SC-F99-01
  Scenario: repos-only 增量同步——只增不减、真仓 origin 不改写、失败仓报告
    Given 沙箱落位根含两仓（可达 origin 与坏 origin）与 upstream 新分支
    When 运行 mirror-sync.sh --repos-only（真仓 origin + insteadOf 重写）
    Then 可达仓 fetch OK 且 upstream 新分支出现在本地（只增不减）
    And origin URL 保持真仓字面值不变（git URL 永不改写）
    And 坏 origin 仓进入 FAIL 报告且整体 exit 1
    And 本地既有分支与引用未被删除

  @SC-F99-02
  Scenario: GHCR 镜像源替换与 installer/checkout 模板断言（F-99e 前缀下线改指向）
    Then ghcr_ref 主机头替换正确（ghcr.nju.edu.cn）且默认 ghcr.io
    And installer 模板无 GIT_URL_PREFIX 且 GHCR_BASE=ghcr.io 且 checkout.sh 纯真仓回退并自动调 checkout-branch

  @SC-F99-03
  Scenario: origin 缺失落位仓由 manifest XML 兜底推导，FAIL 带 stderr 摘要（F-99b/e）
    Given 沙箱落位根含 manifests XML 登记仓、无 origin 裸仓、xml 外仓与坏 origin 仓
    When 运行 mirror-sync.sh --repos-only（F-99b：XML 兜底与 hint 生效）
    Then xml 登记仓 origin 由映射注入且 fetch OK
    And xml 外仓报 SKIP（xml 无此 project）且 FAIL 行带 stderr 摘要（无前缀 hint）
