import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from cad_assistant import build_plan, classify_result, parser
from gear_profile import GearSpec, contour, dimensions, stations


class GearTests(unittest.TestCase):
    def test_helical_pitch_and_signed_lead(self):
        for hand in (-1, 1):
            s = GearSpec('helical', 2.5, 24, 20, 25, helix=hand * 20)
            d = dimensions(s)
            beta = math.radians(20)
            self.assertAlmostEqual(d['pitch_radius_mm'] * 2 * math.cos(beta), 60)
            self.assertAlmostEqual(math.tan(math.radians(d['transverse_pressure_deg'])) * math.cos(beta),
                                   math.tan(math.radians(20)))
            self.assertAlmostEqual(math.radians(d['twist_deg']) * d['pitch_radius_mm'], hand * 20 * math.tan(beta))
            self.assertEqual(d['end_scale'], 1)

    def test_bevel_pitch_cones_share_apex_distance(self):
        first = dimensions(GearSpec('bevel', 3, 20, 16, 22, mate_teeth=40))
        second = dimensions(GearSpec('bevel', 3, 40, 16, 32, mate_teeth=20))
        self.assertAlmostEqual(first['pitch_cone_angle_deg'] + second['pitch_cone_angle_deg'], 90)
        self.assertAlmostEqual(first['cone_distance_mm'], second['cone_distance_mm'])
        self.assertAlmostEqual(first['end_scale'], second['end_scale'])
        self.assertAlmostEqual(first['axial_width_mm'], 16 * 2 / math.sqrt(5))
        self.assertEqual(first['twist_deg'], 0)

    def test_profiles_close_with_correct_tip_and_root_radii(self):
        for s in (GearSpec('bevel', 3, 20, 16, 22, mate_teeth=40),
                  GearSpec('helical', 2.5, 24, 20, 25, helix=-20)):
            d = dimensions(s)
            for _, scale, phase in stations(s, d):
                pieces = list(contour(s, d, scale, phase))
                for (kind, pts), (_, next_pts) in zip(pieces, pieces[1:] + pieces[:1]):
                    endpoint = pts[1] if kind == 'arc' else pts[-1]
                    self.assertLess(math.dist(endpoint, next_pts[0]), 1e-10)
                arc_radii = [math.hypot(*pts[2]) for kind, pts in pieces if kind == 'arc']
                self.assertEqual(len(arc_radii), 2*s.teeth)
                self.assertAlmostEqual(min(arc_radii), scale*d['root_radius_mm'])
                self.assertAlmostEqual(max(arc_radii), scale*d['tip_radius_mm'])

    def test_spur_gear_zero_helix(self):
        d = dimensions(GearSpec('helical', 2, 60, 28, 40, helix=0))
        self.assertAlmostEqual(d['pitch_radius_mm'], 60)
        self.assertAlmostEqual(d['tip_radius_mm'], 62)
        self.assertAlmostEqual(d['root_radius_mm'], 57.5)
        self.assertEqual(d['twist_deg'], 0)
        d15 = dimensions(GearSpec('helical', 2, 15, 32, 14, helix=0))
        self.assertAlmostEqual(d15['pitch_radius_mm'], 15)
        self.assertLess(d15['base_radius_mm'], d15['root_radius_mm'] + 2)  # 薄齿根走直线过渡

    def test_rejects_impossible_or_unsupported_geometry(self):
        for s in (GearSpec('bevel', 3, 20, 30, 12, mate_teeth=40),
                  GearSpec('bevel', 3, 20, 16, 48, mate_teeth=40),
                  GearSpec('helical', 2.5, 24, 20, 25, helix=3),
                  GearSpec('helical', 1, 18, 36, 4, helix=30),
                  GearSpec('helical', float('nan'), 24, 20, 25, helix=20),
                  GearSpec('helical', 2, 10, 20, 8, helix=0),
                  GearSpec('helical', 2, 97, 20, 8, helix=0)):
            with self.subTest(s=s), self.assertRaises(ValueError):
                dimensions(s)

    def test_gear_web_spec_validation(self):
        from types import SimpleNamespace as NS
        from build_gear import web_spec
        spec = GearSpec('helical', 2, 60, 28, 40, helix=0)
        d = dimensions(spec)
        blank = NS(hub_diameter=0, hub_length=0, hole_count=0, hole_circle=0,
                   hole_diameter=0, chamfer=0)
        self.assertIsNone(web_spec(blank, spec, d))
        good = NS(hub_diameter=70, hub_length=10, hole_count=6, hole_circle=93,
                  hole_diameter=14, chamfer=0.5)
        w = web_spec(good, spec, d)
        self.assertEqual(w['hub'], dict(diameter=70, length=10))
        self.assertEqual(w['holes']['count'], 6)
        self.assertEqual(w['chamfer'], 0.5)
        for bad in (NS(**{**vars(blank), 'hub_diameter': 70}),
                    NS(**{**vars(blank), 'hub_diameter': 30, 'hub_length': 10}),
                    NS(**{**vars(blank), 'hub_diameter': 70, 'hub_length': 10, 'hole_count': 2,
                          'hole_circle': 93, 'hole_diameter': 14}),
                    NS(**{**vars(blank), 'hub_diameter': 70, 'hub_length': 10, 'hole_count': 6,
                          'hole_circle': 60, 'hole_diameter': 14}),
                    NS(**{**vars(blank), 'hub_diameter': 70, 'hub_length': 10, 'hole_count': 6,
                          'hole_circle': 93, 'hole_diameter': 40}),
                    NS(**{**vars(blank), 'hub_diameter': 70, 'hub_length': 10, 'chamfer': 9})):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                web_spec(bad, spec, d)

    def test_chinese_plan_and_review_boundary(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / '新输出'
            args = parser().parse_args(['齿轮', '斜齿', '--module', '2.5', '--teeth', '24',
                                        '--width', '20', '--bore', '25', '--helix', '-20',
                                        '--out', str(out), '--plan', '--step'])
            p = build_plan(args)
            self.assertFalse(out.exists())
            self.assertLess(p['gear_geometry']['dimensions']['twist_deg'], 0)
            self.assertEqual([Path(f).name for f in p['expected_outputs']],
                             ['helical.SLDPRT', 'helical.step', 'gear-report.json'])
            self.assertEqual(classify_result(p, 0, '', [{'nonempty': True}]), 'review_required')
            self.assertEqual(classify_result(p, 0, '', [{'nonempty': False}]), 'failed')


if __name__ == '__main__':
    unittest.main()
