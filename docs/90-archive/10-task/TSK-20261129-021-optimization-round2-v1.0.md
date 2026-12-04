# TSK-20261129-021 镜像池优化第二轮（CI 时长/消费体验/遗留缺陷/巡检常态化）

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261129-021 |
| 版本 | v1.0（2026-11-29） |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 用户（"再看看还有什么能优化的，能做的"=授权做可做项） |
| 状态 | 已完成（2026-11-29，40/40 绿+并行冒烟 3/3+推送） |
| 分支 | image-pool-ghcr |

## 1. 背景

M21 后二次深挖，识别 5 个可做项（A~E）。用户已连续批准同类工程优化，本轮沿用该模式直接执行。

## 2. 任务清单

| # | 项 | 内容 | 验收 |
|---|---|---|---|
| A | CI 编译缓存 | group-pool/consumer-kit 加 actions/cache（imgcrypt-out+containerd 静态二进制，key=版本号），命中跳过编译与下载 | SC-M22-05 断言 + CI 实测命中 |
| B | 多仓并行还原 | pool_restore 新增 --repos（逗号分隔多仓）+ --jobs（默认 4，ThreadPoolExecutor，每仓独立 work 子目录）；--repo 保持兼容 | SC-M22-01 三仓并行对账一致 |
| C | F-23 修复 | pool_mirror 单仓模式不再覆盖 pool-manifest.xml：读现有 XML project 集合并保留，追加/替换本仓行 | SC-M22-02 两次单仓调用 XML 含两仓 |
| D | 消费侧巡检 CI 化 | 新增 smoke-check.yml：schedule 每周日+dispatch；拉 kit→还原 smoke 组 1 明 1 密→对账断言→报告 artifact | SC-M22-03 静态断言 |
| E | 根 README 指引 | 补「镜像池（ghcr）」段：包地址/tag 体系/入口手册/kit 一键还原 | SC-M22-04 断言 |
| 收尾 | 治理 | LOG A16 段+TSK 收口→提交推送→CI 验证→终检汇报 | 全绿 |

## 3. 边界与不做

- L4 GH_PAT fine-grained（需用户网页操作，仅提醒）；L3 中已由 B 覆盖（还原并行）；qtkaifajingyan 依赖 GitHub git 协议恢复。
- A 缓存不含 go module cache（setup-go 自带）。

## 4. 风险

- B 线程池共享 ctd-decoder 子进程无状态，安全；ghcr 限流对匿名低频还原无影响（巡检 2 仓/run）。
- D 巡检在 private 包上需 GH_PAT（secrets 已有），public 化后可匿名。
