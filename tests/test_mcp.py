# -*- coding: utf-8 -*-
"""MCP 注册表与计划模式：不需要 SW，验证 check_all 参数链路与 --plan 不报无产物。"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import mcp_server  # noqa: E402


class McpTests(unittest.TestCase):
    def test_stdparts_schema_has_check_all(self):
        tools = {t['name']: t for t in mcp_server.list_tools()}
        schema = tools['sw_stdparts']['inputSchema']
        self.assertIn('check_all', schema['properties'])
        self.assertNotIn('family', schema.get('required', []))
        self.assertNotIn('size', schema.get('required', []))

    def test_stdparts_check_all_plan_is_ok(self):
        with tempfile.TemporaryDirectory() as folder:
            out = os.path.join(folder, 'check-all')
            resp = mcp_server.handle({
                'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                'params': {'name': 'sw_stdparts', 'arguments': {
                    'out': out, 'check_all': True, 'plan': True}}})
            result = resp['result']
            self.assertFalse(result['isError'], result['content'][0]['text'][:300])

    def test_plan_mode_does_not_require_outputs(self):
        with tempfile.TemporaryDirectory() as folder:
            src = os.path.join(folder, 'part.SLDPRT')
            open(src, 'wb').write(b'fixture')
            resp = mcp_server.handle({
                'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                'params': {'name': 'sw_export', 'arguments': {
                    'file': src, 'out': os.path.join(folder, 'o'), 'plan': True}}})
            self.assertFalse(resp['result']['isError'], resp['result']['content'][0]['text'][:300])


if __name__ == '__main__':
    unittest.main()
