import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

import cad_assistant
import drawing_intake


class DrawingIntakeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out = self.dir/'new'
        self.source = self.dir/'plate.pdf'
        self.source.write_bytes(b'drawing fingerprint fixture (not a PDF parser test)')
        self.spec = self.dir/'intake.json'
        self.record = json.loads((ROOT/'references/drawing-intake.example.json').read_text(encoding='utf-8'))
        self.record['source']['sha256'] = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.args = ['图纸建模', str(self.spec), '--source', str(self.source),
                     '--out', str(self.out), '--reports', str(self.dir/'tasks'), '--plan']

    def save(self):
        self.spec.write_text(json.dumps(self.record), encoding='utf-8')

    def plan(self):
        self.save()
        return cad_assistant.build_plan(cad_assistant.parser().parse_args(self.args))

    def test_plan_keeps_evidence_and_does_not_start_cad_or_write(self):
        self.save()
        with patch('cad_assistant.run_plan', side_effect=AssertionError('unexpected runtime')):
            with patch('builtins.print') as output:
                self.assertEqual(cad_assistant.main(self.args), 0)
        plan = json.loads(output.call_args.args[0])
        geometry = plan['drawing-intake_geometry']
        self.assertEqual(geometry['manifest'], self.record)
        self.assertEqual(geometry['nominal']['holes'][1], dict(x_mm=90., y_mm=52., diameter_mm=12.))
        self.assertEqual(plan['inputs'], list(map(str, (self.spec, self.source))))
        self.assertEqual(cad_assistant.classify_result(plan, 0, '', [{'nonempty': True}]), 'review_required')
        self.assertFalse(self.out.exists())
        self.assertFalse((self.dir/'tasks').exists())

    def test_changed_source_or_manifest_is_rejected(self):
        plan = self.plan()
        approved = plan['drawing-intake_geometry']['manifest_sha256']
        self.source.write_bytes(b'another revision')
        with self.assertRaisesRegex(ValueError, '原图 SHA-256'):
            self.plan()
        self.spec.write_bytes(self.spec.read_bytes() + b'\n')
        with self.assertRaisesRegex(ValueError, '预检后发生变更'):
            drawing_intake.read_intake(self.spec, self.source, approved)

    def test_reference_or_unreadable_measurement_does_not_drive_geometry(self):
        for status in ('reference', 'ambiguous', 'missing'):
            with self.subTest(status=status):
                self.record['outline']['thickness']['status'] = status
                with self.assertRaisesRegex(ValueError, '板厚尚未确认'):
                    self.plan()

    def test_wrong_unit_or_datum_is_not_used(self):
        self.record['units']['value'] = 'in'
        with self.assertRaisesRegex(ValueError, '毫米单位'):
            self.plan()
        self.record['units']['value'] = 'mm'
        self.record['datum']['value'] = 'upper_right'
        with self.assertRaisesRegex(ValueError, '左下角'):
            self.plan()

    def test_hole_count_and_specific_feature_type_are_checked(self):
        self.record['scope']['value'] = 3
        with self.assertRaisesRegex(ValueError, '孔明细数量'):
            self.plan()
        self.record['scope']['value'] = 2
        self.record['holes'][0]['kind']['value'] = 'blind'
        with self.assertRaisesRegex(ValueError, '圆通孔'):
            self.plan()

    def test_unknown_features_or_blockers_fail_closed(self):
        self.record['slot'] = {'width': 4}
        with self.assertRaisesRegex(ValueError, 'slot'):
            self.plan()
        del self.record['slot']
        self.record['blockers'] = ['剖视图上凸台高度看不清']
        with self.assertRaisesRegex(ValueError, '凸台高度'):
            self.plan()
        self.assertFalse(self.out.exists())

    def test_bad_dimensions_and_duplicate_fields_are_refused(self):
        self.record['holes'][0]['x']['value'] = True
        with self.assertRaisesRegex(ValueError, '有限毫米数值'):
            self.plan()
        self.record['holes'][0]['x']['value'] = 2
        with self.assertRaisesRegex(ValueError, '孔与外边'):
            self.plan()
        self.record['holes'][0]['x']['value'] = 25
        self.save()
        data = self.spec.read_text(encoding='utf-8').replace('"value": 120', '"value": 120, "value": 130')
        self.spec.write_text(data, encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '重复字段'):
            drawing_intake.read_intake(self.spec, self.source)
