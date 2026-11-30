# -*- coding: utf-8 -*-
"""阶梯轴零件族：按 直径,长度 分段堆叠拉伸，可选两端倒角。

用法：
    python -X utf8 -B build_shaft.py --section 30,40 --section 20,30 --section 25,30 \
        --end-chamfer 1.5 --out new-dir [--preview]
"""
import argparse
import json
from pathlib import Path
import math
import shutil
import sys
import tempfile

import swlib
from build_gear import require, wrap, section, xy_plane, offset_plane


def add_options(parser):
    parser.add_argument('--section', action='append', required=True,
                        metavar='D,L', help='轴段 直径,长度 mm；按顺序沿 +Z 堆叠，可重复 2–12 次')
    parser.add_argument('--end-chamfer', type=float, default=0, help='两端外圆倒角宽 mm（45°）；0 表示无')
    parser.add_argument('--preview', action='store_true')


def specification(args):
    sections = []
    for item in args.section:
        try:
            d, l = (float(v) for v in item.split(','))
        except ValueError as exc:
            raise ValueError('轴段须为 直径,长度：' + item) from exc
        if not (math.isfinite(d) and math.isfinite(l)):
            raise ValueError('轴段数值须为有限值：' + item)
        if not 2 <= d <= 500 or not 1 <= l <= 2000:
            raise ValueError('直径须在 2–500 mm，长度在 1–2000 mm：' + item)
        sections.append(dict(diameter_mm=d, length_mm=l))
    if not 2 <= len(sections) <= 12:
        raise ValueError('轴段数量须在 2–12')
    chamfer = args.end_chamfer
    if chamfer and not math.isfinite(chamfer):
        raise ValueError('倒角宽须为有限值')
    if chamfer and not 0.5 <= chamfer <= 5:
        raise ValueError('倒角宽须在 0.5–5 mm')
    if chamfer and chamfer >= min(s['diameter_mm'] for s in sections) / 4:
        raise ValueError('倒角宽须小于最小轴段半径的一半')
    total = sum(s['length_mm'] for s in sections)
    volume = sum(math.pi * (s['diameter_mm'] / 2) ** 2 * s['length_mm'] for s in sections)
    return dict(sections=sections, end_chamfer_mm=chamfer, total_length_mm=total,
                expected_volume_mm3=volume)


def verify(raw, spec):
    doc = swlib.model(raw)
    require(doc.ForceRebuild3(False), '重建失败')
    bodies = swlib.bodies(raw)
    require(len(bodies) == 1, f'预期单实体，实际 {len(bodies)}')
    body = bodies[0]
    low = body.GetExtremePoint(0., 0., -1., 0., 0., 0.)
    high = body.GetExtremePoint(0., 0., 1., 0., 0., 0.)
    require(low[0] and high[0], '读取轴向极值失败')
    z0, z1 = low[3] * 1000, high[3] * 1000
    require(abs(z0) < .002 and abs(z1 - spec['total_length_mm']) < .002,
            f'轴向长度不符：{z0:g}–{z1:g}')
    spans = []
    z = 0.0
    for item in spec['sections']:
        spans.append((item['diameter_mm'], z, z + item['length_mm']))
        z += item['length_mm']
    found = []
    for face in swlib.faces(body):
        cyl = swlib.cyl_of(face)
        if cyl and abs(cyl[5]) > .9999 and math.hypot(cyl[0], cyl[1]) < .002:
            fb = [v * 1000 for v in face.GetBox()]
            found.append((round(cyl[6] * 2, 3), round(fb[2], 3), round(fb[5], 3)))
    for idx, (diameter, lo, hi) in enumerate(spans):
        lo_expected = lo + (spec['end_chamfer_mm'] if idx == 0 else 0)
        hi_expected = hi - (spec['end_chamfer_mm'] if idx == len(spans) - 1 else 0)
        match = [f for f in found if abs(f[0] - diameter) < .01
                 and abs(f[1] - lo_expected) < .02 and abs(f[2] - hi_expected) < .02]
        require(match, f'轴段 Ø{diameter:g} L={hi-lo:g} 圆柱面回读缺失：{found}')
    volume = swlib.total_volume(raw)
    require(volume < spec['expected_volume_mm3'] + .01, f'体积异常：{volume:g}')
    return dict(bodies=1, axial_range_mm=[z0, z1], cylinder_faces=found,
                volume_mm3=volume)


