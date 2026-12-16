# LOG-20261216-001 — demo alternates 相对路径化（F-100 T9）

| 文档属性 | 内容 |
|---|---|
| 编号 | LOG-20261216-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-16 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待审 |
| 状态 | 生效中 |

## 背景与根因

用户宿主实测：demo 检出的 `work/.repo` 内 alternates 写的是容器绝对路径 `/pd/plain-mirror/<name>.git/objects`，整目录拷回宿主后 `git pull` 报 `unable to normalize alternate object path`。grill 定案 A1：改写为**相对路径**（git 官方支持，相对其所在 objects 目录解析）；只对新检出生效，不做旧迁移；ghcr tag 清理挂起；demo 产物保留（GUIDE 提示可手动删）。

## 改动（文件契约内）

- `tools/docker/demo-entry.sh` 步骤 5：repo sync 后新增改写块——遍历 repo list 每仓，对 `.git/objects/info/alternates` 与 `.repo/projects/<p>.git.git/objects/info/alternates` 中绝对路径行用 `python3 os.path.relpath(<目标>, <alternates 所在目录>)` 改写（纯路径运算，不用 realpath 解析符号链接）；逐文件打印改写前/改写后 debug 行；目标不存在的保留原行并 WARN。本地命中统计随后执行（仅判 alternates 存在性，天然兼容相对行）。
- 步骤 6 验证新增两条断言：alternates 不得含 `/pd/` 绝对前缀；相对行 `readlink -f "$(dirname alt)/<行>"` 回解析后目标目录必须存在。
- `tools/docker/Dockerfile.test`：demo-entry 逐字内嵌副本同步。
- `tools/docker/run-tests.sh` demo-entry 阶段 +2 断言：`demo-alt-relpath`（日志含「改写文件 N 个」）与 `demo-alt-no-abs`（宿主侧 grep 产物 alternates 无 `^/pd/`）。
- `features/pool_f100_demo.feature` 新增 SC-F100-T9-01/02（静态检视钉住 demo/run-tests/GUIDE）+ `tests/bdd_steps_pool.py` 4 个 step。
- `docs/00-guide/GUIDE-main.md` v1.18：§7.1 产物说明（相对路径拷回宿主可直接用 + 验证完可手动删）。

## 改写样例（plain 组实测）

改写前 `/pd/work/.repo/projects/v/bind.git.git/objects/info/alternates`：
```
/pd/plain-mirror/bind.git/objects
```
改写后（相对其所在 objects 目录解析，6 级上跳）：
```
../../../../../../plain-mirror/bind.git/objects
```

## 验证

- 213 清空本地 demo/test 镜像全新链：`bash tools/docker/run-tests.sh` 全 PASS（用例数见提交信息），demo-alt-relpath / demo-alt-no-abs 均 PASS。
- 全量 BDD：`PYTHONPATH=tests python3 -m unittest test_bdd_features` exit 0（302+2 新场景）。
