@M21
功能: 治理守护（版本一致/存储成本/双源校验/CI 依赖钉版）
  作为仓库维护者
  我需要自动化守护文档版本一致、tag 存储可控、组清单单源一致与 CI 依赖钉版
  以免漂移静默积累

  @SC-M21-01
  场景: 全部 GUIDE 文档版本三处一致（B5 归档区带版本文档）
    当 盘点治理文档版本
    那么 每份 GUIDE 文件名版本 头部版本 变更末行版本 三处一致
    而且 报告含文件 GUIDE-20261204-008-key-lifecycle 版本 v1.8

  @SC-M21-02
  场景: 版本守护能抓出三值互异的坏样本
    假如 漂移坏样本 v2.0 头部 v1.9 变更 v1.0
    当 盘点治理文档版本
    那么 坏样本被报出且三值互异

  @SC-M21-03
  场景: prune 扩展覆盖大仓与 kit 日期 tag
    假如 tag 全集 ["robot-apollo-big-20261126", "robot-apollo-big-20261127", "robot-apollo-big-20261128", "robot-apollo-big-20261129", "kit-20261120", "kit-20261122", "kit-20261125", "kit-20261129", "app-20261129", "app", "robot-apollo-big", "kit"]
    当 计算 prune 扩展清单
    那么 扩展应删 ["robot-apollo-big-20261126", "kit-20261120"]
    而且 固定 tag 不在扩展清单

  @SC-M21-04
  场景: 组清单是 Excel 组全集的子集
    假如 Excel 组全集 ["ai", "app", "blog"]
    而且 组清单内容 app:blog:tools
    当 交叉校验组清单
    那么 校验不通过 且 多余组 ["tools"]

  @SC-M21-05
  场景: CI 依赖钉版
    当 审视 CI 依赖配置
    那么 CI 依赖含 "openpyxl==3.1.5" 与 "pre-commit=="

  @SC-M21-06
  场景: 明文层命中敏感文件名即拦截
    假如 扫描命中 清单 [["a.tar", false, ".env"], ["b.tar", true, "id.pem"]]
    当 执行分层判定
    那么 明文层判 FAIL 且 加密层判 WARN

  @SC-M21-07
  场景: excel-sync 自动触发与 kit 自动刷新齐全
    当 审视 excel-sync 与 kit 触发配置
    那么 excel-sync 含 "validate_manifests_xlsx.py" 与 "schedule:" 且 kit 含 "workflow_run" 与 "[bundle-build]"

  @SC-M21-08
  场景: 组构建成功自动刷新 kit
    当 审视 consumer-kit 触发配置
    那么 kit 含 "workflow_run" 且含 "[bundle-build]" 且含 "completed"
