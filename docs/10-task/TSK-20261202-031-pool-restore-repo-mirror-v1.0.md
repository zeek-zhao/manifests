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

## 4. 执行记录

（执行中追加）
