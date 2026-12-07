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

@SC-B17-06
场景: 还原进度可观测（逐仓标记+下载进度+stderr 双写）
  当 检视还原工具与编排器脚本
  那么 还原输出应含进度标记 RESTORE_START 与 RESTORE_PROGRESS 与 blob 下载进度行
  并且 安装器编排段应 stderr 双写 tee 终端与 .orch.err 文件

@SC-B17-07
场景: 编排结果显式落盘 --result-json
  当 检视编排器脚本
  那么 编排器 run 应支持 --result-json 参数落盘且 stdout 仍输出 JSON

@SC-B17-08
场景: 磁盘水位预检不足即拒并独立退出码 rc=9
  当 模拟 df 可用 100MB 并运行磁盘预检 需要 2048MB
  那么 预检应拒绝且错误包含 ENOSPC 与 rc=9
  并且 落位器应有 ENOSPC 汇总与独立退出码 9

@SC-B17-09
场景: 安装器对磁盘失败给出专项处置指引
  当 检视安装器脚本
  那么 安装器编排失败段应对 rc=9 或 ENOSPC 输出 df 与处置指引

@SC-B17-10
场景: verify 以落位真值集合判定且构建侧降级仓不阻断
  假如 本地快照 双桶计划含仓 "linux/keep.git,linux/skip.git,zeek/z1.git"
  当 运行编排 run 且 executor 只落位 "linux/keep.git,zeek/z1.git"
  那么 编排 ok 为真 且降级仓 "linux/skip.git" 仅警告不进 missing

@SC-B17-11
场景: 计划外落位立即失败防止桶路由错乱
  假如 本地快照 双桶计划含仓 "linux/keep.git,linux/skip.git,zeek/z1.git"
  当 运行编排 run 且 executor 落位含计划外仓 "linux/keep.git,private/rogue.git"
  那么 编排应失败且错误包含 "计划外落位"
