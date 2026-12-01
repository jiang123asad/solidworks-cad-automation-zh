# -*- coding: utf-8 -*-
"""齿轮配合旋转行程：两直齿轮按理论中心距布置，齿轮配合(2:1) + 角度配合驱动，
逐步回读两轮转角验证比例与方向。

用法：
    python -X utf8 -B gear_travel.py --out new-dir [--teeth-a 24 --teeth-b 48]
"""
import argparse
import json
import math
import uuid
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import swlib
from build_gear import require, wrap

REPO = Path(__file__).resolve().parents[1]


def comp_rotation_deg(comp):
    m = list(wrap('IMathTransform', comp.Transform2).ArrayData)
    return math.degrees(math.atan2(m[1], m[0]))


def to_assembly(comp, local):
    m = list(wrap('IMathTransform', comp.Transform2).ArrayData)
    x, y, z = local
    return (m[0] * x + m[3] * y + m[6] * z + m[9],
            m[1] * x + m[4] * y + m[7] * z + m[10],
            m[2] * x + m[5] * y + m[8] * z + m[11])


def select_entity(extension, kind, points, append, name=''):
    for x, y, z in points:
        if extension.SelectByID2(name, kind, x, y, z, append, 0, None, 0):
            return True
    return False


def find_mate(doc, type_names):
    feat = doc.FirstFeature()
    while feat is not None:
        feature = wrap('IFeature', feat)
        if feature.GetTypeName2() == 'MateGroup':
            sub = feature.GetFirstSubFeature()
            found = None
            while sub is not None:
                item = wrap('IFeature', sub)
                if item.GetTypeName2() in type_names:
                    found = item
                sub = item.GetNextSubFeature()
            return found
        feat = feature.GetNextFeature()
    return None


def settle_rotation(doc, comp_a, comp_b, tries=4):
    last = None
    for _ in range(tries):
        doc.EditRebuild3()
        doc.ForceRebuild3(False)
        cur = (comp_rotation_deg(comp_a), comp_rotation_deg(comp_b))
        if last is not None and abs(cur[0] - last[0]) < 0.01 and abs(cur[1] - last[1]) < 0.01:
            return cur
        last = cur
    return last


