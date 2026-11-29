"""Build and verify a native gear demonstration part in a new SolidWorks document."""
import argparse
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile

import swlib
from gear_profile import GearSpec, contour, dimensions, stations, summary


def add_options(parser):
    parser.add_argument('kind', choices=('helical', 'bevel', '斜齿', '直齿锥'))
    parser.add_argument('--module', type=float, required=True, help='斜齿法向模数 / 直齿锥大端模数，mm')
    parser.add_argument('--teeth', type=int, required=True, help='本件齿数')
    parser.add_argument('--width', type=float, required=True, help='斜齿轴向齿宽 / 锥齿沿节锥母线齿宽，mm')
    parser.add_argument('--bore', type=float, required=True, help='贯通轴孔直径，mm')
    parser.add_argument('--pressure', type=float, default=20, help='压力角，度；默认 20')
    parser.add_argument('--helix', type=float, default=0, help='斜齿带符号的螺旋角，度')
    parser.add_argument('--mate-teeth', type=int, default=0, help='直齿锥的配对齿数；只生成当前单件')
    parser.add_argument('--step', action='store_true', help='同时导出 STEP')
    parser.add_argument('--preview', action='store_true', help='同时保存等轴 PNG，需要 Pillow')


def spec_from(args):
    kind = {'斜齿': 'helical', '直齿锥': 'bevel'}.get(args.kind, args.kind)
    return GearSpec(kind, args.module, args.teeth, args.width, args.bore,
                    args.pressure, args.helix, args.mate_teeth)


def output_names(spec, args):
    return ([spec.kind + '.SLDPRT'] + ([spec.kind + '.step'] if args.step else [])
            + ([spec.kind + '.png'] if args.preview else []) + ['gear-report.json'])


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def wrap(name, value):
    return swlib.wrap(getattr(swlib.mod(), name), value)


def doubles(data):
    from win32com.client import VARIANT
    import pythoncom
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, list(data))


def xy_plane(doc):
    for kind, name, level in swlib.walk_features(doc):
        if kind != 'RefPlane' or level != 0:
            continue
        feature = swlib.find_feature(doc, name)
        transform = wrap('IRefPlane', feature.GetSpecificFeature2()).Transform
        a = wrap('IMathTransform', transform).ArrayData
        if abs(a[8] - 1) < 1e-9 and max(map(abs, a[9:12])) < 1e-9:
            return feature
    raise RuntimeError('默认零件模板没有法向 +Z 且经过原点的 XY 基准面')


def offset_plane(doc, base, z, name):
    doc.ClearSelection2(True)
    require(base.Select2(False, 0), '选择 XY 基准面失败')
    plane = doc.FeatureManager.InsertRefPlane(8, z / 1000, 0, 0., 0, 0.)
    require(plane is not None, '创建偏置基准面失败')
    candidates = [n for t, n, depth in swlib.walk_features(doc) if t == 'RefPlane' and depth == 0]
    feature = swlib.find_feature(doc, candidates[-1])
    feature.Name = name
    return feature


def section(sw, doc, plane, z, name, draw):
    doc.ClearSelection2(True)
    require(plane.Select2(False, 0), '选择草图基准面失败')
    manager = doc.SketchManager
    manager.InsertSketch(True)
    active = manager.ActiveSketch
    require(active is not None, '未进入二维草图')
    old = manager.AddToDB
    try:
        xf = wrap('ISketch', active).ModelToSketchTransform
        math_util = wrap('IMathUtility', sw.GetMathUtility())

        def transform(x, y):
            p = wrap('IMathPoint', math_util.CreatePoint(doubles((x, y, z / 1000))))
            return wrap('IMathPoint', p.MultiplyTransform(xf)).ArrayData

        a, b, c = transform(0, 0), transform(1, 0), transform(0, 1)
        require(max(abs(p[2]) for p in (a, b, c)) < 1e-8, '草图平面与模型轴向定位不一致')

        def to_sketch(pt):
            x, y = pt[0] / 1000, pt[1] / 1000
            return (a[0] + (b[0] - a[0]) * x + (c[0] - a[0]) * y,
                    a[1] + (b[1] - a[1]) * x + (c[1] - a[1]) * y, 0.)

        manager.AddToDB = True
        draw(manager, to_sketch)
    finally:
        try:
            manager.AddToDB = old
        finally:
            manager.InsertSketch(True)
    feature = swlib.last_sketch(doc)
    require(feature is not None, '退出草图后未取得特征')
    feature.Name = name
    return feature


