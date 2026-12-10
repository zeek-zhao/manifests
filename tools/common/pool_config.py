"""pool_config.py — 集中配置（审计整改 P1-2 / C-1~C-3）

全池工具共享的常量与可调参数唯一来源。config/config.yaml 是权威配置源，
本模块是唯一的读取口：env 覆写仅在此发生，脚本一律 import 本模块，
禁止在各工具内重复定义同类常量。PyYAML 不可用时回退内置默认值（离线 kit 场景）。
"""
# --- toolchain layering bootstrap: 分层后裸名 import 兼容（仓库内多目录 / kit 扁平双布局）---
import sys as _bootstrap_sys
from pathlib import Path as _BootstrapPath
_HERE = _BootstrapPath(__file__).resolve().parent
_CHAINS = ("common", "generate", "sync", "build", "consume")
_TOOLS_ROOT = _HERE.parent if (_HERE.name in _CHAINS and (_HERE.parent / "common").is_dir()) else _HERE
# 仓库布局下排除 kit 抽取目录 pool-tools（本地测试解包副本，旧版模块会遮蔽 tools/common
# 权威源——曾致 retired 名单过期连锁 BDD 误红，LOG-20261211-001 §3.1）；kit 扁平布局不受影响
_kit_dirs = ("pool-tools", "__pycache__")
for _d in (_TOOLS_ROOT, *[p for p in _TOOLS_ROOT.iterdir()
                          if p.is_dir() and p.name not in _kit_dirs]):
    if str(_d) not in _bootstrap_sys.path:
        _bootstrap_sys.path.insert(0, str(_d))
_ROOT = _TOOLS_ROOT.parent if _TOOLS_ROOT.name == "tools" else _TOOLS_ROOT
# --- end bootstrap ---
import os

CONFIG_PATH = _ROOT / "config" / "config.yaml"

# --- YAML 加载（权威源；PyYAML 钉版见 requirements.txt）---
def _load_yaml():
    try:
        import yaml
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}
    except (ImportError, OSError, ValueError):
        return {}


_CFG = _load_yaml()


def _g(section, key, default):
    """从 YAML 段取值；缺失/None 回退 default。"""
    sec = _CFG.get(section) or {}
    val = sec.get(key)
    return default if val is None else val


# --- Registry 访问 ---
GHCR_BASE = os.environ.get("GHCR_BASE") or _g("registry", "base", "https://ghcr.io")  # M23：installer 经 env 注入 mirror 前缀
TIMEOUT_TOKEN = int(_g("registry", "timeout_token", 30))    # registry token 交换（秒）
TIMEOUT_JSON = int(_g("registry", "timeout_json", 120))     # manifest/list JSON 拉取（秒）
TIMEOUT_BLOB = int(_g("registry", "timeout_blob", 600))     # blob 大对象下载（秒）
TIMEOUT_SYNC = int(_g("registry", "timeout_sync", 300))     # registry 副通道（packages API 等）（秒）

# --- Owner / 镜像仓库（TSK-034 N5：owner 单一来源）---
OWNER = os.environ.get("POOL_OWNER") or _g("owner", "name", "zeek-zhao")  # env POOL_OWNER 可覆写；脚本/镜像名/basic auth 共用
IMAGE_REPO = "ghcr.io/" + OWNER + "/manifests"  # F1：统一由 owner 派生，不再读写死的 registry.image_repo

# --- 历史保留 ---
KEEP_VERSIONS = int(_g("retention", "keep_versions", 3))     # cleanup_history 每组保留版本数（用户拍板：keep=3）

