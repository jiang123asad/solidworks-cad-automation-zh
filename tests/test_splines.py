from dataclasses import replace
import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import build_spline
import cad_assistant
from gear_profile import contour


class SplineTests(unittest.TestCase):
    def setUp(self):
        self.spec = build_spline.SplineSpec(2, 16, 32, 26, 24, 18)

    def test_demo_dimensions_and_closed_profile(self):
        d = build_spline.dimensions(self.spec)
        self.assertEqual(d['total_length_mm'], 74)
        self.assertAlmostEqual(2*d['tip_radius_mm'], 35)
        self.assertAlmostEqual(2*d['root_radius_mm'], 29.4)
        self.assertGreater(d['root_radius_mm'], d['base_radius_mm'])
        items = list(contour(self.spec, d))
        self.assertEqual(len(items), 4*self.spec.teeth)
        for (kind, points), (_, following) in zip(items, items[1:]+items[:1]):
            self.assertLess(math.dist(points[1 if kind == 'arc' else -1], following[0]), 1e-9)

    def test_reject_journal_hiding_tooth_roots_and_invalid_values(self):
        for patch in ({'journal': 29}, {'teeth': 8}, {'length': float('inf')}, {'rear': 0}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                build_spline.dimensions(replace(self.spec, **patch))

    def test_chinese_plan_and_status(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'sample'
            args = cad_assistant.parser().parse_args([
                '花键', '--module', '2', '--teeth', '16', '--length', '32', '--journal', '26',
                '--rear', '24', '--front', '18', '--out', str(path), '--step', '--preview', '--plan',
            ])
            plan = cad_assistant.build_plan(args)
            self.assertEqual(plan['action'], 'spline')
            self.assertEqual(plan['inputs'], [])
            self.assertEqual(plan['spline_geometry']['dimensions']['total_length_mm'], 74)
            self.assertEqual([Path(p).name for p in plan['expected_outputs']],
                             ['spline-shaft.SLDPRT', 'spline-shaft.step', 'spline-shaft.png', 'spline-report.json'])
            self.assertEqual(cad_assistant.classify_result(plan, 0, '', [{'nonempty': True}]),
                             'review_required')
            self.assertFalse(path.exists())