def draw_contour(manager, transform, spec, d, scale, phase):
    for typ, points in contour(spec, d, scale, phase):
        coords = [v for point in points for v in transform(point)]
        if typ == 'line':
            entity = manager.CreateLine(*coords)
        elif typ == 'arc':
            entity = manager.Create3PointArc(*coords)
        else:
            entity = manager.CreateSpline2(doubles(coords), False)
        require(entity is not None, f'创建齿廓 {typ} 失败')


def twist_sweep(doc, profile, d):
    doc.ClearSelection2(True)
    manager = doc.SketchManager
    manager.Insert3DSketch(True)
    require(manager.ActiveSketch is not None, '未进入三维路径草图')
    old = manager.AddToDB
    try:
        manager.AddToDB = True
        require(manager.CreateLine(0., 0., 0., 0., 0., d['axial_width_mm'] / 1000) is not None,
                '轴向扫掠路径创建失败')
    finally:
        try:
            manager.AddToDB = old
        finally:
            manager.Insert3DSketch(True)
    names = [n for t, n, lev in swlib.walk_features(doc) if t == '3DProfileFeature' and lev == 0]
    require(names, '缺少扫掠路径特征')
    path = swlib.find_feature(doc, names[-1])
    path.Name = 'Gear_Axis_Path'
    doc.ClearSelection2(True)
    require(profile.Select2(False, 1) and path.Select2(True, 4), '选择扫掠截面或路径失败')
    # swTwistControlConstantTwistAlongPath = 8, sweep profile (not circular-profile mode).
    twist = d['twist_deg']
    feature = doc.FeatureManager.InsertProtrusionSwept4(False, False, 8, False, False, 0, 0,
        False, 0., 0., 0, 0, True, False, True, math.radians(abs(twist)),
        True, False, 0., 0)
    if feature is not None and twist < 0:
        # A negative InsertProtrusionSwept4 angle alone did not reverse the
        # solid in SW2026 SP1.1. Set direction after creation and verify geometry.
        feature = wrap('IFeature', feature)
        data = wrap('ISweepFeatureData', feature.GetDefinition())
        require(data.AccessSelections(doc, None), '无法访问扫掠定义以设置左旋')
        updated = False
        try:
            data.D1ReverseTwistDir = True
            updated = feature.ModifyDefinition(data, doc, None)
            require(updated, '无法修改扫掠旋向')
        finally:
            if not updated:
                data.ReleaseSelectionAccess()
    return feature


