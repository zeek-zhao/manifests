# RPT-20261213-001 F-99 真机验收报告（213 实测）

| 文档属性 | 内容 |
|---|---|
| 编号 | RPT-20261213-001 |
| 日期 | 2026-12-13 |
| 编制 | AI Agent (zeek.zhao) |
| 环境 | 213 真机（10.22.67.213），临时目录 /home/jenkins/zeek_work/tmp-accept/（验收后清理） |
| 关联 | TSK-20261212-003；F-99b~g 各 LOG |
| 状态 | 已完成 |

## 1. 用例与结论

| 用例 | 内容 | 结果 |
|---|---|---|
| A1 | configure-only 镜像源菜单 1~6；回车=直连写 env | ✓ 通过（env GHCR_BASE="https://ghcr.io"，bootstrap+checksums 25 文件） |
| A2 | 选 2 记忆 nju；二次运行默认项=上次选择（标「上次选择，回车=此项」） | ✓ 通过 |
| B1 | 南大源 kit_bootstrap+kit_pull 解包 | ✓ 通过（24 文件） |
| B2 | ghcr.io 直连回归 | ✓ 通过 |
| C1 | checkout.sh 一次执行自动切分支（dest-branch→origin/HEAD→master/main） | ✓ 通过（ws/ws3 抽查 ESP8266-Demos、qemu、cmake-examples、pico-micropython 均在分支，OK=12 FAIL=0） |
| C2 | git pull 正常 | ✓ 通过（Already up to date，track 远端默认分支） |
| C3 | checkout-branch.sh 两位置可找到 | ✓ 通过（mirror 根 landing/checkout-branch.sh + kit pool-tools/checkout-branch.sh；checkout.sh 内三级查找序） |
| D1 | github-proxy-config set 5 条 insteadOf→status 掩码→unset 残留 0 | ✓ 通过 |
| E | mirror-sync 默认模式 + 幂等 | ✓ 通过（repos OK=12 FAIL=0 ×2 次；--groups embedded,other images OK=2 FAIL=0；抽 2 仓 git fetch --prune 幂等 rc=0） |
| F | 分组选择：菜单选 1、5 与加密组 private | ✓ 通过（env POOL_GROUPS="embedded,other,private"；加密缺钥交互提示 rc=6 防护「请加 --key/--key-dir，JWE≠PAT」；再选 tools 组还原成功，pool-groups.txt 累积并集 embedded,other,tools 只增不减） |

## 2. 验收中发现并修复的缺陷（本轮改动）

1. checkout.sh 生成模板：`_CB_SELF` 用相对 `BASH_SOURCE` 在 `cd "$DEST"` 后解析失败（`cd: landing: unbound`），且 `bash "$_CB" "$DEST"` 把相对 DEST 传给 checkout-branch（cwd 已变）→ 自动切分支从未执行。修复：脚本顶部锚定 `_CHK_SRC`/`_DEST_ABS` 绝对路径。
2. checkout-branch.sh 未随 checkout.sh 落到 mirror 根 → 安装器生成 checkout.sh 后 cp 到 `$MIRROR_ROOT_ABS/checkout-branch.sh`（C3 双位置）。
3. mirror-sync.sh env 解析不剥行尾注释：GHCR_BASE/POOL_TAG 带上注释尾巴（同 F-99b installer 同类问题）→ 统一 `sed 's/[[:space:]]*#.*//'`。
4. mirror-sync.sh `GROUPS` 变量与 bash 内置特殊数组 `GROUPS`（用户组 ID）撞名，`--groups` 过滤永远失效（全被 continue 跳过，images OK=0）→ 更名 `SEL_GROUPS`。
5. 安装器菜单 prev 读取改 `${MIRROR_ROOT_ABS:-${LANDING_ROOT:-}}` 兜底（BDD 抽 menu.inc 单跑时不 unbound，真机两阶段均可读 env）。

## 3. 回归与门禁

- 全量 BDD：`PYTHONPATH=tests python3 -m unittest test_bdd_features`（仓库根）→ **Ran 277 tests, OK**（含 F99F 菜单制 3 例、M32/M33 安装器、B16/B17）。
- 真机端到端：restore（embedded+other 11 仓 / +tools 5 仓）→ checkout.sh 检出 ws/ws2/ws3 → checkout-branch OK=12 FAIL=0 → git pull ✓ → mirror-sync repos/images ✓。
- 遗留说明：private（加密）组还原需 JWE 私钥，真机未配置 key，按设计以 rc=6 提示阻断（防护路径已验证提示文案）；images 校验用 docker pull 记录（机器无 skopeo）。

## 4. 产物与提交

- 改动文件：tools/consume/pool-installer.sh、tools/consume/mirror-sync.sh（tools/pool-tools/ 打包副本同步，gitignore 不入库）。
- 提交：见 git log（F-99b 验收修复）；main 与 refactor/v2-slim 同步，CI checks+consumer-kit 双绿后本报告归档。
- 临时目录 tmp-accept/ 验收完成后删除。
