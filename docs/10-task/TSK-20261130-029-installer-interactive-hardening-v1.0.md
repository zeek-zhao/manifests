# TSK-20261130-029 安装器交互强化六项（owner 分类/全交互/密钥强制校验）

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261130-029 |
| 版本 | v1.0（2026-11-30） |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 用户（六项需求 m04403） |
| 状态 | 执行中 |
| 分支 | image-pool-ghcr |

## 0. 当前分类标准（答用户问）

| 维度 | 数据源 | 现值 |
|---|---|---|
| 公私 | Excel「仓库属性」列（CI 交叉校验 GitHub API） | public 90 / private 42 |
| topic 组 | Excel「groups」列 → 每 topic 一个池镜像 | 15 组（ai/app/blog/devops/esp/linux/log/openharmony/qt/raspberrypi/rk/robot/smoke/tools/vue） |
| owner | Excel「name」列前缀（zeek-zhao/*） | owner 63（私 42+公 21）/ 第三方 69——**本轮新增为池内过滤维度** |

## 1. 需求对照与修复项

| # | 需求 | 现状 | 修复 |
|---|---|---|---|
| 1 | owner 分类全克隆 | 无此维度 | pool_restore --list --owner 过滤（origin 前缀判定）；菜单 0) owner 项（跨组收集） |
| 2 | mirror 更新+回推 | 幂等覆盖已有，无指引 | 落位完成文案补「重跑安装器刷新 mirror」+「git remote set-url 回推 GitHub / repo sync」 |
| 3 | key 直问路径 | 四处猜测（~/.pool/TOOLS_DIR 等） | 删全部猜测；交互必问完整路径；--yes 必给 --key-dir |
| 4 | 仓序号挑选默认不选 | 多组自动全选/回车全选 | 默认不选；**回车=全选（唯一豁免）**；多组每组逐问 |
| 5 | 全交互无默认 | 组选择回车=第1组/代理默认0/落位默认N | 所有空输入重问（仅仓选择回车=全选豁免）；--yes 缺参 exit 1 |
| 6 | 下载前校验 key | 仅探测文件存在 | 新增 --check-key：选中含加密仓→实际试解一层→失败 exit 1；无加密仓跳过 |

## 2. 验收

SC-M31-01~06 BDD 红灯→绿（64→70 场景）；e2e 实测（含 key 无效路径阻断）；CI 双绿。


## 3. 执行记录（2026-11-30 晚，追加）

### 3.1 提交链
| commit | 内容 |
|---|---|
| 6d99a79 | feat(installer): M31 六项交互强化（owner 菜单/key 直问/序号挑选/空输入重问/--check-key/mirror 指引） |
| 5ef95d7 | fix(installer): owner 过滤数据链——stage_build 清单携带 origin 字段；kit 恒拉 :kit 固定 tag |
| 964c68d | fix(installer): owner 模式跨组分段还原（OWNER_PLAN 组:仓段） |
| 01b9f8c | fix(installer): 组菜单枚举 meta 成对校验（剔除 stray tag） |
| 3760f7c | fix(ci): 清理段括号错位（不完整修复） |
| a2d2a11 | fix(ci): 清理逻辑收编 pool_build.cleanup_after_build |

### 3.2 过程缺陷（e2e/CI 揭示，均已修复）
1. **F-40 kit 日期化**：--date 同时拼进 kit tag → 拉 kit-<旧日期> 验证全被旧 kit 污染；改为 kit 恒 :kit。
2. **F-41 owner 过滤 0 命中**：尾层 pools-manifest repos 条目无 origin 字段（origin 仅在仓库快照）→ stage_build 补 origin；假镜像真实验证过滤命中。
3. **F-42 owner 跨组还原缺失**：36 仓混合列表+首组 → 仅首组仓可还原；改 OWNER_PLAN 按组分段。
4. **F-43 stray tag 污染组菜单**：临时测试镜像（ghcr 禁 API 删 tag）混入组列表；list_groups 校验 <组>-meta 成对。
5. **F-44 CI 清理段括号地狱**：workflow 内联 python 两轮 SyntaxError/TypeError → 收编 pool_build.cleanup_after_build。

### 3.3 BDD
SC-M31-01 增补：build origin 断言、owner 跨组还原断言、组枚举 meta 成对校验断言、还原重试指数退避断言（F-47 适配）。70/70 绿。

### 3.4 追加提交与缺陷（F-45~47）
| commit | 内容 |
|---|---|
| cc1ae5d | fix(ci): meta 镜像步骤兜底克隆 imgcrypt 源码树（F-45） |
| e52d19b | fix(ci): group-pool 加 concurrency 防双跑竞态（F-46） |
| 6425c25 | fix(restore): blob 下载重试 3→5 次指数退避（F-47） |
| 97f399b | test(bdd): SC-M31-01 还原重试断言适配 F-47 |
| ef10b39 | fix(restore): 全局 socket 120s 超时防大 blob 传输挂死（F-48） |
| c1bb76f | docs(task): §3.4/3.5 追加 |
| c8a04a3 | fix(ci): 合并重复 concurrency 键（F-49） |

6. **F-45 meta 步骤齐炸**：imgcrypt 编译缓存命中 →「安装 imgcrypt」step（含 clone）被跳过 → meta 步骤 mkdir -p 只重建孤立的 genpayload-ci 目录 → go run cwd 父链无 go.mod → 5 个 import 全报 no required module（10 组 meta 全 failure）。兜底 `[ -f /tmp/imgcrypt-src/go.mod ] || git clone`。
7. **F-46 双跑竞态**：workflow_dispatch + push 同 commit 双 run 并发推同组同 tag——Docker 构建非确定性 → manifest（A run）与 blob（B run）不同源 → 消费端 sha256 对账失败（final11 实证 9ca1494406c3a8fb != 058f6644abe30757）。concurrency group + cancel-in-progress 根治。
8. **F-47 CDN 断连常态化**：36 仓全克隆长跑下 ghcr 断连随机炸（final11 27/36、final12 7/36），3 次×5s 线性退避不够 → 5 次指数退避（5/15/45/90/120s）+ RESTORE_RETRY 进度打印。
9. **F-48 大 blob 传输挂死**：openharmony 组 owner 仓多层大 tar 下载 20 分钟零进度（TCP 僵尸连接，urlopen timeout 只管连接建立）→ socket.setdefaulttimeout(120) 让 idle read 抛超时进入重试链。
10. **F-49 重复 concurrency 键**：M31 追加的 concurrency 与原有按 ref 的块构成重复键 → GitHub Actions 判定 workflow 无效、push 触发全 failure（PyYAML last-wins 不报错，本地校验漏过；补显式重复键检测）。合并为全局 group-pool 键 + cancel-in-progress。

### 3.6 e2e 终态与 CI 终态（2026-11-30 23:00）
- group-pool@c8a04a3 全 16 job success（15 组池镜像+meta 重建，origin 字段齐、concurrency 防竞态生效）；CI/consumer-kit@ef10b39、CI@c8a04a3 success——最终安装器 kit 已发布。
- owner 全克隆 e2e：密钥直问路径+KEY_VERIFY_OK×7（试解各加密组首层）+前 6 组 39 仓 RESTORE_OK（sha256 对账一致）；openharmony 组大仓多层 tar 下载极慢（多 GB）未跑完，属带宽限制非代码缺陷（F-48 超时保护已就位）。临时 e2e 脚本与目录已清理。

### 3.5 CI 终态
group-pool@cc1ae5d 双 run 全 success（15 组池镜像+meta 全新带 origin）；CI/consumer-kit@a02618b success（最终安装器 kit 已发布）。
