# -*- coding: utf-8 -*-
"""SolidWorks 中文助手 MCP 服务（stdio，零第三方依赖）。

设计原则：**本层不实现任何 CAD 逻辑**，只把统一入口 `cad_assistant.py` 的动作
包成 MCP 工具。所以排他锁、输入校验、--plan 预演、任务记录、失败待确认状态
这些已有机制全部继承，不存在第二套执行路径。

八个核心动作 + 标准件 + 一个受控透传：
    sw_capabilities   sw_doctor        sw_inspect      sw_export
    sw_render         sw_plate         sw_gear         sw_assembly_check
    sw_stdparts       sw_run

启动:
    python -X utf8 -B scripts/mcp_server.py            # stdio
    python -X utf8 -B scripts/mcp_server.py --list-tools

换解释器:
    MCP 宿主启动本文件用的 python 必须能 import pythoncom。
    若宿主用的是系统 Python 而 SolidWorks 环境在 .venv 里，
    设置环境变量 SW_CAD_PYTHON 指向那个解释器。
"""
import json
import os
import subprocess
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSISTANT = os.path.join(HERE, 'cad_assistant.py')

SERVER_NAME = 'solidworks-cad-assistant'
SERVER_VERSION = '1.11.0'
PROTOCOL_FALLBACK = '2024-11-05'

# 允许 sw_run 透传的动作。menu 是交互菜单、setup 会联网装依赖，都不放进来。
RUNNABLE = (
    'capabilities', 'doctor', 'inspect', 'render', 'export', 'chamfer', 'cone',
    'gear', 'spline', 'plate', 'plate-drawing', 'drawing-intake',
    'assembly-check', 'compare', 'drawing', 'backend-check', 'resolve-pending',
    'stdparts',
)


def ok(data=None, verification=None):
    body = {'ok': True}
    if data is not None:
        body['data'] = data
    if verification is not None:
        body['verification'] = verification
    return body


def fail(code, message, cause='', fix=''):
    return {'ok': False, 'error': {'code': code, 'message': message,
                                   'cause': cause, 'fix': fix}}


def _python():
    return os.environ.get('SW_CAD_PYTHON') or sys.executable


def _run(argv, timeout=1800):
    """跑统一入口。返回 (returncode, stdout, stderr)。"""
    cmd = [_python(), '-X', 'utf8', '-B', ASSISTANT] + [str(x) for x in argv]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           encoding='utf-8', errors='replace',
                           cwd=ROOT, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, '', '超时 %s 秒' % timeout
    except Exception as e:
        return None, '', '%s: %s' % (type(e).__name__, e)
    return p.returncode, p.stdout or '', p.stderr or ''


def _collect(out_dir):
    """列出输出目录里的产物与大小 —— 这是「真的生成了东西」的唯一证据。"""
    if not out_dir or not os.path.isdir(out_dir):
        return []
    items = []
    for base, _dirs, files in os.walk(out_dir):
        for fn in sorted(files):
            p = os.path.join(base, fn)
            try:
                size = os.path.getsize(p)
            except OSError:
                size = -1
            items.append({'path': os.path.relpath(p, out_dir).replace(os.sep, '/'),
                          'bytes': size})
    return items


def _dispatch(argv, out_dir=None, timeout=1800, expect_outputs=True):
    """执行 + 生成验证块。统一入口返回非零时如实报错，不吞。"""
    plan_only = '--plan' in [str(a) for a in argv]
    if plan_only:
        expect_outputs = False
    code, stdout, stderr = _run(argv, timeout=timeout)
    if code is None:
        return fail('RUN_FAILED', '统一入口没有跑完',
                    cause=stderr or '子进程异常',
                    fix='确认 python 能 import pythoncom；必要时设置 SW_CAD_PYTHON 指向 .venv 的解释器')
    outputs = _collect(out_dir) if out_dir else []
    verification = None
    if out_dir and expect_outputs:
        empty = [o['path'] for o in outputs if o['bytes'] <= 0]
        verification = {
            'out_dir': out_dir,
            'outputs': outputs,
            'empty_outputs': empty,
            'verified': bool(outputs) and not empty,
        }
    payload = {
        'action': argv[0] if argv else '',
        'exit_code': code,
        'stdout_tail': stdout[-6000:],
    }
    if stderr.strip():
        payload['stderr_tail'] = stderr[-3000:]
    if code != 0:
        body = fail('ACTION_FAILED', '统一入口返回 %s' % code,
                    cause=(stderr.strip() or stdout.strip() or '无输出')[-1500:],
                    fix='看 stdout_tail 里的中文摘要；失败后先查待确认状态，不要直接重跑写操作')
        body['data'] = payload
        if verification:
            body['verification'] = verification
        return body
    if verification and not verification['verified']:
        body = fail('NO_OUTPUT', '命令返回成功但没有可用产物',
                    cause='输出目录为空或文件为 0 字节：%s' % (out_dir,),
                    fix='不要当成功；检查 --out 是否被占用，或该动作是否需要 --plan 先看计划')
        body['data'] = payload
        body['verification'] = verification
        return body
    return ok(payload, verification)