def make(sw, native, spec):
    raw = swlib.new_part(sw)
    doc = swlib.model(raw)
    try:
        require(not swlib.bodies(raw), '默认模板必须是无空白零件')
        base = xy_plane(doc)
        z = 0.0
        aux = []
        for i, item in enumerate(spec['sections']):
            plane = base if i == 0 else offset_plane(doc, base, z, f'Shaft_Plane_{i:02d}')
            if i:
                aux.append(plane)

            def circle(manager, tf, diameter=item['diameter_mm']):
                require(manager.CreateCircleByRadius(*tf((0, 0)), diameter / 2000) is not None,
                        '轴段轮廓草图失败')

            profile = section(sw, doc, plane, z, f'Shaft_Profile_{i:02d}', circle)
            doc.ClearSelection2(True)
            require(profile.Select2(False, 0), '选择轴段轮廓失败')
            f = doc.FeatureManager.FeatureExtrusion2(
                True, False, False, 0, 0, item['length_mm'] / 1000, 0.,
                False, False, False, False, 0., 0., False, False, False, False,
                True, True, True, 0, 0., False)
            doc.ClearSelection2(True)
            require(f is not None, f'轴段 {i + 1} 拉伸失败')
            wrap('IFeature', f).Name = f'Shaft_Stage_{i + 1}'
            z += item['length_mm']
        for plane in aux:
            doc.ClearSelection2(True)
            require(plane.Select2(False, 0), '隐藏基准面失败')
            doc.BlankRefGeom()
        chamfer = spec['end_chamfer_mm']
        if chamfer:
            volume = swlib.total_volume(raw)
            for target_z, diameter in ((0.0, spec['sections'][0]['diameter_mm']),
                                       (spec['total_length_mm'],
                                        spec['sections'][-1]['diameter_mm'])):
                body, _ = swlib.main_body(raw)
                edge = None
                for candidate in swlib.edges(body):
                    c = swlib.circle_of(candidate)
                    if (c and abs(c[5]) > .9999 and abs(c[2] - target_z) < .01
                            and abs(c[6] * 2 - diameter) < .01):
                        edge = candidate
                        break
                require(edge is not None, f'端部倒角边 z={target_z:g} 未找到')
                doc.ClearSelection2(True)
                require(swlib.select(edge), '倒角边选择失败')
                before = swlib.total_volume(raw)
                f = doc.FeatureManager.InsertFeatureChamfer(
                    4, 1, chamfer / 1000, math.radians(45), 0., 0., 0., 0.)
                doc.ClearSelection2(True)
                require(f is not None and doc.ForceRebuild3(False), '端部倒角失败')
                require(swlib.total_volume(raw) < before - 1e-6, '端部倒角无去料')
        evidence = verify(raw, spec)
        evidence['end_chamfer_mm'] = chamfer
        doc.ShowNamedView2('*Isometric', 7)
        doc.ViewZoomtofit2()
        swlib.save_as(doc, native)
        return evidence
    finally:
        sw.CloseDoc(swlib.title(doc))


def build(spec, out, preview=False):
    require(not out.exists(), '输出目录已经存在')
    out.parent.mkdir(parents=True, exist_ok=True)
    sw = swlib.app(retries=1)
    names = ['shaft.SLDPRT', 'shaft-report.json'] + (['shaft.png'] if preview else [])
    stage = Path(tempfile.mkdtemp(prefix='.sw-shaft-', dir=out.parent))
    publish = None
    try:
        native = stage / names[0]
        created = make(sw, native, spec)
        with swlib.owned_doc(sw, native) as raw:
            reopened = verify(raw, spec)
            require(abs(created['volume_mm3'] - reopened['volume_mm3']) < 1e-6,
                    '重开后体积变化')
            if preview:
                doc = swlib.model(raw)
                doc.ShowNamedView2('*Isometric', 7)
                doc.ViewZoomtofit2()
                swlib.save_bmp(doc, stage / 'shaft.png')
        report = dict(spec=spec, sw_revision=swlib.revision(sw), creation=created,
                      native_reopen=reopened, files=names,
                      scope='阶梯轴演示；未含键槽/螺纹/热处理验收')
        (stage / names[1]).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
        require(all((stage / n).stat().st_size > 0 for n in names), '发现空输出文件')
        publish = Path(tempfile.mkdtemp(prefix='.sw-shaft-publish-', dir=out.parent))
        for name in names:
            shutil.copyfile(stage / name, publish / name)
        publish.rename(out)
    finally:
        for folder in (stage, publish):
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-shaft-'):
                shutil.rmtree(folder, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_options(parser)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        build(specification(args), Path(args.out).resolve(), preview=args.preview)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f'轴系建模未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
