# LOG-20261212-001 checkout 分组同步（-g 累积并集）+ 本地对象优先（F-95）

| 属性 | 内容 |
|---|---|
| 编号 | LOG-20261212-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-12 |
| 编制 | AI Agent (zeek.zhao) |
| 关联任务 | TSK：checkout 报缺仓 + 分组同步改造（用户确认方案后实施） |
| 状态 | 已完成 |

## 1. 背景

用户实测 checkout.sh：`c++/C-C-`（tangtangcoding/C-C-.git）、`c++/CGraph`（ChunelFeng/CGraph.git）本地镜像缺失、file:// 清单无法回退 → repo sync 报错只能走网络。用户裁定：不再以改 manifest 方式解决——保持 default.xml，`repo init -g` 按选中组同步；本地缓存优先、缺仓回退 https（`--reference`）；组清单从配置读取、可累积不覆盖。

## 2. 实现（tools/consume/pool-installer.sh）

1. `pool_groups_merge()`：组累积并集函数——`<landing>/pool-groups.txt` 逐行读旧值 ∪ 本次 `GROUP_CSV`，排序去重回写（只增不减）。每轮安装落位后调用。
2. checkout.sh heredoc 重写：
   - `repo init -u file://<manifest> -b <branch> -g <组列表> --reference=<mirror>/ --no-clone-bundle`
   - 组列表读 pool-groups.txt，缺失回落本次 GROUP_CSV；
   - 不再复制/提交 default-local.xml、不再回落分支切换（旧 F-82/F-85 两段式逻辑移除；default-local.xml 生成逻辑在 installer 侧保留，仅 checkout 不再使用）；
   - `repo sync -j4` 普通 sync：fetch 保持 https://github.com/，`--reference`（git alternates）对象先查本地 mirror——镜像有仓基本零下载，缺仓自动回退网络，无需切换处理。
3. 提示语更新（① 初次检出命令改为 checkout.sh 一键）。

## 3. 测试（SC-F95-01/02/03，features/pool_build.feature + tests/bdd_steps_pool.py）

- SC-F95-01：组累积——已有 1,2 再并 3,2 → 1,2,3，历史不覆盖（抽出 pool_groups_merge 真实函数执行）。
- SC-F95-02：checkout.sh 契约——含 `-g "$GROUP_ARG"`/`--reference="$MIRROR_ROOT/"`/`-b "$BRANCH"`/pool-groups.txt，不含 default-local。
- SC-F95-03：repo 实测端到端——本地双组清单（gA 仓镜像有、gB 仓镜像无且 remote 不可达），`repo init -g gA` + `repo sync` 通过：a 检出、b 不参与且不报错（repo 启动器源用 kit 内 git-repo.bundle 本地 mirror，零外网）。
- 回归：SC-F93-01/02/03、SC-F94-01、SC-R10-1~4、SC-N8-05 全 PASS（旧「落位生成 repo 环境与一键检出脚本」契约由 --local-only 改为 --reference 断言）。

## 4. 遗留

- pool-groups.txt 在 installer 侧仅由本次 `GROUP_CSV` 并入；如后续需要「从独立配置文件预置初始组」，再开任务。
