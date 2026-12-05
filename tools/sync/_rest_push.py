#!/usr/bin/env python3
"""REST 降级直传（push_fast.sh 调用）：Trees API 全量上传 HEAD → tree → commit → PATCH ref。

规避国内 git 协议 502：只用 POST blobs/tree/commit + PATCH ref + GET ref。
token 只经环境变量传递，绝不打印。blob 已存在时 API 返回 422/409 视为成功（内容一致）。
"""
import base64
import json
import os
import subprocess
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed

OWNER = os.environ["OWNER"]
REPO = os.environ["REPO"]
BRANCH = os.environ.get("BRANCH", "main")
TOKEN = os.environ["GITHUB_TOKEN"]
API = "https://api.github.com"
CWD = os.environ.get("CWD", ".")
NAME = os.environ.get("GIT_NAME", "zeek.zhao")
EMAIL = os.environ.get("GIT_EMAIL", "zeek.zhao@foxmail.com")
MSG = subprocess.check_output(["git", "log", "-1", "--format=%B"], cwd=CWD, text=True).strip()


def log(m):
    print(m, flush=True)


def api(method, path, body=None, retries=60, timeout=25):
    url = API + path
    data = json.dumps(body).encode() if body is not None else None
    hdr = {"Authorization": "token " + TOKEN, "Accept": "application/vnd.github+json",
           "User-Agent": "push-fast-rest/1.0", "X-GitHub-Api-Version": "2022-11-28"}
    if data:
        hdr["Content-Type"] = "application/json"
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdr, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            if e.code in (422, 409):
                try:
                    return json.loads(raw)
                except Exception:
                    return {"_exists": True}
            last = "%s %s" % (e.code, raw[:120])
        except Exception as e:
            last = repr(e)
        time.sleep(min(1 + i * 0.4, 6))
    raise RuntimeError("api %s %s failed after %d: %s" % (method, path, retries, last))


def tree_entries(ref):
    raw = subprocess.check_output(["git", "ls-tree", "-r", ref], cwd=CWD, text=True)
    out = {}
    for line in raw.splitlines():
        meta, path = line.split("\t", 1)
        mode, typ, sha = meta.split()
        out[path] = (mode, typ, sha)
    return out


log("REST 降级：GET /git/ref/heads/%s" % BRANCH)
ref = api("GET", "/repos/%s/%s/git/ref/heads/%s" % (OWNER, REPO, BRANCH))
parent_sha = ref["object"]["sha"]
head = tree_entries("HEAD")
blobs = {p: v[2] for p, v in head.items() if v[1] == "blob"}
log("HEAD entries=%d blobs=%d parent=%s" % (len(head), len(blobs), parent_sha[:12]))


def upload(item):
    path, sha = item
    content = subprocess.check_output(["git", "cat-file", "blob", sha], cwd=CWD)
    r = api("POST", "/repos/%s/%s/git/blobs" % (OWNER, REPO),
            {"content": base64.b64encode(content).decode(), "encoding": "base64"})
    if "_exists" not in r and "sha" not in r:
        return ("FAIL", path, r)
    return ("OK", path, sha)


ok, fails = 0, []
with ThreadPoolExecutor(max_workers=8) as ex:
    futs = {ex.submit(upload, it): it for it in sorted(blobs.items())}
    for f in as_completed(futs):
        st, path, info = f.result()
        if st == "OK":
            ok += 1
        else:
            fails.append((path, info))
        if (ok + len(fails)) % 40 == 0:
            log("blob progress %d/%d" % (ok + len(fails), len(blobs)))
log("blobs ok=%d fails=%d" % (ok, len(fails)))
if fails:
    raise RuntimeError("blob uploads failed: %s" % fails[:5])

tree_list = [{"mode": m, "type": t, "sha": s, "path": p} for p, (m, t, s) in sorted(head.items())]
new_tree = api("POST", "/repos/%s/%s/git/trees" % (OWNER, REPO), {"tree": tree_list})
if "sha" not in new_tree:
    raise RuntimeError("tree create failed: %s" % new_tree)
local_tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=CWD, text=True).strip()
log("new tree=%s local=%s match=%s" % (new_tree["sha"][:12], local_tree[:12], new_tree["sha"] == local_tree))
if new_tree["sha"] != local_tree:
    raise RuntimeError("tree sha mismatch: remote=%s local=%s" % (new_tree["sha"], local_tree))

commit = api("POST", "/repos/%s/%s/git/commits" % (OWNER, REPO),
             {"message": MSG, "tree": new_tree["sha"], "parents": [parent_sha],
              "author": {"name": NAME, "email": EMAIL},
              "committer": {"name": NAME, "email": EMAIL}})
if "sha" not in commit:
    raise RuntimeError("commit create failed: %s" % commit)
r = api("PATCH", "/repos/%s/%s/git/refs/heads/%s" % (OWNER, REPO, BRANCH), {"sha": commit["sha"]})
log("ref-> %s" % r.get("object", {}).get("sha", r))
log("REMOTE_HEAD=%s" % commit["sha"])
log("REST_PUSH_OK tree=%s" % new_tree["sha"])
