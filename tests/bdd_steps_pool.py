# -*- coding: utf-8 -*-
"""M16 BDD 步骤实现（pool_build / pool_mirror / pool_scan / CI 门禁自证）。

全部场景为纯逻辑+临时目录夹具，无网络、无 Docker 依赖（CI 门禁可离线跑）。
"""
import argparse
import contextlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
_TOOLS = _HERE.parent / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from bdd_runner import step  # noqa: E402

from pool_build import load_group, pure_name, redline_check, repo_url  # noqa: E402
import pool_mirror  # noqa: E402
from pool_scan import scan  # noqa: E402


# ---------------------------------------------------------------- pool_build

@step("given", r'条目 name 为 "([^"]+)" platform 为 "([^"]+)" 且无 origin')
def given_entry_no_origin(ctx, name, platform):
    ctx["entry"] = {"name": name, "platform": platform}


@step("given", r'条目 name 为 "([^"]+)" platform 为 "([^"]+)"')
def given_entry(ctx, name, platform):
    ctx["entry"] = {"name": name, "platform": platform}


@step("given", r'条目 origin 为 "([^"]+)" name 为 "([^"]+)" platform 为 "([^"]+)"')
def given_entry_origin(ctx, origin, name, platform):
    ctx["entry"] = {"origin": origin, "name": name, "platform": platform}


@step("when", r"解析 pure_name 与 repo_url")
def when_parse(ctx):
    ctx["pure"] = pure_name(ctx["entry"])
    ctx["url"], _raw = repo_url(ctx["entry"])


@step("then", r'纯名为 "([^"]+)"')
def then_pure(ctx, expect):
    assert ctx["pure"] == expect, "pure_name=%s 期望 %s" % (ctx["pure"], expect)


@step("then", r'克隆地址为 "([^"]+)"（origin 优先）')
def then_url_origin(ctx, expect):
    assert ctx["url"] == expect, "repo_url=%s 期望 %s（origin 优先）" % (ctx["url"], expect)


@step("then", r'克隆地址为 "([^"]+)"')
def then_url(ctx, expect):
    assert ctx["url"] == expect, "repo_url=%s 期望 %s" % (ctx["url"], expect)


@step("given", r'快照含仓库 "([^"]+)" 属组 "([^"]+)" 大小 ([\d.]+) 私有')
def given_snap_priv(ctx, name, group, size):
    ctx.setdefault("snap", []).append(
        {"name": name, "groups": group, "size": float(size), "priv": True})


@step("given", r'快照含仓库 "([^"]+)" 属组 "([^"]+)" 大小 ([\d.]+) 公开')
def given_snap_pub(ctx, name, group, size):
    ctx.setdefault("snap", []).append(
        {"name": name, "groups": group, "size": float(size), "priv": False})


@step("when", r'以大小上限 ([\d.]+) 加载组 "([^"]+)"')
def when_load_group(ctx, big_mb, group):
    tmp = Path(tempfile.mkdtemp(prefix="bdd-snap-"))
    repos = [{"name": r["name"], "groups": r["groups"], "platform": "github",
              "仓库大小(MB)": r["size"], "仓库属性": "private" if r["priv"] else "public"}
             for r in ctx["snap"]]
    snap = tmp / "snapshot.json"
    snap.write_text(json.dumps({"repositories": repos}, ensure_ascii=False), encoding="utf-8")
    ctx["pools"], ctx["oversized"] = load_group(str(snap), group, float(big_mb))


@step("then", r"池内条目数为 (\d+)")
def then_pools_count(ctx, n):
    assert len(ctx["pools"]) == int(n), "池内 %d 期望 %s" % (len(ctx["pools"]), n)


@step("then", r'池内 "([^"]+)" 加密标记为 "([^"]+)"')
def then_pool_enc(ctx, name, expect):
    item = [m for m in ctx["pools"] if m["name"] == name]
    assert item, "池内无 %s" % name
    assert str(item[0]["encrypted"]).lower() == expect.lower(), item[0]


@step("then", r"超大条目数为 (\d+)")
def then_over_count(ctx, n):
    assert len(ctx["oversized"]) == int(n), ctx["oversized"]


@step("then", r'超大仓 "([^"]+)" 理由含 "([^"]+)"')
def then_over_reason(ctx, name, frag):
    item = [m for m in ctx["oversized"] if m["name"] == name]
    assert item and frag in item[0].get("reason", ""), item


