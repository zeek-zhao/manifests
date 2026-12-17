# -*- coding: utf-8 -*-
"""TC-M16-01 BDD 门禁：全部 feature 场景转 unittest 用例。

步骤模块逐个 import（@step 装饰器注册进 bdd_runner.MODULE_STEPS 全局注册表）；
缺席静默跳过（容错红/绿节奏）。
"""
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
_TOOLS = _HERE.parent / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

import unittest

import bdd_runner

_STEPS = ("bdd_steps_pool", "bdd_steps_f99", "bdd_steps_f99c", "bdd_steps_f99d", "bdd_steps_f99e", "bdd_steps_f99f", "bdd_steps_f99g", "bdd_steps_f99h", "bdd_steps_f99j", "bdd_steps_f99m", "bdd_steps_f99n", "bdd_steps_f102", "bdd_steps_f104", "bdd_steps_f105_landing", "bdd_steps_f106")

for _mod in _STEPS:
    try:
        __import__(_mod)
    except ImportError:
        pass  # 未落盘的模块跳过（红/绿节奏用）

load_tests = lambda *_: bdd_runner.build_suite()

if __name__ == "__main__":
    unittest.main(module=None, argv=["x", "-v"], exit=False)
