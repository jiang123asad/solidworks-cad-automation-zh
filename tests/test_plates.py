import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import cad_assistant


class PlateTests(unittest.TestCase):
    def plan(self, destination, *options):
        cli = ['板件', '--length', '120', '--width', '80', '--thickness', '12',
               '--out', str(destination), '--plan']
        return cad_assistant.build_plan(cad_assistant.parser().parse_args(cli + list(options)))

    def test_plan_uses_xy_coordinates_and_explicit_mm(self):
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / '样件'
            plan = self.plan(destination, '--hole', '25,25,8', '--hole', '90,52,12')
            geometry = plan['plate_geometry']
            self.assertEqual(geometry['holes'], [
                dict(x_mm=25, y_mm=25, diameter_mm=8),
                dict(x_mm=90, y_mm=52, diameter_mm=12),
            ])
            self.assertAlmostEqual(geometry['expected_volume_mm3'], (120*80-52*math.pi)*12)
            self.assertEqual([Path(p).name for p in plan['expected_outputs']],
                             ['plate.SLDPRT', 'plate-report.json'])
            self.assertFalse(destination.exists())

    def test_plan_rejects_open_boundary_and_overlapping_holes(self):
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / '样件'
            for holes in (('5,12,10',), ('25,25,8', '28,25,8'), ('nan,25,8',)):
                with self.subTest(holes=holes), self.assertRaises(ValueError):
                    self.plan(destination, *(a for h in holes for a in ('--hole', h)))
            self.assertFalse(destination.exists())