@step("given", r"红线输入 JSON (.+)$")
def given_redline(ctx, payload):
    data = json.loads(payload)
    ctx["layerinfo"] = "\n".join(" ".join(parts) for parts in data["rows"].values())
    ctx["redline_man"] = {"repos": data["repos"]}


@step("when", r"执行红线自检")
def when_redline(ctx):
    try:
        redline_check(ctx["layerinfo"], ctx["redline_man"])
        ctx["err"] = None
    except RuntimeError as e:
        ctx["err"] = str(e)


@step("then", r"红线通过")
def then_redline_ok(ctx):
    assert ctx["err"] is None, ctx["err"]


@step("then", r'红线拦截且信息含 "([^"]+)"')
def then_redline_bad(ctx, frag):
    assert ctx["err"] and frag in ctx["err"], ctx["err"]


# ---------------------------------------------------------------- pool_mirror

@step("given", r'本地裸仓库夹具 已提交文件 "([^"]+)" 内容 "([^"]+)"')
def given_bare(ctx, fname, content):
    tmp = Path(tempfile.mkdtemp(prefix="bdd-mirror-"))
    work, bare = tmp / "work", tmp / "bare"
    for cmd in (["git", "init", "-q", str(work)],
                ["git", "-C", str(work), "config", "user.email", "t@t"],
                ["git", "-C", str(work), "config", "user.name", "t"]):
        subprocess.run(cmd, check=True, capture_output=True)
    (work / fname).write_text(content, encoding="utf-8")
    subprocess.run(["git", "-C", str(work), "add", "."], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(work), "commit", "-q", "-m", "seed"],
                   check=True, capture_output=True)
    head = subprocess.run(["git", "-C", str(work), "rev-parse", "HEAD"],
                          check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["git", "clone", "--bare", "-q", str(work), str(bare)],
                   check=True, capture_output=True)
    tar = tmp / "bare.tar"
    with tarfile.open(tar, "w") as tf:
        for p in bare.rglob("*"):
            tf.add(p, arcname=str(p.relative_to(bare)))
    ctx["tmp"], ctx["head"], ctx["bare_tar"] = str(tmp), head, str(tar)


@step("when", r'以正确头打包落位到 "([^"]+)"')
def when_materialize_ok(ctx, dest):
    ctx["dest"] = pool_mirror._materialize(
        ctx["bare_tar"], Path(ctx["tmp"]) / dest, ctx["head"])


@step("then", r"落位目录含 HEAD 文件")
def then_has_head(ctx):
    assert (Path(ctx["dest"]) / "HEAD").is_file(), ctx["dest"]


@step("then", r"HEAD 校验通过")
def then_head_ok(ctx):
    got = subprocess.run(["git", "-C", str(ctx["dest"]), "rev-parse", "HEAD"],
                         check=True, capture_output=True, text=True).stdout.strip()
    assert got == ctx["head"], "%s != %s" % (got[:12], ctx["head"][:12])


@step("when", r'以篡改头落位到 "([^"]+)"')
def when_materialize_bad(ctx, dest):
    try:
        pool_mirror._materialize(ctx["bare_tar"], Path(ctx["tmp"]) / dest, "0" * 40)
        ctx["err"] = None
    except RuntimeError as e:
        ctx["err"] = str(e)


@step("then", r'抛出且信息含 "([^"]+)"')
def then_err(ctx, frag):
    assert ctx["err"] and frag in ctx["err"], ctx["err"]


@step("given", r"落位条目列表 (\[.*\]) fetch 前缀 \"([^\"]+)\"")
def given_repos(ctx, payload, fetch):
    ctx["repos"], ctx["fetch"] = json.loads(payload), fetch
    ctx["tmp"] = tempfile.mkdtemp(prefix="bdd-xml-")


@step("when", r"生成 repo XML 到临时文件")
def when_write_xml(ctx):
    xml_out = Path(ctx["tmp"]) / "pool-manifest.xml"
    pool_mirror._write_xml(ctx["repos"], ctx["fetch"], str(xml_out), "app")
    ctx["xml"] = xml_out.read_text(encoding="utf-8")


@step("then", r"XML 含 '(.+)'")
def then_xml(ctx, frag):
    assert frag in ctx["xml"], ctx["xml"]


@step("given", r"池清单缺失 format 字段（模拟旧版 HEAD 快照）")
def given_bad_format(ctx):
    ctx["_orig_gpm"] = pool_mirror._get_pools_man

    def fake(image):
        return "x/y", {"repos": [{"name": "a", "path_name": "a", "head": ""}]}

    pool_mirror._get_pools_man = fake
    ctx["tmp"] = tempfile.mkdtemp(prefix="bdd-fmt-")


