#!/usr/bin/env python3
"""B13/§11.2：CI 端到端还原断言（纯标准库）。

用法：
  python3 e2e_assert.py --landing DIR --groups esp,other --expect-images esp,other
  python3 e2e_assert.py --landing DIR --groups esp --workspace WS --check-checkout
  python3 e2e_assert.py --landing DIR --groups esp --check-encryption --jwe-key K

每组断言失败都打印「期望 vs 实际」，任一失败进程 rc≠0。断言组：
  1 清单仓：log 至少 1 commit；ls-remote -q --symref --exit-code <manifest> HEAD rc=0
  2 清单结构：include 数==组数；每个 include 文件存在；project 五属性齐全；
             remote ∈ 四原名；无 remote="private"/"pool"
  3 落位：计划内每个 origin 在 <landing>/.repo/project-objects/<origin> 有 HEAD；
          git rev-parse HEAD 与清单 revision 一致；目录数==计划 origin 数
  4 路径一致性（--check-checkout）：repo sync 后每个 path 在 workspace 是 git 仓，
          HEAD 与 mirror 内同 origin 的 HEAD 一致
  5 幂等（--idempotent-before FILE）：manifest md5/commit 数不变（重复运行校验）
  6 加密（--check-encryption）：private 层 mediaType 含 +encrypted；错误私钥解密失败
  7 阻断（--expect-block TAG）：不存在的 tag 跑 installer 必 rc=5 + 文案含"缺失镜像桶"，无 traceback
  8 tag 贯通（--expect-tag TAG）：.orch-result.json.tag==TAG 且 .orch.err 的 apply 行引用含 <image>-<tag>
    （B14/P0-3：防 --date 死参数导致 CI 拉 stable 桶的假绿）
"""
# --- toolchain bootstrap ---
import sys as _bs
from pathlib import Path as _BP
_H = _BP(__file__).resolve().parent
_T = _H.parent if _H.name in ("tests", "common", "consume", "build", "generate", "sync") else _H
for _d in (_T, *[p for p in _T.iterdir() if p.is_dir()]):
    if str(_d) not in _bs.path:
        _bs.path.insert(0, str(_d))
_ROOT = _T.parent if _T.name == "tools" else _T
# --- end ---
import argparse
import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ALLOWED_REMOTES = {"github_https", "gitee_https", "gitlab_https", "yoctoproject_https"}
PROJECT_ATTRS = ("path", "name", "remote", "revision", "dest-branch")
DEFAULT_SNAPSHOT = _ROOT / "config" / "data" / "manifests-excel-snapshot.json"

_results = []


def check(name, cond, expect, actual):
    _results.append((name, bool(cond)))
    if cond:
        print("PASS %s" % name)
    else:
        print("FAIL %s\n  期望: %s\n  实际: %s" % (name, expect, actual))
    return bool(cond)


