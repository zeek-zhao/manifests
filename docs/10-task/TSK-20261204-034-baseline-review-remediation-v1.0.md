# TSK-20261204-034 基线复核整改（N1~N9）

| 项 | 值 |
|---|---|
| 版本 | v1.1（2026-12-04 执行完成） |
| 基线 | main @ 975fbd5（开发分支 image-pool-ghcr，合流方向 ghcr→main） |
| 输入 | 《manifests-main最新基线复核报告》（main @ 975fbd5）+ 本轮实码复核 |
| 状态 | 已完成（执行记录见 §5 与 LOG A20.11） |

## 1. 背景

复核报告以 main @ 975fbd5 为基线复跑全套检查（全绿留证），确认 M36~M38 整改项闭环，另提出 N1~N9 九项新发现/残留。本任务书逐项实码核对后落排期。

### 1.1 核对结论（报告 vs 实码）

| 报告项 | 核对结论 |
|---|---|
| §一 分支关系 | ghcr 实际 @ fca6d29c（报告写 3e9b954 已过时）；ghcr 独有 0 提交、merge-base=ghcr HEAD →「main 已完全包含 ghcr」结论成立 |
| N1 | 成立。e2e-smoke.yml:51 断言 `/tmp/mirror/product-sample.git`、:53 断言 `name="product-sample.git"`，而 pool_mirror.py:210 `dest = sub / _proj_rel(entry)` 为 origin 口径。补充核实：:52（pool-manifest.xml 落 root 根）与 :55（`shutil.move` 语义，pool_mirror.py:228）无需改 |
| N2 | 成立。STAGES（pool_build.py:486）不含 lfs，stage_lfs dormant；白名单 5 行全注释（无有效登记，parse 为空集→消费侧跳过）；已知实例 t-thanh/autoware2020-course 上游 LFS 404 不可登记。**二选一待决策** |
| N3 | 观察项。两处 noqa 有意保留，不处理 |
| N4 | 成立。group-pool.yml:75-76（cleanup_history）与 :179（cleanup_after_build）内联 python |
| N5 | 成立。owner 硬编码 6 脚本共 35 处（generate_manifests 3 / pool_build 8 / pool_kit 8 / pool_manifest 1 / pool_mirror 3 / pool_restore 12） |
| N6 | 成立。pool_mirror.py:137-138 --flat help「<root>/<仓>.git」与实际「<root>/<owner>/<仓>.git」不符（缺省布局描述同样需修正） |
| N7 | 观察项。revision 锁分支 + locked.xml 运行时分发，设计如此，留档确认 |
| N8 | 成立。GH_PAT（ghcr 推拉清理）与 GH_TOKEN/GITHUB_TOKEN（REST API）双变量名，GUIDE 无说明段 |
| N9 | 成立。ci.yml 无任何 unittest 步骤；tools/tests 5 例无 workflow 执行 |

## 2. 里程碑与任务

### MS-1（P1）N1+N6：e2e 断言对齐 origin 口径

- T-034-01 e2e-smoke.yml:51 → `test -d /tmp/mirror/zeek-zhao/product-sample.git`；:53 → `grep -q 'name="zeek-zhao/product-sample.git"'`。
- T-034-02 pool_mirror.py --flat help 与 usage 注释改为 origin 口径（flat=`<root>/<owner>/<仓>.git`；缺省=`<root>/<组>/<owner>/<仓>.git`）。
- BAT：本地 fixture（restore 产物 → --from-restore --flat）落盘路径与 XML name 同源；`test -d`/`grep` 断言逐条通过；不改动 restore/_proj_rel 口径。

### MS-2（P2）N9+N4+N5：门禁与治理

- T-034-03 N9：ci.yml 增 unittest 步骤——`python3 -m unittest discover -s tests` 与 `python3 -m unittest discover -s tools/tests`（注意 tests 步骤需 `PYTHONPATH=tools`）。
- T-034-04 N4：新建 tools/pool_cleanup.py CLI（子命令 `history --keep N [--dry-run]` / `after-build --group G`，内部复用 pool_build.cleanup_history/cleanup_after_build）；group-pool.yml 两处改为调命令。
- T-034-05 N5：pool_config.py 增 `OWNER = os.environ.get("POOL_OWNER", "zeek-zhao")`；6 脚本 35 处逐处甄别——代码引用（URL 拼接、目录前缀、镜像名）替换为 config.OWNER，注释/文档字符串保留；替换后 ruff + BDD 全量回归。

