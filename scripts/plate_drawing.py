"""Draw and verify a small rectangular through-hole plate in a local A3 template."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace

import swlib
from build_gear import require, wrap
from build_plate import specification, verify as verify_part


def read_spec(model, report):
    require(model.suffix.lower() == '.sldprt', '请选择 SLDPRT')
    data = json.loads(report.read_text(encoding='utf-8-sig'))
    s = data['spec']
    l, w, t = (s[k] for k in ('length_mm', 'width_mm', 'thickness_mm'))
    require(all(isinstance(v, (float, int)) and math.isfinite(v) for v in (l,w,t))
            and 15 <= l <= 150 and 15 <= w <= 95 and 1 <= t <= 25,
            'A3 试点布局适用长 15–150、宽 15–95、厚 1–25 mm 的板')
    require(isinstance(s['holes'], list) and len(s['holes']) <= 4,
            'A3 试点最多 4 个圆形通孔')
    holes = [','.join(str(row[k]) for k in ('x_mm','y_mm','diameter_mm')) for row in s['holes']]
    return specification(SimpleNamespace(length=l,width=w,thickness=t,hole=holes))


def expected(s):
    rows = [('length', s['length_mm']), ('width', s['width_mm']), ('thickness', s['thickness_mm'])]
    for i, hole in enumerate(s['holes'], 1):
        rows.extend((f'hole_{i}_{label}', hole[key]) for label, key in
                    (('diameter', 'diameter_mm'), ('x', 'x_mm'), ('y', 'y_mm')))
    return dict(rows)


def position(entity):
    def point(vertex):
        return tuple(v*1000 for v in wrap('IVertex', vertex).GetPoint())
    return point(entity.GetStartVertex()), point(entity.GetEndVertex())


def view_edges(view):
    return [wrap('IEdge', edge) for c in view.GetVisibleComponents() or ()
            for edge in view.GetVisibleEntities2(c, 1) or ()]


def line_edges(view, axis, span):
    rows = []
    for edge in view_edges(view):
        curve = wrap('ICurve', edge.GetCurve())
        if not curve.IsLine():
            continue
        a,b = position(edge)
        if abs(abs(a[axis]-b[axis])-span) < .002 and all(
                abs(a[i]-b[i]) < .002 for i in range(3) if i != axis):
            rows.append((a, edge))
    return rows


def add(doc, drawing, view, edges, kind, location, value):
    doc.ClearSelection2(True)
    require(drawing.ActivateView(view.Name), '不能激活尺寸所在视图')
    for i, edge in enumerate(edges):
        require(view.SelectEntity(edge, bool(i)), '不能选择尺寸的模型边')
    methods = {'h': doc.AddHorizontalDimension2, 'v': doc.AddVerticalDimension2,
               'smart': doc.AddDimension2}
    disp = wrap('IDisplayDimension', methods[kind](*location, 0.))
    return dim_read(disp, value)


def dim_read(display, value=None):
    dim = wrap('IDimension', display.GetDimension2(0))
    ann = wrap('IAnnotation', display.GetAnnotation())
    got = dim.SystemValue*1000
    require(not ann.IsDangling(), f'悬空尺寸：{dim.FullName}')
    if value is not None:
        require(abs(got-value) < .002, f'标注 {dim.FullName} 为 {got:g} mm，应为 {value:g} mm')
    # FullName appends the document title, which changes when the drawing is saved.
    return dict(mm=got, key='@'.join(dim.FullName.split('@')[:2]), type=int(display.Type2),
                position_m=list(ann.GetPosition()[:2]))


def get_views(drawing):
    first = wrap('IView', drawing.GetFirstView())
    raw = first.GetNextView()
    while raw is not None:
        view = wrap('IView', raw)
        yield view
        raw = view.GetNextView()


def verify_drawing(raw, model, rows):
    doc = swlib.model(raw)
    require(doc.ForceRebuild3(False), '工程图重建失败')
    drawing = wrap('IDrawingDoc', raw)
    views = list(get_views(drawing))
    require(len(views)==3, '预期 3 个模型视图')
    found = []
    for view in views:
        source = Path(view.GetReferencedModelName()).resolve()
        require(source == model, f'视图引用错误：{source.name}')
        require(abs(view.ScaleDecimal - 1) < 1e-6, '视图比例应为 1:1')
        display = view.GetFirstDisplayDimension5()
        while display is not None:
            dim = wrap('IDisplayDimension', display)
            found.append(dim_read(dim))
            display = dim.GetNext5()
    by_key = {d['key']: d for d in found}
    require(Counter(d['key'] for d in found) == Counter(d['key'] for d in rows.values()),
            f'尺寸数量或原生引用标识不符：实际 {len(found)}，预期 {len(rows)}')
    for label, old in rows.items():
        actual = by_key[old['key']]
        require(abs(actual['mm']-old['mm'])<.002 and actual['type']==old['type'],
                f'尺寸重开后变化：{label}')
    return dict(views=[v.Name for v in views], dimensions={k:by_key[v['key']] for k,v in rows.items()},
                dangling=0, scale='1:1')


def create(sw, model, template, s, native, pdf):
    raw = sw.NewDocument(str(template), 0, 0., 0.)
    require(raw is not None, '无法打开工程图模板')
    doc = swlib.model(raw)
    try:
        drawing = wrap('IDrawingDoc', raw)
        sheet = wrap('ISheet', drawing.GetCurrentSheet())
        props = sheet.GetProperties2()
        require(len(props)>=7 and abs(props[5]-.420)<.001 and abs(props[6]-.297)<.001,
                f'请提供单页 A3 横向工程图模板；实际尺寸：{props[5:7]}')
        require(len(drawing.GetSheetNames()) == 1 and not list(get_views(drawing)), '模板须为空白单页')
        require(bool(props[4]), '此布局要求第一角投影模板')
        require(sheet.SetScale(1., 1., True, True), '无法设置图纸比例为 1:1')

        def make_view(names, x, y):
            for name in names:
                item = drawing.CreateDrawViewFromModelView3(str(model), name, x,y,0.)
                if item is not None:
                    view = wrap('IView', item)
                    view.UseSheetScale = True
                    return view
            raise RuntimeError('未能创建视图：' + '/'.join(names))

        # In first-angle projection, the right view belongs to the left and top below.
        fx, fy = .213, .191
        side = make_view(('*Right','*右视'), .070,fy)
        top = make_view(('*Top','*上视'), fx,.088)
        front = make_view(('*Front','*前视'), fx,fy)
        require(doc.ForceRebuild3(False), '新增视图重建失败')
        l,w,t = (s[k] for k in ('length_mm','width_mm','thickness_mm'))
        # GetOutline is (xmin,ymin,xmax,ymax) in meters.
        x0,y0,x1,y1 = front.GetOutline()
        for v in (front,side,top):
            ax,ay,bx,by = v.GetOutline()
            require(.035 < ax < bx < .405 and .066 < ay < by < .280, f'视图位置越界：{v.Name}')
        horizontal = line_edges(front, 0, l)
        vertical = line_edges(front, 1, w)
        thick = line_edges(side, 2, t)
        require(horizontal and vertical and thick, '无法定位板件外形边和厚度边')
        lower = min(horizontal, key=lambda item:item[0][1])[1]
        upper = max(horizontal, key=lambda item:item[0][1])[1]
        left = min(vertical, key=lambda item:item[0][0])[1]
        right = max(vertical, key=lambda item:item[0][0])[1]
        dims = {}
        values = expected(s)

        def add_dim(label, view, edges, direction, x,y):
            dims[label] = add(doc,drawing,view,edges,direction,(x,y),values[label])

        add_dim('length',front,[upper],'h',fx,y1+.024)
        add_dim('width',front,[right],'v',x1+.034,fy)
        add_dim('thickness',side,[min(thick,key=lambda a:a[0][1])[1]],'h',.070,y0-.013)
        circles = [(c,edge) for edge in view_edges(front) if (c:=swlib.circle_of(edge))
                   and abs(c[5]) > .9999]
        x_order = {i: lane for lane,i in enumerate(sorted(range(len(s['holes'])),
                   key=lambda i: s['holes'][i]['x_mm']))}
        y_order = {i: lane for lane,i in enumerate(sorted(range(len(s['holes'])),
                   key=lambda i: s['holes'][i]['y_mm']))}
        for i,h in enumerate(s['holes'],1):
            matching = [(c,e) for c,e in circles if abs(c[0]-h['x_mm'])<.002
                        and abs(c[1]-h['y_mm'])<.002 and abs(2*c[6]-h['diameter_mm'])<.002]
            require(matching, f'孔 {i} 在主视图没有可关联的圆边')
            edge = max(matching,key=lambda item:item[0][2])[1]
            px,py = fx+(h['x_mm']-l/2)/1000, fy+(h['y_mm']-w/2)/1000
            add_dim(f'hole_{i}_diameter',front,[edge],'smart',px+.006, y1+.011)
            add_dim(f'hole_{i}_x',front,[left,edge],'h', (x0+px)/2,y0-.009-.007*x_order[i-1])
            add_dim(f'hole_{i}_y',front,[lower,edge],'v', x1+.008+.006*y_order[i-1],(y0+py)/2)
        doc.ClearSelection2(True)
        require(drawing.ActivateView(''), '无法激活图纸以放置通孔说明')
        note = wrap('INote', doc.InsertNote('单位：mm\n所示圆孔均为通孔' if s['holes'] else '单位：mm'))
        require(wrap('IAnnotation',note.GetAnnotation()).SetPosition2(.320,.117,0.), '无法放置通孔说明')
        evidence = verify_drawing(raw,model,dims)
        swlib.save_as(doc,native)
        swlib.save_as(doc,pdf)
        return dims, evidence
    finally:
        sw.CloseDoc(swlib.title(doc))


def build(model, report, template, out):
    s = read_spec(model,report)
    require(template.suffix.lower()=='.drwdot', '模板须为 DRWDOT')
    require(not out.exists(), '输出目录已经存在')
    out.parent.mkdir(parents=True,exist_ok=True)
    sw = swlib.app(retries=1)
    previous = sw.GetCurrentWorkingDirectory()
    stage = Path(tempfile.mkdtemp(prefix='.sw-plate-drawing-', dir=out.parent))
    publish = None
    try:
        names = ('plate.SLDDRW','plate.pdf','plate-drawing-report.json')
        native,pdf,check = (stage/n for n in names)
        try:
            with swlib.owned_doc(sw,model) as raw:
                verify_part(raw,s)
            dims, made = create(sw,model,template,s,native,pdf)
            with swlib.owned_doc(sw,native) as raw:
                reopened = verify_drawing(raw,model,dims)
        finally:
            restore = previous if previous and Path(previous).is_dir() else str(out.parent)
            if not sw.SetCurrentWorkingDirectory(restore):
                print('警告：未能恢复 SolidWorks 工作目录',file=sys.stderr)
        result = dict(status='review_required', sw_revision=swlib.revision(sw), expected_mm=expected(s),
                      creation=made,native_reopen=reopened, pdf='生成；需要检查实际页面和标题栏',
                      scope='A3 第一角通孔板名义尺寸；不自动给定公差、材料和加工要求')
        check.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        publish = Path(tempfile.mkdtemp(prefix='.sw-plate-drawing-publish-',dir=out.parent))
        for n in names:
            shutil.copyfile(stage/n,publish/n)
        publish.rename(out)
    finally:
        for folder in (stage,publish):
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-plate-drawing-'):
                shutil.rmtree(folder,ignore_errors=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('model')
    p.add_argument('--plate-report',required=True)
    p.add_argument('--template',required=True)
    p.add_argument('--out',required=True)
    a=p.parse_args()
    try:
        build(*(Path(v).resolve(strict=True) for v in (a.model,a.plate_report,a.template)),
              Path(a.out).resolve())
    except (RuntimeError, OSError, ValueError, KeyError, TypeError) as e:
        p.exit(1,f'通孔板工程图未完成：{e}\n')


if __name__=='__main__':
    sys.exit(main())
