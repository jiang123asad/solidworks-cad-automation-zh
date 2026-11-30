"""Build a straight external involute spline shaft demonstration in SolidWorks."""
import argparse
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile

import swlib
from build_gear import draw_contour, offset_plane, require, section, wrap, xy_plane
from gear_profile import involute


@dataclass(frozen=True)
class SplineSpec:
    module: float
    teeth: int
    length: float
    journal: float
    rear: float
    front: float


def add_options(parser):
    for key, hint in (
        ('module', '模数，mm'), ('length', '花键段长度，mm'), ('journal', '两端轴颈直径，mm'),
        ('rear', '后轴颈长度，mm'), ('front', '前轴颈长度，mm'),
    ):
        parser.add_argument('--' + key, type=float, required=True, help=hint)
    parser.add_argument('--teeth', type=int, required=True, help='外花键齿数')
    parser.add_argument('--step', action='store_true', help='同时导出和回导校验 STEP')
    parser.add_argument('--preview', action='store_true', help='同时保存等轴 PNG，需要 Pillow')


def spec_from(args):
    return SplineSpec(**{k: getattr(args, k) for k in SplineSpec.__dataclass_fields__})


def output_names(args):
    return (['spline-shaft.SLDPRT'] + (['spline-shaft.step'] if args.step else [])
            + (['spline-shaft.png'] if args.preview else []) + ['spline-report.json'])


def dimensions(s):
    if type(s.teeth) is not int or not 12 <= s.teeth <= 36:
        raise ValueError('演示建模范围：花键齿数 12–36')
    for key, val, low, high in (
        ('模数', s.module, .75, 4), ('花键段长', s.length, 5, 100),
        ('轴颈直径', s.journal, 2, 144), ('后轴颈长', s.rear, 3, 100),
        ('前轴颈长', s.front, 3, 100),
    ):
        if not math.isfinite(val) or not low <= val <= high:
            raise ValueError(f'{key}须在 {low:g}–{high:g} mm')
    alpha = math.radians(30)
    rp = s.module * s.teeth / 2
    rb = rp * math.cos(alpha)
    ra, rf = rp + .75 * s.module, rp - .65 * s.module
    if s.journal / 2 + .2 * s.module > rf:
        raise ValueError('轴颈过大：轴颈半径与花键齿根半径至少相差 0.2 倍模数')
    h = lambda r: math.pi / (2 * s.teeth) + involute(alpha) - involute(math.acos(rb / r))
    if not rb < rf < rp < ra or not 0 < h(ra) < h(rf) < math.pi / s.teeth:
        raise ValueError('该组参数会产生异常齿顶或重叠齿根')
    return dict(pitch_radius_mm=rp, base_radius_mm=rb, tip_radius_mm=ra, root_radius_mm=rf,
                pressure_angle_deg=30, tip_tooth_angle_deg=math.degrees(2*h(ra)),
                root_space_angle_deg=360/s.teeth - math.degrees(2*h(rf)),
                total_length_mm=s.rear + s.length + s.front)


def summary(s):
    return dict(spec=asdict(s), dimensions=dimensions(s),
                scope='外直齿渐开线花键轴演示；不对应标准系列或配合等级')


def extrude(doc, profile, depth, reverse, name):
    doc.ClearSelection2(True)
    require(profile.Select2(False, 0), '选择拉伸轮廓失败：' + name)
    feature = doc.FeatureManager.FeatureExtrusion2(
        True, False, reverse, 0, 0, depth/1000, 0.,
        False, False, False, False, 0., 0., False, False, False, False,
        True, True, True, 0, 0., False)
    require(feature is not None, '无法创建拉伸：' + name)
    wrap('IFeature', feature).Name = name
    doc.ClearSelection2(True)


