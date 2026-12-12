Feature: F-99 mirror 本地增量同步与镜像源前缀开关（TSK-20261212-003）

  Background: mirror 落位根需要日常增量同步（git fetch 只增不减）与
  镜像层可达校验；同时 GIT_URL_PREFIX / GHCR_BASE 两个开关支持
  CF 反代 / 南大镜像等受限网络。默认值必须与旧版行为逐字节一致。

  @SC-F99-01
  Scenario: repos-only 增量同步——只增不减、prefix 注入、失败仓报告
    Given 沙箱落位根含两仓（可达 origin 与坏 origin）与 upstream 新分支
    When 运行 mirror-sync.sh --repos-only（GIT_URL_PREFIX 注入 + insteadOf 重写）
    Then 可达仓 fetch OK 且 upstream 新分支出现在本地（只增不减）
    And origin URL 已带 GIT_URL_PREFIX 前缀且 owner/repo 不变
    And 坏 origin 仓进入 FAIL 报告且整体 exit 1
    And 本地既有分支与引用未被删除

  @SC-F99-02
  Scenario: 前缀开关默认逐字节一致与拼接防呆（CF 全 URL/主机头/GHCR 替换）
    Then prefix_join 空前缀时 URL 原样返回（与旧版逐字节一致）
    And prefix_join CF 反代全 URL（含尾斜杠）正确拼接 owner/repo
    And prefix_join 纯主机头自动补 https:// 且拼完整原 URL
    And ghcr_ref 主机头替换正确（ghcr.nju.edu.cn）且默认 ghcr.io
    And installer 模板含 GIT_URL_PREFIX 空默认与 GHCR_BASE=ghcr.io 且 checkout.sh 回退读 GIT_URL_PREFIX

  @SC-F99-03
  Scenario: origin 缺失落位仓由 manifest XML 兜底推导，网络失败 FAIL 附前缀 hint（F-99b）
    Given 沙箱落位根含 manifests XML 登记仓、无 origin 裸仓、xml 外仓与坏 origin 仓
    When 运行 mirror-sync.sh --repos-only（F-99b：XML 兜底与 hint 生效）
    Then xml 登记仓 origin 由映射注入且 fetch OK
    And xml 外仓报 SKIP（xml 无此 project）且 FAIL 行附 GIT_URL_PREFIX hint
