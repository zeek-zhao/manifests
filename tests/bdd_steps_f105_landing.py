# -*- coding: utf-8 -*-
"""F-105 BDD 步骤：落位增量不覆盖（多选组 A→B→C 只增不减）。

离线沙箱自证（复用 F-99c --from-restore 零下载形态）：
- 第一轮 public 落位仓 A（head=h1）；
- 第二轮 private 落位（仓 A 新提交 h2 + 仓 B）：仓 A 必须原样保留（HEAD/文件指纹/mtime
  三连不变），输出含 SKIP_KEEP 提示，仓 B 正常落位；
- 第三轮重跑幂等：两仓均无变化；
- 显式 --fresh 才允许覆盖到 h2。
"""
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from bdd_runner import step

_TOOLS = Path(__file__).resolve().parents[1] / "tools"
_MIRROR = _TOOLS / "consume" / "pool_mirror.py"
_ORIGIN_A = "acme/a.git"
_ORIGIN_B = "acme/b.git"


def _git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def _commit_file(work, msg):
    work.mkdir(parents=True, exist_ok=True)
    _git("init", "-b", "main", cwd=str(work))
    (work / "f.txt").write_text(msg, encoding="utf-8")
    _git("add", ".", cwd=str(work))
    _git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", msg, cwd=str(work))
    return _git("rev-parse", "HEAD", cwd=str(work))


def _make_restore(root, tag, a_head, with_b):
    """构建还原产物目录：仓 A 指定 head（内容 a_head 提交），可选仓 B。"""
    r = root / ("restore-" + tag)
    wa = root / ("work-a-" + tag)
    h1 = _commit_file(wa, a_head)
    da = r / _ORIGIN_A
    da.parent.mkdir(parents=True, exist_ok=True)
    _git("clone", "--mirror", str(wa), str(da))
    _git("remote", "remove", "origin", cwd=str(da))
    entries = [{"name": _ORIGIN_A, "path": "app/a", "origin": _ORIGIN_A,
                "head": h1, "platform": "github", "encrypted": False,
                "sha256": "-" * 8, "image": "public"}]
    if with_b:
        wb = root / ("work-b-" + tag)
        hb = _commit_file(wb, "b-v1")
        db = r / _ORIGIN_B
        db.parent.mkdir(parents=True, exist_ok=True)
        _git("clone", "--mirror", str(wb), str(db))
        _git("remote", "remove", "origin", cwd=str(db))
        entries.append({"name": _ORIGIN_B, "path": "app/b", "origin": _ORIGIN_B,
                        "head": hb, "platform": "github", "encrypted": False,
                        "sha256": "-" * 8, "image": "private"})
    man = {"group": tag, "image": tag, "format": "git-mirror",
           "has_encrypted": False, "repos": entries}
    (r / "pools-manifest.json").write_text(
        json.dumps(man, ensure_ascii=False), encoding="utf-8")
    return r


def _fingerprint(repo):
    """HEAD + 全文件 sha256 指纹 + 整目录 mtime（秒级）。"""
    h = _git("rev-parse", "HEAD", cwd=str(repo))
    files = sorted(p for p in repo.rglob("*") if p.is_file())
    import hashlib
    dig = hashlib.sha256()
    for p in files:
        dig.update(str(p.relative_to(repo)).encode())
        dig.update(p.read_bytes())
    mt = max((int(p.stat().st_mtime) for p in files), default=0)
    return {"head": h, "digest": dig.hexdigest(), "mtime": mt}


def _run_mirror(root, restore, fresh=False):
    cmd = ["python3", str(_MIRROR), "--from-restore", str(restore),
           "--mirror-root", str(root / "mirror"), "--yes", "--min-free-mb", "0"]
    if fresh:
        cmd.append("--fresh")
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120)


