# -*- coding: utf-8 -*-
"""L 形支架零件族：底板 + 立板 + 四个安装孔（2×竖直 + 2×水平）。

用法：
    python -X utf8 -B build_bracket.py --base-length 80 --base-width 60 \
        --thickness 8 --wall-height 70 --hole-diameter 9 --out new-dir [--preview]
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
    parser.add_argument('--base-length', type=float, required=True, help='底板 X 向长度 mm')
    parser.add_argument('--base-width', type=float, required=True, help='底板 Y 向宽度 mm')
    parser.add_argument('--thickness', type=float, required=True, help='板厚 mm（底板与立板同厚）')
    parser.add_argument('--wall-height', type=float, required=True, help='立板总高 mm（含底板厚）')
    parser.add_argument('--hole-diameter', type=float, required=True, help='安装孔直径 mm')
    parser.add_argument('--preview', action='store_true')


def specification(args):
    for label, v, lo, hi in (('底板长度', args.base_length, 10, 1500),
                             ('底板宽度', args.base_width, 10, 1500),
                             ('板厚', args.thickness, 1, 80),
                             ('立板总高', args.wall_height, 5, 800),
                             ('孔直径', args.hole_diameter, 1, 30)):
        if not math.isfinite(v) or not lo <= v <= hi:
            raise ValueError(f'{label}须在 {lo}–{hi} mm')
    t = args.thickness
    if args.wall_height <= t + 2:
        raise ValueError('立板总高须比板厚大 2 mm 以上')
    if args.base_length < t * 3 or args.base_width < t * 3:
        raise ValueError('底板尺寸须至少为厚度的 3 倍')
    d = args.hole_diameter
    holes = dict(base=[(args.base_length * 0.75, args.base_width / 4),
                       (args.base_length * 0.75, args.base_width * 3 / 4)],
                 wall=[(t + (args.wall_height - t) / 2, args.base_width / 4),
                       (t + (args.wall_height - t) / 2, args.base_width * 3 / 4)])
    for (x, y) in holes['base']:
        if not (d + 2 <= x <= args.base_length - d / 2 - 2
                and d / 2 + 2 <= y <= args.base_width - d / 2 - 2):
            raise ValueError('底板孔与外边距离不足')
    for (z, y) in holes['wall']:
        if not (t + d / 2 + 2 <= z <= args.wall_height - d / 2 - 2):
            raise ValueError('立板孔与边距离不足（检查立板高度/孔直径）')
    solid = (args.base_length * args.base_width * t
             + t * args.base_width * (args.wall_height - t))
    removed = 4 * math.pi * (d / 2) ** 2 * t
    return dict(base_length_mm=args.base_length, base_width_mm=args.base_width,
                thickness_mm=t, wall_height_mm=args.wall_height,
                hole_diameter_mm=d, holes=holes,
                expected_volume_mm3=solid - removed)


def verify(raw, spec):
    doc = swlib.model(raw)
    require(doc.ForceRebuild3(False), '重建失败')
    bodies = swlib.bodies(raw)
    require(len(bodies) == 1, f'预期单实体，实际 {len(bodies)}')
    body = bodies[0]
    ext = []
    for i in range(3):
        lo = hi = None
        for sign in (-1.0, 1.0):
            dv = [0.0, 0.0, 0.0]
            dv[i] = sign
            r = body.GetExtremePoint(*dv, 0.0, 0.0, 0.0)
            require(r[0], '读取包围盒失败')
            if sign < 0:
                lo = r[i + 1] * 1000
            else:
                hi = r[i + 1] * 1000
        ext.append((round(lo, 3), round(hi, 3)))
    expected = ((0.0, spec['base_length_mm']), (0.0, spec['base_width_mm']),
                (0.0, spec['wall_height_mm']))
    for (lo, hi), (elo, ehi) in zip(ext, expected):
        require(abs(lo - elo) < .002 and abs(hi - ehi) < .002,
                f'包围盒不符：{ext} vs {expected}')
    d = spec['hole_diameter_mm']
    z_hits, x_hits = [], []
    for face in swlib.faces(body):
        cyl = swlib.cyl_of(face)
        if not cyl or abs(cyl[6] * 2 - d) > .01:
            continue
        if abs(cyl[5]) > .9999:
            z_hits.append((round(cyl[0], 3), round(cyl[1], 3)))
        elif abs(cyl[3]) > .9999:
            x_hits.append((round(cyl[1], 3), round(cyl[2], 3)))
    want_base = sorted((round(x, 3), round(y, 3)) for x, y in spec['holes']['base'])
    want_wall = sorted((round(y, 3), round(z, 3)) for z, y in spec['holes']['wall'])
    require(sorted(set(z_hits)) == want_base, f'底板孔位置不符：{sorted(set(z_hits))}')
    require(sorted(set(x_hits)) == want_wall, f'立板孔位置不符：{sorted(set(x_hits))}')
    volume = swlib.total_volume(raw)
    require(math.isclose(volume, spec['expected_volume_mm3'], rel_tol=2e-4),
            f'体积 {volume:g} 与解析 {spec["expected_volume_mm3"]:g} 不符')
    return dict(bodies=1, bbox_mm=ext, base_holes=want_base, wall_holes=want_wall,
                volume_mm3=volume)


def make(sw, native, spec):
    raw = swlib.new_part(sw)
    doc = swlib.model(raw)
    try:
        require(not swlib.bodies(raw), '默认模板必须是无空白零件')
        base = xy_plane(doc)
        t = spec['thickness_mm']

        def draw_base(manager, tf):
            require(manager.CreateCornerRectangle(
                *tf((0, 0)), *tf((spec['base_length_mm'], spec['base_width_mm']))) is not None,
                '底板轮廓草图失败')

        profile = section(sw, doc, base, 0., 'Bracket_Base_Profile', draw_base)
        doc.ClearSelection2(True)
        require(profile.Select2(False, 0), '选择底板轮廓失败')
        f = doc.FeatureManager.FeatureExtrusion2(
            True, False, False, 0, 0, t / 1000, 0., False, False, False, False,
            0., 0., False, False, False, False, True, True, True, 0, 0., False)
        doc.ClearSelection2(True)
        require(f is not None, '底板拉伸失败')
        wrap('IFeature', f).Name = 'Bracket_Base'

        def draw_wall(manager, tf):
            require(manager.CreateCornerRectangle(
                *tf((0, 0)), *tf((t, spec['base_width_mm']))) is not None,
                '立板轮廓草图失败')

        from build_gear import offset_plane
        wall_plane = offset_plane(doc, base, t, 'Bracket_Wall_Plane')
        wall_profile = section(sw, doc, wall_plane, t, 'Bracket_Wall_Profile', draw_wall)
        doc.ClearSelection2(True)
        require(wall_profile.Select2(False, 0), '选择立板轮廓失败')
        f = doc.FeatureManager.FeatureExtrusion2(
            True, False, False, 0, 0, (spec['wall_height_mm'] - t) / 1000, 0.,
            False, False, False, False, 0., 0., False, False, False, False,
            True, True, True, 0, 0., False)
        doc.ClearSelection2(True)
        require(f is not None, '立板拉伸失败')
        wrap('IFeature', f).Name = 'Bracket_Wall'
        doc.ClearSelection2(True)
        require(wall_plane.Select2(False, 0), '隐藏立板基准面失败')
        doc.BlankRefGeom()
        doc.ClearSelection2(True)

        d = spec['hole_diameter_mm']

        def draw_base_holes(manager, tf):
            for x, y in spec['holes']['base']:
                require(manager.CreateCircleByRadius(*tf((x, y)), d / 2000) is not None,
                        '底板孔草图失败')

        base_holes = section(sw, doc, base, 0., 'Bracket_BaseHoles_Profile', draw_base_holes)
        doc.ClearSelection2(True)
        require(base_holes.Select2(False, 0), '选择底板孔轮廓失败')
        f = doc.FeatureManager.FeatureCut4(True, False, True, 9, 0, .01, .01, False, False,
            False, False, 0., 0., False, False, False, False, False, True, True, False,
            False, False, 0, 0., False, True)
        doc.ClearSelection2(True)
        require(f is not None, '底板孔切除失败')
        wrap('IFeature', f).Name = 'Bracket_BaseHoles'

        # 立板孔沿 X 向：在右视基准面（X=0）的模型坐标上自建 YZ 草图。
        from build_gear import doubles
        yz_plane = swlib.find_plane(doc, '右视基准面')
        require(yz_plane is not None, '默认模板缺少右视基准面')
        doc.ClearSelection2(True)
        require(yz_plane.Select2(False, 0), '选择右视基准面失败')
        manager = doc.SketchManager
        manager.InsertSketch(True)
        active = wrap('ISketch', manager.ActiveSketch)
        require(active is not None, '未进入 YZ 草图')
        xf = active.ModelToSketchTransform
        math_util = wrap('IMathUtility', sw.GetMathUtility())

        def yz_point(y_mm, z_mm):
            p = wrap('IMathPoint', math_util.CreatePoint(
                doubles((0.0, y_mm / 1000, z_mm / 1000))))
            return wrap('IMathPoint', p.MultiplyTransform(xf)).ArrayData

        manager.AddToDB = True
        try:
            for z_hole, y_hole in spec['holes']['wall']:
                require(manager.CreateCircleByRadius(*yz_point(y_hole, z_hole),
                                                     d / 2000) is not None,
                        '立板孔草图失败')
        finally:
            manager.AddToDB = False
            manager.InsertSketch(True)
        wall_holes = swlib.last_sketch(doc)
        require(wall_holes is not None, '立板孔草图特征缺失')
        f = None
        for sd_, dir_ in ((False, True), (False, False), (True, True)):
            doc.ClearSelection2(True)
            if not wall_holes.Select2(False, 0):
                raise RuntimeError('无法选择立板孔轮廓')
            f = doc.FeatureManager.FeatureCut4(sd_, False, dir_, 9, 9 if not sd_ else 0,
                .01, .01, False, False, False, False, 0., 0., False, False, False, False,
                False, True, True, False, False, False, 0, 0., False, True)
            doc.ClearSelection2(True)
            if f is not None:
                break
        require(f is not None, '立板孔切除失败')
        wrap('IFeature', f).Name = 'Bracket_WallHoles'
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
    names = ['bracket.SLDPRT', 'bracket-report.json'] + (['bracket.png'] if preview else [])
    stage = Path(tempfile.mkdtemp(prefix='.sw-bracket-', dir=out.parent))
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
                swlib.save_bmp(doc, stage / 'bracket.png')
        report = dict(spec=spec, sw_revision=swlib.revision(sw), creation=created,
                      native_reopen=reopened, files=names,
                      scope='L 支架演示（固定两孔位模式）；未含筋/拔模/公差验收')
        (stage / names[1]).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
        require(all((stage / n).stat().st_size > 0 for n in names), '发现空输出文件')
        publish = Path(tempfile.mkdtemp(prefix='.sw-bracket-publish-', dir=out.parent))
        for name in names:
            shutil.copyfile(stage / name, publish / name)
        publish.rename(out)
    finally:
        for folder in (stage, publish):
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-bracket-'):
                shutil.rmtree(folder, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_options(parser)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        build(specification(args), Path(args.out).resolve(), preview=args.preview)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f'支架建模未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