# --- 阈值 / 并发 / 退避（C-3：集中出处）---
# B7-5/B20：旧大仓浅克隆阈值与 D7 自动拆桶均已退役（B20/R08 改为单仓硬上限）
IMAGE_SPLIT_GB = float(_g("thresholds", "image_split_gb", 8.0))   # B20/R08：桶体积告警阈值（GB，仅告警）
# B20/R08：单仓硬上限（GB）——构建侧实测超限即报错（rc=10），人工决定是否移入 big-<仓名> 桶。
REPO_MAX_GB = float(_g("thresholds", "repo_max_gb", 8.0))
# B20/R08：人工例外桶前缀（该前缀桶豁免单仓上限，且只允许 1 仓）。
BIG_PREFIX = "big-"
RESTORE_JOBS = int(_g("concurrency", "restore_jobs", 4))
MIRROR_JOBS = int(_g("concurrency", "mirror_jobs", 4))
REPO_SYNC_J = int(_g("concurrency", "repo_sync_j", 4))
BACKOFF_SECONDS = tuple(_g("retry", "backoff_seconds", (5, 15, 45, 90, 120)))  # 断连指数退避（秒）
GOPROXY = _g("build", "goproxy", "https://proxy.golang.org,direct")  # go run 代理（env GOPROXY 可覆写）

# --- 路径（C-1：集中出处）---
WORKBOOK = _g("paths", "workbook", "config/data/manifests.xlsx")
SNAPSHOT = _g("paths", "snapshot", "config/data/manifests-excel-snapshot.json")
MANIFEST_ROOT = _g("paths", "manifest_root", "manifests")
BUILD_CTX = _g("paths", "build_ctx", "out/pool")
JWE_PUBLIC_KEY = _g("paths", "jwe_public_key", "config/keys/jwe.pub")
# R6/C3：私钥路径占位声明（与公钥对称）；仅约定用途，运行时实际路径由 --key-dir/--key 传入，不读取本值。
JWE_PRIVATE_KEY_HINT = _g("paths", "jwe_private_key", "config/keys/jwe.key")
DECODER = _g("paths", "decoder", "ctd-decoder")
CONTAINERD_SOCKET = _g("paths", "containerd_socket", "/run/pool/containerd.sock")
CTR_ENC = _g("paths", "ctr_enc", "ctr-enc")

# --- 凭证环境变量名（§4：只写变量名，不写明文；访问器见下方 cred_* 函数）---
CRED_GITHUB_API_ENV = _g("credentials", "github_api_env", "GH_TOKEN")
CRED_GHCR_ENV = _g("credentials", "ghcr_env", "GH_PAT")


# --- 凭证访问器（§4：凭证读取单点收口；只认环境变量，不写明文）---
def cred_ghcr_env_name():
    """GHCR 推拉/清理所需凭证的环境变量名（如 GH_PAT）。"""
    return CRED_GHCR_ENV


def cred_ghcr_token():
    """GHCR 凭证值（从 credentials.ghcr_env 声明的环境变量读取）。"""
    return os.environ.get(CRED_GHCR_ENV, "").strip()


def cred_api_env_name():
    """GitHub REST API 凭证的环境变量名提示（主 GH_TOKEN，兜底 GITHUB_TOKEN）。"""
    return "%s（或 GITHUB_TOKEN）" % CRED_GITHUB_API_ENV


def cred_api_token():
    """GitHub REST API 凭证值（主 GH_TOKEN，兜底 GITHUB_TOKEN）。"""
    return (os.environ.get(CRED_GITHUB_API_ENV) or os.environ.get("GITHUB_TOKEN") or "").strip()

# --- 清单生成参数（snapshot config 默认值的集中出处）---
# 注：self_owner / use_proxy_https / quickstart_remote 的实际值来自 Excel snapshot 的
# config 表（generate_manifests.py 读 snapshot），不经本模块，故不在 YAML 重复声明。
# F-85：默认 2 与现行两段结构（row1 表头/row2 起数据）一致——PyYAML 缺失或离线
# kit 无 config.yaml 时回退到该默认，避免静默错读 row3 起（曾致 excel-sync CI 校验失败）。
DATA_START_ROW = int(_g("manifest_gen", "data_start_row", 2))


