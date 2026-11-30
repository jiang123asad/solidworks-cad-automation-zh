"""Offline section geometry for external, unshifted gear demonstration parts."""
from dataclasses import asdict, dataclass
import math


@dataclass(frozen=True)
class GearSpec:
    kind: str
    module: float
    teeth: int
    width: float
    bore: float
    pressure: float = 20.0
    helix: float = 0.0  # Signed degrees. Positive twists CCW along +Z.
    mate_teeth: int = 0


def dimensions(s):
    if s.kind not in ('helical', 'bevel'):
        raise ValueError('齿轮类型必须是 helical 或 bevel')
    if type(s.teeth) is not int or not 12 <= s.teeth <= 96:
        raise ValueError('演示建模范围：齿数 12–96')
    for key, value, lo, hi in (
        ('模数', s.module, 1, 6), ('齿宽', s.width, 3, 36),
        ('轴孔直径', s.bore, 2, 230), ('压力角', s.pressure, 20, 25),
    ):
        if not math.isfinite(value) or not lo <= value <= hi:
            raise ValueError(f'{key}须在 {lo}–{hi} 内')

    beta = math.radians(s.helix)
    delta = 0.0
    axial = s.width
    addendum = s.module
    cone_distance = None
    scale = 1.0
    if s.kind == 'helical':
        if not math.isfinite(s.helix) or abs(s.helix) > 30 or 0 < abs(s.helix) < 5 or s.mate_teeth:
            raise ValueError('直齿填螺旋角 0；斜齿轮螺旋角绝对值须在 5–30 度；不填配对齿数')
        rp = s.module * s.teeth / (2 * math.cos(beta))
        alpha = math.atan(math.tan(math.radians(s.pressure)) / math.cos(beta))
        twist = axial * math.tan(beta) / rp
        if abs(twist) > math.radians(25):
            raise ValueError('本建模流程限制总扭转量不超过 25 度，请减小齿宽或螺旋角')
    else:
        if type(s.mate_teeth) is not int or not 18 <= s.mate_teeth <= 96 or s.helix:
            raise ValueError('直齿锥齿轮只支持 90° 轴交角，配对齿数 18–96，不填螺旋角')
        delta = math.atan2(s.teeth, s.mate_teeth)
        rp = s.module * s.teeth / 2
        cone_distance = rp / math.sin(delta)
        if s.width > min(cone_distance / 3, 10 * s.module):
            raise ValueError('锥齿轮齿宽不得超过锥距的 1/3 或 10 倍模数中的较小者')
        axial = s.width * math.cos(delta)
        scale = 1 - s.width / cone_distance
        # Layout approximation: planar involute with the transverse projection
        # of tooth depth, then homothetic scaling toward the apex.
        addendum *= math.cos(delta)
        alpha = math.radians(s.pressure)
        twist = 0.0

    ra, rf, rb = rp + addendum, rp - 1.25 * addendum, rp * math.cos(alpha)
    if s.bore / 2 + s.module > rf * scale:
        raise ValueError('轴孔过大：最小端齿根与轴孔之间须保留至少一个模数')
    half_pitch_tooth = math.pi / (2 * s.teeth)
    half_tip = half_pitch_tooth + involute(alpha) - involute(math.acos(rb / ra))
    half_root = half_pitch_tooth + involute(alpha) - involute(math.acos(rb / max(rb, rf)))
    if not 0 < half_tip < half_root < math.pi / s.teeth:
        raise ValueError('该组参数产生零齿顶厚度或相邻齿根重叠')
    return dict(pitch_radius_mm=rp, base_radius_mm=rb, tip_radius_mm=ra,
                root_radius_mm=rf, transverse_pressure_deg=math.degrees(alpha),
                pitch_cone_angle_deg=math.degrees(delta), cone_distance_mm=cone_distance,
                axial_width_mm=axial, end_scale=scale, twist_deg=math.degrees(twist),
                half_tip_rad=half_tip, half_root_rad=half_root)


def involute(alpha):
    return math.tan(alpha) - alpha


def stations(s, d):
    """Sketch sections: one for the twist sweep, two for the tapered loft."""
    start = [(0., 1., 0.)]
    return start if s.kind == 'helical' else start + [(d['axial_width_mm'], d['end_scale'], 0.)]


def contour(s, d, scale=1.0, phase=0.0):
    """Return ordered tangential flank splines, circular arcs and root transitions."""
    rb, rf, ra, rp = (d[k] for k in ('base_radius_mm', 'root_radius_mm',
                                    'tip_radius_mm', 'pitch_radius_mm'))
    t0, t1 = (math.sqrt((r / rb)**2 - 1) for r in (max(rf, rb), ra))
    flank = []
    for i in range(9):
        t = t0 + (t1 - t0) * i / 8
        half = math.pi / (2 * s.teeth) + involute(math.acos(rb / rp)) - (t - math.atan(t))
        flank.append((rb * math.hypot(1, t), half))
    step = 2 * math.pi / s.teeth
    for i in range(s.teeth):
        center = phase + step * i

        def point(r, angle):
            return (scale * r * math.cos(center + angle), scale * r * math.sin(center + angle))

        left = [point(r, -h) for r, h in flank]
        right = [point(r, h) for r, h in reversed(flank)]
        half_root = flank[0][1]
        if rf < rb:
            yield 'line', (point(rf, -half_root), left[0])
        yield 'spline', left
        yield 'arc', (left[-1], right[0], point(ra, 0))
        yield 'spline', right
        r0 = point(rf, half_root)
        if rf < rb:
            yield 'line', (right[-1], r0)
        yield 'arc', (r0, point(rf, step - half_root), point(rf, step / 2))


def summary(s):
    d = dimensions(s)
    return dict(spec=asdict(s), dimensions=d, sections=len(stations(s, d)),
                scope='几何演示样件；无齿根刀具包络、公差、啮合或强度验收')
