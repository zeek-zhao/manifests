功能: B21 现状对标收口（Issue #19 路径修复 + R14 文档/口径残留清理）

  作为镜像池维护者
  我需要 sync 脚本路径以 config.yaml 为唯一权威源、Excel 与手册口径与现行 13 列一致
  以便 excel-sync/excel-autofill 在 CI 稳定绿、文档不误导

  背景:
    说明 路径唯一出处 = pool_config.WORKBOOK（config.yaml paths.workbook）。

  @SC-R14-1
  场景: SC-R14-1 sync 脚本默认工作簿路径存在且与配置一致
    当 加载 sync_self_repos 与 autofill_repos
    那么 DEFAULT_XLSX 指向 pool_config.WORKBOOK 且文件存在 且不含 catalogs 且缺文件时报领域错误 rc=2

  @SC-R14-2
  场景: SC-R14-2 现行 Excel 列口径（repos 13 列）
    当 读取仓库工作簿 repos 表头
    那么 表头恰为现行 13 列 且无退役列

  @SC-R14-3
  场景: SC-R14-3 手册口径与现行一致
    当 扫描 restore 与 excel 手册
    那么 restore 手册无体积估算表述 且含最低水位闸门与 rc 契约 且 excel 手册关键列为现行 13 列

  @SC-R14-4
  场景: SC-R14-4 动态统计 size 口径退役
    当 审视 stats_report 实现
    那么 HEADERS 无 size_MB 且无 Top15 图表 且文档串为 3 图

  @SC-R06-4
  场景: SC-R06-4 ci 临时 tag 构建不覆盖生产固定 tag
    当 以 ci tag 与正式 tag 解析推送引用
    那么 ci tag 的固定引用为空 且 正式 tag 保留固定引用
  # SC-R13-2 已移除：其唯一载体 .github/workflows/pool-e2e.yml（l4 输入 + consume-l4 作业）
  # 随七件事重构退役；testenv 镜像链改由 base-testenv/kit-image 供镜像、restore.yml 周巡检消费，
  # L4 容器内全链布线断言已无现存对象，待 L4 链有新载体时以新场景重建。
