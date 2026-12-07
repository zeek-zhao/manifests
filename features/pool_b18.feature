# pool_b18.feature — B18 一键还原收口与文档代码瘦身（TSK-20261207-037）
功能: B18 一键还原收口与文档代码瘦身

  背景:
# 口径：选组=选可还原桶（image 维度 − retired − 0 仓）；预检 4.0 倍+未知 500MB；
# retired 门禁在快照校验器强制；组内体积分流（D3）退役，超大仓由 D7 桶拆分接管。

  @SC-B18-01
  场景: SC-B18-01 选组唯一口径=活跃桶过滤（快照 image 桶 − retired − 0 仓）
    假如 B18 快照夹具含 retired 与空桶
    当 读取活跃桶集合
    那么 活跃桶不含 ai app blog devops smoke 且含 zeek esp private

  @SC-B18-02
  场景: SC-B18-02 退役名单单源（快照 config 优先，缺失回退 pool_config）
    假如 B18 快照夹具含 retired 与空桶
    当 读取退役名单
    那么 退役名单等于 ai app blog devops smoke

  @SC-B18-03
  场景: SC-B18-03 不做体积估算：最低可用空间闸门与超限 rc=10（B20/R01+R08）
    假如 B18 落位夹具 2 仓显式体积 1 仓未知体积
    当 运行落位磁盘预检
    那么 预检不做体积估算且磁盘类异常映射 rc=9

  @SC-B18-04
  场景: SC-B18-04 快照校验 retired 门禁（config groups 与 image 桶不含退役名）
    假如 B18 门禁快照干净
    当 运行 retired 门禁
    那么 门禁通过

  @SC-B18-05
  场景: SC-B18-05 快照校验 retired 门禁拦截（混入退役名即违规清单）
    假如 B18 门禁快照混入退役桶 ai
    当 运行 retired 门禁
    那么 门禁违规清单含 ai
