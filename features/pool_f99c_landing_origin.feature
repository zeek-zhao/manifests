Feature: F-99c 落位写死 origin（真源 URL）——源头治本 mirror-sync SKIP

  Background: gitee 双源仓真 URL 不在 manifests XML，落位时把本次同步实际使用的
  真源 URL 写成 bare 仓 origin（gitee 仓取 gitee、github 仓取 github），幂等；
  存量无 origin 仓再跑落位被补写；mirror-sync 对带 origin 仓直接 fetch OK。

  @SC-F99C-01
  Scenario: 落位注入真源 origin、存量补写、mirror-sync 直用
    Given 沙箱还原产物含 gitee 仓与 github 仓 bare 与 pools-manifest 清单
    When 运行 pool_mirror.py --from-restore 落位（--origin-urls 注入真源）
    Then 落位裸仓 origin 为真源 URL（gitee 仓取 gitee、github 仓取 github）
    When 删除落位仓 origin 模拟存量后重跑 pool_mirror（PoolState 复用补写）
    Then 存量仓 origin 被补写（幂等不重复）
    Given insteadOf 把 gitee 与 github 真源重写到本地上游
    When 运行 mirror-sync.sh --repos-only（带 origin 裸仓）
    Then mirror-sync 对带 origin 仓 fetch OK 且无 SKIP
