# LOG-20261216-001-alternates-relpath-f101

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261216-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-16 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待定 |
| 状态 | 生效中 |
| 关联 | F-101（任务书见 lead 转达，grill 定案 A1）；REF-20261215-002 §10 |

## 1. 背景与任务

用户宿主实证：repo 写的 alternates 绝对路径在宿主路径环境变化后失效（demo 场景）。grill 定案 A1：新检出后把 PY99N 块写的 alternates 绝对路径行改写为 `os.path.relpath` 相对路径（相对 alternates 文件所在目录解析）；只对新检出生效，不做存量迁移。文件契约：只动 `tools/consume/pool-installer.sh`（PY99N 块）、features、tests、GUIDE §6.1、LOG；不碰 `tools/docker/*`（demo 侧由并行代理处理）。

## 2. 实施内容

1. `tools/consume/pool-installer.sh` PY99N 块：直写绝对 alternates 与协商 refs 后，新增第二遍循环——逐仓读 alternates，逐行把绝对路径行改写为 `os.path.relpath(行, dirname(alternates))`；解析目标存在的行改写（每文件首行改打 debug before→after 一行），目标不存在的行保留原绝对行并 warn（仅限落位根前缀行；repo 自写死指针行保留不刷屏）；汇总打印「alternates 相对路径化: N 仓」。
2. 【检出统计】判定兼容：原 `grep -m1 "^$MIRROR_ROOT/"`（只认绝对行）改为逐行解析——相对行按 `dirname(alternates)/行` 还原、绝对行原样，以「解析后目录存在」判定 [本地对象]，兼容新旧两种行。
3. `tools/pool-tools/pool-installer.sh` 打包副本 cp 同步（与 consume 侧逐字节一致）。
4. BDD：`tests/bdd_steps_f99n.py` 模板断言加 `os.path.relpath`/「alternates 相对路径化」/dirname 兼容标记；SC-F99N-03 断言从绝对路径改为「每行无绝对前缀 + relpath 还原目标存在 + 内容等于预期相对行」；新增 SC-F99N-06（检出后相对化断言，复用夹具）、SC-F99N-07（mirror+工作区整体 `os.rename` 搬迁后相对 alternates 仍解析到镜像真身）。
5. GUIDE §6.1 增补「alternates 相对路径化」条目（v1.18 变更记录）。

## 3. 验证

- `bash -n` 语法 OK；`tools/consume` 与 `tools/pool-tools` 副本 cmp 一致。
- 全量 BDD 仓库根 `PYTHONPATH=tests python3 -m unittest discover -s tests -p test_bdd_features.py` exit 0（302 存量 + 新增 2 场景，无回归）。
- 213 真机对照：安装器检出 embedded 组后 `cat alternates` 确认相对行；mirror+工作区一起 `mv` 到新路径后 `git rev-parse HEAD` 仍可达（结果见交付报告）。

## 4. 约束与遗留

- 只对新检出生效，存量绝对路径工作区不迁移（实验阶段无历史负担，grill 定案）。
- ghcr tag 清理挂起未定案，本任务未动。
- 检出统计对「解析后目录存在」判定，理论上绝对行指向已移动失效路径会误判网络回退——该语义符合预期（确实不再命中）。

## 变更记录

| 版本 | 日期 | 变更 |
|---|---|---|
| v1.0 | 2026-12-16 | 首版：F-101 alternates 相对路径化实施与验证记录 |