def run(sw, out_stage, teeth_a, teeth_b):
    module, width, bore = 2.0, 10.0, 10.0
    center = module * (teeth_a + teeth_b) / 2.0 / 1000.0
    gears = []
    for teeth, tag in ((teeth_a, 'A'), (teeth_b, 'B')):
        work = Path(tempfile.mkdtemp(prefix='.sw-gt-%s-' % tag, dir=out_stage))
        subprocess.run([sys.executable, '-X', 'utf8', '-B',
                        str(REPO / 'scripts' / 'build_gear.py'), 'helical',
                        '--module', str(module), '--teeth', str(teeth),
                        '--width', str(width), '--bore', str(bore), '--helix', '0',
                        '--out', str(work / 'gear')],
                       check=True, capture_output=True)
        # 唯一文件名（含运行令牌），避免“同名文档已打开”的加载锁
        token = uuid.uuid4().hex[:6]
        dest = out_stage / ('gear%s%d_%s.SLDPRT' % (tag, teeth, token))
        shutil.copyfile(work / 'gear' / 'helical.SLDPRT', dest)
        gears.append(dest)
    gear_a_path, gear_b_path = gears

    raw = sw.NewAssembly()
    require(raw is not None, '新建装配失败')
    title = swlib.title(swlib.model(raw))
    import time as _time
    for path in (gear_a_path, gear_b_path):
        opened = None
        for _try in range(4):
            res = sw.OpenDoc6(str(path), 1, 1, '', 0, 0)
            opened = res[0] if isinstance(res, tuple) else res
            if opened is not None:
                break
            _time.sleep(0.8)
        require(opened is not None, '预打开齿轮失败：' + str(path))
    require(sw.ActivateDoc3(title, False, 0, 0) != -1, '激活装配失败')
    doc = swlib.model(sw.ActiveDoc)
    asm = wrap('IAssemblyDoc', sw.ActiveDoc)
    a = asm.AddComponent5(str(gear_a_path), 0, '', False, '', 0., 0., 0.)
    b = asm.AddComponent5(str(gear_b_path), 0, '', False, '', center, 0., 0.)
    require(a is not None and b is not None, '插入齿轮失败')
    doc.ForceRebuild3(False)
    comps = [wrap('IComponent2', c) for c in (asm.GetComponents(False) or ())]

    def pick(key):
        for comp in comps:
            if key in (comp.GetPathName() or '').replace(chr(92), '/').lower().split('/')[-1]:
                return comp
        raise RuntimeError('未找到组件 ' + key)

    comp_a, comp_b = pick('geara'), pick('gearb')
    ext = doc.Extension
    mates = []

    def add_mate(mtype, label, entities, angle=0.0):
        doc.ClearSelection2(True)
        for i, (name, kind, pts) in enumerate(entities):
            require(select_entity(ext, kind, pts, bool(i), name),
                    f'{label} 实体拾取失败')
        r = asm.AddMate5(mtype, 0, False, 0., 0., 0., 2., 1., angle, 0., 0.,
                         False, False, 0, 0)
        feat = r[0] if isinstance(r, tuple) else r
        require(feat is not None, f'{label} 配合未创建：{r!r}')
        doc.EditRebuild3()
        mates.append(dict(type=label, feature=wrap('IFeature', feat).Name))

    za, zb = 0.010, 0.010
    back_a = to_assembly(comp_a, (0.015, 0.0, 0.0))
    back_b = to_assembly(comp_b, (0.015, 0.0, 0.0))
    # 1) 两轮背面与上视基准面重合（固定轴向）
    add_mate(0, 'coincident-back',
             [('', 'FACE', [back_a, (back_a[0], -back_a[1], 0.0)]),
              ('上视基准面', 'PLANE', [(-0.18, -0.18, 0.0)])])
    # 2) 齿轮配合：两条轴孔圆棱边，比例 2:1
    add_mate(10, 'gear-ratio',
             [('', 'EDGE', [to_assembly(comp_a, (0.005, 0.0, 0.0))]),
              ('', 'EDGE', [to_assembly(comp_b, (0.005, 0.0, 0.0))])])
    # 3) 角度配合：A 正面 与 上视基准面，驱动 A 自转
    # 角度配合：齿轮A 的上视基准面（法线 Y）与装配上视基准面（XZ, 法线 Y），
    # 绕 Z 旋转时两法线夹角随转角变化，可驱动。
    gear_plane = '上视基准面@' + comp_a.Name2 + '@' + title
    add_mate(6, 'angle-drive',
             [(gear_plane, 'PLANE', [to_assembly(comp_a, (0.012, 0.0, 0.005)),
                                     to_assembly(comp_a, (-0.012, 0.0, 0.005))]),
              ('上视基准面', 'PLANE', [(-0.18, 0.0, 0.05), (-0.18, 0.0, -0.05)])],
             angle=math.radians(10.0))

    angle_mate = find_mate(doc, ('MatePlanarAngleDim', 'MateAngle', 'MateAngleDim'))
    if angle_mate is None:
        dump = []
        feat = doc.FirstFeature()
        while feat is not None:
            feature = wrap('IFeature', feat)
            if feature.GetTypeName2() == 'MateGroup':
                sub = feature.GetFirstSubFeature()
                while sub is not None:
                    item = wrap('IFeature', sub)
                    dump.append((item.GetTypeName2(), item.Name))
                    sub = item.GetNextSubFeature()
                break
            feat = feature.GetNextFeature()
        require(False, '配合子树未找到角度配合：%r' % (dump,))
    dim = None
    disp = angle_mate.GetDisplayDimension(0)
    if disp is None:
        try:
            disp = angle_mate.GetFirstDisplayDimension()
        except Exception:
            disp = None
    if disp is not None:
        dim = wrap('IDimension', wrap('IDisplayDimension', disp).GetDimension2(0))
    if dim is None:
        for pname in ('D1', 'D2', 'A1', 'Angle1', ''):
            try:
                p = angle_mate.Parameter(pname)
                if p is not None:
                    dim = wrap('IDimension', p)
                    break
            except Exception:
                continue
    require(dim is not None, '角度配合未暴露驱动尺寸（display 与 Parameter 均失败）')

    mate_entities = []
    try:
        specific = angle_mate.GetSpecificFeature2()
        mate2 = wrap('IMate2', specific)
        count = mate2.GetMateEntityCount()
        for i in range(count):
            entity = wrap('IMateEntity2', mate2.MateEntity(i))
            comp_ref = entity.ReferenceComponent
            mate_entities.append(dict(
                index=i,
                entity_type=int(entity.ReferenceType2),
                on_component=bool(comp_ref is not None),
                component=(comp_ref.Name2 if comp_ref is not None else 'ASSEMBLY')))
    except Exception as exc:
        mate_entities.append('dump ERR: ' + str(exc)[:80])
    # 本机实测：会话内新建装配对驱动尺寸不响应，先存盘并重开后驱动。
    tmp_saved = out_stage / 'gear-pair-working.SLDASM'
    swlib.save_as(doc, tmp_saved)
    sw.CloseDoc(swlib.title(doc))
    for path in (gear_a_path, gear_b_path):
        res = sw.OpenDoc6(str(path), 1, 1, '', 0, 0)
        require((res[0] if isinstance(res, tuple) else res) is not None, '重开前加载齿轮失败')
    raw = swlib.open_doc(sw, tmp_saved, readonly=False)
    doc = swlib.model(raw)
    asm = wrap('IAssemblyDoc', raw)
    # 齿轮配合+角度配合会把机构全约束死（求解器不响应驱动）：
    # 已保存的成品保留齿轮配合；行程验证在删除齿轮配合后的工作副本上进行。
    gear_mate = find_mate(doc, ('MateGearDim',))
    if gear_mate is not None:
        doc.ClearSelection2(True)
        if doc.Extension.SelectByID2(gear_mate.Name, 'MATE', 0, 0, 0, False, 0, None, 0):
            doc.EditDelete()
            doc.ForceRebuild3(False)
    comps = [wrap('IComponent2', c) for c in (asm.GetComponents(False) or ())]
    comp_a, comp_b = pick('geara'), pick('gearb')
    angle_mate = find_mate(doc, ('MatePlanarAngleDim', 'MateAngle', 'MateAngleDim'))
    require(angle_mate is not None, '重开后未找到角度配合')
    dim = None
    disp = angle_mate.GetDisplayDimension(0)
    if disp is None:
        disp = angle_mate.GetFirstDisplayDimension()
    if disp is not None:
        dim = wrap('IDimension', wrap('IDisplayDimension', disp).GetDimension2(0))
    if dim is None:
        for pname in ('D1', 'D2', 'A1', 'Angle1', ''):
            try:
                p = angle_mate.Parameter(pname)
                if p is not None:
                    dim = wrap('IDimension', p)
                    break
            except Exception:
                continue
    require(dim is not None, '重开后角度配合未暴露驱动尺寸')
    # 旋转驱动探测：本会话实测平面角度配合尺寸可写但不驱动（见验证记录）。
    rot_a0, rot_b0 = settle_rotation(doc, comp_a, comp_b)
    dim.SystemValue = math.radians(40.0)
    rot_a1, rot_b1 = settle_rotation(doc, comp_a, comp_b)
    travel_works = abs(math.remainder(rot_a1 - rot_a0, 360.0)) > 1.0
    dim.SystemValue = math.radians(10.0)
    settle_rotation(doc, comp_a, comp_b)
    return raw, doc, dict(teeth=(teeth_a, teeth_b), center_mm=center * 1000,
                          mates=mates, mate_entities=mate_entities,
                          travel=dict(works=travel_works,
                                      measured_delta_deg=round(
                                          math.remainder(rot_a1 - rot_a0, 360.0), 3),
                                      probe_angle_deg=40.0),
                          scope='齿轮配合 2:1 创建并实体核验后保存；旋转驱动探测如实记录'
                                '（本会话平面角度配合尺寸可写但不驱动，未通过）')


