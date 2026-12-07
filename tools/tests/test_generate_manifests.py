import sys
import unittest
from pathlib import Path


TOOLS_DIR = Path(__file__).resolve().parents[1]
# 脚本已按五条链分层：注入 tools 根与各 chain 子目录，保证裸名 import 可用
for _d in [TOOLS_DIR] + [p for p in TOOLS_DIR.iterdir() if p.is_dir()]:
    if str(_d) not in sys.path:
        sys.path.insert(0, str(_d))

from generate_manifests import build_render_plan, merge_catalogs


CATALOG_CPP = {
    "remotes": {
        "github": {
            "https": "https://github.com",
            "git": "ssh://git@github.com"
        }
    },
    "repositories": [
        {
            "name": "bazelbuild/examples.git",
            "path": "code/cpp/bazel_examples",
            "branch": "main",
            "topic": "c++",
            "platform": "github",
            "language": "c/c++",
            "groups": ["c++"]
        }
    ]
}


CATALOG_ZEEK = {
    "remotes": {
        "gitee": {
            "https": "https://gitee.com",
            "git": "ssh://git@gitee.com"
        }
    },
    "owners": {
        "zeek-zhao": {
            "preferred_protocol": "git",
            "groups": ["owner-zeek-zhao"]
        }
    },
    "repositories": [
        {
            "name": "zeek-zhao/docker-sample.git",
            "path": "sample/docker-sample",
            "branch": "master",
            "topic": "common",
            "platform": "github",
            "language": "nodejs",
            "groups": ["common"],
            "linkfiles": [
                {
                    "src": ".",
                    "dest": "sample/cpp-sample/docker"
                }
            ]
        }
    ]
}


class MergeCatalogsTest(unittest.TestCase):
    def test_multiple_catalogs_are_merged(self) -> None:
        merged = merge_catalogs([CATALOG_CPP, CATALOG_ZEEK])

        self.assertIn("github", merged["remotes"])
        self.assertIn("gitee", merged["remotes"])
        self.assertIn("zeek-zhao", merged["owners"])
        self.assertEqual(2, len(merged["repositories"]))


class BuildRenderPlanTest(unittest.TestCase):
    def test_quickstart_example_manifests_are_generated(self) -> None:
        merged = merge_catalogs([CATALOG_CPP, CATALOG_ZEEK])
        plan = build_render_plan(merged)

        https_example = plan["manifests/examples/quickstart-https.xml"]
        zeek_example = plan["manifests/examples/quickstart-zeek-zhao.xml"]

        self.assertIn('name="bazelbuild/examples.git"', https_example)
        self.assertIn('remote="github_https"', https_example)
        self.assertIn('name="zeek-zhao/docker-sample.git"', zeek_example)
        self.assertIn('remote="github_https"', zeek_example)
        # TSK-015：git 协议（SSH）已全站退役，回归锁定仅 https remote
        self.assertNotIn('remote="github_git"', https_example + zeek_example)

    def test_linkfiles_are_rendered_when_present(self) -> None:
        merged = merge_catalogs([CATALOG_CPP, CATALOG_ZEEK])
        plan = build_render_plan(merged)

        owner_manifest = plan["manifests/generated/by-owner/zeek-zhao.xml"]

        self.assertIn('include name="manifests/_remotes.xml"', owner_manifest)
        self.assertIn('<linkfile src="." dest="sample/cpp-sample/docker" />', owner_manifest)
        self.assertIn('remote="github_https"', owner_manifest)
        self.assertNotIn('remote="github_git"', owner_manifest)

    def test_default_manifest_contains_generated_indexes(self) -> None:
        merged = merge_catalogs([CATALOG_CPP, CATALOG_ZEEK])
        plan = build_render_plan(merged)

        default_manifest = plan["manifests/default.xml"]

        # D12/B0.6：default.xml 仅放 include（remotes-public + 每个 group 一个分片），
        # 不再平铺 project；消费侧按所选组拼装。
        self.assertIn('include name="remotes/remotes-public.xml"', default_manifest)
        self.assertIn('include name="include/group-common.xml"', default_manifest)
        self.assertNotIn('<project ', default_manifest)
        self.assertIn('include name="remotes/remotes-local.xml"', plan["manifests/default-local.xml"])

    def test_project_groups_only_contain_groups_platform_topic(self) -> None:
        merged = merge_catalogs([CATALOG_CPP, CATALOG_ZEEK])
        plan = build_render_plan(merged)

        owner_manifest = plan["manifests/generated/by-owner/zeek-zhao.xml"]

        self.assertIn('groups="common,github"', owner_manifest)
        self.assertNotIn('owner-zeek-zhao', owner_manifest)
        self.assertNotIn(',git,', owner_manifest)
        self.assertNotIn(',https,', owner_manifest)
        self.assertNotIn(',nodejs', owner_manifest)


