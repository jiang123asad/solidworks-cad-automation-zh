"""校核人工或助手复核过的通孔板图纸清单；从原图追溯到名义模型。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys

import build_plate


SOURCE_TYPES = {'.pdf', '.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp'}
OUTPUTS = ('plate.SLDPRT', 'plate-report.json')
FRAME = 'face_lower_left_x_right_y_up'


def fingerprint(path):
    sha = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(chunk)
    return sha.hexdigest()


def object_keys(value, keys, label):
    if not isinstance(value, dict):
        raise ValueError(f'{label}必须是对象')
    missing, extra = keys - value.keys(), value.keys() - keys
    if missing or extra:
        raise ValueError(f'{label}字段不符；缺少：{sorted(missing)}；不支持：{sorted(extra)}')


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('清单含重复字段：' + key)
        result[key] = value
    return result


def nonstandard_number(value):
    raise ValueError('清单含非法数值：' + value)


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{label}须为 {low} 到 {high} 的整数')


def meaningful(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        raise ValueError(f'{label}须填写 1 到 1000 字的说明')


def evidence(row, label):
    object_keys(row, {'value', 'status', 'page', 'location'}, label)
    if row['status'] != 'confirmed':
        raise ValueError(f'{label}尚未确认（不得用参考值或估读值驱动模型）')
    integer(row['page'], 1, 10000, f'{label}页码')
    meaningful(row['location'], f'{label}标注出处')
    return row['value']


def dimension(row, label):
    value = evidence(row, label)
    if type(value) not in (int, float) or not 0 < value <= 2000 or not math.isfinite(value):
        raise ValueError(f'{label}须为大于 0 且不超过 2000 的有限毫米数值')
    return float(value)


def text_list(items, label):
    if not isinstance(items, list) or len(items) > 100:
        raise ValueError(f'{label}须为列表，最多 100 项')
    for item in items:
        meaningful(item, label)


def read_intake(spec_path, source_path, expected_spec_sha=None):
    """解析尺寸清单，不导入原图或启动 SolidWorks。"""
    if spec_path.suffix.lower() != '.json':
        raise ValueError('请选择图纸建模清单 JSON')
    if source_path.suffix.lower() not in SOURCE_TYPES or not source_path.is_file() or not source_path.stat().st_size:
        raise ValueError('请选择非空的原图 PDF 或 PNG/JPEG/TIFF/BMP 文件')
    with spec_path.open('rb') as stream:
        data = stream.read(256 * 1024 + 1)
    if len(data) > 256 * 1024:
        raise ValueError('图纸建模清单不可超过 256 KiB')
    spec_sha = hashlib.sha256(data).hexdigest()
    if expected_spec_sha is not None and spec_sha != expected_spec_sha:
        raise ValueError('清单已在预检后发生变更，请重新核对')
    record = json.loads(data.decode('utf-8-sig'), object_pairs_hook=unique_keys,
                        parse_constant=nonstandard_number)
    object_keys(record, {'schema_version', 'source', 'model', 'units', 'datum', 'scope',
                         'outline', 'holes', 'blockers', 'review_notes'}, '清单')
    if record['schema_version'] != '1.0':
        raise ValueError('图纸建模清单 schema_version 必须是 "1.0"')
    if record['model'] != 'rectangular_through_plate':
        raise ValueError('此模板只支持矩形圆通孔板；其他零件请走专项建模')
    text_list(record['blockers'], '几何待确认项')
    text_list(record['review_notes'], '交付复核备注')
    if record['blockers']:
        raise ValueError('有几何待确认项：' + '；'.join(record['blockers']))
    source = record['source']
    object_keys(source, {'name', 'sha256'}, '原图')
    sha = source['sha256']
    if source['name'] != source_path.name or not isinstance(sha, str) or not re.fullmatch('[a-f0-9]{64}', sha):
        raise ValueError('原图文件名或 SHA-256 格式与清单不符')
    if evidence(record['units'], '单位') != 'mm':
        raise ValueError('此模板只接受原图已确认的毫米单位')
    if evidence(record['datum'], '孔位原点与方向') != FRAME:
        raise ValueError('坐标必须已换算为板正面左下角原点、X 向右、Y 向上')
    count = evidence(record['scope'], '矩形外形、孔总数及无其他需建模特征的审阅')
    integer(count, 0, 32, '孔总数')
    dims = record['outline']
    object_keys(dims, {'length', 'width', 'thickness'}, '板外形')
    holes = record['holes']
    if not isinstance(holes, list) or len(holes) != count:
        raise ValueError(f'孔明细数量与审阅时确认的 {count} 个孔不符')
    arguments = argparse.Namespace(
        length=dimension(dims['length'], '板长'),
        width=dimension(dims['width'], '板宽'),
        thickness=dimension(dims['thickness'], '板厚'),
        hole=[])
    for index, hole in enumerate(holes, 1):
        label = f'孔 {index}'
        object_keys(hole, {'kind', 'x', 'y', 'diameter'}, label)
        if evidence(hole['kind'], f'{label}类型') != 'round_through':
            raise ValueError(f'{label}须为已确认的圆通孔；盲孔、沉孔、螺纹等请走专项建模')
        values = (dimension(hole[key], f'{label} {field}')
                  for key, field in (('x', 'X'), ('y', 'Y'), ('diameter', '直径')))
        arguments.hole.append(','.join(map(str, values)))
    geometry = build_plate.specification(arguments)
    if fingerprint(source_path) != sha:
        raise ValueError('原图 SHA-256 与清单不符，请按当前原图重新核对清单')
    return geometry, record, spec_sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('spec', type=Path)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--spec-sha256', required=True, help='由统一入口预检后传入')
    args = parser.parse_args()
    try:
        spec, intake, spec_sha = read_intake(args.spec, args.source, args.spec_sha256)
        build_plate.build(spec, args.out.resolve(),
                          drawing_intake=dict(manifest_sha256=spec_sha, manifest=intake))
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f'图纸建模未完成：{exc}\n')


if __name__ == '__main__':
    sys.exit(main())
