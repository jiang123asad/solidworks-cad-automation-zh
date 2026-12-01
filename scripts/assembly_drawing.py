# -*- coding: utf-8 -*-
"""装配 BOM 出图：等轴测视图 + 明细表 + PDF，并回读表行/表头/条目文本。

用法：
    python -X utf8 -B assembly_drawing.py --assembly assembly.SLDASM \
        --template A3.drwdot --out new-dir
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

import pythoncom
import swlib
from build_gear import require, wrap
from plate_drawing import get_views, view_edges


def create(sw, model, template, native, pdf, component_names):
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

        item = None
        for name in ('*Isometric', '*等轴测', '*Front', '*前视'):
            item = drawing.CreateDrawViewFromModelView3(str(model), name, .150, .185, 0.)
            if item is not None:
                break
        require(item is not None, '无法创建装配视图')
        view = wrap('IView', item)
        view.UseSheetScale = True
        require(doc.ForceRebuild3(False), '视图重建失败')
        edges = view_edges(view)
        require(edges, '等轴测视图没有可见边')
        ax, ay, bx, by = view.GetOutline()
        require(.010 < ax < bx < .410 and .010 < ay < by < .287,
                f'视图超出 A3 图幅：[{ax:.3f},{ay:.3f}]–[{bx:.3f},{by:.3f}]')

        doc.ClearSelection2(True)
        require(drawing.ActivateView(view.Name), '无法激活装配视图')
        # 关联式明细表：BomType=PartsOnly(1) 才会填充数据行（TopLevelOnly 仅表头，
        # 本机实测）。表注记用“强转 ITableAnnotation”读回（GetTypeInfo 本机失效）。
        doc.ClearSelection2(True)
        require(drawing.ActivateView(view.Name), '无法激活装配视图')
        table_raw = view.InsertBomTable2(False, .300, .250, 1, 1, '', '')
        doc.EditRebuild3()
        doc.ForceRebuild3(False)
        bom = dict(created=table_raw is not None, bom_type='PartsOnly')

        def scan_table():
            sheet_view = wrap('IView', drawing.GetFirstView())
            ann = sheet_view.GetFirstAnnotation3()
            guard = 0
            best = None
            while ann is not None and guard < 900:
                guard += 1
                item = wrap('IAnnotation', ann)
                try:
                    spec = item.GetSpecificAnnotation()
                except Exception:
                    spec = None
                if spec is not None:
                    try:
                        ta = wrap('ITableAnnotation', spec)
                        rows = ta.RowCount if not callable(ta.RowCount) else ta.RowCount()
                        cols = ta.ColumnCount if not callable(ta.ColumnCount) else ta.ColumnCount()
                        if rows >= 2:
                            best = (ta, rows, cols)
                            break
                    except Exception:
                        pass
                try:
                    ann = item.GetNext3()
                except Exception:
                    break
            return best

        found = scan_table()
        require(table_raw is not None and found is not None,
                '关联式明细表未生成数据行（PartsOnly 插入失败）')
        ta, rows, cols = found
        header = [ta.Text(0, c) for c in range(cols)]
        entries = [[ta.Text(r, c) for c in range(cols)] for r in range(1, rows)]
        flat = ' '.join(str(v) for row in entries for v in row).lower()
        require('shaft' in flat and 'flange' in flat,
                f'明细表条目未见组件名：{entries}')
        bom.update(rows=rows, columns=cols, header=header, entries=entries,
                   readback='ok: 关联式明细表（PartsOnly，自动跟随模型）')
        swlib.save_as(doc, native)
        swlib.save_as(doc, pdf)
        require(native.is_file() and native.stat().st_size > 0, '工程图保存为空')
        require(pdf.is_file() and pdf.stat().st_size > 0, 'PDF 导出为空')
        return dict(view=dict(name=view.Name, visible_edges=len(edges)),
                    bom=bom,
                    sheet='A3 第一角，比例 1:1', pdf_bytes=pdf.stat().st_size,
                    scope='装配等轴测视图+BOM 明细表；投影视图/球标/重量栏待扩展')
    finally:
        sw.CloseDoc(swlib.title(doc))


def build(assembly, template, out):
    require(not out.exists(), '输出目录已经存在')
    out.parent.mkdir(parents=True, exist_ok=True)
    sw = swlib.app(retries=1)
    names = ['assembly.SLDDRW', 'assembly.pdf', 'assembly-drawing-report.json']
    stage = Path(tempfile.mkdtemp(prefix='.sw-adrw-', dir=out.parent))
    publish = None
    try:
        # 打开装配以建立引用，再关闭（视图在工程图中重新挂接）
        component_names = []
        existing = sw.GetOpenDocumentByName(str(assembly))
        if existing is not None:
            # 文档已被本会话加载（无法关闭的引用态）：直接复用，不重复打开。
            asm = wrap('IAssemblyDoc', existing)
            comps = asm.GetComponents(False) or ()
            count = len(comps)
            for comp_raw in comps:
                comp = wrap('IComponent2', comp_raw)
                path = (comp.GetPathName() or '').replace(chr(92), '/')
                base = path.split('/')[-1]
                if base:
                    component_names.append(base.rsplit('.', 1)[0])
        else:
            with swlib.owned_doc(sw, assembly) as raw:
                asm = wrap('IAssemblyDoc', raw)
                comps = asm.GetComponents(False) or ()
                count = len(comps)
                for comp_raw in comps:
                    comp = wrap('IComponent2', comp_raw)
                    path = (comp.GetPathName() or '').replace(chr(92), '/')
                    base = path.split('/')[-1]
                    if base:
                        component_names.append(base.rsplit('.', 1)[0])
        info = create(sw, assembly, template, stage / names[0], stage / names[1],
                      component_names)
        if 'rows' in info['bom']:
            require(count == info['bom']['rows'] - 1,
                    f'组件数 {count} 与明细表条目数 {info["bom"]["rows"] - 1} 不一致')
        report = dict(source=str(assembly), components=count,
                      sw_revision=swlib.revision(sw), **info, files=names)
        (stage / names[2]).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
        require(all((stage / n).stat().st_size > 0 for n in names), '发现空输出文件')
        publish = Path(tempfile.mkdtemp(prefix='.sw-adrw-publish-', dir=out.parent))
        for name in names:
            shutil.copyfile(stage / name, publish / name)
        publish.rename(out)
        return report
    finally:
        while sw.GetDocumentCount() > 0 and sw.ActiveDoc is not None:
            try:
                sw.CloseDoc(swlib.title(sw.ActiveDoc))
            except Exception:
                break
        for folder in (stage, publish):
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-adrw-'):
                shutil.rmtree(folder, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--assembly', required=True)
    ap.add_argument('--template', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    try:
        assembly = Path(args.assembly).resolve(strict=True)
        template = Path(args.template).resolve(strict=True)
        require(assembly.suffix.lower() == '.sldasm', '请选择 SLDASM')
        require(template.suffix.lower() == '.drwdot', '请选择 DRWDOT 模板')
        report = build(assembly, template, Path(args.out).resolve())
        print(json.dumps(report['bom'], ensure_ascii=False))
    except (ValueError, OSError, RuntimeError) as exc:
        ap.exit(1, f'装配出图未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
