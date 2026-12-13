Feature: F-99d/e mirror-sync 噪音修复 + pool-stats 落位 + checkout-branch（TSK-20261212-003）

  Background: 真机反馈四点——FAIL 要带真实 stderr 且私有仓支持 GH_PAT
  临时注入；pool-stats.json 随落位复制进 mirror 根使镜像层校验恢复；
  repo sync 后转默认分支使 git pull 直接可用。F-99e 起 git URL 前缀
  机制下线：任何模式都不改写 origin，也不输出前缀 WARN。

  @SC-F99D-01
  Scenario: origin 永不改写——gitee/github 双源仓直连与残留前缀变量均不生效
    Given 沙箱落位根含 gitee 源仓与 github 源仓（真 origin 字面 URL）
    When 运行 mirror-sync 且 GIT_URL_PREFIX 留空（直连模式）
    Then 两仓均无 WARN 且 fetch OK（gitee 不参与前缀核对）
    When 再设 GIT_URL_PREFIX 为 CF 前缀重跑（F-99e：该机制已下线应被忽略）
    Then 两仓 origin 保持真仓字面 URL 且无 WARN（前缀机制已下线）

  @SC-F99D-02
  Scenario: FAIL 真实 stderr 摘要 + GH_PAT 临时注入（不落盘）
    Given 沙箱落位根含坏 origin 仓、github 私有仓与 pool-restore.env（GH_PAT）
    When 运行 mirror-sync（GH_PAT 注入 + stderr 捕获）
    Then FAIL 行带真实 fetch stderr 摘要且报告含 stderr 段
    And 认证类错误才附 GH_PAT/github-proxy hint（本地可达仓不受影响）
    And GH_PAT 未写裸仓 config 也未落盘（extraHeader 仅临时）
    And auth-check 自检组装 Authorization 头且往返一致（不打印 token）

  @SC-F99D-03
  Scenario: pool-stats.json 候选路径提示与 --stats 显式指定
    Given 沙箱落位根无 pool-stats.json
    When 运行 mirror-sync --images-only（无登记表）
    Then IMAGE-SKIP 行列出候选路径与 --stats 提示
    When 以 --stats 显式指定登记表重跑（无 image 条目）
    Then 不再 IMAGE-SKIP 且 images 段完成（OK=0 FAIL=0）

  @SC-F99D-04
  Scenario: checkout-branch.sh——dest-branch 优先解析 + 切分支后逐仓 ahead/behind
    Given 沙箱检出根含 detached 仓、已在分支仓、含 origin/HEAD 的仓、dest-branch 仓与无 origin 仓
    When 运行 checkout-branch.sh
    Then detached 仓转到默认分支并 track origin（git pull 可用）
    And dest-branch 清单优先于 origin/HEAD（include 递归生效）
    And 无远端引用仓 FAIL 不影响其余（整体 exit 1）
