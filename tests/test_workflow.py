import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import cad_assistant


class WorkflowTests(unittest.TestCase):
    def test_plate_drawing_plan_checks_inputs_and_lists_each_hole_dimension(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            model, report, template = (root/n for n in ('m.sldprt','report.json','a3.drwdot'))
            model.touch()
            template.touch()
            spec = dict(length_mm=120, width_mm=80, thickness_mm=12, holes=[
                dict(x_mm=25, y_mm=25, diameter_mm=8), dict(x_mm=90, y_mm=52, diameter_mm=12)])
            report.write_text(json.dumps(dict(spec=spec)), encoding='utf-8')
            out = root/'drawing'
            args = cad_assistant.parser().parse_args(['板件出图',str(model),'--plate-report',str(report),
                   '--template',str(template),'--out',str(out),'--plan'])
            plan = cad_assistant.build_plan(args)
            self.assertEqual(plan['inputs'],list(map(str,(model,report,template))))
            self.assertEqual(len(plan['plate-drawing_geometry']),9)
            self.assertEqual(plan['plate-drawing_geometry']['hole_2_y'],52)
            self.assertEqual(cad_assistant.classify_result(plan,0,'',[{'nonempty':True}]),
                             'review_required')
            spec['holes'][0]['x_mm'] = 2
            report.write_text(json.dumps(dict(spec=spec)),encoding='utf-8')
            with self.assertRaises((RuntimeError,ValueError)):
                cad_assistant.build_plan(args)
            self.assertFalse(out.exists())

    def test_assembly_plan_accepts_saved_assembly_only(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for name in ('part.SLDPRT','assy.SLDASM'):
                source = root/name
                source.touch()
                args = cad_assistant.parser().parse_args(['装配检查',str(source),'--out',
                       str(root/'check'),'--plan'])
                if name.startswith('part'):
                    with self.assertRaises(ValueError):
                        cad_assistant.build_plan(args)
                else:
                    plan=cad_assistant.build_plan(args)
                    self.assertEqual(Path(plan['expected_outputs'][0]).name,'assembly-check.json')
                    self.assertEqual(cad_assistant.classify_result(plan,0,'',[{'nonempty':True}]),
                                     'review_required')
