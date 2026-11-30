# -*- coding: utf-8 -*-
"""法兰零件族：圆盘 + 可选背面轮毂 + 贯通轴孔 + 螺栓孔圈 + 倒角。

用法：
    python -X utf8 -B build_flange.py --diameter 120 --thickness 12 --bore 40 \
        --bolt-count 6 --bolt-circle 90 --bolt-diameter 11 --out new-dir [--preview]
"""
import argparse
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile

import swlib
from build_gear import require, wrap, section, xy_plane


def add_options(parser):
    parser.add_argument('--diameter', type=float, required=True, help='法兰外径 mm')
    parser.add_argument('--thickness', type=float, required=True, help='法兰厚度 mm')
    parser.add_argument('--bore', type=float, required=True, help='中心轴孔直径 mm')
    parser.add_argument('--hub-diameter', type=float, default=0, help='背面轮毂外径 mm；0 表示无')
    parser.add_argument('--hub-length', type=float, default=0, help='轮毂长度 mm')
    parser.add_argument('--bolt-count', type=int, default=0, help='螺栓孔数量 3–12；0 表示无')
    parser.add_argument('--bolt-circle', type=float, default=0, help='螺栓孔分布圆直径 mm')
    parser.add_argument('--bolt-diameter', type=float, default=0, help='螺栓孔直径 mm')
    parser.add_argument('--chamfer', type=float, default=0, help='轴孔两端 45° 倒角宽 mm；0 表示无')
    parser.add_argument('--preview', action='store_true')


def specification(args):
    values = (args.diameter, args.thickness, args.bore, args.hub_diameter,
              args.hub_length, args.bolt_circle, args.bolt_diameter, args.chamfer)
    if not all(math.isfinite(v) and v >= 0 for v in values):
        raise ValueError('尺寸须为非负有限数值')
    if not 10 <= args.diameter <= 2000:
        raise ValueError('外径须在 10–2000 mm')
    if not 1 <= args.thickness <= 300:
        raise ValueError('厚度须在 1–300 mm')
    if not (args.bore + 6 <= args.diameter - 4):
        raise ValueError('轴孔须比外径小 10 mm 以上')
    if bool(args.hub_diameter) != bool(args.hub_length):
        raise ValueError('轮毂外径与长度须同时给出或同时为 0')
    if args.hub_diameter and not (args.bore + 4 <= args.hub_diameter <= args.diameter - 4):
        raise ValueError('轮毂外径须在轴孔与外径之间（各留 4 mm）')
    if args.hub_diameter and not 1 <= args.hub_length <= 100:
        raise ValueError('轮毂长度须在 1–100 mm')
    count = int(args.bolt_count or 0)
    if bool(count) != bool(args.bolt_circle) or (count and not args.bolt_diameter):
        raise ValueError('螺栓孔数量/分布圆/孔径须同时给出或同时为 0')
    if count:
        if not 3 <= count <= 12:
            raise ValueError('螺栓孔数须在 3–12')
        if not 2 <= args.bolt_diameter <= 30:
            raise ValueError('螺栓孔直径须在 2–30 mm')
        ring = args.bolt_circle / 2
        inner = (args.hub_diameter / 2 if args.hub_diameter else args.bore / 2)
        if ring - args.bolt_diameter / 2 < inner + 2:
            raise ValueError('螺栓孔与轴孔/轮毂间须留至少 2 mm')
        if ring + args.bolt_diameter / 2 > args.diameter / 2 - 3:
            raise ValueError('螺栓孔与外缘间须留至少 3 mm')
        if 2 * ring * math.sin(math.pi / count) < args.bolt_diameter + 2:
            raise ValueError('螺栓孔彼此间须留至少 2 mm')
    if args.chamfer and not 0.2 <= args.chamfer <= 5:
        raise ValueError('倒角宽须在 0.2–5 mm')
    return dict(diameter_mm=args.diameter, thickness_mm=args.thickness, bore_mm=args.bore,
                hub=(dict(diameter_mm=args.hub_diameter, length_mm=args.hub_length)
                     if args.hub_diameter else None),
                bolts=(dict(count=count, circle_diameter_mm=args.bolt_circle,
                            diameter_mm=args.bolt_diameter) if count else None),
                chamfer_mm=args.chamfer)


