"""按外形和孔坐标建可编辑的矩形通孔板。"""
import argparse
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile

import swlib
from build_gear import require, section, wrap, xy_plane
from build_spline import extrude


def add_options(parser):
    parser.add_argument('--length', required=True, type=float, help='X 向板长，mm')
    parser.add_argument('--width', required=True, type=float, help='Y 向板宽，mm')
    parser.add_argument('--thickness', required=True, type=float, help='Z 向板厚，mm')
    parser.add_argument('--hole', action='append', default=[], metavar='X,Y,D',
                        help='孔坐标和直径，mm；可重复填写，原点在板左下角')


def specification(args):
    for label, value in (('板长', args.length), ('板宽', args.width), ('厚度', args.thickness)):
        if not math.isfinite(value) or not 0.1 <= value <= 2000:
            raise ValueError(f'{label}须是 0.1–2000 mm 内的有限数值')
    if len(args.hole) > 32:
        raise ValueError('每件最多 32 个孔')
    holes = []
    for item in args.hole:
        try:
            x, y, diameter = map(float, item.split(','))
        except ValueError as exc:
            raise ValueError(f'孔参数须为 X,Y,直径：{item}') from exc
        if not all(map(math.isfinite, (x, y, diameter))) or diameter < 0.1:
            raise ValueError(f'孔坐标须有限，直径至少 0.1 mm：{item}')
        r = diameter / 2
        if min(x, args.length-x, y, args.width-y)-r < 0.05:
            raise ValueError(f'孔与外边之间须至少保留 0.05 mm：{item}')
        if any(math.hypot(x-h['x_mm'], y-h['y_mm'])-r-h['diameter_mm']/2 < 0.05 for h in holes):
            raise ValueError(f'孔与孔之间须至少保留 0.05 mm：{item}')
        holes.append(dict(x_mm=x, y_mm=y, diameter_mm=diameter))
    return dict(length_mm=args.length, width_mm=args.width, thickness_mm=args.thickness,
                holes=holes, expected_volume_mm3=expected_volume(args, holes))


def expected_volume(args, holes):
    return (args.length*args.width - math.fsum(math.pi*(h['diameter_mm']/2)**2 for h in holes)) * args.thickness


def verify(raw, spec):
    doc = swlib.model(raw)
    require(doc.ForceRebuild3(False), '板件重建失败')
    for name in ('Plate_Base', 'Plate_Through_Holes') if spec['holes'] else ('Plate_Base',):
        feature = swlib.find_feature(doc, name)
        require(feature is not None, '缺少原生特征：' + name)
        result = feature.GetErrorCode2(False)
        require((result[0] if isinstance(result, tuple) else result) == 0, f'{name} 错误：{result}')
    bodies = swlib.bodies(raw)
    require(len(bodies) == 1, f'预期单实体，实际 {len(bodies)}')
    body = bodies[0]
    # GetExtremePoint is independent of display tessellation.
    limits = []
    for i, span in enumerate((spec['length_mm'], spec['width_mm'], spec['thickness_mm'])):
        ends = []
        for sign in (-1., 1.):
            direction = [0., 0., 0.]
            direction[i] = sign
            result = body.GetExtremePoint(*direction, 0., 0., 0.)
            require(result[0], '读取板件边界失败')
            ends.append(result[i+1]*1000)
        require(abs(ends[0]) < .002 and abs(ends[1]-span) < .002, f'板件坐标范围异常：{ends}')
        limits.append(ends)

    observed = []
    thickness = spec['thickness_mm']
    for face in swlib.faces(body):
        cylinder = swlib.cyl_of(face)
        if not cylinder:
            continue
        x, y, _, _, _, az, radius = cylinder
        require(abs(az) > .9999, '孔圆柱轴向与板厚方向不一致')
        rims = [edge[2] for e in swlib.edges_of_face(face)
                if (edge := swlib.circle_of(e)) and abs(edge[6]-radius)<.002
                and math.hypot(edge[0]-x, edge[1]-y)<.002]
        require(rims and abs(min(rims)) < .002 and abs(max(rims)-thickness) < .002,
                f'未验证贯通：孔 ({x:g}, {y:g})')
        observed.append(dict(x_mm=x, y_mm=y, diameter_mm=2*radius, rim_z_mm=sorted(rims)))
    remaining = observed[:]
    for hole in spec['holes']:
        matched = [h for h in remaining if all(abs(h[k]-hole[k]) < .002 for k in hole)]
        require(len(matched) == 1, f'孔位置或直径不符：{hole}')
        remaining.remove(matched[0])
    require(not remaining, '发现未指定的圆柱孔特征')
    volume = swlib.total_volume(raw)
    require(math.isclose(volume, spec['expected_volume_mm3'], rel_tol=1e-7, abs_tol=1e-7),
            f'实体体积 {volume:g} mm³ 与解析值 {spec["expected_volume_mm3"]:g} mm³ 不符')
    return dict(bodies=1, limits_mm=limits, through_holes=observed, volume_mm3=volume, feature_errors=0)


