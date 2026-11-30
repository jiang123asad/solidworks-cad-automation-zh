# -*- coding: utf-8 -*-
"""通用零件出图 v1：任意单实体零件 → A3 第一角三视图 + PDF（不含自动尺寸）。

用法：
    python -X utf8 -B part_drawing.py part.SLDPRT --template A3.drwdot --out new-dir

范围：视图与 PDF 为 v1；自动标注/剖视/BOM/公差未包含，需人工补充。
"""
import argparse
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile

import swlib
from build_gear import require, wrap
from plate_drawing import get_views, view_edges, dim_read, line_edges, position


def set_tolerance(disp, tol_mm):
    if not tol_mm:
        return None
    dim = wrap('IDimension', disp.GetDimension2(0))
    require(dim.SetToleranceType(4), '无法设置对称公差')  # swTolSYMMETRIC
    require(dim.SetToleranceValues(-tol_mm / 1000, tol_mm / 1000), '无法设置公差值')
    return dict(type='symmetric', value_mm=tol_mm)


def add_dim(doc, drawing, view, edges, kind, location, value, tol_mm):
    doc.ClearSelection2(True)
    require(drawing.ActivateView(view.Name), '无法激活尺寸视图：' + view.Name)
    for i, edge in enumerate(edges):
        require(view.SelectEntity(edge, bool(i)), '无法选择尺寸边')
    methods = {'h': doc.AddHorizontalDimension2, 'v': doc.AddVerticalDimension2,
               'smart': doc.AddDimension2}
    disp = wrap('IDisplayDimension', methods[kind](*location, 0.))
    info = dim_read(disp, value)
    tol = set_tolerance(disp, tol_mm)
    if tol:
        info['tolerance'] = tol
    return info


def flange_dims(doc, drawing, front, side, model, spec_path, tol_mm):
    """法兰族自动尺寸：外径/轴孔/螺栓孔/分布圆/厚度/轮毂外径。"""
    import json as _json
    report = _json.loads(Path(spec_path).read_text(encoding='utf-8-sig'))
    s = report.get('spec') or {}
    require(all(k in s for k in ('diameter_mm', 'thickness_mm', 'bore_mm')),
            '--spec 不是法兰报告（缺少 diameter_mm/thickness_mm/bore_mm）')
    out = {}
    circles = []
    for edge in view_edges(front):
        c = swlib.circle_of(edge)
        if c and abs(c[5]) > .9999:
            circles.append((c, edge))
    D, T, B = s['diameter_mm'], s['thickness_mm'], s['bore_mm']
    fx, fy = .213, .191

    def circle_at(r_target, x_target=None, y_target=None, tol=.01):
        hits = []
        for c, e in circles:
            if abs(c[6] - r_target) > tol:
                continue
            if x_target is not None and abs(c[0] - x_target) > tol:
                continue
            if y_target is not None and abs(c[1] - y_target) > tol:
                continue
            hits.append((c, e))
        return hits

    outer = circle_at(D / 2)
    require(outer, f'前视图未找到外径圆边（Ø{D:g}）')
    out['outer_diameter'] = add_dim(doc, drawing, front, [outer[0][1]], 'smart',
                                    (fx + D / 2000 + .012, fy + .010), D, tol_mm)
    bore = circle_at(B / 2)
    require(bore, f'前视图未找到轴孔圆边（Ø{B:g}）')
    out['bore_diameter'] = add_dim(doc, drawing, front, [bore[0][1]], 'smart',
                                   (fx - B / 2000 - .014, fy + .010), B, tol_mm)
    bolts = s.get('bolts') or {}
    if bolts:
        ring = bolts['circle_diameter_mm'] / 2
        bd = bolts['diameter_mm']
        pos = circle_at(bd / 2, ring, 0.0)
        neg = circle_at(bd / 2, -ring, 0.0)
        require(pos and neg, '前视图未找到对置螺栓孔圆边')
        out['bolt_diameter'] = add_dim(doc, drawing, front, [pos[0][1]], 'smart',
                                       (fx + ring / 1000 + .010, fy - .018), bd, tol_mm)
        out['bolt_circle'] = add_dim(doc, drawing, front, [pos[0][1], neg[0][1]], 'smart',
                                     (fx, fy + ring / 1000 + .030),
                                     bolts['circle_diameter_mm'], tol_mm)
    thick = line_edges(side, 2, T)
    side_outline = side.GetOutline()
    if thick:
        out['thickness'] = add_dim(doc, drawing, side, [min(thick, key=lambda a: a[0][1])[1]],
                                   'h', (.070, side_outline[1] - .013), T, tol_mm)
    else:
        # 圆柱侧视轮廓是整圆投影：用前后圆边（r=D/2）在视图中的水平位置标厚度。
        rims = {}
        for e in view_edges(side):
            c = swlib.circle_of(e)
            if c and abs(c[6] - D / 2) < .02 and abs(c[5]) > .9999:
                rims.setdefault(round(c[2], 3), []).append(e)
        zs = sorted(rims)
        require(len(zs) == 2 and abs((zs[1] - zs[0]) - T) < .01,
                f'侧视图外圆投影不符：{zs}（预期两条相距 {T:g} mm）')
        out['thickness'] = add_dim(doc, drawing, side,
                                   [rims[zs[0]][0], rims[zs[1]][0]], 'h',
                                   (.070, side_outline[1] - .015), T, tol_mm)
    return out