def verify(raw, spec):
    doc = swlib.model(raw)
    require(doc.ForceRebuild3(False), '重建失败')
    bodies = swlib.bodies(raw)
    require(len(bodies) == 1, f'预期单实体，实际 {len(bodies)}')
    body = bodies[0]
    hub_len = spec['hub']['length_mm'] if spec['hub'] else 0.0
    low = body.GetExtremePoint(0., 0., -1., 0., 0., 0.)
    high = body.GetExtremePoint(0., 0., 1., 0., 0., 0.)
    require(low[0] and high[0], '读取轴向极值失败')
    z0, z1 = low[3] * 1000, high[3] * 1000
    require(abs(z0 + hub_len) < .002 and abs(z1 - spec['thickness_mm']) < .002,
            f'轴向范围不符：{z0:g}–{z1:g}')
    outer = []
    for face in swlib.faces(body):
        cyl = swlib.cyl_of(face)
        if cyl and abs(cyl[5]) > .9999 and math.hypot(cyl[0], cyl[1]) < .002:
            fb = [v * 1000 for v in face.GetBox()]
            outer.append((round(cyl[6] * 2, 3), round(fb[2], 3), round(fb[5], 3)))
    require(any(abs(o[0] - spec['diameter_mm']) < .01 for o in outer),
            f'法兰外圆回读缺失：{outer}')
    if spec['hub']:
        require(any(abs(o[0] - spec['hub']['diameter_mm']) < .01 and o[1] < -.01
                    for o in outer), f'轮毂外圆回读缺失：{outer}')
    bolts = spec['bolts']
    bolt_found = []
    if bolts:
        for face in swlib.faces(body):
            cyl = swlib.cyl_of(face)
            if not cyl or abs(cyl[5]) < .9999 or abs(cyl[6] * 2 - bolts['diameter_mm']) > .01:
                continue
            if abs(math.hypot(cyl[0], cyl[1]) - bolts['circle_diameter_mm'] / 2) < .02:
                bolt_found.append(math.degrees(math.atan2(cyl[1], cyl[0])) % 360)
        require(len(bolt_found) == bolts['count'],
                f'螺栓孔圆柱数 {len(bolt_found)}，预期 {bolts["count"]}')
    volume = swlib.total_volume(raw)
    expected = (math.pi * (spec['diameter_mm'] / 2) ** 2 * spec['thickness_mm']
                - math.pi * (spec['bore_mm'] / 2) ** 2
                * (spec['thickness_mm'] + hub_len))
    if spec['hub']:
        expected += math.pi * (spec['hub']['diameter_mm'] / 2) ** 2 * hub_len
    if bolts:
        expected -= (bolts['count'] * math.pi * (bolts['diameter_mm'] / 2) ** 2
                     * spec['thickness_mm'])
    require(volume < expected + .01, f'体积超过理论实心值：{volume:g} vs {expected:g}')
    return dict(bodies=1, axial_range_mm=[z0, z1], cylinders=outer,
                bolt_angles_deg=[round(a, 3) for a in sorted(bolt_found)],
                volume_mm3=volume, expected_solid_volume_mm3=expected)