def make(sw, path, spec):
    raw = swlib.new_part(sw)
    doc = swlib.model(raw)
    try:
        require(not swlib.bodies(raw), '默认零件模板必须是无实体的空白零件')
        plane = xy_plane(doc)
        length, width, thickness = (spec[k] for k in ('length_mm', 'width_mm', 'thickness_mm'))

        def rectangle(m, t):
            corners = [(0, 0), (length, 0), (length, width), (0, width)]
            for a, b in zip(corners, corners[1:] + corners[:1]):
                require(m.CreateLine(*t(a), *t(b)) is not None, '无法创建矩形轮廓')

        profile = section(sw, doc, plane, 0., 'Plate_Outline', rectangle)
        extrude(doc, profile, thickness, False, 'Plate_Base')
        if spec['holes']:
            def circles(m, t):
                for h in spec['holes']:
                    require(m.CreateCircleByRadius(*t((h['x_mm'], h['y_mm'])), h['diameter_mm']/2000)
                            is not None, '无法创建孔定位草图')
            profile = section(sw, doc, plane, 0., 'Plate_Hole_Locations', circles)
            doc.ClearSelection2(True)
            require(profile.Select2(False, 0), '无法选择孔定位草图')
            feature = doc.FeatureManager.FeatureCut4(True, False, True, 1, 0, .01, .01,
                False, False, False, False, 0., 0., False, False, False, False, False, True,
                True, False, False, False, 0, 0., False, True)
            require(feature is not None, '未创建贯穿切除')
            wrap('IFeature', feature).Name = 'Plate_Through_Holes'
        result = verify(raw, spec)
        doc.ShowNamedView2('*Isometric', 7)
        doc.ViewZoomtofit2()
        swlib.save_as(doc, path)
        return result
    finally:
        sw.CloseDoc(swlib.title(doc))


def build(spec, out, *, drawing_intake=None):
    require(not out.exists(), '输出目录已经存在')
    out.parent.mkdir(parents=True, exist_ok=True)
    sw = swlib.app(retries=1)
    previous = sw.GetCurrentWorkingDirectory()
    names = ('plate.SLDPRT', 'plate-report.json')
    stage = Path(tempfile.mkdtemp(prefix='.sw-plate-', dir=out.parent))
    publish = None
    try:
        path = stage/names[0]
        try:
            print('创建矩形板及通孔切除', flush=True)
            created = make(sw, path, spec)
            with swlib.owned_doc(sw, path) as raw:
                reopened = verify(raw, spec)
        finally:
            restore = previous if previous and Path(previous).is_dir() else str(out.parent)
            if not sw.SetCurrentWorkingDirectory(restore):
                print('警告：未能恢复 SolidWorks 工作目录', file=sys.stderr)
        report = dict(spec=spec, sw_revision=swlib.revision(sw), creation=created, native_reopen=reopened)
        if drawing_intake is not None:
            report['drawing_intake'] = drawing_intake
        (stage/names[1]).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        publish = Path(tempfile.mkdtemp(prefix='.sw-plate-publish-', dir=out.parent))
        for name in names:
            shutil.copyfile(stage/name, publish/name)
        publish.rename(out)
    finally:
        for folder in (stage, publish):
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-plate-'):
                shutil.rmtree(folder, ignore_errors=True)
                if folder.exists():
                    print(f'提示：SolidWorks 保留了临时目录 {folder}', file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_options(parser)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        build(specification(args), Path(args.out).resolve())
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f'板件建模未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