@step("when", r'运行落位命令 参数 "(.+)"')
def when_run_mirror(ctx, argv_line):
    argv = argv_line.replace("{tmp}", ctx["tmp"]).split()
    try:
        pool_mirror.main(argv)
        ctx["err"] = None
    except (RuntimeError, SystemExit) as e:
        ctx["err"] = str(e)
    finally:
        pool_mirror._get_pools_man = ctx["_orig_gpm"]


# ---------------------------------------------------------------- pool_scan

@step(r"given", r'ctx 夹具 组 "([^"]+)" 仓 "([^"]+)" 加密 "([^"]+)" 快照私有 "([^"]+)" tar 含敏感文件 "([^"]+)"')
def given_ctx(ctx, group, repo, enc, priv, sensitive):
    tmp = Path(tempfile.mkdtemp(prefix="bdd-scan-"))
    ctx_dir, pools_dir = tmp / "ctx", tmp / "ctx" / "pools" / group
    pools_dir.mkdir(parents=True)
    tar = pools_dir / ("%s.tar" % repo)
    with tarfile.open(tar, "w") as tf:
        info = tarfile.TarInfo("configs/%s" % sensitive)
        import io as _io
        tf.addfile(info, _io.BytesIO(b"x"))
    man = {"group": group, "repos": [{"name": repo, "layer_index": 0,
                                      "path": "pools/%s/%s.tar" % (group, repo),
                                      "encrypted": enc == "true", "sha256": "x"}]}
    (ctx_dir / "pools-manifest.json").write_text(
        json.dumps(man, ensure_ascii=False), encoding="utf-8")
    snap = {"repositories": [{"name": "zeek-zhao/%s.git" % repo,
                              "仓库属性": priv, "platform": "github"}]}
    snap_path = tmp / "snapshot.json"
    snap_path.write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
    ctx.update({"ctx_dir": str(ctx_dir), "snapshot": str(snap_path), "tmp": str(tmp)})


@step("given", r'ctx 残留目录 "([^"]+)"')
def given_leftover(ctx, name):
    (Path(ctx["ctx_dir"]) / name).mkdir(parents=True, exist_ok=True)


@step("when", r"执行门禁扫描")
def when_scan(ctx):
    args = argparse.Namespace(ctx=ctx["ctx_dir"], snapshot=ctx["snapshot"])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ctx["rc"] = scan(args)
    ctx["out"] = buf.getvalue()


@step("then", r"扫描退出码为 (\d+)")
def then_rc(ctx, n):
    assert ctx["rc"] == int(n), "rc=%s out=%s" % (ctx["rc"], ctx["out"])


@step("then", r'输出含 "([^"]+)"')
def then_out(ctx, frag):
    assert frag in ctx["out"], ctx["out"]


# ---------------------------------------------------------------- CI 门禁自证

_ROOT = _HERE.parent


@step("given", r'加载工作流 "([^"]+)"')
def given_wf(ctx, rel):
    ctx["wf"] = (_ROOT / rel).read_text(encoding="utf-8")


@step("then", r'工作流含 "([^"]+)"')
def then_wf(ctx, frag):
    assert frag in ctx["wf"], "%s 缺 %s" % (ctx.get("wf", "")[:80], frag)


# ---------------------------------------------------------------- M17 单一镜像双 tag
_M17 = {}


@step("given", r"目标类型 \"([^\"]+)\" 日期 tag \"([^\"]+)\"")
def given_type_date(ctx, group, date_tag):
    _M17["group"], _M17["date"] = group, date_tag


@step("when", r"生成镜像引用集")
def when_make_refs(ctx):
    import pool_build as pb
    _M17["refs"] = pb.tags_for(_M17["group"], _M17["date"])


@step("then", r"池日期引用为 \"([^\"]+)\"")
def then_pool_date(ctx, v):
    assert _M17["refs"]["pool_date"] == v, _M17["refs"]


@step("then", r"池固定引用为 \"([^\"]+)\"")
def then_pool_stable(ctx, v):
    assert _M17["refs"]["pool_stable"] == v, _M17["refs"]


@step("then", r"载荷日期引用为 \"([^\"]+)\"")
def then_meta_date(ctx, v):
    assert _M17["refs"]["meta_date"] == v, _M17["refs"]


@step("then", r"载荷固定引用为 \"([^\"]+)\"")
def then_meta_stable(ctx, v):
    assert _M17["refs"]["meta_stable"] == v, _M17["refs"]