def verify(raw, spec, d):
    doc = swlib.model(raw)
    require(doc.ForceRebuild3(False), 'SolidWorks 重建失败')
    bodies = swlib.bodies(raw)
    require(len(bodies) == 1, f'预期 1 个实体，实际 {len(bodies)}')
    for name in ('Gear_Twist' if spec.kind == 'helical' else 'Gear_Loft', 'Gear_Bore'):
        feature = swlib.find_feature(doc, name)
        require(feature is not None, '缺少特征：' + name)
        result = feature.GetErrorCode2(False)
        require((result[0] if isinstance(result, tuple) else result) == 0, f'{name} 错误：{result}')

    expected_z = d['axial_width_mm']
    low = bodies[0].GetExtremePoint(0., 0., -1., 0., 0., 0.)
    high = bodies[0].GetExtremePoint(0., 0., 1., 0., 0., 0.)
    require(low[0] and high[0], '无法读取实体轴向极值')
    z_min, z_max = low[3] * 1000, high[3] * 1000
    require(abs(z_min) < .002 and abs(z_max - expected_z) < .002,
            f'轴向齿宽回读不符：{z_min:g} 到 {z_max:g}，预期 0 到 {expected_z:g} mm')
    bore, bore_rims = [], []
    for face in swlib.faces(bodies[0]):
        cyl = swlib.cyl_of(face)
        if (cyl and abs(cyl[5]) > .9999 and math.hypot(cyl[0], cyl[1]) < .002
                and abs(cyl[6] * 2 - spec.bore) < .002):
            rims = []
            for edge in swlib.edges_of_face(face):
                circ = swlib.circle_of(edge)
                if circ and abs(2 * circ[6] - spec.bore) < .002:
                    rims.append(circ[2])
                else:
                    params = wrap('ICurveParamData', edge.GetCurveParams3())
                    endpoints = (params.StartPoint, params.EndPoint)
                    if abs(endpoints[0][2] - endpoints[1][2]) < 1e-7:
                        rims.append(endpoints[0][2] * 1000)
            bore.append(cyl[6] * 2)
            bore_rims.extend(rims)
    require(bore_rims and abs(min(bore_rims) - z_min) < .002 and abs(max(bore_rims) - z_max) < .002,
            f'中心轴孔圆柱数={len(bore)}，圆边位置={bore_rims}，未验证贯通')

    # Verify tooth count and angular phase at both end faces from tooth tip arcs.
    target = [(0., d['tip_radius_mm'], 0.),
              (expected_z, d['tip_radius_mm'] * d['end_scale'], d['twist_deg'])]
    teeth = [[] for _ in target]
    outer_edges = []
    for edge in swlib.edges(bodies[0]):
        circ = swlib.circle_of(edge)
        if not circ or math.hypot(circ[0], circ[1]) > .002 or abs(circ[5]) < .9999:
            outer_edges.append(edge)
            continue
        for i, (z, r, _) in enumerate(target):
            if abs(circ[2] - z) > .002 or abs(circ[6] - r) > .002:
                continue
            start, end = edge.GetStartVertex(), edge.GetEndVertex()
            require(start is not None and end is not None, '齿顶边意外成整圆')
            a, b = (wrap('IVertex', vertex).GetPoint() for vertex in (start, end))
            teeth[i].append((math.atan2(a[1] + b[1], a[0] + b[0]), circ[2], 2 * circ[6]))

    checks = []
    for samples, (z, _, angle) in zip(teeth, target):
        angles = [p[0] for p in samples]
        require(len(angles) == spec.teeth, f'端面 z={z:.4f} 的齿顶弧数量是 {len(angles)}，预期 {spec.teeth}')
        pitch_angle = 2 * math.pi / spec.teeth
        ordered = sorted(angle % (2 * math.pi) for angle in angles)
        spans = [b - a for a, b in zip(ordered, ordered[1:] + [ordered[0] + 2 * math.pi])]
        require(max(abs(s - pitch_angle) for s in spans) < 2e-4, '端面齿距不均匀')
        error = max(abs(math.remainder(a - math.radians(angle), pitch_angle)) for a in angles)
        require(error < 2e-4, '端面齿相位回读不符')
        phases = [math.remainder(a - math.radians(angle), pitch_angle) for a in angles]
        checks.append(dict(z_mm=sum(p[1] for p in samples) / len(samples),
                           tip_diameter_mm=sum(p[2] for p in samples) / len(samples),
                           tooth_count=len(angles), phase_error_deg=math.degrees(error),
                           measured_phase_deg=angle + math.degrees(sum(phases) / len(phases)),
                           expected_phase_deg=angle))
    longitudinal = verify_tooth_lines(outer_edges, spec, d)
    volume = swlib.total_volume(raw)
    require(math.isfinite(volume) and volume > 0, '实体体积无效')
    return dict(bodies=1, volume_mm3=volume, bore_mm=bore[0],
                axial_width_mm=z_max-z_min, end_faces=checks, tooth_lines=longitudinal,
                feature_errors=0)


