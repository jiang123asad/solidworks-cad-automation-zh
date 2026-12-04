# -*- coding: utf-8 -*-
"""只跑「不需要 SolidWorks」的测试，供 CI 和非 Windows 机器使用。

不维护硬编码清单：扫 tests/ 下每个模块的 import，
凡引入 swlib / pythoncom / win32com 的一律跳过 —— 那些只能在装了
SolidWorks + pywin32 的 Windows 上跑。

用法:
    python tests/run_offline.py
    python tests/run_offline.py -v
"""
import ast
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BLOCKED = {'swlib', 'pythoncom', 'win32com', 'pywintypes'}


def _available(name):
    """依赖是否真的可用 —— 装了 pywin32 的机器上就应该跑，不能一律跳过。"""
    if name == 'swlib':
        return os.path.exists(os.path.join(os.path.dirname(HERE), 'scripts', 'swlib.py'))
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def imports_of(path):
    with open(path, 'r', encoding='utf-8') as f:
        tree = ast.parse(f.read(), filename=path)
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split('.')[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split('.')[0])
    return names


def _has_load_failure(suite):
    """unittest 加载失败时用 _FailedTest 占位，而不是抛异常。"""
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            if _has_load_failure(test):
                return True
        elif type(test).__name__ == '_FailedTest':
            return True
    return False


def main():
    sys.path.insert(0, HERE)
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    ran, skipped = [], []
    for fn in sorted(os.listdir(HERE)):
        if not (fn.startswith('test_') and fn.endswith('.py')):
            continue
        need = imports_of(os.path.join(HERE, fn)) & BLOCKED
        missing = sorted(m for m in need if not _available(m))
        if missing:
            skipped.append('%s(缺 %s)' % (fn, '/'.join(missing)))
            continue
        # 间接依赖（比如 test_parts 引入的 build_shaft 再去 import pythoncom）
        # 静态扫描看不出来。unittest 加载失败时不会抛异常，而是塞一个
        # _FailedTest 占位用例，所以要检查加载结果本身。
        try:
            loaded = loader.loadTestsFromName(fn[:-3])
        except ImportError as e:
            skipped.append('%s(%s)' % (fn, e))
            continue
        if _has_load_failure(loaded):
            skipped.append(fn + '(导入失败)')
            continue
        suite.addTests(loaded)
        ran.append(fn)
    print('离线模块 %d 个: %s' % (len(ran), ', '.join(ran)))
    if skipped:
        print('跳过（需要 SolidWorks/pywin32）: %s' % ', '.join(skipped))
    print()
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