# ---------------------------------------------------------------------------
# 八个核心动作
# ---------------------------------------------------------------------------

def t_capabilities(args):
    return _dispatch(['capabilities'], expect_outputs=False)


def t_doctor(args):
    return _dispatch(['doctor'], expect_outputs=False)


def t_inspect(args):
    argv = ['inspect', args['file']]
    if args.get('edges'):
        argv.append('--edges')
    if args.get('plan'):
        argv.append('--plan')
    return _dispatch(argv, expect_outputs=False)


def t_export(args):
    out = args['out']
    argv = ['export', args['file'], '--out', out,
            '--formats', args.get('formats') or 'x_t,step']
    if args.get('plan'):
        argv.append('--plan')
    return _dispatch(argv, out_dir=out)


def t_render(args):
    out = args['out']
    argv = ['render', args['file'], '--out', out,
            '--view', args.get('view') or 'iso']
    if args.get('plan'):
        argv.append('--plan')
    return _dispatch(argv, out_dir=out)


def t_plate(args):
    out = args['out']
    argv = ['plate', '--out', out,
            '--length', args['length'], '--width', args['width'],
            '--thickness', args['thickness']]
    for hole in (args.get('holes') or []):
        argv += ['--hole', hole]
    if args.get('plan'):
        argv.append('--plan')
    return _dispatch(argv, out_dir=out)


def t_gear(args):
    out = args['out']
    kind = args.get('kind') or 'helical'
    argv = ['gear', kind, '--out', out,
            '--module', args['module'], '--teeth', args['teeth'],
            '--width', args['width'], '--bore', args['bore']]
    for key, flag in (('pressure', '--pressure'), ('helix', '--helix'),
                      ('mate_teeth', '--mate-teeth'),
                      ('hub_diameter', '--hub-diameter'), ('hub_length', '--hub-length'),
                      ('hole_count', '--hole-count'), ('hole_circle', '--hole-circle'),
                      ('hole_diameter', '--hole-diameter'), ('chamfer', '--chamfer'),
                      ('recess_diameter', '--recess-diameter'),
                      ('recess_depth', '--recess-depth')):
        if args.get(key) is not None:
            argv += [flag, args[key]]
    if args.get('step'):
        argv.append('--step')
    if args.get('preview'):
        argv.append('--preview')
    if args.get('plan'):
        argv.append('--plan')
    return _dispatch(argv, out_dir=out)


def t_assembly_check(args):
    out = args['out']
    argv = ['assembly-check', args['file'], '--out', out]
    if args.get('plan'):
        argv.append('--plan')
    return _dispatch(argv, out_dir=out)


def t_stdparts(args):
    out = args['out']
    if args.get('check_all'):
        argv = ['stdparts', '--check-all', '--out', out]
        if args.get('plan'):
            argv.append('--plan')
        return _dispatch(argv, out_dir=out)
    if not args.get('family') or not args.get('size'):
        return fail('MISSING_ARG', '需要 family + size，或 check_all=true',
                    cause='check_all 模式不需要 family/size',
                    fix='例：{"out":"D:/o","family":"bolt_hex","size":"M8"} 或 {"out":"D:/o","check_all":true}')
    argv = ['stdparts', '--family', args['family'], '--size', args['size'], '--out', out]
    if args.get('length') is not None:
        argv += ['--length', args['length']]
    if args.get('form'):
        argv += ['--form', args['form']]
    if args.get('no_chamfer'):
        argv.append('--no-chamfer')
    if args.get('plan'):
        argv.append('--plan')
    return _dispatch(argv, out_dir=out)


# ---------------------------------------------------------------------------
# 受控透传
# ---------------------------------------------------------------------------