def verify_tooth_lines(edges, spec, d):
    """Trace tip edges across the face; end phase alone cannot detect a wrong loft."""
    width = d['axial_width_mm']
    tip = d['tip_radius_mm']
    twist = math.radians(d['twist_deg'])
    slope = d['end_scale'] - 1
    radial_error = angle_error = 0.
    count = 0
    for edge in edges:
        p = wrap('ICurveParamData', edge.GetCurveParams3())
        a, b = sorted((p.StartPoint, p.EndPoint), key=lambda q: q[2])
        if not (abs(a[2] * 1000) < .002 and abs(b[2] * 1000 - width) < .002
                and abs(math.hypot(*a[:2]) * 1000 - tip) < .002
                and abs(math.hypot(*b[:2]) * 1000 - tip * d['end_scale']) < .002):
            continue
        count += 1
        start_angle = math.atan2(a[1], a[0])
        curve = wrap('ICurve', edge.GetCurve())
        ok, lo, hi, _, _ = curve.GetEndParams(0., 0., False, False)
        require(ok, '无法读取齿线曲线自身的参数范围')
        first = curve.Evaluate2(lo, 0)[:3]
        last = curve.Evaluate2(hi, 0)[:3]
        if first[2] > last[2]:
            lo, hi, first, last = hi, lo, last, first
        require(abs(first[2] - a[2]) < 2e-6 and abs(last[2] - b[2]) < 2e-6,
                '齿线曲线参数与边端点不符')
        for fraction in (.25, .5, .75, 1.0):
            if fraction == 1.0:
                x, y, z = b
            else:
                lower, upper = lo, hi
                for _ in range(15):
                    middle = (lower + upper) / 2
                    x, y, z = curve.Evaluate2(middle, 0)[:3]
                    if abs(z * 1000 - width * fraction) < .002:
                        break
                    if z * 1000 < width * fraction:
                        lower = middle
                    else:
                        upper = middle
                require(abs(z * 1000 - width * fraction) < .01, '未取得跨齿宽的有效齿线采样点')
            t = z * 1000 / width
            radial_error = max(radial_error, abs(math.hypot(x, y) * 1000 - tip * (1 + slope * t)))
            angle_error = max(angle_error, abs(math.remainder(math.atan2(y, x) - start_angle - t * twist,
                                                              2 * math.pi)))
    require(count == 2 * spec.teeth, f'贯穿齿宽的齿顶边数={count}，预期 {2 * spec.teeth}')
    require(radial_error < .02 and angle_error < math.radians(.06),
            f'齿线偏差：径向 {radial_error:.6g} mm，相位 {math.degrees(angle_error):.6g}°')
    return dict(checked_edges=count, internal_samples_per_edge=3,
                max_radius_error_mm=radial_error, max_phase_error_deg=math.degrees(angle_error))


def make(sw, native, spec, d):
    raw = swlib.new_part(sw)
    doc = swlib.model(raw)
    try:
        require(not swlib.bodies(raw), '默认模板必须是无实体的空白零件')
        base = xy_plane(doc)
        profiles, auxiliary = [], []
        for i, (z, scale, phase) in enumerate(stations(spec, d)):
            print(f'创建第 {i+1} 个齿廓截面，z={z:.4f} mm', flush=True)
            plane = offset_plane(doc, base, z, f'Gear_Plane_{i:02d}') if i else base
            if i:
                auxiliary.append(plane)
            profiles.append(section(sw, doc, plane, z, f'Gear_Profile_{i:02d}',
                                    lambda m, t: draw_contour(m, t, spec, d, scale, phase)))
        doc.ClearSelection2(True)
        if spec.kind == 'helical':
            print('沿轴线恒扭转扫掠', flush=True)
            f = twist_sweep(doc, profiles[0], d)
            body_feature = 'Gear_Twist'
        else:
            for i, profile in enumerate(profiles):
                require(profile.Select2(bool(i), 1), '选择放样截面失败')
            print('放样齿体', flush=True)
            f = doc.FeatureManager.InsertProtrusionBlend2(False, False, False, 1., 0, 0, 1., 1.,
                False, False, False, 0., 0., 0, True, False, True, 0)
            body_feature = 'Gear_Loft'
        require(f is not None, '齿体特征未创建：检查轮廓连接与特征选择')
        wrap('IFeature', f).Name = body_feature
        for plane in auxiliary:
            doc.ClearSelection2(True)
            require(plane.Select2(False, 0), '选择待隐藏的基准面失败')
            doc.BlankRefGeom()
        doc.ClearSelection2(True)

        def draw_bore(manager, tf):
            require(manager.CreateCircleByRadius(*tf((0, 0)), spec.bore / 2000) is not None,
                    '轴孔圆草图失败')

        bore_profile = section(sw, doc, base, 0., 'Gear_Bore_Profile', draw_bore)
        doc.ClearSelection2(True)
        require(bore_profile.Select2(False, 0), '选择轴孔草图失败')
        before = swlib.total_volume(raw)
        f = doc.FeatureManager.FeatureCut4(True, False, True, 9, 0, .01, .01, False, False,
            False, False, 0., 0., False, False, False, False, False, True, True, False, False,
            False, 0, 0., False, True)
        require(f is not None, '贯通轴孔切除未创建')
        wrap('IFeature', f).Name = 'Gear_Bore'
        doc.ClearSelection2(True)
        volume_removed = before - swlib.total_volume(raw)
        ideal = math.pi * (spec.bore / 2)**2 * d['axial_width_mm']
        require(math.isclose(volume_removed, ideal, rel_tol=1e-4),
                f'轴孔去料量 {volume_removed:g} mm³ 不等于贯通圆柱 {ideal:g} mm³')
        evidence = verify(raw, spec, d)
        doc.ShowNamedView2('*Isometric', 7)
        doc.ViewZoomtofit2()
        swlib.save_as(doc, native)
        return dict(**evidence, bore_removal_mm3=volume_removed, expected_bore_removal_mm3=ideal)
    finally:
        sw.CloseDoc(doc.GetTitle())


