# -*- coding: utf-8 -*-
"""单实体线弹性静力分析：约束面/载荷面按轴向端面指定，压力幅值可写。

前提：SolidWorks 已注册 SOLIDWORKS Simulation 插件（工具→插件 勾选一次即可；
本脚本也会尝试 LoadAddIn 兜底）。研究写入手工副本中，源文件不被修改。

用法示例：
    python -X utf8 -B fea_static.py part.SLDPRT --out result-dir \
        --fixed-axis 2 --fixed-coord 0 --load-axis 2 --load-coord 100 \
        --pressure-mpa 10 --element-mm 3 --tol-mm 0.15 --expect-mm 0.005
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path

import pythoncom
import win32com.client.gencache as gc
from win32com.client import VARIANT
import swlib

LIB = ('{B5697F4F-C68A-4685-A7B8-478AF05EF605}', 0, 19, 0)


def call0(obj, name, *args):
    attr = getattr(obj, name)
    if callable(attr):
        return attr(*args)
    if args:
        raise TypeError(name + ' not callable')
    return attr


def ensure_simulation(sw):
    """取 Simulation 回调；未加载时尝试 LoadAddIn，失败给出明确提示。"""
    obj = sw.GetAddInObject('SldWorks.Simulation')
    if obj is not None:
        return obj
    dll = Path(swlib._tlb_path()).parent / 'Simulation' / 'cosworks.dll'
    if dll.is_file():
        sw.LoadAddIn(str(dll))
        obj = sw.GetAddInObject('SldWorks.Simulation')
    if obj is None:
        raise RuntimeError('SOLIDWORKS Simulation 未加载：请在 工具→插件 勾选 '
                           'SOLIDWORKS Simulation 的活动插件后重试')
    return obj


def expected_displacement_mm(pressure_mpa, length_mm, e_mpa=200000.0):
    """等截面杆轴向压缩/拉伸解析解 pL/E（mm）。"""
    return pressure_mpa * length_mm / e_mpa


def run(sw, part, args):
    C = gc.GetModuleForTypelib(*LIB)
    raw = swlib.open_doc(sw, part, readonly=False)
    doc = swlib.model(raw)
    try:
        bodies = swlib.bodies(raw)
        if len(bodies) != 1:
            raise RuntimeError(f'静力 v1 只支持单实体，实际 {len(bodies)} 个')
        axis = args.load_axis
        fixed_face = swlib.plane_face_at(raw, axis, args.fixed_coord, tol=.05)
        load_face = swlib.plane_face_at(raw, axis, args.load_coord, tol=.05)
        if fixed_face is None or load_face is None:
            raise RuntimeError('按轴线/坐标找不到约束面或载荷面（检查 --fixed/load 轴与坐标）')

        addin = ensure_simulation(sw)._oleobj_
        cw_ole = addin.Invoke(addin.GetIDsOfNames('CosmosWorks'), 0,
                              pythoncom.DISPATCH_PROPERTYGET, True)
        csw = C.ICosmosWorks(cw_ole)
        cw_doc = C.ICWModelDoc(call0(csw, 'ActiveDoc')._oleobj_)
        mgr = C.ICWStudyManager(call0(cw_doc, 'StudyManager')._oleobj_)
        name = args.study_name
        for i in range(call0(mgr, 'StudyCount')):
            if call0(C.ICWStudy(call0(mgr, 'GetStudy', i)._oleobj_), 'Name') == name:
                call0(mgr, 'DeleteStudy', name)
        res = mgr.CreateNewStudy(name, 0, 0)
        study = C.ICWStudy((res[0] if isinstance(res, tuple) else res)._oleobj_)
        loads = C.ICWLoadsAndRestraintsManager(
            call0(study, 'LoadsAndRestraintsManager')._oleobj_)
        ents = lambda f: VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [f])
        r1 = loads.AddRestraint(0, ents(fixed_face), None)
        if (r1[1] if isinstance(r1, tuple) else r1) != 0:
            raise RuntimeError('固定约束创建失败')
        r2 = loads.AddPressure(0, ents(load_face), None)
        if (r2[1] if isinstance(r2, tuple) else r2) != 0:
            raise RuntimeError('压力载荷创建失败')
        pressure = C.ICWPressure((r2[0] if isinstance(r2, tuple) else r2)._oleobj_)
        p_ole = pressure._oleobj_
        # 本机实测：必须进入编辑会话才能写入幅值；默认单位为 Pa。
        p_ole.Invoke(p_ole.GetIDsOfNames('PressureBeginEdit'), 0,
                     pythoncom.DISPATCH_METHOD, True)
        pressure.Value = args.pressure_mpa * 1e6
        error = p_ole.Invoke(p_ole.GetIDsOfNames('PressureEndEdit'), 0,
                             pythoncom.DISPATCH_METHOD, True)
        if error != 0:
            raise RuntimeError('压力编辑会话提交失败: %r' % (error,))
        unit, value = call0(pressure, 'Unit'), call0(pressure, 'Value')
        if unit != 0 or abs(value - args.pressure_mpa * 1e6) > 1e-3:
            raise RuntimeError('压力幅值回读不符: unit=%r value=%r' % (unit, value))
        if study.CreateMesh(0, args.element_mm, args.tol_mm) != 0:
            raise RuntimeError('网格失败')
        if study.RunAnalysis() != 0:
            raise RuntimeError('求解失败')
        results = C.ICWResults(call0(study, 'Results')._oleobj_)
        got = results.GetMinMaxDisplacement(3, 0, None, 0)
        values = [float(v) for v in (got[0] if isinstance(got, tuple) else got)]
        ures_mm = values[3]
        if not math.isfinite(ures_mm) or ures_mm <= 0:
            raise RuntimeError('位移结果无效: %r' % (values,))
        evidence = dict(part=str(part), study=name, fixed=(axis, args.fixed_coord),
                        load=(axis, args.load_coord), pressure_mpa=args.pressure_mpa,
                        mesh_mm=[args.element_mm, args.tol_mm],
                        ures_max_mm=ures_mm, disp_values=values,
                        seconds=None)
        if args.expect_mm:
            rel = abs(ures_mm - args.expect_mm) / args.expect_mm
            evidence.update(expect_mm=args.expect_mm, rel_error=rel)
            if rel > args.tolerance:
                raise RuntimeError('与预期位移偏差 %.3f%% 超过 %.1f%%'
                                   % (rel * 100, args.tolerance * 100))
        return evidence
    finally:
        sw.CloseDoc(swlib.title(doc))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('part')
    ap.add_argument('--out', required=True, help='尚不存在的输出目录')
    ap.add_argument('--fixed-axis', type=int, default=2, choices=(0, 1, 2))
    ap.add_argument('--fixed-coord', type=float, default=0.0, help='约束端面坐标 mm')
    ap.add_argument('--load-axis', type=int, default=2, choices=(0, 1, 2))
    ap.add_argument('--load-coord', type=float, required=True, help='载荷端面坐标 mm')
    ap.add_argument('--pressure-mpa', type=float, required=True, help='压力 MPa（正=N/mm²）')
    ap.add_argument('--element-mm', type=float, default=3.0)
    ap.add_argument('--tol-mm', type=float, default=0.15)
    ap.add_argument('--expect-mm', type=float, default=0.0, help='预期最大位移 mm（可选对照）')
    ap.add_argument('--tolerance', type=float, default=0.02, help='对照容差（比例），默认 2%%')
    ap.add_argument('--study-name', default='FEA_STATIC')
    args = ap.parse_args()
    out = Path(args.out).resolve()
    if out.exists():
        ap.error('请选一个尚不存在的输出目录')
    t0 = time.time()
    sw = swlib.app()
    evidence = run(sw, Path(args.part).resolve(strict=True), args)
    evidence['seconds'] = round(time.time() - t0, 1)
    out.mkdir(parents=True)
    (out / 'fea-report.json').write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(evidence, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
