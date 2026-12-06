# pool_b17.feature — B17 跨分片去重与还原组菜单过滤（SC-B17-01~05）
功能: B17 清单去重合并与组菜单过滤


@SC-B17-01
场景: 单组还原清单恒等（无重叠时零重写）
  假如 本地清单夹具 含组 "linux" 的 project 行 "rk/kernel,firefly/docs"
  当 运行跨分片去重合并 组 "linux"
  那么 合并报告重写数为 "0" 且 兜底重复检测为空

@SC-B17-02
场景: 双组重叠去重 首组拥有且 groups 并集
  假如 本地清单夹具 含组 "linux" 的 project 行 "rk/kernel,firefly/docs,docker-sample,product-sample"
  并且 本地清单夹具 含组 "zeek" 的 project 行 "standard-version,PagePipe,docker-sample,product-sample"
  当 运行跨分片去重合并 组 "linux,zeek"
  那么 重叠仓 "docker-sample,product-sample" 归属首组 "linux" 且 groups 并集为 "linux,zeek"
  并且 兜底重复检测为空

@SC-B17-03
场景: 追加组时对已存在分片幂等去重
  假如 本地清单夹具 含组 "linux" 的 project 行 "rk/kernel,docker-sample"
  当 运行跨分片去重合并 组 "linux"
  当 本地清单夹具 含组 "zeek" 的 project 行 "standard-version,docker-sample"
  当 运行跨分片去重合并 组 "linux,zeek"
  那么 重叠仓 "docker-sample" 归属首组 "linux" 且 groups 并集为 "linux,zeek"
  并且 再次运行去重合并 组 "linux,zeek" 零重写

@SC-B17-04
场景: 同名仓双检出路径判数据错
  假如 本地清单夹具 含组 "esp" 的 project 行 "obsidian@project/obsidian,obsidian@project/obsidian-md"
  当 运行跨分片去重合并 组 "esp"
  那么 合并以数据错误拒绝 且 错误包含 "不同 path"

@SC-B17-05
场景: 还原组菜单不出现退役组与空桶组
  假如 本地快照 含退役镜像名单 "smoke,ai,app,blog,devops"
  当 运行还原组菜单派生
  那么 菜单不含组 "ai,app,blog,devops,smoke"
  并且 菜单按桶口径计数 zeek 为 "21"
