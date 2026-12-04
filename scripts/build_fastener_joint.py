# -*- coding: utf-8 -*-
"""标准件连接副 v1：螺栓 + 垫圈 + 螺母 堆叠装配样件。

用法:
    python -X utf8 -B build_fastener_joint.py --size M8 --out new-dir [--bolt-length 30] [--preview]

内容：用 stdparts 三个生成器建件（同一 SW 会话）→ 新建装配 → 插装 →
同轴 + 端面重合配合 → 干涉检查 → 保存重开核对组件与配合。

范围：光杆螺栓 + 光孔螺母的几何堆叠演示；未含螺纹啮合、夹紧力、BOM 工程图；
配合后的相对位置由 SW 求解，实测值写入报告。
"""
import argparse
import json
import shutil
import tempfile
from pathlib import Path

import swlib
import stdparts
from build_gear import require, wrap
from build_assembly import select_entity

POS_X = (0.05, 0.08)   # 插入时的 X 偏置（m），同轴配合后归零


def build_parts(sw, size, bolt_length, folder):
    parts = {}
    for fam, length in (('bolt_hex', bolt_length), ('washer_flat', None), ('nut_hex', None)):
        name = '%s-%s.SLDPRT' % (fam, size)
        path = folder / name
        res = stdparts.make(fam, size, length=length, out=str(path), sw=sw)
        require(res.get('ok'), '生成 %s 失败: %s' % (name, res.get('error')))
        parts[fam] = path
    return parts


def comp_by_file(asm, filename):
    for c in (asm.GetComponents(False) or ()):
        comp = wrap('IComponent2', c)
        full = (comp.GetPathName() or '').replace('\\', '/')
        if full.split('/')[-1].lower() == filename.lower():
            return comp
    raise RuntimeError('未按文件名找到组件：' + filename)


def comp_box(comp):
    """组件包围盒（装配坐标，mm）：[xmin,ymin,zmin,xmax,ymax,zmax]。"""
    box = comp.GetBox(False, False)
    return [round(v * 1000.0, 2) for v in box] if box else None