def create(sw, model, template, native, pdf, spec=None, tolerance_mm=0):

    raw = sw.NewDocument(str(template), 0, 0., 0.)
    require(raw is not None, '无法打开工程图模板')
    doc = swlib.model(raw)
    try:
        drawing = wrap('IDrawingDoc', raw)
        sheet = wrap('ISheet', drawing.GetCurrentSheet())
        props = sheet.GetProperties2()
        require(len(props) >= 7 and abs(props[5] - .420) < .001 and abs(props[6] - .297) < .001,
                f'请提供单页 A3 横向工程图模板；实际尺寸：{props[5:7]}')
        require(len(drawing.GetSheetNames()) == 1 and not list(get_views(drawing)),
                '模板须为空白单页')
        require(bool(props[4]), '此布局要求第一角投影模板')
        require(sheet.SetScale(1., 1., True, True), '无法设置图纸比例为 1:1')

        def make_view(names, x, y):
            for name in names:
                item = drawing.CreateDrawViewFromModelView3(str(model), name, x, y, 0.)
                if item is not None:
                    view = wrap('IView', item)
                    view.UseSheetScale = True
                    return view
            raise RuntimeError('未能创建视图：' + '/'.join(names))

        fx, fy = .213, .191
        side = make_view(('*Right', '*右视'), .070, fy)
        top = make_view(('*Top', '*上视'), fx, .088)
        front = make_view(('*Front', '*前视'), fx, fy)
        require(doc.ForceRebuild3(False), '新增视图重建失败')
        views = []
        for view in (front, side, top):
            ax, ay, bx, by = view.GetOutline()
            require(.010 < ax < bx < .410 and .010 < ay < by < .287,
                    f'视图 {view.Name} 超出 A3 图幅（零件过大或位置异常）：'
                    f'[{ax:.3f},{ay:.3f}]–[{bx:.3f},{by:.3f}]')
            edges = view_edges(view)
            require(edges, f'视图 {view.Name} 没有可见边')
            views.append(dict(name=view.Name, outline_m=[round(ax, 4), round(ay, 4),
                                                         round(bx, 4), round(by, 4)],
                              visible_edges=len(edges)))
        dims = None
        if spec:
            dims = flange_dims(doc, drawing, front, side, model, spec, tolerance_mm)
        swlib.save_as(doc, native)
        swlib.save_as(doc, pdf)
        require(native.is_file() and native.stat().st_size > 0, '工程图保存为空')
        require(pdf.is_file() and pdf.stat().st_size > 0, 'PDF 导出为空')
        return dict(views=views, sheet='A3 第一角，比例 1:1', pdf_bytes=pdf.stat().st_size,
                    dimensions=dims,
                    scope=('法兰族自动尺寸+对称公差' if dims else
                           '通用三视图 v1：无自动尺寸/剖视/BOM/公差，需人工补标'))
    finally:
        sw.CloseDoc(swlib.title(doc))


def build(part, template, out, spec=None, tolerance_mm=0):
    require(not out.exists(), '输出目录已经存在')
    out.parent.mkdir(parents=True, exist_ok=True)
    sw = swlib.app(retries=1)
    names = ['part.SLDDRW', 'part.pdf', 'part-drawing-report.json']
    stage = Path(tempfile.mkdtemp(prefix='.sw-pdrw-', dir=out.parent))
    publish = None
    try:
        native = stage / names[0]
        pdf = stage / names[1]
        with swlib.owned_doc(sw, part) as raw:
            volume = swlib.total_volume(raw)
            body_count = len(swlib.bodies(raw))
        info = create(sw, part, template, native, pdf, spec, tolerance_mm)
        report = dict(source=str(part), volume_mm3=volume, bodies=body_count,
                      sw_revision=swlib.revision(sw), **info, files=names)
        (stage / names[2]).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
        require(all((stage / n).stat().st_size > 0 for n in names), '发现空输出文件')
        publish = Path(tempfile.mkdtemp(prefix='.sw-pdrw-publish-', dir=out.parent))
        for name in names:
            shutil.copyfile(stage / name, publish / name)
        publish.rename(out)
    finally:
        for folder in (stage, publish):
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-pdrw-'):
                shutil.rmtree(folder, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('part')
    ap.add_argument('--template', required=True, help='本机空白单页 A3 第一角 DRWDOT')
    ap.add_argument('--out', required=True, help='尚不存在的输出目录')
    ap.add_argument('--spec', default=None, help='生成器报告 JSON（如 flange-report.json）；提供则自动标注尺寸')
    ap.add_argument('--tolerance', type=float, default=0, help='全尺寸对称公差 ±mm（0 关闭）')
    args = ap.parse_args()
    try:
        part = Path(args.part).resolve(strict=True)
        template = Path(args.template).resolve(strict=True)
        require(part.suffix.lower() == '.sldprt', '请选择 SLDPRT')
        require(template.suffix.lower() == '.drwdot', '请选择 DRWDOT 模板')
        build(part, template, Path(args.out).resolve(),
              Path(args.spec).resolve(strict=True) if args.spec else None,
              args.tolerance)
    except (ValueError, OSError, RuntimeError) as exc:
        ap.exit(1, f'通用出图未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
