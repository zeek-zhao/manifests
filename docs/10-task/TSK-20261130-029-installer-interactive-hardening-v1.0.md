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
