# TSK-20261202-031 还原交互修复与 repo mirror 对齐

| 项 | 内容 |
|---|---|
| 版本 | v1.0（ISO 文档标准；方案 v2 经用户三点调整确认） |
| 日期 | 2026-12-02 |
| 分支 | image-pool-ghcr（OWNER=zeek-zhao） |
| 前置 | TSK-20261201-030（M32）已收口 |
| 授权 | 用户「确认 继续」 |

## 1. 排查结论（F-51~53）

| # | 问题 | 根因 |
|---|---|---|
| F-51 | 序号报错 | 组菜单复合输入含 0（如 `0 2`）→parse_group_selection 判 0 越界，报「编号 0 越界」与菜单 0=owner 语义冲突 |
| F-52 | 勾选又问/只能回车全选 | parse_selection 越界序号（0/99）静默过滤返回空→shell 判空→无限重问无提示；多组逐组询问为设计（保留）；owner 模式不可勾选 |
| F-53 | manifest 不对齐/路径随机 | 产物=池自造结构 restore/<组>/pools/…tar+pools-manifest.json，与用户 manifest 仓零关联；路径=构建侧 entry["path"] |

关键事实：池 tar=`git clone --mirror` bare 仓本体（pool_build.py:138-176，M15），含全部引用——mirror 化有现成基础。

## 2. 里程碑与任务

| 里程碑 | 内容 |
|---|---|
| MS-1 | 任务书+BDD 红灯 SC-M33-01~06 |
| MS-2 | 交互修复：parse_selection 越界/0 显式报错带 token；组菜单 0 复合输入拦截；owner 模式逐组勾选（回车=该组全选）；逐组选完回显「已选 ✓ 生效」 |
| MS-3 | manifest 三问（列候选选编号范式）：①manifest 仓候选（池内含 manifest 名优先，含手动 URL）②该仓 XML 文件列表 ③分支列表——全交互无默认，选定值落 mirror-info.txt |
| MS-4 | 还原落盘 repo mirror 化（无 legacy）：<out>/manifests.git + projects/<path>.git（池 tar 解压，路径=manifest project path）+mirror-info.txt；对账=解压后 git rev-parse HEAD 对 entry.commit |
| MS-5 | build 侧 manifest entry 补 commit 字段（head 已算，写入 pools-manifest.json） |
| MS-6 | e2e 实测（还原+repo init --reference 四步法+BDD 绿）+提交推送+CI+汇报 |

## 3. 交互设计（用户确认 v2）

- 多组勾选**保持逐组**（组1 确认后再组2）
- manifest 问询=三问全「列出→选编号」（候选/XML/分支），无凭空输入、无输入重问
- 产物结构直接替换，不保留平铺 legacy

## 4. 执行记录（2026-12-02 全部完成）

| 里程碑 | 结果 |
|---|---|
| MS-1 | SC-M33-01~06 追加 pool_installer.feature，红灯确认（6 ERROR→6 FAIL） |
| MS-2 | parse_selection 返回 (list, err)：越界/0/非数字显式报错带 token（不静默丢弃）；连带修复 shell 端 `r, e =` 对旧 list 返回值错误拆包 bug；parse_group_selection 0 复合输入特判；installer.sh 组菜单 0 复合拦截+owner 模式（OWNER_MODE）逐组勾选（删 M31 预选）+勾选回显「✓ 生效」 |
| MS-3 | installer.sh manifest 三问：池内含 manifest 名仓候选+手动 URL→clone --bare 列 XML（ls-tree）→列分支（for-each-ref）全选编号，空输入重问；GH_PAT 注入私有仓 clone |
| MS-4 | pool_restore.py：落盘改 projects/<origin>.git（池 tar=mirror bare 本体直接解压，无平铺 legacy）；HEAD 对账（解压后 rev-parse vs entry head，不一致报缺）；mirror-info.txt（manifest url/xml/branch 头+每仓对账，threading 锁并发追加）；增量判断改 projects 目录 HEAD 对账（旧池无 head 全量覆盖）；CLI --manifest-url/--manifest-xml/--manifest-branch |
| MS-5 | build 侧零改动：entry head 字段已存在（pool_build.py:217，M15 起） |
| MS-6 | e2e 实测：smoke 组 product-sample 还原→projects/zeek-zhao/product-sample.git+HEAD_OK（e5f7be9008b6）+mirror-info 三行头；重跑 SKIP_RESTORE（增量 HEAD 路径）；bare 仓 log/branch 完整；BDD 84/84 绿 |

## 5. 语义演进记录

- M31-01「owner 预选全部」被 M33-03「owner 逐组勾选（回车=全选）」取代（用户三点调整第 1 点）；SC-M31-01 断言同步更新（OWNER_MODE 驱动）。
- F-52 根因扩展：shell 端 `r, e = parse_selection(...)` 对旧 list 返回值错误拆包（选第一个仓当 r、第二个当 e）——tuple 化后语义归位。
- manifests.git 落盘由 installer 承担（三问 clone .manifest-ask.git → 还原后 mv restore/manifests.git）；pool_restore.py 只管 projects 布局与对账。
