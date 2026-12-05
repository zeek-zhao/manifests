@B8
功能: B8 端到端验收用例 E1~E17（plan→apply→verify / 分桶路由 / 状态缓存 / repo 骨架）
  作为交付验收者
  我需要 17 个端到端判据全部可复验
  以便宣告镜像池接线完成

  @SC-B8-E1
  场景: E1 单选 1 公开组（只拉 1 个公开镜像/落位正确/清单 1 行 include）
    当 E1 单选公开组生成计划
    那么 计划仅含 1 个公开镜像且落位目录为 project-objects

  @SC-B8-E2
  场景: E2 多选 5 组（无重复弹窗/key 只问一次/镜像集合去重）
    当 E2 多组生成计划
    那么 need_key 单一为真且镜像集合已去重

  @SC-B8-E3
  场景: E3 加第 6 组（diff = 1 新分片 + 1 行 include）
    当 E3 增量加组对比计划
    那么 计划差集恰为 1 新镜像与 1 新 include

  @SC-B8-E4
  场景: E4 二次运行（全 SKIP 按 .pool-state.json 不重下）
    当 E4 状态缓存命中跳过
    那么 apply_cached 全部走 skipped 且 executor 零调用

  @SC-B8-E5
  场景: E5 选 zeek（63 仓全覆盖/不索要 PAT）
    当 E5 选 owner 组 zeek 生成计划
    那么 计划覆盖全部 zeek 仓且 need_key 不触发 PAT

  @SC-B8-E6
  场景: E6 选 other（公开与私有可达/提示需私钥与体积）
    当 E6 选兜底组 other 生成计划
    那么 计划含体积汇总且 need_key 为真（含私有）

  @SC-B8-E7
  场景: E7 桶 >5GB（摘最大仓后剩余 ≤5GB）
    当 E7 超限桶拆分
    那么 拆分后剩余桶 ≤ 阈值且最大仓独立镜像

  @SC-B8-E8
  场景: E8 单仓 >5GB（全量独立镜像允许超阈值/SKIP 正常）
    当 E8 单仓超阈值独立镜像
    那么 独立镜像为全量克隆且重复运行 SKIP 命中

  @SC-B8-E9
  场景: E9 同 origin 两 path（tar 一份/清单两 project/两目录检出）
    当 E9 同 origin 多 path 打包与清单
    那么 打包按 origin 去重一份且清单保留两行

  @SC-B8-E10
  场景: E10 无变更周重建（digest 不变/构建跳过）
    当 E10 内容 hash 未变判定跳过
    那么 should_skip_bucket 为真且 digest 稳定

  @SC-B8-E11
  场景: E11 私有组（只拉 private 镜像且必须 key/公开镜像无 key）
    当 E11 私有仓计划路由
    那么 私有仓只进 private 且 need_key 为真，公开组为假

  @SC-B8-E12
  场景: E12 子模块仓（检测 .gitmodules 并告警/清单透传）
    那么 构建层检测子模块并告警且文档提示

  @SC-B8-E13
  场景: E13 PR ref 剥离（裸仓 for-each-ref 无 refs/pull/*）
    当 审视构建层 fetch refspec
    那么 显式 heads/tags refspec 且无 refs/pull

  @SC-B8-E14
  场景: E14 ③ 最小骨架（仅 project-objects + manifests 时 --reference 成功）
    当 审视三是骨架与 repo init 模板
    那么 骨架仅 project-objects 与 manifests 且带 --reference 与 --no-clone-bundle

  @SC-B8-E15
  场景: E15 ② 更新（本地清单 + repo sync 取到 mirror 新增提交）
    当 审视二是更新链路与本地清单
    那么 本地清单四个原名 remote 指向绝对路径且 repo sync 走本地

  @SC-B8-E16
  场景: E16 多镜像路由（一次选择跨 3 镜像落位无覆盖/无冲突）
    当 E16 跨三镜像路由落位
    那么 路由表三镜像且落位 origin 无覆盖无冲突

  @SC-B8-E17
  场景: E17 状态缓存（换周后已落位仓不重下）
    当 E17 换 digest 后状态缓存判定
    那么 旧 digest 不命中新 digest 命中且只重下变化仓