# --- 清单访问（C-1/C-2：4 txt 并入 YAML；函数与 txt 兼容副本同源）---
def groups():
    """组清单（原 pool-groups.txt）。"""
    return [str(x) for x in _g("lists", "groups", [])]


# B7-5：big_repos() 已删除（旧大仓白名单语义被 D7 桶拆分取代）


def lfs_repos():
    """LFS 白名单（原 pool-lfs-whitelist.txt）。"""
    return [str(x) for x in _g("lists", "lfs_repos", [])]


def retired_images():
    """B14/P0-2：退役镜像白名单（历史的、现已不在当前桶矩阵（快照派生）的镜像名）。

    verify-images 的 DRIFT 判定忽略这些镜像的遗留 tag，避免 O6 死锁。
    PyYAML 不可用（离线 kit 无 config.yaml）时回退内置名单——必须与 config.yaml
    retired_images 同步维护（B17/D4：还原组菜单同样依赖此名单过滤退役组）。
    """
    val = _g("lists", "retired_images", None)
    if val is None:
        return ["smoke", "ai", "app", "blog", "devops"]
    return [str(x) for x in val]


# O2：离线 kit 场景（无 config.yaml）的代理兜底仅此一处定义，installer 不再内联第二份数组。
_DEFAULT_PROXIES = [
    ("ghcr.nju.edu.cn", "南京大学镜像站（默认推荐）"),
    ("docker.m.daocloud.io", "DaoCloud 镜像站"),
    ("ghfast.top", "GhFast 加速"),
    ("docker.1ms.run", "1MS 镜像站"),
]


def proxy_candidates():
    """代理候选（原 pool-mirrors.txt + installer 数组，C-2 单一来源）→ [(host, desc)]。

    config.yaml 未随 kit 分发时回退内置默认（env 覆写仍只在 pool_config）。
    """
    items = _g("lists", "proxy_candidates", None)
    if not items:
        return list(_DEFAULT_PROXIES)
    out = []
    for item in items:
        if isinstance(item, dict):
            out.append((str(item.get("host", "")), str(item.get("desc", ""))))
        elif isinstance(item, str):
            parts = item.split(None, 1)
            out.append((parts[0], parts[1] if len(parts) > 1 else ""))
    return [x for x in out if x[0]]


def kit_files():
    """随 kit 分发的脚本/二进制清单（原 installer KIT_FILES 字符串）。"""
    return [str(x) for x in _g("kit", "files", [])]


def installer_version():
    """B4.5：installer 版本号（config.yaml installer.version，唯一来源）。"""
    return str(_g("installer", "version", "v1.3"))


def kit_tag():
    """B4.5/D13：kit 镜像固定 tag（stable 指向最新）。"""
    return str(_g("installer", "kit_tag", "kit"))


# --- B12/P0-2：has_encrypted 唯一判据（构建侧/消费侧共用）---
def _repo_is_private(repo):
    """仓库是否加密仓：快照'仓库属性'==private（与构建期 pool_build 口径一致）。"""
    return str((repo or {}).get("仓库属性", "")).strip() == "private"


def image_has_encrypted(repositories, image):
    """桶 has_encrypted：桶内任一仓为 private 即 True（any(encrypted) 同口径）。

    这是 meta tag 是否必需的唯一判据——纯明文桶无 payload 可分发，构建侧故意
    不产 -meta；消费侧预检/落位不得再无条件要求 meta。
    """
    for r in repositories or []:
        if str((r or {}).get("image", "")).strip() == image and _repo_is_private(r):
            return True
    return False


def image_encryption_map(repositories):
    """一次算出 {image: has_encrypted}，供批量查询（precheck/executor）。"""
    out = {}
    for r in repositories or []:
        im = str((r or {}).get("image", "")).strip()
        if im:
            out[im] = out.get(im, False) or _repo_is_private(r)
    return out