def t_run(args):
    action = args.get('action')
    if action not in RUNNABLE:
        return fail('ACTION_NOT_ALLOWED', '不允许透传的动作: %s' % action,
                    cause='menu 是交互菜单、setup 会联网装依赖，都不开放',
                    fix='可用动作: ' + ', '.join(RUNNABLE))
    raw = args.get('args') or []
    if not isinstance(raw, list):
        return fail('BAD_ARGS', 'args 必须是字符串数组',
                    cause='收到的是 %s' % type(raw).__name__,
                    fix='例：["--out", "D:/out", "--module", "2", "--teeth", "24"]')
    out_dir = args.get('out')
    return _dispatch([action] + [str(x) for x in raw], out_dir=out_dir)


# ---------------------------------------------------------------------------
# 工具注册表
# ---------------------------------------------------------------------------

def _schema(params):
    props, required = {}, []
    for name, (typ, desc, req) in params.items():
        props[name] = {'type': typ, 'description': desc}
        if req:
            required.append(name)
    s = {'type': 'object', 'properties': props}
    if required:
        s['required'] = required
    return s


TOOLS = [
    ('sw_capabilities', '查看能力状态与验收边界（不启动 SolidWorks）。'
                        '回答「这个功能到底能不能做、验收到什么程度」的第一入口。',
     {}, t_capabilities),
    ('sw_doctor', '检查本机环境（pythoncom、SolidWorks 注册、依赖），不启动 SolidWorks。',
     {}, t_doctor),
    ('sw_inspect', '检查一个零件：外形、体积、面数、圆边、特征树。输入必须已保存并关闭。',
     {'file': ('string', '零件绝对路径', True),
      'edges': ('boolean', '额外列出圆边', False),
      'plan': ('boolean', '只显示执行计划，不启动 SW', False)}, t_inspect),
    ('sw_export', '导出中性格式（x_t / step / iges），给旧版 SolidWorks 或其它 CAD。',
     {'file': ('string', '零件或装配绝对路径', True),
      'out': ('string', '尚不存在的输出文件夹', True),
      'formats': ('string', '逗号分隔，默认 x_t,step', False),
      'plan': ('boolean', '只显示计划', False)}, t_export),
    ('sw_render', '导出模型图形区 PNG。',
     {'file': ('string', '零件或装配绝对路径', True),
      'out': ('string', '尚不存在的输出文件夹', True),
      'view': ('string', 'iso / front / top / right', False),
      'plan': ('boolean', '只显示计划', False)}, t_render),
    ('sw_plate', '新建矩形板与圆形通孔（可编辑特征）。',
     {'out': ('string', '尚不存在的输出文件夹', True),
      'length': ('number', 'X 向板长 mm', True),
      'width': ('number', 'Y 向板宽 mm', True),
      'thickness': ('number', 'Z 向板厚 mm', True),
      'holes': ('array', '孔，元素形如 "x,y,d"；可多个', False),
      'plan': ('boolean', '只显示计划', False)}, t_plate),
    ('sw_gear', '生成齿轮演示零件：helical 外斜齿 / bevel 90° 直齿锥齿。',
     {'kind': ('string', 'helical 或 bevel，默认 helical', False),
      'out': ('string', '尚不存在的输出文件夹', True),
      'module': ('number', '模数 mm（斜齿为法向，锥齿为大端）', True),
      'teeth': ('number', '本件齿数', True),
      'width': ('number', '齿宽 mm', True),
      'bore': ('number', '轴孔直径 mm', True),
      'pressure': ('number', '压力角，度', False),
      'helix': ('number', '螺旋角，度', False),
      'mate_teeth': ('number', '配对齿数', False),
      'step': ('boolean', '同时导出 STEP', False),
      'preview': ('boolean', '同时导出预览图', False),
      'plan': ('boolean', '只显示计划', False)}, t_gear),
    ('sw_assembly_check', '只读检查现有装配：引用缺失、配合错误、静态干涉。',
     {'file': ('string', '装配绝对路径', True),
      'out': ('string', '尚不存在的输出文件夹', True),
      'plan': ('boolean', '只显示计划', False)}, t_assembly_check),
    ('sw_stdparts', '按国标参数化生成标准件：bolt_hex 螺栓 / nut_hex 螺母 / '
                    'washer_flat 平垫圈 / key_parallel 平键 / pin_cyl 圆柱销。'
                    'check_all=true 时全规格真机自检（耗时较长，报告在 out/check-all.json）。',
     {'family': ('string', 'bolt_hex | nut_hex | washer_flat | key_parallel | pin_cyl', False),
      'size': ('string', '螺栓螺母垫圈 M6~M30；平键 6x6~32x18；圆柱销 4~20', False),
      'out': ('string', '尚不存在的输出文件夹', True),
      'check_all': ('boolean', '全部规格逐件生成并核对包围盒/解析体积', False),
      'length': ('number', '长度 mm，省略用族默认（螺栓 2.5d / 键 4b / 销 5d）', False),
      'form': ('string', '平键型式 A 双圆头（默认）/ B 双平头', False),
      'no_chamfer': ('boolean', '圆柱销不倒角', False),
      'plan': ('boolean', '只显示计划', False)}, t_stdparts),
    ('sw_run', '透传统一入口的其它动作（chamfer / cone / spline / plate-drawing / '
               'drawing-intake / compare / drawing / backend-check / resolve-pending）。'
               '参数原样透传，先加 --plan 看计划最稳。',
     {'action': ('string', '动作名，如 spline', True),
      'args': ('array', '参数数组，如 ["--out","D:/o","--module","2","--teeth","20"]', False),
      'out': ('string', '可选：输出文件夹，用于产物核验', False)}, t_run),
]