@step("when", r"执行固定标签同步（伪造 ctr-enc）")
def when_sync_stable(ctx):
    import pool_build as pb
    calls = []

    def fake_ce(args, cmd, capture=False):
        calls.append(cmd)
        return "ok" if capture else None

    refs = pb.tags_for(_M17["group"], _M17["date"])
    pb.sync_stable(fake_ce, refs["pool_date"], refs["pool_stable"], user="user:pat")
    _M17["calls"] = calls


@step("then", r"ctr 调用序列共 2 步")
def then_calls_len(ctx, n=None):
    assert len(_M17["calls"]) == 2, _M17["calls"]


@step("then", r"首步为 images tag 复制到 \"([^\"]+)\"")
def then_first_tag(ctx, stable):
    c = _M17["calls"][0]
    assert c[:2] == ["images", "tag"] and c[-1] == stable, c


@step("then", r"次步为带凭据的 images push 推送 \"([^\"]+)\"")
def then_second_push(ctx, stable):
    c = _M17["calls"][1]
    assert c[:2] == ["images", "push"] and c[-1] == stable, c
    assert "--user" in c, c  # 匿名推送在 ghcr 必 401（run-35 教训）


@step("when", r"检查池构建参数缺省")
def when_check_defaults(ctx):
    import pool_build as pb
    import argparse
    src = Path(pb.__file__).read_text(encoding="utf-8")
    _M17["default_tag"] = pb.DEFAULT_TAG if hasattr(pb, "DEFAULT_TAG") else None


@step("then", r"缺省 tag 匹配正则 \"([^\"]+)\"")
def then_default_tag(ctx, pattern):
    import re
    assert _M17.get("default_tag") and re.match(pattern, _M17["default_tag"]), _M17.get("default_tag")


@step("when", r"检查工作流 tag 逻辑")
def when_check_workflows(ctx):
    root = Path(__file__).resolve().parents[1]
    gp = (root / ".github" / "workflows" / "group-pool.yml").read_text(encoding="utf-8")
    ck = (root / ".github" / "workflows" / "consumer-kit.yml").read_text(encoding="utf-8")
    _M17["wf"] = {"gp": gp, "ck": ck}


@step("then", r"group-pool 使用 date -u \+%Y%m%d 生成 tag")
def then_gp_date(ctx):
    assert "date -u +%Y%m%d" in _M17["wf"]["gp"]


@step("then", r"group-pool 不再使用 run 号默认 tag")
def then_gp_no_run(ctx):
    assert "run-${GITHUB_RUN_NUMBER}" not in _M17["wf"]["gp"]


@step("then", r"consumer-kit 构建并推送 manifests:kit 固定 tag")
def then_ck_kit(ctx):
    ck = _M17["wf"]["ck"]
    assert "/manifests:kit" in ck and "docker push" in ck


@step("when", r"检查还原主流程临时目录管理")
def when_check_restore_main(ctx):
    import pool_restore
    src = Path(pool_restore.__file__).read_text(encoding="utf-8")
    i = src.index("def main")
    _M17["main_src"] = src[i:]


@step("then", r"main 调用 fetch_repo_tar 时传递共享 work 目录")
def then_main_work(ctx):
    assert "work=work" in _M17["main_src"], "F-26：fetch_repo_tar 必须接收共享 work（自建自清会悬挂返回引用）"


@step("then", r"main 在 copy 完成后统一清理共享 work")
def then_main_cleanup(ctx):
    assert "rmtree(work" in _M17["main_src"], "共享 work 需在 copy 后统一清理"


@step("given", r"组 \"([^\"]+)\" 的全部 tag (\[.*\])")
def given_all_tags(ctx, group, payload):
    _M17["tags_group"] = group
    _M17["all_tags"] = json.loads(payload)


@step("when", r"计算过期 tag（保留最近 (\d+) 个日期）")
def when_prune(ctx, keep):
    import pool_build as pb
    _M17["prune"] = pb.tags_to_prune(_M17["all_tags"], _M17["tags_group"], keep=int(keep))


@step("then", r"待删集合恰为 (\[.*\])")
def then_prune_set(ctx, payload):
    assert _M17["prune"] == json.loads(payload), _M17["prune"]


@step("then", r"固定 tag 与其他组不受影响")
def then_prune_safe(ctx):
    pruned = set(_M17["prune"])
    assert "app" not in pruned and "app-meta" not in pruned
    assert not any(t.startswith("qt") for t in pruned)
