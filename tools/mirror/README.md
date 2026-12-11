# mirror 清单聚合（510 / 525 / 535 全分支）

> 2026-12-11 · 自动化生成 + 完整性测试 · 上游参考：todo/mirror/june_run_20260629.md（六月旧版 95 输入手工脚本）

## 用途

把 `git://10.22.1.102` manifests 仓（origin/master, c7e2b357b）中 sa510m / sa525m / sa535m
三个系列 `branches/` + `qct/` 下的全部一级 manifest：

1. 逐个用 `repo manifest -o` 展开成自包含产物 `output/manifests/<series>_<subdir>_<name>_manifest.xml`；
2. 按 name 去重合并为单一 `output/manifest_all.xml`（565 项目）；
3. 用 verify_manifest.py 六个用例验证完整性（见下）。

产物可直接用于：

- **建 mirror**（主用途）：`repo init -u <本地或远端 manifests 仓> -b master -m manifest_all.xml` + `repo sync --mirror`（mirror 按 name 同步，path 无冲突压力）；
- **workspace 检出**：per-series 展开产物可直接 `repo init -m <展开产物>`；merged 全量检出亦可用（不同仓共路径已自动 `.dupN` 去重，见「已知问题 2」）。

## 文件

| 文件 | 说明 |
|---|---|
| `create_mirror.sh` | 主流水线（WSL 运行）：repo init/forall 展开 → 合并 → 黑名单兜底 |
| `merge_manifests.py` | 按 name 去重合并 + PATH_MAP/自动重写 + 冲突 `.dupN` 自动去重 + summary.json |
| `verify_manifest.py` | TC1–TC6 完整性测试，写 output/test_report.txt，任一 FAIL 退出码 1 |
| `run_pipeline.bat` | Windows 入口：调 WSL 跑 create_mirror.sh |
| `run_tests.bat` | Windows 入口：调 WSL 跑 verify_manifest.py |
| `output/manifests/` | 每输入一份展开产物（119 份） |
| `output/manifest_all.xml` | 合并结果（565 项目 / 1 remote / 1 default） |
| `output/merge_summary.json` | 输入清单、黑名单命中、冲突与 `.dupN` 改写台账 |
| `output/input_files.txt` | 本次输入文件绝对路径清单（119 行） |
| `output/test_report.txt` | 最近一次测试报告 |

## 输入范围（119 份）

| 系列 | branches | qct | 小计 |
|---|---|---|---|
| sa510m | 5 | 6 | 11 |
| sa525m | 28 | 75 | 103 |
| sa535m | 2 | 3 | 5 |

排除：`ut/`、`tags/`、sa535m/branches 下 2 个同名目录、各目录二级以下文件。

## 测试用例（verify_manifest.py）

- TC1 覆盖完整性：每输入 project（黑名单除外）∈ merged
- TC2 并集一致性：merged == 输入并集 − 黑名单；与 summary.json 交叉核对
- TC3 黑名单排除：`external/qct/sa525m_emmc`、`yocto-downloads-3.1` 不在结果
- TC4 path 冲突：不同仓共路径必须已 `.dupN` 改写且唯一落盘；merged 内 name 唯一
- TC5 remote 完整：输入 remote 并集 ⊆ merged
- TC6 输入零丢失：119 输入 ↔ 119 展开产物一一对应

## 已知问题（上游 manifests 数据本身）

1. **symlink 敏感**：vienna/ 与 mr31-nspdev 的部分 manifest 是仓内 symlink
   （如 `sa525mr30_4.0_afp_rn93xx.r0.vienna/platform.xml -> ../sa525mr30_4.0_afp_rn93xx.r0.alps/platform.xml`）。
   必须在 **WSL（真 symlink）** 里检出 manifests 后再跑本流水线；Windows git（core.symlinks=false）
   会把 symlink 物化成文本文件，repo manifest 解析即失败（六月工具链无此问题）。
2. **跨系列同 path 不同仓**（合并器已 `.dupN` 自动去重，见 merge_summary.json:path_rewrites）：
   - `meta-layers/meta-qti/meta-qti-audio`：`external/clo/le/meta-qti-audio`(510) vs
     `external/clo/le/platform/vendor/qcom-opensource/meta-audioreach`(535)
   - `poky/meta-selinux`：`external/clo/le/meta-selinux`(510/525) vs
     `external/clo/ype/external/yoctoproject.org/meta-selinux`(535)
   - `sa535m/.../build/kernel`：535 上游有一条坏条目 `name="external/clo/private/"`（尾斜杠缺库名）
3. **`nspdev/carrier` 无 fetch**：sa525m mr31 nspdev 系列 remote=nspdev 指向 `git://10.22.1.102/`（无路径），
   repo init 阶段报 `cannot fetch nspdev/carrier`，不影响展开产物正确性（该 remote 未被任何 project 引用）。

## 环境要求

- WSL（Ubuntu-24.04-Zeek）：repo launcher、python3、git；Windows 侧仅 git-bash 做 py_compile 自检
- manifests 检出：`todo/mirror/.repo/manifests`（分支 default→master，revision=c7e2b357b）