> **已归档 · 已被取代**：本文历史留档，内容已并入 M1 常规 repo 下载与同步手册（GUIDE-20261204-004）。请优先阅读新版手册；本文件仅在追溯历史时使用。

| 文档属性 | 内容 |
|---|---|
| 编号 | GUIDE-20261128-002 |
| 版本 | v1.0 |
| 日期 | 2026-11-28 |
| 编制 | AI Agent (zeek.zhao) |
| 状态 | 生效中 |

# 最小示例清单

本工程提供两份面向 `repo init` 的最小示例清单，目标是降低首次使用成本，方便单仓快速拉取和对外说明。

## 文件位置

- `manifests/examples/quickstart-https.xml`
- `manifests/examples/quickstart-zeek-zhao.xml`

这两份文件都只包含一个 `<project>`，并且仍然复用统一的 `manifests/_remotes.xml` 和 `manifests/_base.xml`。

## 示例一：公共仓库 HTTPS 拉取

适用场景：首次体验、无需 SSH 密钥、对外演示。

```bash
tmpdir=$(mktemp -d)
cd "$tmpdir"
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/examples/quickstart-https.xml
repo sync -c -j30 c++/bazel_examples
```

当前示例仓库：`bazelbuild/examples.git`

## 示例二：zeek-zhao HTTPS 拉取

适用场景：验证全站 HTTPS remote（owner 维度示例 remote 用 github_https）、内部协作说明。

```bash
tmpdir=$(mktemp -d)
cd "$tmpdir"
repo init -u https://github.com/zeek-zhao/manifests.git -b main -m manifests/examples/quickstart-zeek-zhao.xml
repo sync -c -j30 sample/docker-sample
```

当前示例仓库：`zeek-zhao/docker-sample.git`

## 维护约定

- 示例清单由 `tools/generate_manifests.py` 生成，不手工修改。
- 示例仓库由 `catalogs/manifests.xlsx` 的 config 表（`quickstart_https_repo` / `quickstart_self_repo`）配置。
- 示例仓库应尽量满足“单仓可直接拉取、依赖少、说明成本低”。
- 如果示例仓库变更，应同步更新本文件中的命令和仓库说明。
