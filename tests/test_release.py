# -*- coding: utf-8 -*-
"""发布一致性检查：版本号全包一致 + MANIFEST 逐文件哈希与清单完整。

不需要 SolidWorks 或 pywin32，CI 可直接跑。
改动任何分发文件后必须重新生成 MANIFEST.json，否则这里会失败。
"""
import hashlib
import json
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIRS = ('scripts', 'tests', 'references', 'data', 'agents', 'examples', 'licenses', 'backup', '.github')


def _read(rel):
    with open(os.path.join(ROOT, rel), 'r', encoding='utf-8') as f:
        return f.read()


def _manifest():
    return json.loads(_read('MANIFEST.json'))


class TestVersions(unittest.TestCase):
    def test_版本号全包一致(self):
        versions = {
            'MANIFEST.json': _manifest()['version'],
            'capabilities.json': json.loads(_read('capabilities.json'))['version'],
        }
        m = re.search(r"SERVER_VERSION\s*=\s*'([^']+)'", _read('scripts/mcp_server.py'))
        self.assertIsNotNone(m, 'mcp_server.py 里找不到 SERVER_VERSION')
        versions['mcp_server.py'] = m.group(1)
        m = re.search(r'^\s*version:\s*"([^"]+)"', _read('SKILL.md'), re.M)
        self.assertIsNotNone(m, 'SKILL.md 前置元数据里找不到 version')
        versions['SKILL.md'] = m.group(1)
        self.assertEqual(len(set(versions.values())), 1, '版本号不一致: %s' % versions)


class TestManifest(unittest.TestCase):
    def test_文件数一致(self):
        d = _manifest()
        self.assertEqual(d['file_count'], len(d['files']))

    def test_每个文件存在且哈希一致(self):
        for f in _manifest()['files']:
            p = os.path.join(ROOT, f['path'])
            self.assertTrue(os.path.isfile(p), '清单里的文件不存在: %s' % f['path'])
            with open(p, 'rb') as fh:
                data = fh.read()
            self.assertEqual(len(data), f['bytes'], '%s 字节数变了' % f['path'])
            self.assertEqual(hashlib.sha256(data).hexdigest(), f['sha256'],
                             '%s 哈希变了；改完文件要重新生成 MANIFEST.json' % f['path'])

    def test_清单覆盖全部分发文件(self):
        d = _manifest()
        listed = {f['path'] for f in d['files']}
        actual = set()
        for rel in DIRS:
            base = os.path.join(ROOT, rel)
            if not os.path.isdir(base):
                continue
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = [x for x in dirnames if x != '__pycache__']
                for fn in filenames:
                    if fn.endswith('.pyc'):
                        continue
                    actual.add(os.path.relpath(os.path.join(dirpath, fn), ROOT).replace(os.sep, '/'))
        skip = {d.get('file_count_excludes') or 'MANIFEST.json'}
        for fn in os.listdir(ROOT):
            if os.path.isfile(os.path.join(ROOT, fn)) and fn not in skip:
                actual.add(fn)
        self.assertEqual(sorted(actual - listed), [],
                         '这些文件没进 MANIFEST: %s' % sorted(actual - listed))
        self.assertEqual(sorted(listed - actual), [],
                         'MANIFEST 里有不存在的文件: %s' % sorted(listed - actual))


if __name__ == '__main__':
    unittest.main()