if __name__ == "__main__":
    unittest.main()


class WritebackMachineColumnsTest(unittest.TestCase):
    """B7-1 + B20/R15：Excel image 机器列回写 + 缺列容忍（体积列已退役）。"""

    def _make_xlsx(self, path):
        from openpyxl import Workbook
        from generate_manifests import REPO_COLUMNS
        wb = Workbook()
        ws = wb.active
        ws.title = "repos"
        cols = [c for c in REPO_COLUMNS if c != "image"]  # 模拟旧表：无 image 列
        ws.append(cols)  # row 1 表头
        ws.append(["列说明"] * len(cols))  # row 2 说明
        row = ["owner/repo.git", "code/repo", "main", "github", "public", "",
               "robot", "", "", "", "", ""]
        ws.append(row)  # row 3 数据
        # 其余 sheet（load_from_excel 要求四个 sheet 存在）
        r = wb.create_sheet("remotes"); r.append(["platform", "https", "git", "proxy_https"])
        r.append(["说明", "", "", ""]); r.append(["github", "https://github.com", "", ""])
        c = wb.create_sheet("config"); c.append(["key", "value"]); c.append(["说明", ""])
        c.append(["self_owner", "zeek-zhao"])
        d = wb.create_sheet("readme"); d.append(["x"])
        wb.save(path)
        wb.close()

    def test_writeback_adds_image_col(self):
        import tempfile
        from openpyxl import load_workbook
        from generate_manifests import (load_from_excel, writeback_machine_columns,
                                        derive_image, derive_groups)
        with tempfile.TemporaryDirectory() as td:
            xlsx = Path(td) / "m.xlsx"
            self._make_xlsx(xlsx)
            # 首次读入：容忍缺 image 列
            merged = load_from_excel(xlsx, allow_missing_machine_cols=True, skip_gate=True)
            for r in merged["repositories"]:
                r["image"] = derive_image(r, "zeek-zhao")
                r["groups"] = derive_groups(r, "zeek-zhao")
            # 回写：image 列（B20/R15：size_overrides 参数已退役，传了也不写）
            touched = writeback_machine_columns(xlsx, merged, {"owner/repo.git": 12.5})
            self.assertEqual(1, len(touched))
            wb = load_workbook(xlsx)
            h = [c.value for c in wb["repos"][1]]
            self.assertEqual("image", h[-1])  # 表头纯 image（重读可精确匹配）
            img = [c.value for c in wb["repos"][3]][-1]
            self.assertTrue(img)  # image 有派生值
            self.assertNotIn("仓库大小(MB)", h)  # B20/R15：体积列已退役
            wb.close()
            # 重读：不再报缺列
            merged2 = load_from_excel(xlsx, skip_gate=True)
            self.assertIn("image", merged2["repositories"][0])

    def test_writeback_size_override_is_noop(self):
        """B20/R15：size_overrides 参数保留兼容，但体积列已不存在，不做任何写入。"""
        import tempfile
        from openpyxl import load_workbook
        from generate_manifests import load_from_excel, writeback_machine_columns
        with tempfile.TemporaryDirectory() as td:
            xlsx = Path(td) / "m.xlsx"
            self._make_xlsx(xlsx)
            merged = load_from_excel(xlsx, allow_missing_machine_cols=True, skip_gate=True)
            writeback_machine_columns(xlsx, merged, {"owner/repo.git": 12.5})
            wb = load_workbook(xlsx)
            h = [c.value for c in wb["repos"][1]]
            self.assertNotIn("仓库大小(MB)", h)  # 无体积列可写
            self.assertEqual(len(h), len([c for c in __import__("generate_manifests").REPO_COLUMNS]),
                             "回写后列数应等于 13（含 image）")
            wb.close()
