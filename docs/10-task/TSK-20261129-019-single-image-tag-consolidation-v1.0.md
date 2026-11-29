# TSK-20261129-019 单一 manifests 镜像与「类型+日期」双 tag 体系

| 属性 | 内容 |
|---|---|
| 编号 | TSK-20261129-019 |
| 版本 | v1.0 |
| 日期 | 2026-11-29 |
| 编制 | AI Agent (zeek.zhao) |
| 审核 | 待用户授权（授权点见 §6） |
| 状态 | 方案已汇报，待授权后实施 |
| 分支 | image-pool-ghcr |

## 1. 需求

1. 所有镜像合并为单一镜像 `ghcr.io/zeek-zhao/manifests`，Packages 界面只管理这一个镜像；
2. tag = 类型名称 + 日期 区分类型与版本；每种类型固定一个默认 tag，推送新日期 tag 时同步更新固定 tag 指向（同一 digest 多引用）。

## 2. tag 命名规则与预期终态

| tag | 含义 | 更新方式 |
|---|---|---|
| `<类型>-<YYYYMMDD>`（如 `app-20261129`） | 当日成功构建的不可变版本 | 每次构建新增 |
| `<类型>`（如 `app`） | 固定 tag，始终指向最新成功构建 | 随日期 tag 同步重指 |

类型清单与终态（首次落地日示例）：

```
ghcr.io/zeek-zhao/manifests
  app / app-20261129          # 组池镜像（加密层）
  app-meta / app-meta-20261129# 消费侧解密 payloads
  qt / qt-20261129 / qt-meta / qt-meta-20261129
  robot / robot-20261129 / robot-meta / robot-meta-20261129
  smoke / smoke-20261129 / smoke-meta / smoke-meta-20261129
  kit / kit-20261129          # 消费套件（restore+ctd-decoder）
```

保留策略：每类型固定 tag + 最近 3 个日期 tag，更早日期 tag 定期清理（本轮不批量删日期 tag）。

## 3. 实施改动（BDD 流程：feature 红灯 → 实现 → 绿灯 → CI 门禁）

1. `tools/pool_build.py`：镜像引用 `manifests-pool-<组>:run-<N>` → `manifests:app-<date>`；
   新增 `--date`（默认当天 UTC）；push 后 `ctr images tag` 复制为固定 tag 再 push（同 digest 秒级）；
   meta tag 同步 `<组>-meta-<date>`/`<组>-meta`；
2. `tools/pool_restore.py` / `tools/pool_mirror.py`：无必改（--image/--meta 已参数化），默认值与文档约定更新；
3. `.github/workflows/group-pool.yml`：tag 生成改 `date +%Y%m%d`，步骤输出「日期 tag/固定 tag」清单；
4. `.github/workflows/consumer-kit.yml`：kit 推 `kit-<date>` + 固定 `kit` 双 tag；
5. 消费侧拉取约定：`docker pull ghcr.io/zeek-zhao/manifests:app`（固定=最新）；回滚用日期 tag；
6. GUIDE 消费/运维两册镜像名与 tag 表更新（v1.4/v1.3）。

关键命令（组 app 为例）：

```bash
IMG=ghcr.io/zeek-zhao/manifests
D=$(date -u +%Y%m%d)
ctr-enc images tag $IMG:app-$D $IMG:app && ctr-enc images push --platform linux/amd64 $IMG:app
```

## 4. 验证

- BDD：SC-M17-01~04（tag 生成函数/双 tag 推送调用/restore 兼容/workflow tag 逻辑）红→绿；
- CI：group-pool 四组+kit 重建全绿（新 tag 落地）；
- 消费侧：`manifests:smoke` + `manifests:smoke-meta` 还原抽验（public+private 各一）；
- ghcr 复核：manifests 包 tags 含全部固定 tag 与日期 tag，digest 与日期 tag 一致。

## 5. 旧包处置

迁移验证通过后删除 5 个旧包（含全部 run-NN tag）：manifests-pool-app / -qt / -robot / -smoke / -kit。

## 6. 授权点（用户界面操作）

- [ ] A1 同意实施本方案（BDD 全流程：feature→实现→绿灯→CI 门禁→消费侧抽验）；
- [ ] A2 授权删除上述 5 个旧包（验证通过后执行；delete:packages 权限已在 PAT scopes）；
- [ ] A3（可选，非本轮）各类型包 public 化仍需 UI（user 包限制，TSK-018 结论不变）。

授权 A1+A2 后，剩余操作（代码改造/BDD/CI/验证/删除旧包/文档）全部由 Agent 一次执行完毕，无需逐步确认。

## 7. 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| v1.0 | 2026-11-29 | 初版（方案汇报稿） |
