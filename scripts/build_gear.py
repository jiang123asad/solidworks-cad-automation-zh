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
    parser.add_argument('--helix', type=float, default=0, help='斜齿带符号的螺旋角，度；直齿填 0')
    parser.add_argument('--mate-teeth', type=int, default=0, help='直齿锥的配对齿数；只生成当前单件')
    parser.add_argument('--hub-diameter', type=float, default=0, help='背面轮毂外径 mm；0 表示无轮毂')
    parser.add_argument('--hub-length', type=float, default=0, help='轮毂背面凸出长度 mm；与轮毂外径同时给出')
    parser.add_argument('--hole-count', type=int, default=0, help='辐板减重孔数量 3–12；0 表示无')
    parser.add_argument('--hole-circle', type=float, default=0, help='减重孔分布圆直径 mm')
    parser.add_argument('--hole-diameter', type=float, default=0, help='减重孔直径 mm')
    parser.add_argument('--chamfer', type=float, default=0, help='轴孔两端与轮毂外缘倒角宽 mm（45°）；0 表示无')
    parser.add_argument('--recess-diameter', type=float, default=0, help='正面环形凹腔直径 mm；0 表示无')
    parser.add_argument('--recess-depth', type=float, default=0, help='凹腔深度 mm；与直径同时给出')
    parser.add_argument('--hub-bolt-count', type=int, default=0, help='轮毂安装孔数量 3–12；0 表示无')
    parser.add_argument('--hub-bolt-circle', type=float, default=0, help='轮毂安装孔分布圆直径 mm')
    parser.add_argument('--hub-bolt-diameter', type=float, default=0, help='轮毂安装孔直径 mm')
    parser.add_argument('--step', action='store_true', help='同时导出 STEP')
    parser.add_argument('--preview', action='store_true', help='同时保存等轴 PNG，需要 Pillow')


def spec_from(args):
    kind = {'斜齿': 'helical', '直齿锥': 'bevel'}.get(args.kind, args.kind)
    return GearSpec(kind, args.module, args.teeth, args.width, args.bore,
                    args.pressure, args.helix, args.mate_teeth)


def output_names(spec, args):
    return ([spec.kind + '.SLDPRT'] + ([spec.kind + '.step'] if args.step else [])
            + ([spec.kind + '.png'] if args.preview else []) + ['gear-report.json'])