def verify_shape(raw, s, d, tol=.003):
    solid = swlib.bodies(raw)
    require(len(solid) == 1, f'要求单实体，实际 {len(solid)}')
    body = solid[0]
    ends = [body.GetExtremePoint(0., 0., side, 0., 0., 0.) for side in (-1., 1.)]
    z_min, z_max = (p[3]*1000 for p in ends)
    require(all(p[0] for p in ends) and abs(z_min + s.rear) < tol
            and abs(z_max - s.length - s.front) < tol, '轴总长或方向与参数不符')
    journals = []
    for face in swlib.faces(body):
        cyl = swlib.cyl_of(face)
        if not cyl or abs(cyl[5]) < .9999 or abs(cyl[6]*2 - s.journal) >= tol or math.hypot(*cyl[:2]) >= tol:
            continue
        rims = [c[2] for edge in swlib.edges_of_face(face) if (c := swlib.circle_of(edge))
                and abs(c[6]*2 - s.journal) < tol and abs(c[5]) > .9999]
        if len(rims) >= 2:
            journals.append((min(rims), max(rims), cyl[6]*2))
    journals.sort()
    require(len(journals) == 2 and all(abs(a-b) < tol for actual, expected in
            zip(journals, [(-s.rear, 0, s.journal), (s.length, s.length + s.front, s.journal)])
            for a, b in zip(actual, expected)), f'轴颈位置、长度或直径回读不符：{journals}')

    arcs = {kind: [[], []] for kind in ('tip', 'root')}
    straight = 0
    for edge in swlib.edges(body):
        c = swlib.circle_of(edge)
        if c and abs(c[5]) > .9999 and math.hypot(*c[:2]) < tol:
            for i, z in enumerate((0, s.length)):
                if abs(c[2]-z) >= tol:
                    continue
                for kind in arcs:
                    if abs(c[6] - d[kind + '_radius_mm']) >= tol:
                        continue
                    a, b = (wrap('IVertex', v).GetPoint() for v in
                            (edge.GetStartVertex(), edge.GetEndVertex()))
                    va, vb = math.atan2(a[1], a[0]), math.atan2(b[1], b[0])
                    span = abs(math.remainder(vb - va, 2*math.pi))
                    arcs[kind][i].append((math.atan2(a[1]+b[1], a[0]+b[0]), span, c[6]*2))
        elif not c:
            bounds = wrap('ICurveParamData', edge.GetCurveParams3())
            a, b = sorted((bounds.StartPoint, bounds.EndPoint), key=lambda v: v[2])
            if (abs(a[2]*1000) < tol and abs(b[2]*1000 - s.length) < tol
                and abs(math.hypot(*a[:2])*1000 - d['tip_radius_mm']) < tol
                and math.hypot(a[0]-b[0], a[1]-b[1])*1000 < tol
                and wrap('ICurve', edge.GetCurve()).IsLine()):
                straight += 1

    records = []
    pitch = 2*math.pi/s.teeth
    for i, z in enumerate((0, s.length)):
        tip, root = arcs['tip'][i], arcs['root'][i]
        require(len(tip) == len(root) == s.teeth,
                f'z={z:g}：齿顶弧/齿槽弧 {len(tip)}/{len(root)}，预期各 {s.teeth}')
        for kind, edges, phase, span in (
            ('齿顶', tip, 0, d['tip_tooth_angle_deg']),
            ('齿槽', root, pitch/2, d['root_space_angle_deg']),
        ):
            sectors = {round((a-phase)/pitch) % s.teeth for a, _, _ in edges}
            require(len(sectors) == s.teeth and all(
                abs(math.remainder(a-phase, pitch)) < .001 and abs(math.degrees(w)-span) < .05
                for a, w, _ in edges), f'z={z:g}：{kind}齿距或弧宽不符')
        records.append(dict(z_mm=z, tooth_count=len(tip), tip_diameter_mm=tip[0][2],
                            root_diameter_mm=root[0][2]))
    require(straight == 2*s.teeth, f'跨花键段的直齿顶边数 {straight}，预期 {2*s.teeth}')
    volume = swlib.total_volume(raw)
    require(math.isfinite(volume) and volume > 0, '实体体积无效')
    return dict(bodies=1, total_length_mm=z_max-z_min, journal_spans_mm=journals,
                section_ends=records, straight_tip_edges=straight, volume_mm3=volume)


def verify_native(raw, s, d):
    doc = swlib.model(raw)
    require(doc.ForceRebuild3(False), '原生零件重建失败')
    for name in ('Spline_External', 'Spline_Journal_Rear', 'Spline_Journal_Front'):
        feature = swlib.find_feature(doc, name)
        require(feature is not None, '缺少原生拉伸特征：' + name)
        err = feature.GetErrorCode2(False)
        require((err[0] if isinstance(err, tuple) else err) == 0, f'{name} 特征错误：{err}')
    return dict(**verify_shape(raw, s, d), feature_errors=0)