def make(sw, native, spec):
    raw = swlib.new_part(sw)
    doc = swlib.model(raw)
    try:
        require(not swlib.bodies(raw), '默认模板必须是无空白零件')
        base = xy_plane(doc)

        def draw_disc(manager, tf):
            require(manager.CreateCircleByRadius(*tf((0, 0)),
                                                 spec['diameter_mm'] / 2000) is not None,
                    '法兰轮廓草图失败')

        profile = section(sw, doc, base, 0., 'Flange_Profile', draw_disc)
        doc.ClearSelection2(True)
        require(profile.Select2(False, 0), '选择法兰轮廓失败')
        f = doc.FeatureManager.FeatureExtrusion2(
            True, False, False, 0, 0, spec['thickness_mm'] / 1000, 0.,
            False, False, False, False, 0., 0., False, False, False, False,
            True, True, True, 0, 0., False)
        doc.ClearSelection2(True)
        require(f is not None, '法兰盘拉伸失败')
        wrap('IFeature', f).Name = 'Flange_Disc'

        hub_len = spec['hub']['length_mm'] if spec['hub'] else 0.0
        if spec['hub']:
            def draw_hub(manager, tf):
                require(manager.CreateCircleByRadius(*tf((0, 0)),
                                                     spec['hub']['diameter_mm'] / 2000) is not None,
                        '轮毂轮廓草图失败')

            hub_profile = section(sw, doc, base, 0., 'Flange_Hub_Profile', draw_hub)
            doc.ClearSelection2(True)
            require(hub_profile.Select2(False, 0), '选择轮毂轮廓失败')
            before = swlib.total_volume(raw)
            f = doc.FeatureManager.FeatureExtrusion2(
                True, False, True, 0, 0, hub_len / 1000, 0., False, False, False, False,
                0., 0., False, False, False, False, True, True, True, 0, 0., False)
            doc.ClearSelection2(True)
            require(f is not None, '轮毂凸台未创建')
            wrap('IFeature', f).Name = 'Flange_Hub'
            added = swlib.total_volume(raw) - before
            require(math.isclose(added, math.pi * (spec['hub']['diameter_mm'] / 2) ** 2
                                 * hub_len, rel_tol=1e-4), '轮毂加料量不符')

        def draw_bore(manager, tf):
            require(manager.CreateCircleByRadius(*tf((0, 0)),
                                                 spec['bore_mm'] / 2000) is not None,
                    '轴孔草图失败')

        bore_profile = section(sw, doc, base, 0., 'Flange_Bore_Profile', draw_bore)
        doc.ClearSelection2(True)
        require(bore_profile.Select2(False, 0), '选择轴孔轮廓失败')
        before = swlib.total_volume(raw)
        sd_flag = not bool(hub_len)
        f = doc.FeatureManager.FeatureCut4(sd_flag, False, True, 9, 0 if sd_flag else 9,
            .01, .01, False, False, False, False, 0., 0., False, False, False, False, False,
            True, True, False, False, False, 0, 0., False, True)
        doc.ClearSelection2(True)
        require(f is not None, '轴孔切除未创建')
        wrap('IFeature', f).Name = 'Flange_Bore'
        removed = before - swlib.total_volume(raw)
        ideal = math.pi * (spec['bore_mm'] / 2) ** 2 * (spec['thickness_mm'] + hub_len)
        require(math.isclose(removed, ideal, rel_tol=1e-4), '轴孔去料量不符')

        bolts = spec['bolts']
        if bolts:
            def draw_bolts(manager, tf):
                for i in range(bolts['count']):
                    angle = 2 * math.pi * i / bolts['count']
                    require(manager.CreateCircleByRadius(
                        *tf((bolts['circle_diameter_mm'] / 2 * math.cos(angle),
                             bolts['circle_diameter_mm'] / 2 * math.sin(angle))),
                        bolts['diameter_mm'] / 2000) is not None, f'螺栓孔 {i + 1} 草图失败')

            bolt_profile = section(sw, doc, base, 0., 'Flange_Bolts_Profile', draw_bolts)
            doc.ClearSelection2(True)
            require(bolt_profile.Select2(False, 0), '选择螺栓孔轮廓失败')
            before = swlib.total_volume(raw)
            f = None
            for sd_, t1_, t2_ in ((sd_flag, 9, 0 if sd_flag else 9), (False, 9, 9), (True, 9, 0)):
                doc.ClearSelection2(True)
                if not bolt_profile.Select2(False, 0):
                    raise RuntimeError('无法选择螺栓孔轮廓')
                f = doc.FeatureManager.FeatureCut4(sd_, False, True, t1_, t2_, .01, .01,
                    False, False, False, False, 0., 0., False, False, False, False, False,
                    True, True, False, False, False, 0, 0., False, True)
                doc.ClearSelection2(True)
                if f is not None:
                    break
            require(f is not None, '螺栓孔切除未创建')
            wrap('IFeature', f).Name = 'Flange_Bolts'
            removed = before - swlib.total_volume(raw)
            ideal = (bolts['count'] * math.pi * (bolts['diameter_mm'] / 2) ** 2
                     * spec['thickness_mm'])
            require(math.isclose(removed, ideal, rel_tol=1e-4), '螺栓孔去料量不符')

        if spec['chamfer_mm']:
            targets = [(spec['bore_mm'] / 2, -hub_len),
                       (spec['bore_mm'] / 2, spec['thickness_mm'])]
            if spec['hub']:
                targets.append((spec['hub']['diameter_mm'] / 2, -hub_len))
            for i, (r_target, z_target) in enumerate(targets):
                body, _ = swlib.main_body(raw)
                edge = None
                for candidate in swlib.edges(body):
                    c = swlib.circle_of(candidate)
                    if (c and abs(c[5]) > .9999 and abs(c[6] - r_target) < .01
                            and abs(c[2] - z_target) < .01):
                        edge = candidate
                        break
                require(edge is not None, f'倒角边 {i + 1} 未找到')
                doc.ClearSelection2(True)
                require(swlib.select(edge), '倒角边选择失败')
                before = swlib.total_volume(raw)
                f = doc.FeatureManager.InsertFeatureChamfer(
                    4, 1, spec['chamfer_mm'] / 1000, math.radians(45), 0., 0., 0., 0.)
                doc.ClearSelection2(True)
                require(f is not None and doc.ForceRebuild3(False), '倒角失败')
                require(swlib.total_volume(raw) < before - 1e-6, '倒角无去料')
        evidence = verify(raw, spec)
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
    names = ['flange.SLDPRT', 'flange-report.json'] + (['flange.png'] if preview else [])
    stage = Path(tempfile.mkdtemp(prefix='.sw-flange-', dir=out.parent))
    publish = None
    try:
        native = stage / names[0]
        created = make(sw, native, spec)
        with swlib.owned_doc(sw, native) as raw:
            reopened = verify(raw, spec)
            require(abs(created['volume_mm3'] - reopened['volume_mm3']) < 1e-6, '重开后体积变化')
            if preview:
                doc = swlib.model(raw)
                doc.ShowNamedView2('*Isometric', 7)
                doc.ViewZoomtofit2()
                swlib.save_bmp(doc, stage / 'flange.png')
        report = dict(spec=spec, sw_revision=swlib.revision(sw), creation=created,
                      native_reopen=reopened, files=names,
                      scope='法兰演示；未含密封面/配合公差验收')
        (stage / names[1]).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
        require(all((stage / n).stat().st_size > 0 for n in names), '发现空输出文件')
        publish = Path(tempfile.mkdtemp(prefix='.sw-flange-publish-', dir=out.parent))
        for name in names:
            shutil.copyfile(stage / name, publish / name)
        publish.rename(out)
    finally:
        for folder in (stage, publish):
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-flange-'):
                shutil.rmtree(folder, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_options(parser)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        build(specification(args), Path(args.out).resolve(), preview=args.preview)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f'法兰建模未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