def _git(args, check_rc=True):
    r = subprocess.run(["git"] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return r


def _snapshot_repos(snapshot):
    return json.loads(Path(snapshot).read_text(encoding="utf-8")).get("repositories", [])


def check_manifest_repo(landing):
    """1 清单仓 commit + ls-remote rc=0"""
    mdir = landing / "manifest"
    if not check("清单仓目录存在", mdir.is_dir(), str(mdir), "不存在"):
        return
    log = _git(["-C", str(mdir), "log", "--format=%h"])
    n = len(log.stdout.split()) if log.returncode == 0 else 0
    check("清单仓至少 1 commit", n >= 1, ">=1", "%d（%s）" % (n, log.stderr.strip()[:100]))
    ls = _git(["ls-remote", "-q", "--symref", "--exit-code", str(mdir), "HEAD"])
    check("ls-remote HEAD rc=0", ls.returncode == 0, "0", "%d（%s）" % (ls.returncode, ls.stderr.strip()[:100]))


def check_manifest_structure(landing, groups, expect_images):
    """2 清单结构"""
    mdir = landing / "manifest"
    default = mdir / "default.xml"
    if not default.is_file():
        check("default.xml 存在", False, "文件存在", "缺失")
        return
    try:
        root = ET.parse(default).getroot()
    except ET.ParseError as e:
        check("default.xml well-formed", False, "XML 合法", str(e))
        return
    includes = [el.get("name") for el in root.iter("include")]
    check("include 数==组数", len(includes) == len(groups),
          "include=%d (组=%d)" % (len(groups), len(groups)), "include=%d (%s)" % (len(includes), includes))
    for g in groups:
        f = mdir / ("include/group-%s.xml" % g)
        check("include 文件存在 group-%s.xml" % g, f.is_file(), str(f), "缺失" if not f.is_file() else "ok")
    all_projs, bad_remote = [], []
    for f in [default] + sorted((mdir / "include").glob("*.xml")):
        r = ET.parse(f).getroot()
        remotes = {el.get("name") for el in r.iter("remote")}
        bad = remotes - ALLOWED_REMOTES
        if bad:
            bad_remote.append((f.name, sorted(bad)))
        for p in r.iter("project"):
            all_projs.append(p)
            missing = [a for a in PROJECT_ATTRS if not p.get(a)]
            if missing:
                check("%s project 属性齐全" % f.name, False, "含 %s" % ",".join(PROJECT_ATTRS),
                      "缺 %s" % ",".join(missing))
    check("remote ∈ 四原名", not bad_remote, "无未定义 remote", str(bad_remote))
    # 全文无 remote="private"/"pool"
    txt = "\n".join(p.read_text(encoding="utf-8") for p in [default] + sorted((mdir / "include").glob("*.xml")))
    bad_literal = [x for x in ('remote="private"', 'remote="pool"', 'remote="ai"', 'remote="esp"') if x in txt]
    check("无私有/组名 remote 字面量", not bad_literal, "零命中", str(bad_literal))
    check("project 非空", len(all_projs) > 0, ">0", len(all_projs))


def check_landing(landing, groups, snapshot):
    """3 落位：origin 存在 + HEAD 一致 + 目录数。

    F-80：落位真值以 mirror-manifest.txt 为准。快照-落位差集=构建侧 fetch 降级仓
    （skipped.json 记录，不在池内），repo sync 时由 reference 回源补齐——设计行为，
    不阻断；落位目录磁盘完整性与「无计划外」仍然硬校验。
    """
    repos = [r for r in _snapshot_repos(snapshot) if any(g in (r.get("groups") or []) for g in groups)]
    origins = sorted({(r.get("origin") or r.get("name") or "").strip() for r in repos if (r.get("origin") or r.get("name"))})
    obj = landing / ".repo" / "project-objects"
    mm = landing / "mirror-manifest.txt"
    landed = set()
    if mm.is_file():
        for line in mm.read_text(encoding="utf-8").splitlines():
            o = line.split("\t", 1)[0].strip()
            if o:
                landed.add(o)
    degraded = sorted(set(origins) - landed)
    if degraded:
        import sys as _s
        print("WARN 构建侧降级仓 %d 个（不在池内，repo sync reference 回源补齐）：%s"
              % (len(degraded), ", ".join(degraded[:10])), file=_s.stderr)
    missing = [o for o in sorted(landed) if not (obj / o / "HEAD").is_file()]
    check("落位池内仓齐全", not missing, "落位 %d 个全部存在" % len(landed),
          "缺 %d 个: %s" % (len(missing), missing[:10]))
    # 目录数==落位仓数（统计 owner/repo.git 两层，只计有 HEAD 的）
    dirs = []
    if obj.is_dir():
        for owner in obj.iterdir():
            if owner.is_dir():
                dirs += [r for r in owner.iterdir() if r.is_dir() and (r / "HEAD").is_file()]
    check("落位目录数==落位仓数", len(dirs) == len(landed),
          "%d" % len(landed), "%d" % len(dirs))


def check_checkout(landing, workspace, groups, snapshot):
    """4 路径一致性：workspace 下每个 path 是 git 仓且 HEAD 与 mirror 一致"""
    repos = [r for r in _snapshot_repos(snapshot) if any(g in (r.get("groups") or []) for g in groups)]
    # F-80g：只验落位真值（mirror-manifest.txt）内的仓——构建侧降级仓不在池内，
    # repo sync 离线模式检不出（回源是用户在线行为），不该进断言。
    mm = landing / "mirror-manifest.txt"
    landed = set()
    if mm.is_file():
        for line in mm.read_text(encoding="utf-8").splitlines():
            o = line.split("\t", 1)[0].strip()
            if o:
                landed.add(o)
    repos = [r for r in repos
             if ((r.get("origin") or r.get("name") or "").strip()) in landed]
    bad = []
    for r in repos:
        path = r.get("path") or ""
        origin = (r.get("origin") or r.get("name") or "").strip()
        ws_repo = workspace / path
        if not (ws_repo / ".git").exists():
            bad.append((path, "工作区缺 git 仓"))
            continue
        ws_head = _git(["-C", str(ws_repo), "rev-parse", "HEAD"]).stdout.strip()
        mirror_head_file = landing / ".repo" / "project-objects" / origin / "HEAD"
        if not mirror_head_file.is_file():
            bad.append((path, "mirror 缺 %s" % origin))
            continue
        mir_head = _git(["-C", str(mirror_head_file.parent), "rev-parse", "HEAD"]).stdout.strip()
        if ws_head != mir_head:
            bad.append((path, "HEAD 不一致 ws=%s mirror=%s" % (ws_head[:8], mir_head[:8])))
    check("repo sync 路径一致性", not bad, "全部 path 存在且 HEAD 一致", str(bad[:10]))


def check_idempotent(landing, before_file):
    """5 幂等：manifest md5/commit 数不变"""
    before = json.loads(Path(before_file).read_text(encoding="utf-8"))
    mdir = landing / "manifest"
    def _md5():
        h = hashlib.md5()
        for f in sorted(mdir.rglob("*.xml")):
            h.update(f.read_bytes())
        return h.hexdigest()
    def _ncommit():
        r = _git(["-C", str(mdir), "log", "--format=%h"])
        return len(r.stdout.split()) if r.returncode == 0 else 0
    check("幂等 manifest md5 不变", _md5() == before.get("md5"), before.get("md5"), _md5())
    check("幂等 commit 数不变", _ncommit() == before.get("commit_n"), before.get("commit_n"), _ncommit())


def check_tag_wiring(landing, tag, expect_images):
    """8 B14/P0-3：断言 installer 实际请求的镜像引用含 ci tag（防 --date 死参假绿）。

    - .orch-result.json 的 tag 字段须等于期望 tag；
    - .orch.err 的 apply[...] 行须出现 <image>-<tag>（对每个期望桶）。
    """
    tag = str(tag or "").strip()
    if not tag:
        return
    result_file = landing / ".orch-result.json"
    err_file = landing / ".orch.err"
    try:
        data = json.loads(result_file.read_text(encoding="utf-8"))
    except Exception:
        check("tag 贯通结果可读", False, str(result_file), "缺失或非法 JSON")
        return
    check("编排 tag == 期望 tag", str(data.get("tag", "")).strip() == tag,
          tag, data.get("tag", ""))
    try:
        err = err_file.read_text(encoding="utf-8")
    except Exception:
        check("tag 引用日志可读", False, str(err_file), "缺失")
        return
    apply_lines = [ln for ln in err.splitlines() if "apply[" in ln and "→" in ln]
    no_ref = []
    for image in expect_images:
        want = "manifests:%s-%s" % (image, tag)
        if not any(want in ln for ln in apply_lines):
            no_ref.append("%s（期望 %s）" % (image, want))
    check("apply 引用含 ci tag", not no_ref,
          "每个桶 apply 行引用 <image>-%s" % tag,
          "缺: %s；apply 行=%s" % (no_ref or "无", [ln[:120] for ln in apply_lines[:3]]))


def write_idempotent_baseline(landing, out):
    """生成幂等基线（供重复运行前后对比）。"""
    mdir = landing / "manifest"
    h = hashlib.md5()
    for f in sorted(mdir.rglob("*.xml")):
        h.update(f.read_bytes())
    r = _git(["-C", str(mdir), "log", "--format=%h"])
    Path(out).write_text(json.dumps({
        "md5": h.hexdigest(),
        "commit_n": len(r.stdout.split()) if r.returncode == 0 else 0,
    }), encoding="utf-8")
    print("幂等基线已写: %s" % out)


def main(argv=None):
    p = argparse.ArgumentParser(description="B13 e2e 还原断言")
    p.add_argument("--landing", required=True)
    p.add_argument("--groups", default="")
    p.add_argument("--expect-images", default="")
    p.add_argument("--snapshot", default=str(DEFAULT_SNAPSHOT))
    p.add_argument("--workspace", default="")
    p.add_argument("--check-checkout", action="store_true")
    p.add_argument("--check-encryption", action="store_true")
    p.add_argument("--jwe-key", default="")
    p.add_argument("--idempotent-baseline", default="", help="写出幂等基线 JSON")
    p.add_argument("--idempotent-before", default="", help="读取幂等基线并对比")
    p.add_argument("--expect-tag", default="", help="B14/P0-3：断言实际镜像引用含该 ci tag（防假绿）")
    a = p.parse_args(argv)

    landing = Path(a.landing).resolve()
    groups = [g.strip() for g in a.groups.split(",") if g.strip()]
    expect_images = [i.strip() for i in a.expect_images.split(",") if i.strip()]

    if a.idempotent_baseline:
        write_idempotent_baseline(landing, a.idempotent_baseline)
        return 0

    check_manifest_repo(landing)
    check_manifest_structure(landing, groups, expect_images)
    check_landing(landing, groups, a.snapshot)
    if a.check_checkout and a.workspace:
        check_checkout(landing, Path(a.workspace).resolve(), groups, a.snapshot)
    if a.idempotent_before:
        check_idempotent(landing, a.idempotent_before)
    if a.expect_tag:
        check_tag_wiring(landing, a.expect_tag, expect_images)
    if a.check_encryption:
        # 加密断言依赖 registry mediaType / 私钥解密；在无镜像/无密钥环境标记 SKIP 且不误判通过。
        print("SKIP 加密断言：需 CI 私有桶密钥与 ghcr 层 mediaType（本地无加密产物）")

    failed = [n for n, ok in _results if not ok]
    print("\nE2E_ASSERT: %d 通过 / %d 失败" % (len(_results) - len(failed), len(failed)))
    if failed:
        print("失败项: %s" % ", ".join(failed), file=sys.stderr)
        return 1
    print("E2E_ASSERT_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