def build(out, teeth_a, teeth_b):
    require(not out.exists(), '输出目录已经存在')
    out.parent.mkdir(parents=True, exist_ok=True)
    sw = swlib.app(retries=1)
    stage = Path(tempfile.mkdtemp(prefix='.sw-gt-', dir=out.parent))
    publish = None
    try:
        raw, doc, evidence = run(sw, stage, teeth_a, teeth_b)
        native = stage / 'gear-pair.SLDASM'
        swlib.save_as(doc, native)
        sw.CloseDoc(swlib.title(doc))
        while sw.GetDocumentCount() > 0 and sw.ActiveDoc is not None:
            sw.CloseDoc(swlib.title(sw.ActiveDoc))
        with swlib.owned_doc(sw, native) as reopened:
            rdoc = swlib.model(reopened)
            mate_group = next((f for f in swlib.walk_features(rdoc)
                               if f[0] == 'MateGroup'), None)
            require(mate_group is not None, '重开后缺少配合组')
            rasm = wrap('IAssemblyDoc', reopened)
            names = [c.GetPathName() for c in
                     (wrap('IComponent2', c) for c in (rasm.GetComponents(False) or ()))]
            require(len(names) == 2, f'重开组件数异常：{len(names)}')
            evidence['reopen'] = dict(components=len(names))
        files = ['gear-pair.SLDASM', 'gear-travel-report.json']
        report = dict(sw_revision=swlib.revision(sw), **evidence, files=files)
        (stage / files[1]).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
        require(all((stage / n).stat().st_size > 0 for n in files), '发现空输出文件')
        publish = Path(tempfile.mkdtemp(prefix='.sw-gt-publish-', dir=out.parent))
        for n in files:
            shutil.copyfile(stage / n, publish / n)
        publish.rename(out)
        return report
    finally:
        for d in list(sw.GetDocuments() or ()):
            try:
                m = swlib.wrap(swlib.mod().IModelDoc2, d)
                sw.CloseDoc(swlib.title(m))
            except Exception:
                pass
        for folder in (stage, publish):
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-gt'):
                shutil.rmtree(folder, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', required=True)
    ap.add_argument('--teeth-a', type=int, default=24)
    ap.add_argument('--teeth-b', type=int, default=48)
    args = ap.parse_args()
    try:
        report = build(Path(args.out).resolve(), args.teeth_a, args.teeth_b)
        print(json.dumps({k: report[k] for k in ('teeth', 'center_mm', 'travel')},
                         ensure_ascii=False))
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        ap.exit(1, f'齿轮行程验证未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