def web_spec(args, spec, d):
    """轮毂/减重孔/倒角的外挂结构参数；全部为 0 时返回 None（保持原纯齿体行为）。"""
    def num(name):
        value = getattr(args, name, 0) or 0
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError(name + ' 须为非负有限数值')
        return value
    hub_d, hub_l = num('hub_diameter'), num('hub_length')
    count, circle, hole_d = int(num('hole_count')), num('hole_circle'), num('hole_diameter')
    chamfer = num('chamfer')
    recess_d, recess_h = num('recess_diameter'), num('recess_depth')
    bolt_n = int(num('hub_bolt_count'))
    bolt_circle, bolt_d = num('hub_bolt_circle'), num('hub_bolt_diameter')
    if bool(hub_d) != bool(hub_l):
        raise ValueError('轮毂外径与轮毂长度须同时给出或同时为 0')
    if bool(recess_d) != bool(recess_h):
        raise ValueError('凹腔直径与深度须同时给出或同时为 0')
    if bool(bolt_n) != bool(bolt_circle) or (bolt_n and not bolt_d) or (bolt_d and not bolt_n):
        raise ValueError('轮毂安装孔的数量/分布圆/孔径须同时给出或同时为 0')
    if not (hub_d or count or chamfer or recess_d or bolt_n):
        return None
    root = d['root_radius_mm']
    if hub_d:
        if not (spec.bore + 4 <= hub_d <= 2 * root - 4):
            raise ValueError('轮毂外径须大于轴孔并小于齿根圆（各留 4 mm）')
        if not 1 <= hub_l <= 60:
            raise ValueError('轮毂长度须在 1–60 mm')
    if count:
        if not 3 <= count <= 12:
            raise ValueError('减重孔数须在 3–12')
        if not (circle and hole_d):
            raise ValueError('减重孔须同时给出分布圆直径与孔直径')
        if not 2 <= hole_d <= 40:
            raise ValueError('减重孔直径须在 2–40 mm')
        ring = circle / 2
        inner = hub_d / 2 if hub_d else spec.bore / 2
        if ring - hole_d / 2 < inner + 2:
            raise ValueError('减重孔与轮毂/轴孔间须留至少 2 mm')
        if ring + hole_d / 2 > root - 2:
            raise ValueError('减重孔与齿根间须留至少 2 mm')
        if 2 * ring * math.sin(math.pi / count) < hole_d + 2:
            raise ValueError('减重孔彼此间须留至少 2 mm')
    if chamfer and not 0.2 <= chamfer <= 5:
        raise ValueError('倒角宽须在 0.2–5 mm')
    if recess_d:
        if not (spec.bore + 4 <= recess_d <= 2 * root - 4):
            raise ValueError('凹腔直径须大于轴孔并小于齿根圆（各留 4 mm）')
        if not 0.5 <= recess_h <= d['axial_width_mm'] - 1:
            raise ValueError('凹腔深度须在 0.5 mm 与小齿宽-1 mm 之间')
    if bolt_n:
        if not hub_d:
            raise ValueError('轮毂安装孔需要同时给轮毂外径与长度')
        if not 3 <= bolt_n <= 12:
            raise ValueError('轮毂安装孔数须在 3–12')
        if not 2 <= bolt_d <= 20:
            raise ValueError('轮毂安装孔直径须在 2–20 mm')
        ring = bolt_circle / 2
        if ring - bolt_d / 2 < spec.bore / 2 + 2:
            raise ValueError('安装孔与轴孔间须留至少 2 mm')
        if ring + bolt_d / 2 > hub_d / 2 - 2:
            raise ValueError('安装孔与轮毂外缘间须留至少 2 mm')
        if 2 * ring * math.sin(math.pi / bolt_n) < bolt_d + 2:
            raise ValueError('安装孔彼此间须留至少 2 mm')
    return dict(hub=dict(diameter=hub_d, length=hub_l) if hub_d else None,
                holes=dict(count=count, circle_diameter=circle, diameter=hole_d) if count else None,
                chamfer=chamfer,
                recess=dict(diameter=recess_d, depth=recess_h) if recess_d else None,
                hub_bolts=dict(count=bolt_n, circle_diameter=bolt_circle,
                               diameter=bolt_d) if bolt_n else None)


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


