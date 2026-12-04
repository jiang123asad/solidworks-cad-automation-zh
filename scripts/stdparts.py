# -*- coding: utf-8 -*-
"""国标标准件参数化生成器（数据驱动）。

设计原则：**尺寸全在 data/stdparts.json，代码里不写死任何一个数**。
改规格只改数据文件，不改代码 —— 这样别人补一个 M24 不需要动 Python。

当前五族（都只用已验证的图元：直线 / 圆 / 圆弧 / 拉伸 / 切除 / 旋转切除）：
    bolt_hex      六角头螺栓（头部端面 30° 锥倒角；光杆，非真实螺纹）
    nut_hex       1 型六角螺母（两端 30° 锥倒角）
    washer_flat   平垫圈 A 级
    key_parallel  普通平键 A 型（双圆头）/ B 型（双平头）
    pin_cyl       圆柱销（两端 45° 倒角，可关）

端面锥倒角：端面直径取对边距 s，锥面 30°，切到外接圆为止（深度 0.134s）；
体积核对用独立数值积分，不依赖 API 返回值。

刻意没做的：
    - 真实螺纹（扫描切除）：慢且易失败，先用光杆 + 标注代替
    - 装饰螺纹：本机 SW2026 SP1.1 运行时接口全部拒绝（InsertCosmeticThread /
      InsertCosmeticThread2/3 报“找不到成员”，CreateDefinition(29) 返回 None），
      不实现、不宣称；证据见 references/live-validation-1.11.0.md
    - 轴承（钢球要圆周阵列，而阵列 API 在本机不可用，得走 GUI）

全规格自检（真机，一条命令）:
    python stdparts.py --check-all --out out/check-all
    # 遍历全部规格生成零件，逐件核对包围盒 + 解析体积，写 check-all.json

用法:
    python stdparts.py --list
    python stdparts.py --check-table
    python stdparts.py bolt_hex M8 --length 30 --out out/M8x30.SLDPRT
    python stdparts.py nut_hex M10 --out out/nut.sldprt
    python stdparts.py washer_flat M8
    python stdparts.py key_parallel 8x7 --length 32 --out out/key.sldprt
    python stdparts.py pin_cyl 6 --length 30

规格大小写不敏感：m8 / M8、8X7 / 8x7 / 8×7 都可以。

⚠ 数据是人工录入的常用规格子集，未逐条核对现行国标。
  首次使用务必看回读的包围盒是否等于预期尺寸。
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, 'data', 'stdparts.json')

M = 1000.0          # mm -> m
COS30 = math.cos(math.radians(30.0))
TAN30 = math.tan(math.radians(30.0))
HEX_AREA = 0.8660254037844386   # 正六边形面积系数：A = 0.866 * s^2


def chamfer_depth(s):
    """端面锥倒角深度：从对边距 s 的端面圆扩展到外接圆。"""
    return (s / (2.0 * COS30) - s / 2.0) / TAN30


def chamfer_removal(s, sides=1):
    """端面 30° 锥倒角去除体积（mm³），数值积分，独立于 SolidWorks。

    端面圆半径 a=s/2，向材料内按 r(z)=a+z*tan30 扩大，直到 r=R=s/(2cos30)。
    每层去除面积 = 六边形面积 − 六边形∩圆盘面积；圆盘超出对边时按 6 段弓形扣减。
    """
    R = s / (2.0 * COS30)
    a = s / 2.0
    h = (R - a) / TAN30
    area_hex = HEX_AREA * s * s
    n = 200
    dz = h / n
    total = 0.0
    for i in range(n):
        z = (i + 0.5) * dz
        r = a + z * TAN30
        if r <= a:
            area_int = math.pi * r * r
        else:
            area_int = math.pi * r * r - 6.0 * (
                r * r * math.acos(min(1.0, a / r)) - a * math.sqrt(max(0.0, r * r - a * a)))
        total += (area_hex - area_int) * dz
    return total * sides


def expected_volume(family, size, length=None):
    """按几何规则独立计算体积（mm³）。返回 (体积, 实际使用的长度)。

    与 SolidWorks 无关；check-all 用它做第二重核对。
    """
    data = load()
    fam = data['families'][family]
    row = fam['sizes'][size]
    if length is None:
        factor = (fam.get('defaults') or {}).get('length_factor')
        if factor:
            key = 'b' if family == 'key_parallel' else 'd'
            length = round(row[key] * factor)
    if family == 'bolt_hex':
        s, k, d = row['s'], row['k'], row['d']
        v = HEX_AREA * s * s * k + math.pi * (d / 2.0) ** 2 * length - chamfer_removal(s)
    elif family == 'nut_hex':
        s, m, d = row['s'], row['m'], row['d']
        v = HEX_AREA * s * s * m - math.pi * (d / 2.0) ** 2 * m - chamfer_removal(s, sides=2)
    elif family == 'washer_flat':
        v = math.pi * ((row['d2'] / 2.0) ** 2 - (row['d1'] / 2.0) ** 2) * row['h']
    elif family == 'key_parallel':
        b, h = row['b'], row['h']
        v = ((length - b) * b + math.pi * (b / 2.0) ** 2) * h
    elif family == 'pin_cyl':
        d, c = row['d'], row['c']
        r = d / 2.0
        v = math.pi * r * r * length - 2.0 * math.pi * c * c * (r - c / 3.0)
    else:
        raise ValueError('未知族：' + family)
    return round(v, 1), length


def load(path=DATA):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def normalize_size(family, size):
    """把 m8 / 8X7 / 8×7 / 带空格 之类统一成数据表里的规格键。"""
    s = str(size).strip().replace(' ', '')
    s = s.replace('×', 'x').replace('X', 'x').replace('*', 'x')
    if family in ('bolt_hex', 'nut_hex', 'washer_flat'):
        s = s.upper()
    return s


# ---------------------------------------------------------------------------
# 数据校验（离线可跑，CI 里用来抓录入错误）
# ---------------------------------------------------------------------------

def check_table(doc=None):
    """形状常识校验 + 单调性校验。返回 (errors, warnings)。"""
    doc = doc or load()
    fams = doc.get('families') or {}
    checks = doc.get('checks') or {}
    errs, warns = [], []

    for fam_name, fam in fams.items():
        sizes = fam.get('sizes') or {}
        if not sizes:
            errs.append('%s 没有尺寸数据' % fam_name)
            continue
        rule = checks.get(fam_name) or {}
        sort_by = rule.get('sort_by', 'd')

        for size, row in sizes.items():
            if sort_by not in row:
                errs.append('%s %s 缺主尺寸字段 %s（checks.%s.sort_by 指定的）'
                            % (fam_name, size, sort_by, fam_name))
                continue
            for key, val in rule.items():
                if '_over_' not in key:
                    continue
                if not (isinstance(val, list) and len(val) == 2):
                    errs.append('%s 的校验规则 %s 必须是 [下界, 上界]' % (fam_name, key))
                    continue
                parts = key.split('_over_', 1)
                if len(parts) != 2:
                    errs.append('%s 的校验规则名不合法: %s' % (fam_name, key))
                    continue
                a, b = parts
                lo, hi = val
                if a not in row or b not in row:
                    errs.append('%s %s 缺字段 %s/%s（校验规则要求）' % (fam_name, size, a, b))
                    continue
                if not row[b]:
                    errs.append('%s %s 的 %s 为 0，不能做比值' % (fam_name, size, b))
                    continue
                ratio = row[a] / float(row[b])
                if not (lo <= ratio <= hi):
                    errs.append('%s %s: %s/%s = %.3f，超出常识区间 [%.2f, %.2f]'
                                % (fam_name, size, a, b, ratio, lo, hi))

        # 单调性：按 sort_by 排序后，monotonic 列出的尺寸必须递增
        ordered = sorted(sizes.items(), key=lambda kv: kv[1].get(sort_by, 0))
        grow_keys = rule.get('monotonic')
        if grow_keys is None:
            grow_keys = [k for k in ('s', 'k', 'm', 'd2', 'b') if ordered and k in ordered[0][1]]
        for key in grow_keys:
            vals = [row.get(key) for _sz, row in ordered]
            if any(v is None for v in vals):
                continue
            if any(vals[i] > vals[i + 1] for i in range(len(vals) - 1)):
                warns.append('%s 的 %s 不是随 %s 单调递增: %s'
                             % (fam_name, key, sort_by, vals))

    return errs, warns


# ---------------------------------------------------------------------------
# 草图与特征小工具（只用本包已验证的调用方式）
# ---------------------------------------------------------------------------

def _sketch_on(doc, plane='前视基准面'):
    import swlib
    doc.ClearSelection2(True)
    p = swlib.find_plane(doc, plane)
    if p is None:
        raise RuntimeError('找不到基准面 %s' % plane)
    swlib.select(p)
    sk = doc.SketchManager
    sk.InsertSketch(True)
    try:
        sk.AddToDB = True          # 关掉推断，避免短边被吞点
    except Exception:
        pass
    return sk


def _close_sketch(sk):
    try:
        sk.AddToDB = False
    except Exception:
        pass
    sk.InsertSketch(True)


def _hexagon(sk, across_flats, phase_deg=30.0):
    """画正六边形：顶点在半径 R 上，两条对边间距 = across_flats。

    phase=30° 时，左右两条边垂直于 X 轴，对边距正好沿 X —— 即扳手夹的面。
    """
    R = across_flats / (2.0 * COS30)
    pts = []
    for i in range(6):
        a = math.radians(phase_deg + 60.0 * i)
        pts.append((R * math.cos(a) / M, R * math.sin(a) / M))
    for i in range(6):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % 6]
        sk.CreateLine(x0, y0, 0, x1, y1, 0)


def _extrude(doc, depth_mm, flip=False, both=False):
    """拉伸。前两个参数是 Sd / Flip，第 3 个是 Dir（双向）。

    这是 api_selftest.py 里已验证的调用序列，只把 Flip 暴露出来。
    """
    import swlib
    s = swlib.last_sketch(doc)
    if s is None:
        raise RuntimeError('没有可拉伸的草图')
    doc.ClearSelection2(True)
    s.Select2(False, 0)
    r = doc.FeatureManager.FeatureExtrusion2(
        True, flip, both, 0, 0, depth_mm / M, 0.0,
        False, False, False, False, 0, 0,
        False, False, False, False, True, True, True, 0, 0, False)
    doc.ClearSelection2(True)
    doc.ForceRebuild3(False)
    return r


def _cut(doc, depth_mm):
    """拉伸切除。Dir 必须为 True，否则切不动（实测结论）。"""
    import swlib
    s = swlib.last_sketch(doc)
    if s is None:
        raise RuntimeError('没有可切除的草图')
    doc.ClearSelection2(True)
    s.Select2(False, 0)
    r = doc.FeatureManager.FeatureCut4(
        True, False, True, 0, 0, depth_mm / M, 0.0,
        False, False, False, False, 0.0, 0.0,
        False, False, False, False, False, True, True, False, False, False,
        0, 0.0, False, True)
    doc.ClearSelection2(True)
    doc.ForceRebuild3(False)
    return r


def _end_chamfer_cut(doc, across_flats, end_z, inward=-1):
    """端面 30° 锥倒角：端面圆直径 = 对边距，锥面切到外接圆。

    本机实测（SW2026 SP1.1）：上视基准面草图的 Y 轴对应全局 −Z，
    所以剖面点用 −z 写入。inward 指向材料内部的 z 方向：
    上端面 −1，下端面 +1（方向反了切除量为 0，特征会直接失败）。
    """
    import swlib
    R = across_flats / (2.0 * COS30)
    a = across_flats / 2.0
    h = (R - a) / TAN30
    pts = [(a, -end_z), (R, -(end_z + inward * h)), (R, -end_z)]
    sk = _sketch_on(doc, '上视基准面')
    for i in range(3):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % 3]
        sk.CreateLine(x0 / M, y0 / M, 0, x1 / M, y1 / M, 0)
    sk.CreateCenterLine(0, 0, 0, 0, (end_z + h) / M, 0)
    _close_sketch(sk)
    s = swlib.last_sketch(doc)
    doc.ClearSelection2(True)
    s.Select2(False, 0)
    ft = doc.FeatureManager.FeatureRevolveCut2(
        2 * math.pi, False, 0.0, 0, 0, False, True, False, False, False)
    doc.ClearSelection2(True)
    doc.ForceRebuild3(False)
    if ft is None:
        raise RuntimeError('端面倒角旋转切除失败（s=%.2f z=%.2f）' % (across_flats, end_z))


# ---------------------------------------------------------------------------
# 五族生成器
# ---------------------------------------------------------------------------

def build_bolt_hex(sw, size, length=None, **opts):
    """六角头螺栓：头部拉伸 k，再在头部顶面开草图拉伸杆部 l。

    为什么不靠 Flip 反向拉伸：本机实测 FeatureExtrusion2 的第 2 个参数（Flip）
    不改变方向，头和杆会朝同一侧长，总长只有 max(k,l) 而不是 k+l
    （M8×30 实测 Z=30，应为 35.3）。改在头部顶面开草图，方向问题直接消失。
    """
    import swlib
    doc_data = load()['families']['bolt_hex']
    row = doc_data['sizes'][size]
    d, s, k = row['d'], row['s'], row['k']
    if length is None:
        length = round(row['d'] * doc_data['defaults']['length_factor'])
    if length <= k:
        raise ValueError('螺栓长度 %s 必须大于头高 %s' % (length, k))

    raw = swlib.new_part(sw)
    doc = swlib.model(raw)

    # 头：六边形拉伸 k，端面 30° 锥倒角
    sk = _sketch_on(doc)
    _hexagon(sk, s)
    _close_sketch(sk)
    _extrude(doc, k)
    _end_chamfer_cut(doc, s, k)
    v_head = swlib.total_volume(raw)

    # 杆：在头部顶面（z=k）开草图，再拉伸 l
    doc.ForceRebuild3(False)
    top = swlib.plane_face_at(raw, 2, k, tol=0.2)
    if top is None:
        raise RuntimeError('找不到头部顶面（z=%.2f），无法在其上建杆部草图' % k)
    doc.ClearSelection2(True)
    swlib.select(top)
    sk = doc.SketchManager
    sk.InsertSketch(True)
    try:
        sk.AddToDB = True
    except Exception:
        pass
    sk.CreateCircleByRadius(0, 0, 0, d / 2.0 / M)
    _close_sketch(sk)
    _extrude(doc, length)

    doc.ForceRebuild3(False)
    return raw, {
        'family': 'bolt_hex', 'size': size, 'standard': doc_data['standard'],
        'd': d, 's': s, 'k': k, 'length': length,
        'thread_length': row.get('b'),
        # 六边形 phase=30°：X 向是对边距 s，Y 向是对角距（标称 2R = s/cos30 ≈ 1.155s）。
        # 注意别用数据表里的 e —— 那是国标给的「对角距最小值」（扳手间隙用），
        # 比标称值小 1~2mm，拿它当包围盒会误判失败。
        # 长度 l 从「头下」量起，所以总高 = k + l。
        'expected_bbox_mm': [s, s / COS30, k + length],
        'head_volume_mm3': round(v_head, 1),
        'total_volume_mm3': round(swlib.total_volume(raw), 1),
    }


def build_nut_hex(sw, size, length=None, **opts):
    """六角螺母：六边形拉伸 m，中心通孔切除。"""
    import swlib
    doc_data = load()['families']['nut_hex']
    row = doc_data['sizes'][size]
    d, s, m = row['d'], row['s'], row['m']

    raw = swlib.new_part(sw)
    doc = swlib.model(raw)

    sk = _sketch_on(doc)
    _hexagon(sk, s)
    _close_sketch(sk)
    _extrude(doc, m)
    v_solid = swlib.total_volume(raw)

    # 两端 30° 锥倒角（先倒角，再钻孔；钻孔后倒角在本机会失败）
    _end_chamfer_cut(doc, s, 0, inward=+1)
    _end_chamfer_cut(doc, s, m)

    sk = _sketch_on(doc)
    sk.CreateCircleByRadius(0, 0, 0, d / 2.0 / M)
    _close_sketch(sk)
    _cut(doc, m * 2.0)

    doc.ForceRebuild3(False)
    return raw, {
        'family': 'nut_hex', 'size': size, 'standard': doc_data['standard'],
        'd': d, 's': s, 'm': m,
        'expected_bbox_mm': [s, s / COS30, m],
        'solid_volume_mm3': round(v_solid, 1),
        'total_volume_mm3': round(swlib.total_volume(raw), 1),
    }


def build_washer_flat(sw, size, length=None, **opts):
    """平垫圈：同心双圆一次拉伸。"""
    import swlib
    doc_data = load()['families']['washer_flat']
    row = doc_data['sizes'][size]
    d1, d2, h = row['d1'], row['d2'], row['h']

    raw = swlib.new_part(sw)
    doc = swlib.model(raw)

    sk = _sketch_on(doc)
    sk.CreateCircleByRadius(0, 0, 0, d2 / 2.0 / M)
    sk.CreateCircleByRadius(0, 0, 0, d1 / 2.0 / M)
    _close_sketch(sk)
    _extrude(doc, h)

    doc.ForceRebuild3(False)
    return raw, {
        'family': 'washer_flat', 'size': size, 'standard': doc_data['standard'],
        'd1': d1, 'd2': d2, 'h': h,
        'expected_bbox_mm': [d2, d2, h],
        'total_volume_mm3': round(swlib.total_volume(raw), 1),
    }


def build_key_parallel(sw, size, length=None, form='A', **opts):
    """普通平键。

    A 型：两端半圆（两条 CreateArc + 两条直线），B 型：双平头（矩形）。
    CreateArc 在 IModelDoc2 上（不在 ISketchManager），且 180° 圆弧的方向
    决定了它走哪一侧 —— 方向反了轮廓就闭合不上，拉伸会失败。
    B 型是 A 型失败时的兜底：矩形一定能成。
    """
    import swlib
    doc_data = load()['families']['key_parallel']
    row = doc_data['sizes'][size]
    b, h = row['b'], row['h']
    if length is None:
        length = round(row['b'] * doc_data['defaults']['length_factor'])
    if length <= b:
        raise ValueError('键长 %s 必须大于键宽 %s，否则两端圆弧会重叠' % (length, b))

    raw = swlib.new_part(sw)
    doc = swlib.model(raw)

    sk = _sketch_on(doc)
    r = b / 2.0 / M
    half = (length - b) / 2.0 / M        # 两个半圆圆心到原点的距离
    form = str(form).upper()
    if form == 'A':
        # 必须用 ISketchManager.CreateArc(XC,YC,Zc, X1,Y1,Z1, X2,Y2,Z2, Direction)。
        # IModelDoc2.CreateArc 在 SW2026 类型库里只有 4 个参数（三点+方向），
        # 拿旧版的 9 坐标写法会报 "takes from 1 to 5 positional arguments"。
        # Direction=-1 走顺时针：左端从 -90°→180°→+90° 鼓向 -X，
        # 右端从 +90°→0°→-90° 鼓向 +X，正好是两个外侧半圆。
        sk.CreateArc(-half, 0, 0, -half, -r, 0, -half, r, 0, -1)
        sk.CreateArc(half, 0, 0, half, r, 0, half, -r, 0, -1)
        sk.CreateLine(-half, r, 0, half, r, 0)
        sk.CreateLine(half, -r, 0, -half, -r, 0)
        # A 型理论体积：(矩形 (L-b)×b + 圆 πr²) × h
        expected_volume = ((length - b) * b + math.pi * (b / 2.0) ** 2) * h
    else:
        sk.CreateCornerRectangle(-length / 2.0 / M, -r, 0, length / 2.0 / M, r, 0)
        expected_volume = length * b * h
    _close_sketch(sk)
    _extrude(doc, h)

    doc.ForceRebuild3(False)
    total = swlib.total_volume(raw)
    return raw, {
        'family': 'key_parallel', 'size': size, 'standard': doc_data['standard'],
        'form': form, 'b': b, 'h': h, 'length': length,
        'expected_bbox_mm': [length, b, h],
        'expected_volume_mm3': round(expected_volume, 1),
        'volume_deviation_pct': round((total - expected_volume) / expected_volume * 100, 2),
        'total_volume_mm3': round(total, 1),
    }


def build_pin_cyl(sw, size, length=None, chamfer=True, **opts):
    """圆柱销：圆柱沿 X 拉伸，两端 45° 倒角用「旋转切除」做。

    为什么倒角不用 InsertFeatureChamfer：那个要按几何选边，选错就倒到别的边上。
    旋转切除的调用序列在 api_selftest 里已验证过（闭合三角形 + 中心线 + mark 0）。
    倒角失败不致命 —— 光杆圆柱本身就是可用零件，会如实报 chamfer_done=False。
    """
    import swlib
    doc_data = load()['families']['pin_cyl']
    row = doc_data['sizes'][size]
    d, c = row['d'], row['c']
    if length is None:
        length = round(row['d'] * doc_data['defaults']['length_factor'])
    if length <= 2 * c:
        raise ValueError('销长 %s 必须大于两倍倒角 %s' % (length, 2 * c))

    raw = swlib.new_part(sw)
    doc = swlib.model(raw)
    r = d / 2.0 / M

    # 圆柱：右视基准面法向为 X，圆在 YZ 面上，沿 X 拉伸
    sk = _sketch_on(doc, '右视基准面')
    sk.CreateCircleByRadius(0, 0, 0, r)
    _close_sketch(sk)
    _extrude(doc, length)
    v_cyl = swlib.total_volume(raw)

    chamfer_done, chamfer_err = False, None
    if chamfer:
        try:
            for x0, sgn in ((0.0, 1.0), (length / M, -1.0)):
                sk = _sketch_on(doc)          # 前视基准面：草图 X 就是全局 X（轴线方向）
                xa = x0
                xb = x0 + sgn * c / M
                sk.CreateLine(xa, (d / 2.0 - c) / M, 0, xa, r, 0)
                sk.CreateLine(xa, r, 0, xb, r, 0)
                sk.CreateLine(xb, r, 0, xa, (d / 2.0 - c) / M, 0)
                sk.CreateCenterLine(0, 0, 0, length / M, 0, 0)
                _close_sketch(sk)
                s = swlib.last_sketch(doc)
                doc.ClearSelection2(True)
                s.Select2(False, 0)
                doc.FeatureManager.FeatureRevolveCut2(
                    2 * math.pi, False, 0.0, 0, 0, False, True, False, False, False)
                doc.ClearSelection2(True)
                doc.ForceRebuild3(False)
            chamfer_done = True
        except Exception as e:
            chamfer_err = '%s: %s' % (type(e).__name__, e)
            try:
                doc.ClearSelection2(True)
                doc.ForceRebuild3(False)
            except Exception:
                pass

    doc.ForceRebuild3(False)
    info = {
        'family': 'pin_cyl', 'size': size, 'standard': doc_data['standard'],
        'd': d, 'c': c, 'length': length,
        'expected_bbox_mm': [length, d, d],
        'cylinder_volume_mm3': round(v_cyl, 1),
        'total_volume_mm3': round(swlib.total_volume(raw), 1),
        'chamfer_done': chamfer_done,
    }
    if chamfer_err:
        info['chamfer_error'] = chamfer_err
    return raw, info


BUILDERS = {
    'bolt_hex': build_bolt_hex,
    'nut_hex': build_nut_hex,
    'washer_flat': build_washer_flat,
    'key_parallel': build_key_parallel,
    'pin_cyl': build_pin_cyl,
}


# ---------------------------------------------------------------------------
# 统一入口：给 MCP 和 CLI 共用
# ---------------------------------------------------------------------------

def _bbox_mm(raw):
    """包围盒（mm），用所有面 GetBox 的并集算。

    IBody2.GetBox 在本机早期绑定下取不到（返回空），而 IFace2.GetBox 是这套代码
    统一在用的（build_flange/build_shaft/build_gear 都这么取），所以走面并集。
    """
    import swlib
    lo = [float('inf')] * 3
    hi = [float('-inf')] * 3
    found = False
    for body in swlib.bodies(raw):
        for f in swlib.faces(body):
            try:
                b = f.GetBox()
            except Exception:
                continue
            if not b or len(b) < 6:
                continue
            for i in range(3):
                lo[i] = min(lo[i], b[i] * 1000.0)
                hi[i] = max(hi[i], b[i + 3] * 1000.0)
            found = True
    if not found:
        return None
    return [round(hi[i] - lo[i], 2) for i in range(3)]


def make(family, size, length=None, out=None, sw=None, verify_tol=0.6, **opts):
    """生成零件，回读包围盒，判断是否与预期一致。

    返回 dict（不抛异常，失败也返回结构化结果），便于 MCP 直接透传。
    opts 透传给具体族的生成器（如 key 的 form、pin 的 chamfer）。
    """
    family = str(family).strip()
    if family not in BUILDERS:
        return {'ok': False, 'error': {
            'code': 'UNKNOWN_FAMILY', 'message': '未知族: %s' % family,
            'cause': '当前实现了 %d 个族' % len(BUILDERS),
            'fix': '可选: ' + ', '.join(sorted(BUILDERS))}}
    size = normalize_size(family, size)

    data = load()
    fam = data['families'].get(family) or {}
    if size not in (fam.get('sizes') or {}):
        return {'ok': False, 'error': {
            'code': 'UNKNOWN_SIZE', 'message': '%s 没有规格 %s' % (family, size),
            'cause': '数据文件里没有这个规格（大小写和 x 分隔符不敏感）',
            'fix': '可选: ' + ', '.join(sorted(fam.get('sizes') or {}))}}

    try:
        if sw is None:
            import swlib
            sw = swlib.app()
        raw, info = BUILDERS[family](sw, size, length, **opts)
    except Exception as e:
        return {'ok': False, 'error': {
            'code': 'BUILD_FAILED', 'message': '%s: %s' % (type(e).__name__, e),
            'cause': '特征没建出来，常见于草图不闭合、拉伸方向反了、切除 Dir 不为 True',
            'fix': '用 sw_features 看特征树缺哪一步；把 Flip 取反试一次'}}

    import swlib
    bbox = _bbox_mm(raw)

    exp = info.get('expected_bbox_mm') or []
    bbox_ok = None
    if bbox and exp:
        bbox_ok = all(abs(bbox[i] - exp[i]) <= verify_tol for i in range(3))

    info['bbox_mm'] = bbox
    info['bbox_matches_expected'] = bbox_ok
    info['data_status'] = data.get('data_status')

    exp_vol, length_used = expected_volume(family, size, info.get('length'))
    info['expected_volume_mm3'] = exp_vol
    if info.get('total_volume_mm3') is not None:
        info['volume_deviation_pct'] = round(
            (info['total_volume_mm3'] - exp_vol) / exp_vol * 100, 3)

    saved = None
    if out:
        try:
            p = os.path.abspath(out)
            if os.path.isdir(p) or not os.path.splitext(p)[1]:
                p = os.path.join(p, '%s-%s.SLDPRT' % (family, size))
            os.makedirs(os.path.dirname(p) or '.', exist_ok=True)
            doc = swlib.model(raw)
            if not doc.SaveAs(p):
                raise RuntimeError('SaveAs 返回 False：' + p)
            saved = p
        except Exception as e:
            info['save_error'] = str(e)
    info['saved'] = saved

    # 必须关掉自己建的文档：不关会在输出目录留下 ~$ 锁文件，
    # 后续 inspect/export 会因「File already open」直接拒绝。
    # 注意不能用 GetTitle() 去关 —— new_part() 建的是未命名零件，
    # SaveAs 之后 GetTitle 仍可能返回旧名，CloseDoc 会静默失败。
    # 正确做法：按保存路径反查 SW 里真正打开的文档，再关。
    try:
        opened = sw.GetOpenDocumentByName(saved) if saved else None
        if opened is not None:
            sw.CloseDoc(swlib.model(opened).GetTitle())
            info['closed'] = True
        else:
            # 兜底：SaveAs 后按当前文档标题再试一次
            try:
                sw.CloseDoc(swlib.model(raw).GetTitle())
                info['closed'] = True
                info['close_note'] = '按当前标题兜底关闭'
            except Exception:
                info['closed'] = False
                info['close_error'] = '保存后没在 SW 里找到该文档，可能已被关闭'
    except Exception as e:
        info['closed'] = False
        info['close_error'] = str(e)

    ok = bool(info.get('total_volume_mm3', 0) > 0) and (bbox_ok is not False)
    return {'ok': ok, 'data': info,
            'verification': {'bbox_expected': exp, 'bbox_actual': bbox,
                             'verified': bool(bbox_ok)}}


def check_all(out_root, verify_tol=0.6):
    """全部规格实机自检：一个 SW 会话内逐件生成，核对包围盒与解析体积。"""
    import swlib
    data = load()
    out_root = os.path.abspath(out_root)
    if os.path.exists(out_root):
        raise ValueError('输出目录必须尚不存在：' + out_root)
    os.makedirs(out_root)
    sw = swlib.app()
    results = []
    for family, fam in (data.get('families') or {}).items():
        for size in _sorted_sizes(family, fam, data):
            part_dir = os.path.join(out_root, '%s-%s' % (family, size))
            part = os.path.join(part_dir, '%s-%s.SLDPRT' % (family, size))
            res = make(family, size, out=part, sw=sw, verify_tol=verify_tol)
            info = res.get('data') or {}
            v_ok = None
            ev = info.get('expected_volume_mm3')
            tv = info.get('total_volume_mm3')
            if ev is not None and tv is not None:
                tol = max(0.5, abs(ev) * 0.002)
                v_ok = abs(tv - ev) <= tol
            item = dict(
                family=family, size=size, length=info.get('length'),
                bbox_mm=info.get('bbox_mm'), bbox_expected_mm=info.get('expected_bbox_mm'),
                bbox_ok=info.get('bbox_matches_expected'),
                volume_mm3=tv, volume_expected_mm3=ev, volume_ok=v_ok,
                closed=info.get('closed'), saved=info.get('saved'),
                ok=bool(res.get('ok')) and info.get('bbox_matches_expected') is True
                   and v_ok is True and info.get('closed') is True)
            results.append(item)
            print('%-12s %-4s len=%-4s bbox=%-5s vol=%s/%s ok=%s' % (
                family, size, item['length'], item['bbox_ok'], tv, ev, item['ok']), flush=True)
    failures = [r for r in results if not r['ok']]
    report = dict(schema=1, unit='mm',
                  generated_at=__import__('datetime').datetime.now().isoformat(timespec='seconds'),
                  count=len(results), failures=len(failures),
                  verify_tol_mm=verify_tol, results=results)
    path = os.path.join(out_root, 'check-all.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print('\n全规格自检：%d 件，失败 %d 件；报告 %s' % (len(results), len(failures), path))
    return report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _sorted_sizes(fam_name, fam, doc):
    """按 checks.<族>.sort_by 指定的主尺寸排序，取不到就退回名称排序。"""
    sizes = (fam.get('sizes') or {})
    rule = ((doc.get('checks') or {}).get(fam_name)) or {}
    sort_by = rule.get('sort_by', 'd')
    return sorted(sizes, key=lambda k: (sizes[k].get(sort_by, 0), k))


def _print_list(doc):
    for name, fam in (doc.get('families') or {}).items():
        print('%-12s %-30s %s' % (name, fam.get('name'),
                                  ', '.join(_sorted_sizes(name, fam, doc))))
        print('%-12s 依据 %s；参数 %s' % ('', fam.get('standard'), '/'.join(fam.get('params') or [])))
    print('\n数据状态: %s' % doc.get('data_status'))


def main():
    ap = argparse.ArgumentParser(description='国标标准件参数化生成')
    ap.add_argument('family', nargs='?',
                    help='bolt_hex / nut_hex / washer_flat / key_parallel / pin_cyl')
    ap.add_argument('size', nargs='?',
                    help='螺栓螺母垫圈 M6~M20；平键 8x7；圆柱销 4~12。大小写不敏感')
    ap.add_argument('--length', type=float, default=None, help='长度 mm（螺栓默认 2.5d，键 4b，销 5d）')
    ap.add_argument('--form', default='A', help='平键型式：A 双圆头（默认）/ B 双平头')
    ap.add_argument('--no-chamfer', action='store_true', help='圆柱销不倒角（光杆）')
    ap.add_argument('--out', default=None, help='另存为 .SLDPRT；--check-all 时为输出根目录')
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--check-table', action='store_true')
    ap.add_argument('--check-all', action='store_true',
                    help='全部规格真机自检：逐件生成 + 包围盒/解析体积核对')
    args = ap.parse_args()

    doc = load()

    if args.check_all:
        if not args.out:
            ap.error('--check-all 需要 --out 指定尚不存在的输出根目录')
        report = check_all(args.out)
        return 0 if report['failures'] == 0 else 1

    if args.check_table:
        errs, warns = check_table(doc)
        for e in errs:
            print('ERROR ' + e)
        for w in warns:
            print('WARN  ' + w)
        print('\n%d 个错误 / %d 个提醒' % (len(errs), len(warns)))
        return 1 if errs else 0

    if args.list or not args.family:
        _print_list(doc)
        return 0
    if not args.size:
        ap.error('需要规格，例如 bolt_hex M8；或加 --list / --check-all')

    res = make(args.family, args.size, length=args.length, out=args.out,
               form=args.form, chamfer=not args.no_chamfer)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get('ok') else 1


if __name__ == '__main__':
    sys.exit(main())