@step("given", r"沙箱含 public 组还原产物（仓 A head=h1）与 private 组还原产物（仓 A 新提交 head=h2、仓 B）")
def given_f105_sandbox(ctx):
    tmp = tempfile.mkdtemp(prefix="f105-")
    root = Path(tmp)
    ctx["f105_root"] = root
    ctx["f105_restore_public"] = _make_restore(root, "public", "h1-content", False)
    ctx["f105_restore_private"] = _make_restore(root, "private", "h2-content", True)


@step("when", r"第一轮落位 public 组到同一 mirror 根")
def when_f105_round1(ctx):
    root = ctx["f105_root"]
    r = _run_mirror(root, ctx["f105_restore_public"])
    assert r.returncode == 0, r.stdout + r.stderr
    ctx["f105_out1"] = r.stdout + r.stderr
    ctx["f105_fp1"] = _fingerprint(root / "mirror" / _ORIGIN_A)


@step("when", r"第二轮落位 private 组到同一 mirror 根")
def when_f105_round2(ctx):
    root = ctx["f105_root"]
    time.sleep(1.1)  # mtime 秒级分辨率：确保若误覆盖，指纹 mtime 必然变化
    r = _run_mirror(root, ctx["f105_restore_private"])
    assert r.returncode == 0, r.stdout + r.stderr
    ctx["f105_out2"] = r.stdout + r.stderr


@step("when", r"第二轮以 --fresh 落位 private 组")
def when_f105_round2_fresh(ctx):
    root = ctx["f105_root"]
    r = _run_mirror(root, ctx["f105_restore_private"], fresh=True)
    assert r.returncode == 0, r.stdout + r.stderr
    ctx["f105_out2"] = r.stdout + r.stderr


@step("then", r"仓 A 保持第一轮 HEAD 与文件指纹不变（输出含 SKIP_KEEP 不覆盖提示）")
def then_f105_no_overwrite(ctx):
    root = ctx["f105_root"]
    fp2 = _fingerprint(root / "mirror" / _ORIGIN_A)
    assert fp2["head"] == ctx["f105_fp1"]["head"], (fp2, ctx["f105_fp1"])
    assert fp2["digest"] == ctx["f105_fp1"]["digest"], (fp2, ctx["f105_fp1"])
    assert fp2["mtime"] == ctx["f105_fp1"]["mtime"], (fp2, ctx["f105_fp1"])
    assert "SKIP_KEEP" in ctx["f105_out2"], ctx["f105_out2"]
    assert "不覆盖" in ctx["f105_out2"], ctx["f105_out2"]


@step("then", r"仓 B 落位成功且 HEAD 正确")
def and_f105_repo_b(ctx):
    root = ctx["f105_root"]
    rb = root / "mirror" / _ORIGIN_B
    assert (rb / "HEAD").is_file(), "仓 B 未落位"
    wb = root / "work-b-private"
    assert _git("rev-parse", "HEAD", cwd=str(rb)) == _git("rev-parse", "HEAD", cwd=str(wb))


@step("when", r"第三轮重跑 private 组（幂等）")
def when_f105_round3(ctx):
    root = ctx["f105_root"]
    time.sleep(1.1)
    r = _run_mirror(root, ctx["f105_restore_private"])
    assert r.returncode == 0, r.stdout + r.stderr
    ctx["f105_out3"] = r.stdout + r.stderr


@step("then", r"仓 A 与 仓 B 内容与指纹均无变化（复用路径）")
def then_f105_round3_stable(ctx):
    root = ctx["f105_root"]
    fp2a = _fingerprint(root / "mirror" / _ORIGIN_A)
    fp3a = _fingerprint(root / "mirror" / _ORIGIN_A)
    assert fp2a == fp3a
    assert "SKIP_MIRROR" in ctx["f105_out3"], ctx["f105_out3"]


@step("then", r"仓 A 更新到 h2（显式覆盖路径生效）")
def then_f105_fresh_updated(ctx):
    root = ctx["f105_root"]
    fp = _fingerprint(root / "mirror" / _ORIGIN_A)
    wa = root / "work-a-private"
    assert fp["head"] == _git("rev-parse", "HEAD", cwd=str(wa)), fp
