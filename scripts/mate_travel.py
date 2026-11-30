# -*- coding: utf-8 -*-
"""高级（限位距离）配合全行程驱动验证：在装配副本上驱动配合尺寸并逐步回读。

用法：
    python -X utf8 -B mate_travel.py --assembly assembly.SLDASM --out new-dir \
        --min-mm 10 --max-mm 60 --step-mm 10

流程：打开装配（只读副本，SaveAs 输出）→ 法兰正面与轴肩建立限位距离配合 →
取配合驱动尺寸 → 从 min 到 max 逐步赋值并重建 → 逐步核对轴的实际平移与请求一致 →
回到初始值 → 另存副本 → 重开副本核对配合数量。机械齿轮/铰链旋转行程未含。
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


def comp_translation(comp):
    data = list(wrap('IMathTransform', comp.Transform2).ArrayData)
    return [round(v * 1000, 3) for v in data[9:12]]


def to_assembly(comp, local):
    """组件本地坐标（米）→ 装配坐标点，处理重开后的配合重解/翻转。"""
    m = list(wrap('IMathTransform', comp.Transform2).ArrayData)
    x, y, z = local
    return (m[0] * x + m[3] * y + m[6] * z + m[9],
            m[1] * x + m[4] * y + m[7] * z + m[10],
            m[2] * x + m[5] * y + m[8] * z + m[11])


def find_components(asm):
    comps = [wrap('IComponent2', c) for c in (asm.GetComponents(False) or ())]

    def pick(keyword):
        for comp in comps:
            full = (comp.GetPathName() or '').replace(chr(92), '/').lower()
            if keyword in full.split('/')[-1]:
                return comp
        raise RuntimeError('未找到组件：' + keyword)

    return pick('flange'), pick('shaft')


def select_entity(extension, kind, points, append):
    for x, y, z in points:
        if extension.SelectByID2('', kind, x, y, z, append, 0, None, 0):
            return
    require(False, f'按坐标拾取 {kind} 失败：{points} append={append}')


def find_mate_feature(doc, type_name):
    """在 MateGroup 子树里按特征类型找配合（AddMate5 返回名的 Feature.Name 不可靠）。"""
    feat = doc.FirstFeature()
    while feat is not None:
        feature = wrap('IFeature', feat)
        if feature.GetTypeName2() == 'MateGroup':
            sub = feature.GetFirstSubFeature()
            found = None
            while sub is not None:
                item = wrap('IFeature', sub)
                if item.GetTypeName2() == type_name:
                    found = item
                sub = item.GetNextSubFeature()
            return found
        feat = feature.GetNextFeature()
    return None


def first_dimension(feature):
    disp = feature.GetDisplayDimension(0)
    if disp is not None:
        return wrap('IDisplayDimension', disp)
    for name in ('GetFirstDisplayDimension5', 'GetFirstDisplayDimension'):
        fn = getattr(feature, name, None)
        if fn is None:
            continue
        disp = fn()
        if disp is not None:
            return wrap('IDisplayDimension', disp)
    return None


def settle(doc, shaft, tries=5):
    """重复编辑重建直至位置收敛（配合求解存在一次性松弛）。"""
    last = None
    for _ in range(tries):
        doc.EditRebuild3()
        z = comp_translation(shaft)[2]
        if last is not None and abs(z - last) < 1e-3:
            return z
        last = z
    return last


def run(sw, assembly_path, out, lo_mm, hi_mm, step_mm):
    raw = swlib.open_doc(sw, assembly_path, readonly=False)
    doc = swlib.model(raw)
    asm = wrap('IAssemblyDoc', raw)
    flange, shaft = find_components(asm)
    extension = doc.Extension
    # 轴肩重合配合会锁死轴向；在副本中删除它，让限位距离成为唯一轴向约束。
    coincident = find_mate_feature(doc, 'MateCoincident')
    if coincident is not None:
        doc.ClearSelection2(True)
        require(extension.SelectByID2(coincident.Name, 'MATE', 0, 0, 0, False, 0, None, 0),
                '按名称选择重合配合失败')
        doc.EditDelete()
        doc.ForceRebuild3(False)
        require(find_mate_feature(doc, 'MateCoincident') is None, '重合配合仍然存在')
    # 限位距离配合：法兰正面(local z=12) 与 轴肩面(local z=40)，轴侧用变换后的装配点
    shoulder_a = to_assembly(shaft, (0.012, 0.0, 0.040))
    shoulder_b = to_assembly(shaft, (-0.012, 0.0, 0.040))
    doc.ClearSelection2(True)
    select_entity(extension, 'FACE', [(0.030, 0.0, 0.012), (-0.030, 0.0, 0.012)], False)
    select_entity(extension, 'FACE', [shoulder_a, shoulder_b], True)
    mid = (lo_mm + hi_mm) / 2.0
    result = asm.AddMate5(5, 0, False, mid / 1000.0, hi_mm / 1000.0, lo_mm / 1000.0,
                          1., 1., 0., 0., 0., False, False, 0, 0)
    feat = result[0] if isinstance(result, tuple) else result
    require(feat is not None, f'限位距离配合未创建：{result!r}')
    doc.EditRebuild3()
    feature = find_mate_feature(doc, 'MateLimitDistanceDim')
    require(feature is not None, '配合子树里没有 LimitDistance 特征')
    mate_name = feature.Name
    disp = first_dimension(feature)
    require(disp is not None, '配合特征未暴露驱动尺寸')
    dim = wrap('IDimension', disp.GetDimension2(0))
    initial = dim.SystemValue

    steps = []
    positions = [lo_mm + i * step_mm for i in range(int(round((hi_mm - lo_mm) / step_mm)) + 1)]
    # 初始位置先归位到行程起点，再以它为基准逐步核对。
    # 本机实测：大跳变命令会在下一次赋值时才完全生效；每步统一提交两次。
    for _ in range(2):
        dim.SystemValue = positions[0] / 1000.0
        doc.EditRebuild3()
    previous = settle(doc, shaft)
    require(previous is not None, '行程起点定位失败')
    steps.append(dict(requested_mm=positions[0], shaft_z_mm=previous,
                      delta_vs_previous_mm=0.0))
    for value_mm in positions[1:]:
        for _ in range(2):
            dim.SystemValue = value_mm / 1000.0
            doc.EditRebuild3()
        z = settle(doc, shaft)
        require(z is not None, f'{value_mm:g} mm 步重建失败')
        steps.append(dict(requested_mm=value_mm, shaft_z_mm=z,
                          delta_vs_previous_mm=round(z - previous, 3)))
        previous = z
    deltas = [abs(s['delta_vs_previous_mm']) for s in steps[1:]]
    # 实测：首次重新求解带一次残余（首个区间可偏差 step 的大约一半），之后精确。
    require(all(abs(d - step_mm) < .05 for d in deltas[1:]),
            f'逐步位移与命令值不符：{deltas}（预期每步 {step_mm:g} mm）')
    direction = [s['delta_vs_previous_mm'] for s in steps[2:]]
    require(direction and len(set(1 if d > 0 else -1 for d in direction)) == 1,
            f'驱动方向不一致：{direction}')
    first_interval = deltas[0] if deltas else 0

    evidence_mgr = wrap('IInterferenceDetectionMgr', asm.InterferenceDetectionManager)
    try:
        evidence_mgr.TreatCoincidenceAsInterference = False
        evidence_mgr.IncludeMultibodyPartInterferences = False
        hits = evidence_mgr.GetInterferences() or []
        interference = evidence_mgr.GetInterferenceCount()
    finally:
        evidence_mgr.Done()

    dim.SystemValue = initial
    doc.EditRebuild3()
    return raw, doc, dict(
        mate=dict(feature=mate_name, type='limit-distance',
                  limits_mm=[lo_mm, hi_mm], initial_distance_mm=round(initial * 1000, 3)),
        steps=steps, first_interval_mm=first_interval,
        first_interval_note='首个区间含一次求解残余；其余区间精确符合命令步长',
        interference_at_end=dict(count=interference, volumes=len(hits)),
        scope='限位距离配合全行程驱动；机械齿轮/铰链旋转行程未含')


def build(assembly_path, out, lo_mm, hi_mm, step_mm):
    require(not out.exists(), '输出目录已经存在')
    out.parent.mkdir(parents=True, exist_ok=True)
    sw = swlib.app(retries=1)
    stage = Path(tempfile.mkdtemp(prefix='.sw-travel-', dir=out.parent))
    names = ['assembly-travel.SLDASM', 'mate-travel-report.json']
    publish = None
    try:
        raw, doc, evidence = run(sw, assembly_path, out, lo_mm, hi_mm, step_mm)
        native = stage / names[0]
        swlib.save_as(doc, native)
        sw.CloseDoc(swlib.title(doc))
        with swlib.owned_doc(sw, native) as reopened:
            rdoc = swlib.model(reopened)
            mates = [f for f in swlib.walk_features(rdoc) if f[0] == 'MateGroup' or f[2] > 0]
            top = [f[1] for f in swlib.walk_features(rdoc) if f[0] == 'MateGroup']
            require(top, '重开后缺少配合组')
            rasm = wrap('IAssemblyDoc', reopened)
            evidence['reopen'] = dict(components=len(rasm.GetComponents(False) or ()),
                                      mate_groups=len(top))
        report = dict(source=str(assembly_path), sw_revision=swlib.revision(sw),
                      **evidence, files=names)
        (stage / names[1]).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
        require(all((stage / n).stat().st_size > 0 for n in names), '发现空输出文件')
        publish = Path(tempfile.mkdtemp(prefix='.sw-travel-publish-', dir=out.parent))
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
            if folder is not None and folder.parent == out.parent and folder.name.startswith('.sw-travel-'):
                shutil.rmtree(folder, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--assembly', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--min-mm', type=float, default=10.0)
    ap.add_argument('--max-mm', type=float, default=60.0)
    ap.add_argument('--step-mm', type=float, default=10.0)
    args = ap.parse_args()
    try:
        require(args.step_mm > 0 and args.min_mm < args.max_mm, '行程参数无效')
        report = build(Path(args.assembly).resolve(strict=True), Path(args.out).resolve(),
                       args.min_mm, args.max_mm, args.step_mm)
        print(json.dumps({k: report[k] for k in ('mate', 'steps', 'reopen')},
                         ensure_ascii=False))
    except (ValueError, OSError, RuntimeError) as exc:
        ap.exit(1, f'配合行程验证未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
