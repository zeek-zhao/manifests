# LOG-20261213-005 checkout 健壮性与旧版落位迁移 F-99h

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261213-005 |
| 日期 | 2026-12-13 |
| 编制 | AI Agent (zeek.zhao) |
| 关联 | TSK-20261212-003 v1.7；F-99e/f（LOG-20261213-003、TSK v1.5） |
| 状态 | 生效中 |

## 1. 现象与根因

用户真机 `/home/zeek.zhao/pool` 旧版落位运行新版 checkout.sh 报：

```
fatal: manifest 'manifests/default.xml' not available
fatal: Unable to sync manifest manifests/default.xml
```

213 tmp 复现确认根因：旧版落位的本地 manifests.git 种子把 default.xml 放在
**仓库根**，而新 checkout.sh 以 `-m manifests/default.xml`（manifests/ 子目录
新结构）初始化 → 「旧数据 + 新脚本」结构错位，repo 只给裸 fatal。

## 2. 修复（四项，均为体验约定）

1. **checkout.sh 健壮性 + 结构化报错**：init 前自检清单源
   （`git cat-file -e <branch>:manifests/default.xml`）；repo init/sync 失败点
   全检查，失败输出「原因分析 + 建议动作」块（旧结构→重跑安装器或
   `bash <mirror根>/mirror-sync.sh` 刷新；网络类→`bash github-proxy-config.sh set`），
   退出码 3；启动打印脚本来源路径与安装器镜像版本（`安装器镜像 $IMAGE 版本 $VERSION`）。
2. **旧版落位增量迁移**：安装器解析 landing 根后检测旧结构种子 → 打印
   「检测到旧版落位」→ fetch 真 manifests.git 增量刷新清单结构
   （**不删除任何既有裸仓/镜像**）；刷新失败仅警告并保留旧种子路径。
   真机验证：旧结构 seed.git → configure-only 后 `main:manifests/default.xml`
   cat-file 通过（NEW-STRUCT-OK）。
3. **不自动删除**：安装器选组步骤的 .groups/.list 临时文件由 `rm -f` 改为
   移入 `pool-tools/.trash/` 保留并提示「可手动删除」；清单镜像/种子无任何
   自动删除路径（BDD 断言钉住）。
4. **话术优先封装脚本**：落位完成提示改为「① bash <mirror根>/checkout.sh <目标目录>
   （推荐封装脚本，自动切默认分支）② bash <mirror根>/mirror-sync.sh 更新镜像 /
   重跑 checkout.sh 更新工作区 ③ bash github-proxy-config.sh set 代理」，
   裸 repo init/sync 命令降级为「附录」。

## 3. 验证

- 213 tmp 复现：旧结构 seed → 复现原 fatal → 安装器增量刷新 → checkout.sh
  自检通过；构造旧结构 seed 直接运行生成 checkout.sh → rc=3 结构化报错。
- BDD：SC-F99H-01~05 新增（模板断言 / 旧种子真实运行 rc=3 / 迁移不删除 /
  话术 / trash 保留），全量 **282 用例 OK**（tests/bdd_steps_f99h.py）。
- GUIDE-main v1.8 §6.1、pool_kit.py README Q4、TSK v1.7 同步更新。

## 4. 影响面

- 生成物 checkout.sh 文案与结构变化（kit 打包随之更新，consumer-kit 校验）；
- 无既有 BDD 断言被改指向（纯新增场景）。