def build(spec, args, out):
    d = dimensions(spec)
    if out.exists():
        raise FileExistsError('请使用尚不存在的输出目录：' + str(out))
    out.parent.mkdir(parents=True, exist_ok=True)
    sw = swlib.app(retries=1)
    previous = sw.GetCurrentWorkingDirectory()
    names = output_names(spec, args)
    stage = Path(tempfile.mkdtemp(prefix='.sw-gear-', dir=out.parent))
    publish = None
    try:
        native = stage / names[0]
        try:
            built = make(sw, native, spec, d)
            with swlib.owned_doc(sw, native) as raw:
                saved = verify(raw, spec, d)
                require(math.isclose(built['volume_mm3'], saved['volume_mm3'], rel_tol=1e-7),
                        '原生保存重开后体积变化')
                doc = swlib.model(raw)
                if args.step:
                    swlib.save_as(doc, stage / (spec.kind + '.step'))
                if args.preview:
                    doc.ShowNamedView2('*Isometric', 7)
                    doc.ViewZoomtofit2()
                    swlib.save_bmp(doc, stage / (spec.kind + '.png'))
        finally:
            restore = previous if previous and Path(previous).is_dir() else str(out.parent)
            if not sw.SetCurrentWorkingDirectory(restore):
                print('警告：未能恢复 SolidWorks 工作目录', file=sys.stderr)
        info = dict(**summary(spec), sw_revision=sw.RevisionNumber(), creation=built, native_reopen=saved,
                    live_check='pass', step_check='只保存' if args.step else None, files=names)
        (stage / names[-1]).write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
        require(all((stage / n).stat().st_size > 0 for n in names), '发现空输出文件')
        # The SW process can retain its open/export directory. Publish from a
        # separate sibling it has never used, and never replace existing output.
        publish = Path(tempfile.mkdtemp(prefix='.sw-gear-publish-', dir=out.parent))
        for name in names:
            shutil.copyfile(stage / name, publish / name)
        publish.rename(out)
    finally:
        for folder in (stage, publish):
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-gear-'):
                shutil.rmtree(folder, ignore_errors=True)
                if folder.exists():
                    print(f'提示：SolidWorks 保留了临时目录 {folder}', file=sys.stderr)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    add_options(p)
    p.add_argument('--out', required=True)
    args = p.parse_args()
    try:
        build(spec_from(args), args, Path(args.out).resolve())
    except (ValueError, OSError, RuntimeError) as exc:
        p.exit(1, f'齿轮建模未完成：{exc}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