def make(sw, native, s, d):
    raw = swlib.new_part(sw)
    doc = swlib.model(raw)
    try:
        require(not swlib.bodies(raw), '默认零件模板必须是无实体的空白零件')
        base = xy_plane(doc)
        profile = section(sw, doc, base, 0., 'Spline_Involute_Profile',
                          lambda m, t: draw_contour(m, t, s, d, 1., 0.))
        extrude(doc, profile, s.length, False, 'Spline_External')

        def circle(m, t):
            require(m.CreateCircleByRadius(*t((0, 0)), s.journal/2000) is not None, '轴颈草图失败')

        rear = section(sw, doc, base, 0., 'Spline_Journal_Rear_Profile', circle)
        extrude(doc, rear, s.rear, True, 'Spline_Journal_Rear')
        front_plane = offset_plane(doc, base, s.length, 'Spline_Plane_Front')
        front = section(sw, doc, front_plane, s.length, 'Spline_Journal_Front_Profile', circle)
        extrude(doc, front, s.front, False, 'Spline_Journal_Front')
        require(front_plane.Select2(False, 0), '无法选择前轴颈辅助平面')
        doc.BlankRefGeom()
        doc.ClearSelection2(True)
        check = verify_native(raw, s, d)
        doc.ShowNamedView2('*Isometric', 7)
        doc.ViewZoomtofit2()
        swlib.save_as(doc, native)
        return check
    finally:
        sw.CloseDoc(swlib.title(doc))


def verify_step(sw, path, s, d, native):
    require(sw.GetOpenDocumentByName(str(path)) is None, '不可回导已打开的 STEP')
    raw, errors = sw.LoadFile4(str(path), 'r', sw.GetImportFileData(str(path)), 0)
    try:
        require(raw is not None and not errors, f'STEP 回导失败，代码 {errors}')
        check = verify_shape(raw, s, d, tol=.01)
        require(math.isclose(check['volume_mm3'], native['volume_mm3'], rel_tol=5e-4),
                'STEP 回导体积与原生不一致')
        return dict(**check, load_errors=errors)
    finally:
        if raw is not None:
            sw.CloseDoc(swlib.title(swlib.model(raw)))


def build(s, args, out):
    d = dimensions(s)
    require(not out.exists(), '输出目录已经存在')
    out.parent.mkdir(parents=True, exist_ok=True)
    sw = swlib.app(retries=1)
    previous = sw.GetCurrentWorkingDirectory()
    names = output_names(args)
    stage = Path(tempfile.mkdtemp(prefix='.sw-spline-', dir=out.parent))
    publish = None
    try:
        native = stage / names[0]
        try:
            print('创建外渐开线花键和两端轴颈', flush=True)
            made = make(sw, native, s, d)
            with swlib.owned_doc(sw, native) as raw:
                reopened = verify_native(raw, s, d)
                require(math.isclose(made['volume_mm3'], reopened['volume_mm3'], rel_tol=1e-7),
                        '原生保存重开后体积变化')
                doc = swlib.model(raw)
                if args.step:
                    swlib.save_as(doc, stage/'spline-shaft.step')
                if args.preview:
                    doc.ShowNamedView2('*Isometric', 7)
                    doc.ViewZoomtofit2()
                    swlib.save_bmp(doc, stage/'spline-shaft.png')
            step = verify_step(sw, stage/'spline-shaft.step', s, d, reopened) if args.step else None
        finally:
            restore = previous if previous and Path(previous).is_dir() else str(out.parent)
            if not sw.SetCurrentWorkingDirectory(restore):
                print('警告：未能恢复 SolidWorks 工作目录', file=sys.stderr)

        report = dict(**summary(s), sw_revision=swlib.revision(sw), creation=made,
                      native_reopen=reopened, step_reimport=step, files=names)
        (stage/names[-1]).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        require(all((stage/n).stat().st_size > 0 for n in names), '发现空输出文件')
        publish = Path(tempfile.mkdtemp(prefix='.sw-spline-publish-', dir=out.parent))
        for name in names:
            shutil.copyfile(stage/name, publish/name)
        publish.rename(out)
    finally:
        for folder in (stage, publish):
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-spline-'):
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
        p.exit(1, f'花键建模未完成：{exc}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