### MS-3 N2 决策落地 + N8+N7 文档留档

- T-034-06 N2（按用户决策）：**方案 A 降级（推荐）**——GUIDE 标注「LFS 内容不含，仅指针随池；stage_lfs 为预留能力（白名单登记后需接入 STAGES 调度，见 DSN §6）」，stage_lfs docstring 同步标注；**方案 B 接入**——STAGES 加 lfs（白名单非空时执行）+ BDD 往返用例（当前无可用 LFS 实例，端到端验证受限）。
- T-034-07 N8：GUIDE 增凭证说明段（GH_PAT vs GH_TOKEN/GITHUB_TOKEN 用途边界）。
- T-034-08 N7：REF/DSN 确认 locked.xml 运行时分发策略已有记载，缺则补句；N3 以本表记录，不动作。

### MS-4 收口

- T-034-09 离线全套复跑：py_compile、BDD 100+新增场景、tools/tests 5、`--excel --check`、validate_manifests_xlsx、catalog_to_markdown --check、check_snapshot_sync、check_md_links、ruff。
- T-034-10 文档：本任务书 v1.1 执行记录 + LOG-20261128-017 增 A20.11；提交推送 image-pool-ghcr → CI 三工作流绿 → 合流 main（身份合规合并提交）→ 汇报。

## 3. 风险与对策

| 风险 | 对策 |
|---|---|
| N5 替换误伤注释/文档串 | 先 grep -n 全列 35 处逐处分类，替换仅限代码引用；ruff+BDD 回归兜底 |
| N4 新 CLI 与 workflow 参数错位 | 本地实跑两条子命令（dry-run）后再改 workflow；BDD 断言脚本可执行 |
| N9 discover 双目录环境差异 | CI 步骤显式 PYTHONPATH=tools；本地先复现同命令 |
| e2e 断言改动与 nightly 实际数据不符 | 以 fixture 实证输出为准（报告已给出同源实证，落盘前再跑一遍） |
| LFS 方案 B 无实例可验证 | 推荐方案 A；若选 B 需接受白名单为空时仅单测覆盖 |

## 4. DoD

- [ ] N1：e2e mirror 复用步断言与 origin 口径一致，fixture 重跑全过。
- [ ] N9：tools/tests 5 例进入 ci.yml 主门禁；tests 100+ 例保持绿。
- [ ] N4：group-pool.yml 无内联 python，pool_cleanup.py 可独立执行。
- [ ] N5：owner 常量单一来源（POOL_OWNER 可覆写），35 处甄别替换完成。
- [ ] N6：--flat 文档与行为一致；N2 状态在代码与文档一致；N8 凭证说明落档；N7 留档确认。
- [ ] 第二节离线全套在干净环境复跑全绿。

> 复核报告注：部分内容由豆包 AI 生成；本任务书经实码复核修正后由 Claude 代理落盘。

## 5. 执行记录（v1.1，2026-12-04）

| 任务 | 结果 |
|---|---|
| T-034-01/02（MS-1） | 完成：e2e-smoke.yml:51/53 origin 口径；--flat help+usage 产物行 origin 口径。BAT fixture 四断言全过（DIR_OK/XML_NAME_OK/XML_ROOT_OK/MOVE_OK） |
| T-034-03（N9） | 完成：ci.yml 增 unittest 两步（tests 步 PYTHONPATH=tools） |
| T-034-04（N4） | 完成：tools/pool_cleanup.py（history 缺省 dry-run + --execute；after-build）；group-pool.yml 两处内联清零；SC-M35-12 防回归 |
| T-034-05（N5） | 完成：pool_config.OWNER/IMAGE_REPO（POOL_OWNER env 覆写）；17 处代码引用替换、18 处注释/usage/示例保留（逐处甄别） |
| T-034-06（N2 方案 A） | 完成（用户确认降级）：stage_lfs docstring 预留标注；GUIDE-017 LFS 行「仅指针随池」并纠正 --lfs 幻影参数表述 |
| T-034-07/08（N8/N7） | 完成：operations GUIDE 凭证变量说明节；locked.xml 双层锁留档 |
| 回归 | BDD 101/101、tools/tests 5、ruff 0、一致性门禁/快照/md 内链/py_compile 全绿；pre-commit 11 hooks 待 CI 复核 |
| 教训 | F-59（docstring 追加双闭合引号错位）、F-60（GUIDE 版本四处同步）——见 LOG A20.11 |

变更记录：v1.0 初版（2026-12-04）；v1.1 执行完成（2026-12-04）。