def run(sw, parts, size, bolt_length):
    data = stdparts.load()
    bolt = data['families']['bolt_hex']['sizes'][size]
    washer = data['families']['washer_flat']['sizes'][size]
    nut = data['families']['nut_hex']['sizes'][size]
    d, k = bolt['d'], bolt['k']
    d1, d2, h = washer['d1'], washer['d2'], washer['h']
    m = nut['m']
    require(bolt_length is None or bolt_length > k, '螺栓长度必须大于头高')

    raw = sw.NewAssembly()
    require(raw is not None, '新建装配体失败（需默认装配模板）')
    title = swlib.title(swlib.model(raw))
    for path in parts.values():
        res = sw.OpenDoc6(str(path), 1, 1, '', 0, 0)
        opened = res[0] if isinstance(res, tuple) else res
        require(opened is not None, '预打开零件失败：' + str(path))
    require(sw.ActivateDoc3(title, False, 0, 0) != -1, '重新激活装配体失败')
    doc = swlib.model(sw.ActiveDoc)
    require(swlib.title(doc) == title, '当前活动文档不是装配体')
    asm = wrap('IAssemblyDoc', sw.ActiveDoc)

    # AddComponent5 的 X/Y/Z 是组件包围盒中心的位置（本机实测），
    # 螺栓插到原点时，头部顶面在 z = k - (k+L)/2。
    head_top = k - (k + bolt_length) / 2.0
    b = asm.AddComponent5(str(parts['bolt_hex']), 0, '', False, '', 0., 0., 0.)
    w = asm.AddComponent5(str(parts['washer_flat']), 0, '', False, '',
                          POS_X[0], 0., (head_top + h / 2.0) / 1000.0)
    n = asm.AddComponent5(str(parts['nut_hex']), 0, '', False, '',
                          POS_X[1], 0., (head_top + h + m / 2.0) / 1000.0)
    require(b is not None and w is not None and n is not None, '插入组件失败')
    doc.ForceRebuild3(False)
    bolt_c = comp_by_file(asm, parts['bolt_hex'].name)
    wash_c = comp_by_file(asm, parts['washer_flat'].name)
    nut_c = comp_by_file(asm, parts['nut_hex'].name)

    if not bolt_c.IsFixed():
        doc.ClearSelection2(True)
        if bolt_c.Select2(True, 0):
            try:
                asm.FixComponent()
            except Exception:
                pass
        doc.ClearSelection2(True)
    require(bolt_c.IsFixed(), '螺栓未能固定')

    ext = doc.Extension

    def sel_count():
        return doc.SelectionManager.GetSelectedObjectCount2(-1)

    def add_mate_locked(mate_type, label):
        result = asm.AddMate5(mate_type, 2, False, 0., 0., 0., 1., 1., 0., 0., 0.,
                              False, True, 0, 0)
        feat = result[0] if isinstance(result, tuple) else result
        require(feat is not None, '%s 配合未创建：%r' % (label, result))
        return dict(type=label, feature=wrap('IFeature', feat).Name)

    def select_planar(comp, z_mm, append):
        """在组件实体里找 z=z_mm 的平面并选中（ISurface 法向不保证朝外，只按 z 定位）。"""
        import swlib as _sl
        for raw_body in (comp.GetBodies2(0) or ()):
            body = _sl.wrap(_sl.mod().IBody2, raw_body)
            for f in _sl.faces(body):
                try:
                    box = f.GetBox()
                except Exception:
                    continue
                if not box or len(box) < 6:
                    continue
                zmin, zmax = box[2] * 1000.0, box[5] * 1000.0
                if abs(zmin - z_mm) > 0.05 or abs(zmax - z_mm) > 0.05:
                    continue
                try:
                    surf = _sl.wrap(_sl.mod().ISurface, f.GetSurface())
                    if not surf.IsPlane():
                        continue
                except Exception:
                    continue
                ent = _sl.wrap(_sl.mod().IEntity, f)
                if ent.Select2(append, 0):
                    return True
        return False

    mates = []
    bbox = comp_box(bolt_c)
    bcx = (bbox[0] + bbox[3]) / 2000.0
    bcy = (bbox[1] + bbox[4]) / 2000.0
    btop = bbox[5] / 1000.0

    # 1) 垫圈下端面与螺栓头顶面重合（插入时已按包围盒中心对位）
    doc.ClearSelection2(True)
    require(select_planar(wash_c, 0.0, False), '选垫圈下端面失败')
    require(select_planar(bolt_c, k, True), '选螺栓头顶面失败')
    require(sel_count() == 2, '端面选择数 %d' % sel_count())
    mates.append(add_mate_locked(0, '垫圈端面'))
    doc.ForceRebuild3(False)
    wbox = comp_box(wash_c)
    require(wbox and abs(wbox[2] - head_top) < 0.3
            and abs(wbox[5] - (head_top + h)) < 0.3,
            '垫圈端面未贴合：bbox=%s' % wbox)

    # 2) 垫圈内孔与螺栓杆同轴
    doc.ClearSelection2(True)
    wbox = comp_box(wash_c)
    select_entity(ext, 'EDGE',
                  [(POS_X[0] + d1 / 2000.0, 0.0, wbox[2] / 1000.0),
                   (POS_X[0] - d1 / 2000.0, 0.0, wbox[2] / 1000.0)], False)
    select_entity(ext, 'EDGE', [(bcx + d / 2000.0, bcy, btop),
                                (bcx - d / 2000.0, bcy, btop)], True)
    mates.append(add_mate_locked(1, '垫圈同轴'))
    doc.ForceRebuild3(False)
    wbox = comp_box(wash_c)
    require(wbox and abs((wbox[0] + wbox[3]) / 2) < 0.3
            and abs(wbox[2] - head_top) < 0.3,
            '垫圈未归位：bbox=%s' % wbox)

    # 3) 螺母下端面与垫圈上端面重合
    doc.ClearSelection2(True)
    require(select_planar(nut_c, 0.0, False), '选螺母下端面失败')
    require(select_planar(wash_c, h, True), '选垫圈上端面失败')
    require(sel_count() == 2, '端面选择数 %d' % sel_count())
    mates.append(add_mate_locked(0, '螺母端面'))
    doc.ForceRebuild3(False)
    nbox = comp_box(nut_c)
    require(nbox and abs(nbox[2] - (head_top + h)) < 0.3
            and abs(nbox[5] - (head_top + h + m)) < 0.3,
            '螺母端面未贴合：bbox=%s' % nbox)

    # 4) 螺母内孔与螺栓杆同轴
    doc.ClearSelection2(True)
    nbox = comp_box(nut_c)
    select_entity(ext, 'EDGE',
                  [(POS_X[1] + d / 2000.0, 0.0, nbox[2] / 1000.0),
                   (POS_X[1] - d / 2000.0, 0.0, nbox[2] / 1000.0)], False)
    select_entity(ext, 'EDGE', [(bcx + d / 2000.0, bcy, btop),
                                (bcx - d / 2000.0, bcy, btop)], True)
    mates.append(add_mate_locked(1, '螺母同轴'))
    doc.ForceRebuild3(False)
    nbox = comp_box(nut_c)
    require(nbox and abs((nbox[0] + nbox[3]) / 2) < 0.3
            and abs(nbox[2] - (head_top + h)) < 0.3,
            '螺母未归位：bbox=%s' % nbox)

    mgr = wrap('IInterferenceDetectionMgr', asm.InterferenceDetectionManager)
    try:
        mgr.TreatCoincidenceAsInterference = False
        mgr.IncludeMultibodyPartInterferences = False
        hits = mgr.GetInterferences() or []
        count = mgr.GetInterferenceCount()
        volumes = [wrap('IInterference', i).Volume * 1e9 for i in hits]
    finally:
        mgr.Done()
    require(count == 0, '存在干涉 %d 处：%s' % (count, volumes))

    comps = [bolt_c.Name2, wash_c.Name2, nut_c.Name2]
    return raw, doc, asm, dict(
        size=size, bolt_length=bolt_length, components=comps, bolt_fixed=bool(bolt_c.IsFixed()),
        mates=mates, interference=dict(count=count, volumes_mm3=volumes),
        boxes_mm=dict(bolt=comp_box(bolt_c), washer=comp_box(wash_c), nut=comp_box(nut_c)),
        stack=dict(head_top_z_mm=head_top, washer_box_z=comp_box(wash_c)[2:6:3],
                   nut_box_z=comp_box(nut_c)[2:6:3]),
        note='光杆螺栓+光孔螺母的几何堆叠；未验证螺纹啮合与夹紧力')