TOOL_INDEX = {t[0]: t for t in TOOLS}


def list_tools():
    return [{'name': n, 'description': d, 'inputSchema': _schema(p)} for n, d, p, _f in TOOLS]


# ---------------------------------------------------------------------------
# JSON-RPC
# ---------------------------------------------------------------------------

def handle(req):
    method = req.get('method')
    rid = req.get('id')
    if method == 'initialize':
        pv = (req.get('params') or {}).get('protocolVersion') or PROTOCOL_FALLBACK
        return {'jsonrpc': '2.0', 'id': rid, 'result': {
            'protocolVersion': pv,
            'capabilities': {'tools': {'listChanged': False}},
            'serverInfo': {'name': SERVER_NAME, 'version': SERVER_VERSION}}}
    if method in ('notifications/initialized', 'initialized', 'notifications/cancelled'):
        return None
    if method == 'ping':
        return {'jsonrpc': '2.0', 'id': rid, 'result': {}}
    if method == 'tools/list':
        return {'jsonrpc': '2.0', 'id': rid, 'result': {'tools': list_tools()}}
    if method == 'tools/call':
        params = req.get('params') or {}
        name = params.get('name')
        args = params.get('arguments') or {}
        entry = TOOL_INDEX.get(name)
        if not entry:
            return {'jsonrpc': '2.0', 'id': rid, 'result': {
                'content': [{'type': 'text', 'text': '未知工具: %s' % name}], 'isError': True}}
        try:
            body = entry[3](args)
        except KeyError as e:
            body = fail('MISSING_ARG', '缺少必填参数 %s' % e,
                        cause='工具 schema 里标了 required',
                        fix='按 tools/list 里的 inputSchema 补齐')
        except Exception as e:
            body = fail('UNEXPECTED', '%s: %s' % (type(e).__name__, e),
                        cause='未捕获异常', fix=traceback.format_exc(limit=3))
        is_err = not body.get('ok', False)
        if is_err:
            e = body['error']
            text = '[%s] %s' % (e['code'], e['message'])
            if e.get('cause'):
                text += '\n原因: ' + e['cause']
            if e.get('fix'):
                text += '\n处理: ' + e['fix']
            if body.get('data'):
                text += '\n\n' + json.dumps(body['data'], ensure_ascii=False, indent=2)[:3000]
        else:
            text = json.dumps(body, ensure_ascii=False, indent=2)
        return {'jsonrpc': '2.0', 'id': rid, 'result': {
            'content': [{'type': 'text', 'text': text}], 'isError': is_err}}
    if 'id' not in req:
        return None
    return {'jsonrpc': '2.0', 'id': rid,
            'error': {'code': -32601, 'message': 'Method not found: %s' % method}}


def serve():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': None,
                                         'error': {'code': -32700, 'message': 'Parse error'}}) + '\n')
            sys.stdout.flush()
            continue
        resp = handle(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + '\n')
            sys.stdout.flush()


def main():
    if '--list-tools' in sys.argv:
        for t in list_tools():
            print('%-18s %s' % (t['name'], t['description'].split('。')[0]))
        print('\n共 %d 个工具；透传白名单 %d 个动作' % (len(TOOLS), len(RUNNABLE)))
        return 0
    try:
        serve()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
