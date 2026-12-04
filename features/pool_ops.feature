@M22
功能: 运维优化（CI 缓存/并行还原/XML 合并/巡检常态化/入口指引）
  作为仓库维护者与消费者
  我需要 CI 构建更快、批量还原更省时、单仓落位不破坏 XML、巡检自动化与文档入口
  以降低使用与维护成本

  @SC-M22-01
  场景: 多仓并行还原对账一致
    假如 还原清单 ["product-sample", "CThreadPool", "database-sample"]
    当 执行并行还原计划 4 线程
    那么 每仓独立任务 且 任务数为 3
    而且 计划含对账步骤

  @SC-M22-02
  场景: 单仓落位不覆盖既有 XML
    假如 既有 XML 内容 <project name="kuaidian.git" revision="abc"/>
    而且 本次落位仓 "vue-sample" HEAD "def123"
    当 生成合并 XML
    那么 结果含 "kuaidian.git" 且含 "vue-sample.git"

  @SC-M22-03
  场景: 消费侧巡检流水线齐全
    当 审视巡检 workflow 文本
    那么 巡检 workflow 含 "schedule:" 且含 "pool_restore.py" 且含 "upload-artifact"

  @SC-M22-04
  场景: 根 README 含镜像池入口
    当 审视根 README 文本
    那么 根 README 入口含 "ghcr.io" 与 "encrypted-restore"

  @SC-M22-05
  场景: CI 编译缓存就位
    当 审视构建 workflow 缓存配置
    那么 group-pool 含 "actions/cache" 且 consumer-kit 含 "actions/cache"

  @SC-M22-06
  场景: D5 两条 installer 全链 E2E（有 docker / 无 docker）
    当 审视端到端 workflow 文本
    那么 端到端覆盖有 docker 与无 docker 两条全链
