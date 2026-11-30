import math
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_shaft, build_flange, build_bracket, fea_static


class ShaftTests(unittest.TestCase):
    def spec(self, sections, chamfer=0.0):
        return NS(section=sections, end_chamfer=chamfer)

    def test_accepts_stepped_shaft(self):
        s = build_shaft.specification(self.spec(['30,40', '20,30', '25,30'], 1.5))
        self.assertEqual(len(s['sections']), 3)
        self.assertAlmostEqual(s['total_length_mm'], 100)
        self.assertAlmostEqual(s['expected_volume_mm3'],
                               sum(math.pi * (d / 2) ** 2 * l for d, l in
                                   ((30, 40), (20, 30), (25, 30))))

    def test_rejects_bad_sections(self):
        for args in (self.spec(['30,40']),
                     self.spec(['30,-1', '20,30']),
                     self.spec(['30,40', '20,30'], chamfer=20),
                     self.spec(['30,40', 'x']),
                     self.spec(['600,40', '20,30'])):
            with self.subTest(args=args), self.assertRaises(ValueError):
                build_shaft.specification(args)


class FlangeTests(unittest.TestCase):
    def args(self, **kw):
        base = dict(diameter=120, thickness=12, bore=40, hub_diameter=70, hub_length=15,
                    bolt_count=6, bolt_circle=90, bolt_diameter=11, chamfer=1)
        base.update(kw)
        return NS(**base)

    def test_accepts_standard_flange(self):
        s = build_flange.specification(self.args())
        self.assertEqual(s['bolts']['count'], 6)
        self.assertEqual(s['hub']['diameter_mm'], 70)

    def test_rejects_bad_flange(self):
        for kw in (dict(bore=115), dict(hub_diameter=70, hub_length=0),
                   dict(bolt_count=2, bolt_circle=90, bolt_diameter=11),
                   dict(bolt_count=6, bolt_circle=60, bolt_diameter=11),
                   dict(bolt_diameter=40),
                   dict(chamfer=9)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                build_flange.specification(self.args(**kw))


class BracketTests(unittest.TestCase):
    def args(self, **kw):
        base = dict(base_length=80, base_width=60, thickness=8, wall_height=70,
                    hole_diameter=9)
        base.update(kw)
        return NS(**base)

    def test_accepts_l_bracket(self):
        s = build_bracket.specification(self.args())
        self.assertEqual(len(s['holes']['base']), 2)
        self.assertEqual(len(s['holes']['wall']), 2)
        self.assertGreater(s['expected_volume_mm3'], 0)

    def test_rejects_bad_bracket(self):
        for kw in (dict(wall_height=9), dict(thickness=0.5),
                   dict(hole_diameter=28), dict(base_length=20)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                build_bracket.specification(self.args(**kw))


class FeaTests(unittest.TestCase):
    def test_analytic_displacement(self):
        self.assertAlmostEqual(
            fea_static.expected_displacement_mm(10.0, 100.0), 0.005, places=12)
        self.assertAlmostEqual(
            fea_static.expected_displacement_mm(5.0, 200.0, e_mpa=100000.0), 0.01, places=12)


if __name__ == '__main__':
    unittest.main()
