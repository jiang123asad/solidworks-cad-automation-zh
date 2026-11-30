# -*- coding: utf-8 -*-
"""装配 v1：插装 + 同轴/重合配合 + 干涉检查 + 爆炸视图（轴 + 法兰样件）。

用法：
    python -X utf8 -B build_assembly.py --shaft shaft.SLDPRT --flange flange.SLDPRT \
        --out new-dir [--explode-mm 80] [--preview]

范围：两件插装（法兰在原点、轴先偏移再配合归位）、同轴+端面重合、干涉检查、
单步爆炸与渲染；机械配合行程、BOM 与多件装配未含。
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

X_OFFSET_M = 0.2   # 轴初始偏移（便于按坐标拾取面）


def find_components(asm, flange_path, shaft_path):
    comps = [wrap('IComponent2', c) for c in (asm.GetComponents(False) or ())]
    require(len(comps) == 2, f'预期 2 个组件，实际 {len(comps)}')

    def pick(target):
        want = target.name.lower()
        for comp in comps:
            full = (comp.GetPathName() or '').replace(chr(92), '/')
            if full.split('/')[-1].lower() == want:
                return comp
        raise RuntimeError('未按文件名找到组件：' + target.name)

    return pick(flange_path), pick(shaft_path)


def comp_translation(comp):
    data = list(wrap('IMathTransform', comp.Transform2).ArrayData)
    return [round(v * 1000, 3) for v in data[9:12]]


def select_entity(extension, kind, points, append):
    for x, y, z in points:
        if extension.SelectByID2('', kind, x, y, z, append, 0, None, 0):
            return
    require(False, f'按坐标拾取 {kind} 失败：候选 {points} append={append}')


def add_mate(asm, mate_type, label):
    result = asm.AddMate5(mate_type, 0, False, 0., 0., 0., 1., 1., 0., 0., 0.,
                          False, False, 0, 0)
    feat = result[0] if isinstance(result, tuple) else result
    require(feat is not None, f'{label} 配合未创建：{result!r}')
    return dict(type=label, feature=wrap('IFeature', feat).Name)


def run(sw, shaft_path, flange_path):
    raw = sw.NewAssembly()
    require(raw is not None, '新建装配体失败（需默认装配模板）')
    title = swlib.title(swlib.model(raw))
    # 本机实测：新 SW 会话中组件须先打开再插入，否则 AddComponent5 静默返回 None。
    for path in (flange_path, shaft_path):
        res = sw.OpenDoc6(str(path), 1, 1, '', 0, 0)
        opened = res[0] if isinstance(res, tuple) else res
        require(opened is not None, '预打开零件失败：' + str(path))
    require(sw.ActivateDoc3(title, False, 0, 0) != -1, '重新激活装配体失败')
    doc = swlib.model(sw.ActiveDoc)
    require(swlib.title(doc) == title, '当前活动文档不是装配体')
    asm = wrap('IAssemblyDoc', sw.ActiveDoc)

    a = asm.AddComponent5(str(flange_path), 0, '', False, '', 0., 0., 0.)
    b = asm.AddComponent5(str(shaft_path), 0, '', False, '', X_OFFSET_M, 0., 0.)
    require(a is not None and b is not None, '插入组件失败')
    doc.ForceRebuild3(False)
    flange, shaft = find_components(asm, flange_path, shaft_path)

    fixed = False
    doc.ClearSelection2(True)
    if flange.Select2(True, 0):
        try:
            fixed = bool(asm.FixComponent())
        except Exception:
            fixed = False
    doc.ClearSelection2(True)

    extension = doc.Extension
    # 同轴：圆柱面-圆柱面在本机不接受，改用圆棱边对（实测可行）。
    doc.ClearSelection2(True)
    select_entity(extension, 'EDGE', [(-0.015, 0.0, 0.012), (0.015, 0.0, 0.012)], False)
    select_entity(extension, 'EDGE', [(X_OFFSET_M + 0.015, 0.0, 0.0),
                                      (X_OFFSET_M - 0.015, 0.0, 0.0)], True)
    mates = [add_mate(asm, 1, 'coaxial')]
    doc.ForceRebuild3(False)
    # 同心会先移动轴；轴肩面拾取用配合后的实时位置。
    after_coax = comp_translation(shaft)
    doc.ClearSelection2(True)
    # 法兰正面(z=12) 与 轴肩面；轴向位置由配合求解，实测值写入报告。
    select_entity(extension, 'FACE', [(0.030, 0.0, 0.012), (-0.030, 0.0, 0.012)], False)
    select_entity(extension, 'FACE',
                  [(after_coax[0] + 0.012, 0.0, after_coax[2] + 0.040),
                   (after_coax[0] - 0.012, 0.0, after_coax[2] + 0.040),
                   (after_coax[0] + 0.012, 0.0, after_coax[2])], True)
    mates.append(add_mate(asm, 0, 'coincident'))
    rebuild_ok = bool(doc.ForceRebuild3(False))
    require(rebuild_ok, '装配重建失败')
    moved = comp_translation(shaft)
    require(abs(moved[0]) < 0.05, f'配合后轴未归位（X）：{moved}')

    mgr = wrap('IInterferenceDetectionMgr', asm.InterferenceDetectionManager)
    try:
        mgr.TreatCoincidenceAsInterference = False
        mgr.IncludeMultibodyPartInterferences = False
        hits = mgr.GetInterferences() or []
        count = mgr.GetInterferenceCount()
        volumes = [wrap('IInterference', i).Volume * 1e9 for i in hits]
    finally:
        mgr.Done()
    require(count == 0, f'存在干涉 {count} 处：{volumes}')

    return raw, doc, asm, dict(
        components=[flange.Name2, shaft.Name2], flange_fixed=fixed,
        mates=mates, interference=dict(count=count, volumes_mm3=volumes),
        shaft_translation_after_mates_mm=moved, rebuild=rebuild_ok,
        note='轴向位置由配合求解，实际值见 shaft_translation_after_mates_mm')


def explode(sw, doc, asm, shaft, explode_mm, preview_path):
    doc.ClearSelection2(True)
    data = wrap('ISelectionMgr', doc.SelectionManager).CreateSelectData()
    data.Mark = 1
    require(shaft.Select4(False, data, False), '以 Mark1 选择轴失败')
    before = comp_translation(shaft)
    require(asm.CreateExplodedView(), '创建爆炸视图失败')
    names = list(asm.GetExplodedViewNames() or ())
    require(names, '未取得爆炸视图名称')
    config = doc.ConfigurationManager.ActiveConfiguration
    step = config.AddExplodeStep2(explode_mm / 1000.0, 2, False, 0.0, 0, False,
                                  False, False, 0)
    require(step is not None, '爆炸步骤未创建')
    steps = config.GetNumberOfExplodeSteps()
    require(steps >= 1, f'爆炸步骤数异常：{steps}')
    doc.ForceRebuild3(False)
    after = comp_translation(shaft)
    delta = [round(a2 - b2, 3) for a2, b2 in zip(after, before)]
    require(delta[2] > 1.0, f'爆炸未产生有效位移：{delta}')
    if abs(delta[2] - explode_mm) >= .01:
        print('提示：请求 %.1f mm，SW 实际爆炸位移 %.1f mm（记录在报告）' %
              (explode_mm, delta[2]), flush=True)
    require(asm.ShowExploded2(True, names[0]), '显示爆炸视图失败')
    doc.ShowNamedView2('*Isometric', 7)
    doc.ViewZoomtofit2()
    if preview_path:
        swlib.save_bmp(doc, preview_path, w=1600, h=1100)
    return dict(view=names[0], steps=steps, translation_delta_mm=delta,
                requested_mm=explode_mm,
                note='SW2026 实测爆炸位移与请求值存在偏差，按实际记录')


def build(shaft_path, flange_path, out, explode_mm, preview):
    require(not out.exists(), '输出目录已经存在')
    out.parent.mkdir(parents=True, exist_ok=True)
    sw = swlib.app(retries=1)
    names = ['assembly.SLDASM', 'assembly-report.json'] + (
        ['assembly-exploded.png'] if preview else [])
    stage = Path(tempfile.mkdtemp(prefix='.sw-asm-', dir=out.parent))
    publish = None
    try:
        raw, doc, asm, evidence = run(sw, shaft_path, flange_path)
        try:
            comps = find_components(asm, flange_path, shaft_path)
            shaft = next(c for c in comps if 'shaft' in (c.GetPathName() or '').lower())
            evidence['explode'] = explode(
                sw, doc, asm, shaft, explode_mm,
                stage / 'assembly-exploded.png' if preview else None)
            asm.ShowExploded2(False, evidence['explode']['view'])
            doc.ClearSelection2(True)
            native = stage / names[0]
            swlib.save_as(doc, native)
        finally:
            try:
                sw.CloseDoc(swlib.title(doc))
            except Exception:
                pass
        while sw.GetDocumentCount() > 0 and sw.ActiveDoc is not None:
            sw.CloseDoc(swlib.title(sw.ActiveDoc))
        with swlib.owned_doc(sw, native) as reopened:
            rdoc = swlib.model(reopened)
            rasm = wrap('IAssemblyDoc', reopened)
            mate_group = next((f for f in swlib.walk_features(rdoc)
                               if f[0] == 'MateGroup'), None)
            require(mate_group is not None, '重开后缺少配合组')
            rcomps = len(rasm.GetComponents(False) or ())
            require(rcomps == 2, f'重开后组件数 {rcomps}')
            steps = rdoc.ConfigurationManager.ActiveConfiguration.GetNumberOfExplodeSteps()
            evidence['reopen'] = dict(components=rcomps, explode_steps=steps)
        report = dict(sources=dict(shaft=str(shaft_path), flange=str(flange_path)),
                      sw_revision=swlib.revision(sw), **evidence, files=names,
                      scope='两件插装+同轴/重合配合+干涉检查+单步爆炸；'
                            '机械配合行程与 BOM 未含')
        (stage / names[1]).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
        require(all((stage / n).stat().st_size > 0 for n in names), '发现空输出文件')
        publish = Path(tempfile.mkdtemp(prefix='.sw-asm-publish-', dir=out.parent))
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
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-asm-'):
                shutil.rmtree(folder, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--shaft', required=True)
    ap.add_argument('--flange', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--explode-mm', type=float, default=80.0, help='爆炸位移 mm（沿 +Z）')
    ap.add_argument('--preview', action='store_true')
    args = ap.parse_args()
    try:
        build(Path(args.shaft).resolve(strict=True), Path(args.flange).resolve(strict=True),
              Path(args.out).resolve(), args.explode_mm, args.preview)
    except (ValueError, OSError, RuntimeError) as exc:
        ap.exit(1, f'装配未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