def verify(raw, spec, d, web=None):
    doc = swlib.model(raw)
    require(doc.ForceRebuild3(False), 'SolidWorks 重建失败')
    bodies = swlib.bodies(raw)
    require(len(bodies) == 1, f'预期 1 个实体，实际 {len(bodies)}')
    feature_names = ['Gear_Twist' if spec.kind == 'helical' else 'Gear_Loft', 'Gear_Bore']
    if web:
        feature_names += [n for n in ('Gear_Hub', 'Gear_Holes', 'Gear_Recess', 'Gear_HubBolts')
                          if swlib.find_feature(doc, n) is not None]
    for name in feature_names:
        feature = swlib.find_feature(doc, name)
        require(feature is not None, '缺少特征：' + name)
        result = feature.GetErrorCode2(False)
        require((result[0] if isinstance(result, tuple) else result) == 0, f'{name} 错误：{result}')

    expected_z = d['axial_width_mm']
    hub_len = web['hub']['length'] if web and web['hub'] else 0.0
    low = bodies[0].GetExtremePoint(0., 0., -1., 0., 0., 0.)
    high = bodies[0].GetExtremePoint(0., 0., 1., 0., 0., 0.)
    require(low[0] and high[0], '无法读取实体轴向极值')
    z_min, z_max = low[3] * 1000, high[3] * 1000
    require(abs(z_min + hub_len) < .002 and abs(z_max - expected_z) < .002,
            f'轴向范围回读不符：{z_min:g} 到 {z_max:g}，预期 {-hub_len:g} 到 {expected_z:g} mm')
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
    chamfer_w = web['chamfer'] if web else 0
    bore_top = z_max - (web['recess']['depth'] if web and web.get('recess') else 0)
    require(bore_rims and abs(min(bore_rims) - (z_min + chamfer_w)) < .002
            and abs(max(bore_rims) - (bore_top - chamfer_w)) < .002,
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
    web_checks = None
    if web:
        web_checks = {}
        if web['hub']:
            hd, hl = web['hub']['diameter'], web['hub']['length']
            spans = []
            for face in swlib.faces(bodies[0]):
                cyl = swlib.cyl_of(face)
                if (cyl and abs(cyl[5]) > .9999 and math.hypot(*cyl[:2]) < .002
                        and abs(cyl[6] * 2 - hd) < .01):
                    fb = [v * 1000 for v in face.GetBox()]
                    spans.append((round(fb[2], 3), round(fb[5], 3)))
            require(spans and min(s[0] for s in spans) < -hl + chamfer_w + .02
                    and max(s[1] for s in spans) < .02, f'轮毂外圆回读不符：{spans}')
            web_checks['hub'] = dict(diameter_mm=hd, length_mm=hl, cylinder_spans_z_mm=sorted(spans))
        if web['holes']:
            h = web['holes']
            angles = []
            for face in swlib.faces(bodies[0]):
                cyl = swlib.cyl_of(face)
                if not cyl or abs(cyl[5]) < .9999 or abs(cyl[6] * 2 - h['diameter']) > .01:
                    continue
                ring_r = math.hypot(cyl[0], cyl[1])
                if abs(ring_r - h['circle_diameter'] / 2) < .02:
                    angles.append(math.degrees(math.atan2(cyl[1], cyl[0])) % 360)
            require(len(angles) == h['count'], f'减重孔圆柱数 {len(angles)}，预期 {h["count"]}')
            angles.sort()
            step = 360.0 / h['count']
            offsets = [math.remainder(a - angles[0], step) for a in angles]
            require(max(abs(o) for o in offsets) < .1, '减重孔角度分布不均匀')
            web_checks['holes'] = dict(count=len(angles), diameter_mm=h['diameter'],
                                       circle_diameter_mm=h['circle_diameter'],
                                       angles_deg=[round(a, 3) for a in angles])
        if web.get('recess'):
            rd, rh = web['recess']['diameter'], web['recess']['depth']
            spans_r = []
            for face in swlib.faces(bodies[0]):
                cyl = swlib.cyl_of(face)
                if (cyl and abs(cyl[5]) > .9999 and math.hypot(*cyl[:2]) < .002
                        and abs(cyl[6] * 2 - rd) < .01):
                    fb = [v * 1000 for v in face.GetBox()]
                    spans_r.append((round(fb[2], 3), round(fb[5], 3)))
            require(spans_r and any(abs(s[0] - (z_max - rh)) < .02 and abs(s[1] - z_max) < .02
                                    for s in spans_r), f'凹腔侧壁回读不符：{spans_r}')
            web_checks['recess'] = dict(diameter_mm=rd, depth_mm=rh,
                                        cylinder_spans_z_mm=spans_r)
        if web.get('hub_bolts'):
            b = web['hub_bolts']
            angles_b = []
            for face in swlib.faces(bodies[0]):
                cyl = swlib.cyl_of(face)
                if not cyl or abs(cyl[5]) < .9999 or abs(cyl[6] * 2 - b['diameter']) > .01:
                    continue
                if abs(math.hypot(cyl[0], cyl[1]) - b['circle_diameter'] / 2) < .02:
                    angles_b.append(math.degrees(math.atan2(cyl[1], cyl[0])) % 360)
            require(len(angles_b) == b['count'], f'安装孔圆柱数 {len(angles_b)}，预期 {b["count"]}')
            web_checks['hub_bolts'] = dict(count=len(angles_b), diameter_mm=b['diameter'],
                                           circle_diameter_mm=b['circle_diameter'],
                                           angles_deg=[round(a, 3) for a in sorted(angles_b)])
        if web['chamfer']:
            web_checks['chamfer'] = dict(width_mm=web['chamfer'], angle_deg=45)
    volume = swlib.total_volume(raw)
    require(math.isfinite(volume) and volume > 0, '实体体积无效')
    evidence = dict(bodies=1, volume_mm3=volume, bore_mm=bore[0],
                    axial_width_mm=z_max-z_min, end_faces=checks, tooth_lines=longitudinal,
                    feature_errors=0)
    if web_checks is not None:
        evidence['web'] = web_checks
    return evidence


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


def make(sw, native, spec, d, web=None):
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

        web_evidence = {}
        if web and web['hub']:
            hub_d, hub_l = web['hub']['diameter'], web['hub']['length']

            def draw_hub(manager, tf):
                require(manager.CreateCircleByRadius(*tf((0, 0)), hub_d / 2000) is not None,
                        '轮毂轮廓草图失败')

            hub_profile = section(sw, doc, base, 0., 'Gear_Hub_Profile', draw_hub)
            doc.ClearSelection2(True)
            require(hub_profile.Select2(False, 0), '无法选择轮毂轮廓')
            before = swlib.total_volume(raw)
            f = doc.FeatureManager.FeatureExtrusion2(True, False, True, 0, 0, hub_l / 1000, 0.,
                False, False, False, False, 0., 0., False, False, False, False, True, True,
                True, 0, 0., False)
            doc.ClearSelection2(True)
            require(f is not None, '轮毂凸台未创建')
            wrap('IFeature', f).Name = 'Gear_Hub'
            added = swlib.total_volume(raw) - before
            ideal_add = math.pi * (hub_d / 2) ** 2 * hub_l
            require(math.isclose(added, ideal_add, rel_tol=1e-4),
                    f'轮毂加料 {added:g} mm³ 与理论圆盘 {ideal_add:g} mm³ 不符')
            web_evidence['hub_add_mm3'] = added

        def draw_bore(manager, tf):
            require(manager.CreateCircleByRadius(*tf((0, 0)), spec.bore / 2000) is not None,
                    '轴孔圆草图失败')

        bore_profile = section(sw, doc, base, 0., 'Gear_Bore_Profile', draw_bore)
        doc.ClearSelection2(True)
        require(bore_profile.Select2(False, 0), '选择轴孔草图失败')
        before = swlib.total_volume(raw)
        # 有轮毂时轴孔要双向贯穿（Sd=False 才启用 T2），否则单向贯穿即可。
        sd_flag = not bool(web and web['hub'])
        f = doc.FeatureManager.FeatureCut4(sd_flag, False, True, 9, 9 if not sd_flag else 0,
            .01, .01, False, False,
            False, False, 0., 0., False, False, False, False, False, True, True, False, False,
            False, 0, 0., False, True)
        require(f is not None, '贯通轴孔切除未创建')
        wrap('IFeature', f).Name = 'Gear_Bore'
        doc.ClearSelection2(True)
        volume_removed = before - swlib.total_volume(raw)
        bore_length = d['axial_width_mm'] + (web['hub']['length'] if web and web['hub'] else 0)
        ideal = math.pi * (spec.bore / 2)**2 * bore_length
        require(math.isclose(volume_removed, ideal, rel_tol=1e-4),
                f'轴孔去料量 {volume_removed:g} mm³ 不等于贯通圆柱 {ideal:g} mm³')

        if web and web['holes']:
            count_h = web['holes']['count']
            ring_h = web['holes']['circle_diameter'] / 2
            diam_h = web['holes']['diameter']

            def draw_holes(manager, tf):
                for i in range(count_h):
                    angle = 2 * math.pi * i / count_h
                    require(manager.CreateCircleByRadius(
                        *tf((ring_h * math.cos(angle), ring_h * math.sin(angle))),
                        diam_h / 2000) is not None, f'减重孔 {i + 1} 草图失败')

            hole_profile = section(sw, doc, base, 0., 'Gear_Holes_Profile', draw_holes)
            doc.ClearSelection2(True)
            require(hole_profile.Select2(False, 0), '无法选择减重孔轮廓')
            before = swlib.total_volume(raw)
            f = doc.FeatureManager.FeatureCut4(True, False, True, 9, 0, .01, .01, False, False,
                False, False, 0., 0., False, False, False, False, False, True, True, False,
                False, False, 0, 0., False, True)
            doc.ClearSelection2(True)
            require(f is not None, '减重孔切除未创建')
            wrap('IFeature', f).Name = 'Gear_Holes'
            removed = before - swlib.total_volume(raw)
            ideal_remove = count_h * math.pi * (diam_h / 2) ** 2 * d['axial_width_mm']
            require(math.isclose(removed, ideal_remove, rel_tol=1e-4),
                    f'减重孔去料 {removed:g} mm³ 与理论 {ideal_remove:g} mm³ 不符')
            web_evidence['holes_removed_mm3'] = removed

        if web and web['hub_bolts']:
            bolt = web['hub_bolts']
            hub_len_b = web['hub']['length'] if web['hub'] else 0.0

            def draw_hub_bolts(manager, tf):
                for i in range(bolt['count']):
                    angle = 2 * math.pi * i / bolt['count']
                    require(manager.CreateCircleByRadius(
                        *tf((bolt['circle_diameter'] / 2 * math.cos(angle),
                             bolt['circle_diameter'] / 2 * math.sin(angle))),
                        bolt['diameter'] / 2000) is not None, f'安装孔 {i + 1} 草图失败')

            bolt_profile = section(sw, doc, base, 0., 'Gear_HubBolts_Profile', draw_hub_bolts)
            before = swlib.total_volume(raw)
            f = None
            for sd_, flip_, dir_, t1_, t2_ in ((False, False, True, 9, 9), (True, False, True, 9, 0),
                                               (False, False, False, 9, 9), (True, True, True, 9, 0)):
                doc.ClearSelection2(True)
                if not bolt_profile.Select2(False, 0):
                    raise RuntimeError('无法选择安装孔轮廓')
                f = doc.FeatureManager.FeatureCut4(sd_, flip_, dir_, t1_, t2_, .01, .01,
                    False, False, False, False, 0., 0., False, False, False, False, False,
                    True, True, False, False, False, 0, 0., False, True)
                doc.ClearSelection2(True)
                if f is not None:
                    break
            doc.ClearSelection2(True)
            require(f is not None, '轮毂安装孔切除未创建')
            wrap('IFeature', f).Name = 'Gear_HubBolts'
            removed = before - swlib.total_volume(raw)
            ideal_remove = (bolt['count'] * math.pi * (bolt['diameter'] / 2) ** 2
                            * (d['axial_width_mm'] + hub_len_b))
            require(math.isclose(removed, ideal_remove, rel_tol=1e-4),
                    f'安装孔去料 {removed:g} mm³ 与理论 {ideal_remove:g} mm³ 不符')
            web_evidence['hub_bolts_removed_mm3'] = removed

        if web and web['recess']:
            recess_d, recess_h = web['recess']['diameter'], web['recess']['depth']
            top_plane = offset_plane(doc, base, d['axial_width_mm'], 'Gear_Recess_Plane')

            def draw_recess(manager, tf):
                require(manager.CreateCircleByRadius(*tf((0, 0)), recess_d / 2000) is not None,
                        '凹腔轮廓草图失败')

            recess_profile = section(sw, doc, top_plane, d['axial_width_mm'],
                                     'Gear_Recess_Profile', draw_recess)
            doc.ClearSelection2(True)
            require(recess_profile.Select2(False, 0), '无法选择凹腔轮廓')
            before = swlib.total_volume(raw)
            # 顶部偏移平面上的盲切：Dir=False 朝向实体（实测组合）。
            f = doc.FeatureManager.FeatureCut4(True, False, False, 0, 0, recess_h / 1000, .01,
                False, False, False, False, 0., 0., False, False, False, False, False, True,
                True, False, False, False, 0, 0., False, True)
            doc.ClearSelection2(True)
            require(f is not None, '凹腔切除未创建')
            wrap('IFeature', f).Name = 'Gear_Recess'
            removed = before - swlib.total_volume(raw)
            ideal_remove = math.pi * ((recess_d / 2) ** 2 - (spec.bore / 2) ** 2) * recess_h
            require(math.isclose(removed, ideal_remove, rel_tol=1e-4),
                    f'凹腔去料 {removed:g} mm³ 与理论 {ideal_remove:g} mm³ 不符')
            web_evidence['recess_removed_mm3'] = removed
            doc.ClearSelection2(True)
            require(top_plane.Select2(False, 0), '隐藏凹腔基准面失败')
            doc.BlankRefGeom()
            doc.ClearSelection2(True)

        if web and web['chamfer']:
            width_c = web['chamfer']
            z_hi = d['axial_width_mm']
            if web and web.get('recess'):
                z_hi = d['axial_width_mm'] - web['recess']['depth']
            z_lo = -(web['hub']['length'] if web and web['hub'] else 0.0)
            targets = [(spec.bore / 2, z_lo), (spec.bore / 2, z_hi)]
            if web['hub']:
                targets.append((web['hub']['diameter'] / 2, z_lo))
            removed_chamfer = 0.0
            for i, (r_target, z_target) in enumerate(targets):
                body, _ = swlib.main_body(raw)
                edge = None
                for candidate in swlib.edges(body):
                    c = swlib.circle_of(candidate)
                    if (c and abs(c[5]) > .9999 and abs(c[6] - r_target) < .01
                            and abs(c[2] - z_target) < .01):
                        edge = candidate
                        break
                require(edge is not None, f'倒角目标边 r={r_target:g} z={z_target:g} 未找到')
                doc.ClearSelection2(True)
                require(swlib.select(edge), '倒角边选择失败')
                before = swlib.total_volume(raw)
                f = doc.FeatureManager.InsertFeatureChamfer(
                    4, 1, width_c / 1000, math.radians(45), 0., 0., 0., 0.)
                doc.ClearSelection2(True)
                require(f is not None and doc.ForceRebuild3(False), '倒角特征失败')
                after = swlib.total_volume(raw)
                require(after < before - 1e-6, f'倒角 {i + 1} 未产生去料')
                wrap('IFeature', f).Name = f'Gear_Chamfer_{i + 1}'
                removed_chamfer += before - after
            web_evidence['chamfer_removed_mm3'] = removed_chamfer

        evidence = verify(raw, spec, d, web)
        if web and web_evidence:
            evidence.setdefault('web', {})
            evidence['web'].update({k: v for k, v in web_evidence.items()})
        doc.ShowNamedView2('*Isometric', 7)
        doc.ViewZoomtofit2()
        swlib.save_as(doc, native)
        return dict(**evidence, bore_removal_mm3=volume_removed, expected_bore_removal_mm3=ideal)
    finally:
        sw.CloseDoc(swlib.title(doc))


def build(spec, args, out):
    d = dimensions(spec)
    web = web_spec(args, spec, d)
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
            built = make(sw, native, spec, d, web)
            with swlib.owned_doc(sw, native) as raw:
                saved = verify(raw, spec, d, web)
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
        info = dict(**summary(spec), sw_revision=swlib.revision(sw), creation=built, native_reopen=saved,
                    live_check='pass', step_check='只保存' if args.step else None, files=names)
        if web:
            info['web_spec'] = web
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
