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
from plate_drawing import get_views, view_edges


def create(sw, model, template, native, pdf):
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
        swlib.save_as(doc, native)
        swlib.save_as(doc, pdf)
        require(native.is_file() and native.stat().st_size > 0, '工程图保存为空')
        require(pdf.is_file() and pdf.stat().st_size > 0, 'PDF 导出为空')
        return dict(views=views, sheet='A3 第一角，比例 1:1', pdf_bytes=pdf.stat().st_size,
                    scope='通用三视图 v1：无自动尺寸/剖视/BOM/公差，需人工补标')
    finally:
        sw.CloseDoc(swlib.title(doc))


def build(part, template, out):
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
        info = create(sw, part, template, native, pdf)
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
    args = ap.parse_args()
    try:
        part = Path(args.part).resolve(strict=True)
        template = Path(args.template).resolve(strict=True)
        require(part.suffix.lower() == '.sldprt', '请选择 SLDPRT')
        require(template.suffix.lower() == '.drwdot', '请选择 DRWDOT 模板')
        build(part, template, Path(args.out).resolve())
    except (ValueError, OSError, RuntimeError) as exc:
        ap.exit(1, f'通用出图未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
