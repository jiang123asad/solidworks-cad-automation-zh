# -*- coding: utf-8 -*-
"""标准件尺寸表的离线校验：不需要 SolidWorks，专门抓录入错误和几何常识错误。

这些用例守的是「数据对不对」，不是「能不能建出来」。
真机能否生成，靠 stdparts 回读的 bbox_matches_expected 判定。
"""
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import stdparts  # noqa: E402


class TestStdPartsData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = stdparts.load()

    def test_数据表无一致性错误(self):
        errs, warns = stdparts.check_table(self.doc)
        self.assertEqual(errs, [], '尺寸表有问题: %s' % errs)

    def test_五个族与规格数(self):
        expect = {'bolt_hex': 8, 'nut_hex': 8, 'washer_flat': 8,
                  'key_parallel': 12, 'pin_cyl': 8}
        fams = self.doc['families']
        self.assertEqual(set(fams), set(expect))
        for name, n in expect.items():
            self.assertEqual(len(fams[name]['sizes']), n, '%s 规格数不对' % name)

    def test_比值规则真的会被执行(self):
        """曾经的条件写成 endswith('_over_')，导致所有 X_over_Y 规则静默跳过。"""
        import copy
        bad = copy.deepcopy(self.doc)
        bad['families']['bolt_hex']['sizes']['M8']['e'] = 40.0  # e/s 远超区间
        errs, _warns = stdparts.check_table(bad)
        self.assertTrue(any('e/s' in e for e in errs), '比值规则没有生效: %s' % errs)

    def test_默认长度满足几何前提(self):
        """螺栓长度要大于头高，平键大于键宽，圆柱销大于两倍倒角。"""
        fams = self.doc['families']
        for size, row in fams['bolt_hex']['sizes'].items():
            length = round(row['d'] * fams['bolt_hex']['defaults']['length_factor'])
            self.assertGreater(length, row['k'], '螺栓 %s 默认长度不足' % size)
        for size, row in fams['key_parallel']['sizes'].items():
            length = round(row['b'] * fams['key_parallel']['defaults']['length_factor'])
            self.assertGreater(length, row['b'], '平键 %s 默认长度不足' % size)
        for size, row in fams['pin_cyl']['sizes'].items():
            length = round(row['d'] * fams['pin_cyl']['defaults']['length_factor'])
            self.assertGreater(length, 2 * row['c'], '圆柱销 %s 默认长度不足' % size)

    def test_端面倒角去除体积与实测一致(self):
        """SW2026 实测 M8（s=13）单端去除 7.16 mm³；数值积分应在 0.1 内。"""
        self.assertAlmostEqual(stdparts.chamfer_removal(13), 7.15, delta=0.1)
        vol, _ = stdparts.expected_volume('bolt_hex', 'M8', 20)
        self.assertAlmostEqual(vol, 1773.8, delta=0.3)
        vol, _ = stdparts.expected_volume('nut_hex', 'M8')
        self.assertAlmostEqual(vol, 639.1, delta=0.3)

    def test_六边形包围盒是s乘对角距(self):
        """phase=30° 时 X 向是对边距 s，Y 向是标称对角距 2R = s/cos30。

        这里曾经写成 [s, s, ...]，真机会直接判失败。数据表的 e 是国标给的
        「对角距最小值」，比标称 2R 小 1~2mm，不能拿来当包围盒。
        """
        for s in (10, 13, 16, 18, 24, 30):
            R = s / (2.0 * math.cos(math.radians(30.0)))
            pts = [(R * math.cos(math.radians(30 + 60 * i)),
                    R * math.sin(math.radians(30 + 60 * i))) for i in range(6)]
            w = max(p[0] for p in pts) - min(p[0] for p in pts)
            h = max(p[1] for p in pts) - min(p[1] for p in pts)
            self.assertAlmostEqual(w, s, places=6, msg='对边距应为 %s' % s)
            self.assertAlmostEqual(h, 2 * R, places=6, msg='对角距应为 2R')

    def test_数据表里的e与标称对角距接近(self):
        """e 是国标最小值，应比标称 2R 略小（2%~7%），偏差过大说明录入有问题。"""
        for size, row in self.doc['families']['bolt_hex']['sizes'].items():
            nominal = 2.0 * (row['s'] / (2.0 * math.cos(math.radians(30.0))))
            gap = (nominal - row['e']) / nominal
            self.assertTrue(0.0 <= gap <= 0.07,
                            '%s: e=%s 与标称 %0.2f 偏差 %.1f%%，不像国标值'
                            % (size, row['e'], nominal, gap * 100))

    def test_平键默认长度合法(self):
        """默认长度必须大于键宽，否则两端圆弧重叠、草图闭合不上。"""
        fam = self.doc['families']['key_parallel']
        for size, row in fam['sizes'].items():
            L = row['b'] * fam['defaults']['length_factor']
            self.assertGreater(L, row['b'], '%s 默认长度 %s 不大于键宽' % (size, L))

    def test_圆柱销倒角小于半径(self):
        """倒角大于半径时旋转切除会切穿轴线，几何直接崩。"""
        for size, row in self.doc['families']['pin_cyl']['sizes'].items():
            self.assertLess(row['c'], row['d'] / 2.0,
                            '%s 倒角 %s 不小于半径' % (size, row['c']))

    def test_圆柱销倒角符合国标表(self):
        """GB/T 119.1-2000 的 c≈：4→0.63、5→0.8、6→1.2、8→1.6、10→2、12→2.5。

        早期版本按 0.15d 手填成 0.6/0.8/1.0/1.2/1.5/1.8，不是国标值；
        2026-12-04 按标准表与《机械设计手册》表 6-3-5 核对修正。
        """
        expect = {'4': 0.63, '5': 0.8, '6': 1.2, '8': 1.6,
                  '10': 2.0, '12': 2.5, '16': 3.0, '20': 3.5}
        sizes = self.doc['families']['pin_cyl']['sizes']
        for size, c in expect.items():
            self.assertAlmostEqual(sizes[size]['c'], c, places=3,
                                   msg='%s 倒角 c 与国标表不符' % size)

    def test_数据状态必须显式声明(self):
        """不允许悄悄把未核对的数据当成权威值。"""
        self.assertIn('未逐条核对', self.doc['data_status'])
        self.assertIn('disclaimer', self.doc)


class TestStdPartsErrors(unittest.TestCase):
    def test_未知族返回结构化错误而不抛异常(self):
        res = stdparts.make('不存在的族', 'M8')
        self.assertFalse(res['ok'])
        self.assertEqual(res['error']['code'], 'UNKNOWN_FAMILY')
        self.assertIn('fix', res['error'])

    def test_未知规格返回结构化错误(self):
        res = stdparts.make('bolt_hex', 'M999')
        self.assertFalse(res['ok'])
        self.assertEqual(res['error']['code'], 'UNKNOWN_SIZE')


if __name__ == '__main__':
    unittest.main(verbosity=2)