def build(size, bolt_length, out, preview):
    require(not out.exists(), '输出目录已经存在')
    out.parent.mkdir(parents=True, exist_ok=True)
    sw = swlib.app(retries=1)
    names = ['joint.SLDASM', 'joint-report.json'] + (['joint.png'] if preview else [])
    stage = Path(tempfile.mkdtemp(prefix='.sw-joint-', dir=out.parent))
    try:
        parts_dir = stage / 'parts'
        parts_dir.mkdir()
        parts = build_parts(sw, size, bolt_length, parts_dir)
        raw, doc, asm, evidence = run(sw, parts, size, bolt_length)
        if preview:
            doc.ShowNamedView2('*Isometric', 7)
            doc.ViewZoomtofit2()
            swlib.save_bmp(doc, stage / 'joint.png', w=1600, h=1100)
        swlib.save_as(doc, stage / names[0])
        try:
            sw.CloseDoc(swlib.title(doc))
        except Exception:
            pass
        while sw.GetDocumentCount() > 0 and sw.ActiveDoc is not None:
            sw.CloseDoc(swlib.title(sw.ActiveDoc))
        with swlib.owned_doc(sw, stage / names[0]) as reopened:
            rdoc = swlib.model(reopened)
            rasm = wrap('IAssemblyDoc', reopened)
            comps = len(rasm.GetComponents(False) or ())
            require(comps == 3, '重开后组件数 %d' % comps)
            mate_group = next((f for f in swlib.walk_features(rdoc)
                               if f[0] == 'MateGroup'), None)
            require(mate_group is not None, '重开后缺少配合组')
            evidence['reopen'] = dict(components=comps, mate_group=mate_group[1])
        report = dict(sources={k: str(v.name) for k, v in parts.items()},
                      sw_revision=swlib.revision(sw), **evidence, files=names,
                      scope='三件堆叠 + 端面重合/同轴配合 + 干涉检查；未含螺纹啮合与 BOM 出图')
        (stage / names[1]).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
        require(all((stage / n).stat().st_size > 0 for n in names), '发现空输出文件')
        publish = Path(tempfile.mkdtemp(prefix='.sw-joint-publish-', dir=out.parent))
        for name in names:
            shutil.copyfile(stage / name, publish / name)
        for p in parts.values():
            shutil.copyfile(p, publish / p.name)
        publish.rename(out)
        return report
    finally:
        while sw.GetDocumentCount() > 0 and sw.ActiveDoc is not None:
            try:
                sw.CloseDoc(swlib.title(sw.ActiveDoc))
            except Exception:
                break
        shutil.rmtree(stage, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description='标准件连接副样件（螺栓+垫圈+螺母）')
    ap.add_argument('--size', default='M8', help='公称直径规格，如 M8 / M10')
    ap.add_argument('--bolt-length', type=float, default=None,
                    help='螺栓长度 mm；省略用族默认（2.5d）')
    ap.add_argument('--out', required=True, help='尚不存在的输出文件夹')
    ap.add_argument('--preview', action='store_true', help='额外保存等轴测 PNG')
    ap.add_argument('--plan', action='store_true', help='只校验参数，不启动 SW')
    args = ap.parse_args()
    data = stdparts.load()
    for fam in ('bolt_hex', 'washer_flat', 'nut_hex'):
        if args.size not in data['families'][fam]['sizes']:
            raise SystemExit('%s 没有规格 %s；可选 %s' % (
                fam, args.size, '、'.join(data['families'][fam]['sizes'])))
    length = args.bolt_length
    if length is None:
        length = round(data['families']['bolt_hex']['sizes'][args.size]['d'] * 2.5)
    if args.plan:
        print('连接副计划：%s 螺栓(长 %s) + 垫圈 + 螺母 → %s' % (args.size, length, args.out))
        return 0
    report = build(args.size, length, Path(args.out).resolve(), args.preview)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
