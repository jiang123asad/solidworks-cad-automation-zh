---
name: solidworks-cad-automation
description: 在 Windows 上通过本机 SolidWorks COM 和必要的 GUI 操作 CAD。用于按 PDF 或图片工程图读尺寸、复建并回读矩形通孔板，零件检查、改型和导出、A3 出图、装配引用与干涉检查、齿轮及外花键样件，以及基础装配与静力参考流程。
metadata:
  version: "1.11.0"
---

# 中文 SolidWorks 助手

面向中文用户，用本机 SolidWorks 完成可验证的 CAD 操作。优先 COM 精确定位与建模，必要时用当前宿主提供的桌面工具补充操作。环境不可用时交付脚本与明确的未验证项，不声称已生成或验证 CAD。

文件位置和每个文件的内容见 [文件说明](文件说明.md)；安装与人工阅读从 [README.md](README.md) 开始。

## 开始与任务分流

1. 确认输入、目标尺寸、配置、输出位置及目标 CAD 版本。能从文件和已有指令确定的信息直接读取；影响几何的缺失尺寸才询问，不把案例参数当设计要求。
2. 优先使用统一入口 `python -X utf8 -B scripts/cad_assistant.py`：`能力` 查询 [capabilities.json](capabilities.json)，`诊断` 只检查环境。命令见 [中文使用指南](中文使用指南.md)，安装见 [INSTALL.md](INSTALL.md)。任务加 `--plan` 先核对输入与后端；现成入口不适用时再按下表使用库或写专用脚本，不误称受入口排他锁保护。脚本路径相对 skill 根目录。
3. 按任务仅加载下列参考文件，不一次读取全部资料。

| 任务 | 入口与参考 |
|---|---|
| 零件检查、测量、特征树 | `scripts/inspect_model.py`；绑定或几何错误读 [API 排错](references/api-pitfalls.md) |
| 零件副本倒角、密封锥 | [建模配方](references/recipes.md)，再选 `seal_chamfer.py` / `add_cone.py` |
| 两版零件目录初筛 | `compare_versions.py`；结果为指标差异，不能证明几何完全相同 |
| 跨版本或跨 CAD 交付 | [能力与兼容性](references/capability-matrix.md)，再用 `export_neutral.py` |
| 阵列、镜像、独立拔模、加厚、筋、孔向导 | [已验证调用要点](references/extended-api-recipes.md)；`extended_selftest.py --out 新目录` 创建验证样件 |
| API 失败、GUI 操作 | 先读 [API 排错](references/api-pitfalls.md)，需要键鼠、窗口不可见，或双击仅在 SW 已开启时有效，先读 [GUI 协同](references/gui-and-tooling.md) |
| 实体螺纹 | [螺纹建模与出图](references/threads.md) |
| 外斜/直齿圆柱齿轮、直齿锥齿轮实体 | `齿轮` 命令；先读 [齿轮样件](references/gears.md)，直齿填 `--helix 0`（齿数 12–96），斜齿 5–30°，区分法向/大端模数、旋向及齿宽。仅限单件示例，不由 Gear Mate 代替 |
| 沿轴传扭的外渐开线花键 | `花键` 命令；先读 [花键轴样件](references/splines.md)，区分外花键、内花键和标准配合。仅生成带两端轴颈的外直齿示例 |
| 阶梯轴 / 法兰 / L 支架 | `build_shaft.py` / `build_flange.py` / `build_bracket.py`；段表、螺栓孔圈、固定孔位模式，自带解析体积与重开回读 |
| 任一本工具生成零件的 A3 三视图 | `part_drawing.py`；第一角三视图 + PDF（v1 无自动标注），零件须能 1:1 放入 A3 |
| 单实体线弹性静力 | `fea_static.py`；端面约束+端面压力（幅值可写），位移与解析对照；需已注册 SOLIDWORKS Simulation 插件，配方见 [仿真](references/simulation.md) |
| 矩形板、安装板或垫板的圆形通孔 | `板件` 命令；先读 [通孔板](references/plates.md)，以板左下角为原点填写 XY 和孔径 |
| 国标标准件（螺栓/螺母/垫圈/平键/圆柱销） | `标准件` 命令或菜单 16；先读 [标准件](references/stdparts.md)。五族各抽一规格已实机核对（包围盒 + 解析体积），尺寸表仍为人工录入、未逐条核对国标，换规格时仍须回读包围盒 |
| 按 PDF、图片或工程图复建零件 | 先读 [图纸到模型](references/drawing-intake.md)，逐项记录来源、尺寸与缺项；规则矩形圆通孔板用 `图纸建模 --plan` 预检后执行，其他零件按图纸选择专项 API 或 GUI |
| 本工具生成的规则板件出图 | `板件出图`；选本机空白 A3 第一角模板，输出关联尺寸工程图及 PDF；见 [通孔板工程图](references/plate-drawing.md) |
| 已有装配的引用、配合错误和干涉 | `装配检查` 只读处理活动配置；见 [装配检查与配合](references/assembly-mates.md) |
| 装配配合、皮带、爆炸视图 | [装配专项](references/assembly-mates.md)；区分配合创建与运动行为验证 |
| 工程图视图、BOM/气泡、孔表、尺寸与公差/焊接符号 | [工程图与标注](references/drawings-annotations.md)；按尺寸策略和实际 PDF 验收，零件几何脚本不直接适用 |
| 基础结构静力仿真、附加模块 | [基础仿真](references/simulation.md)；先确认模块可用，再核对材料/载荷/单位与解析量级 |

## 统一入口与扩展后端

统一入口见 [中文使用指南](中文使用指南.md)，一次处理一个模型。新建与改型明确填写关键尺寸，输出目录必须全新。它使用参数列表启动子进程、记录输入指纹与结果；运行期间不要并行人工编辑。失败或中断先读日志核对 SW，不自动重做写操作，恢复见 [执行与恢复](references/execution-and-recovery.md)。

需要结构化工程图时，可由用户显式配置固定提交的 wzyn 后端，见 [后端接入](references/backend-integration.md)。当前适配已在 SW2026 SP1.1 打通基础三视图/保存重开/PDF；样例尺寸不完整，不能作为生产验收；不自动安装或换后端。工程图可审视结果仍标“需要人工检查”；不能宣称外部项目所有工具均已集成。普通任务不安装依赖，只有明确调用安装环境命令才创建本包 .venv 并联网安装基础包。

## MCP 接入（可选）

`scripts/mcp_server.py` 是 stdio MCP 服务，零第三方依赖，把统一入口的八个核心动作
（能力/诊断/检查/导出/截图/板件/齿轮/装配检查）加标准件和受控透传包成 10 个工具。

**它不实现任何 CAD 逻辑**，只调用 `cad_assistant.py`，因此排他锁、输入校验、
`--plan` 预演、任务记录、失败待确认状态全部继承，不存在第二套执行路径。

写操作的工具返回里带 `verification`（输出目录、产物大小、空文件列表、verified）。
`verified` 为 false 时不要当成功 —— 命令返回 0 但没有产物，和失败是两回事。

宿主启动本文件用的 python 必须能 `import pythoncom`；若宿主用系统 Python 而
SolidWorks 环境在 `.venv` 里，设 `SW_CAD_PYTHON` 指向那个解释器。

## 操作与数据约定

- 使用 `scripts/swlib.py` 的类型库绑定和接口包装。API 输入默认 **米、弧度**；封装返回的长度为 **mm**、体积为 **mm³**，方向向量无量纲，`cone_of` 半角为度。
- 只操作本任务输入和创建的文档。脚本遇到已打开的同路径文件会退出，避免关闭用户文档或读取未保存状态；可另建输入副本继续。不要调用 `CloseAllDocuments` 或为了恢复批处理强杀 SolidWorks。
- 修改在隔离副本中完成，验证和保存成功后才发布输出。默认拒绝覆盖、同名冲突和源目标相同；需要重跑时选新的输出目录。批量失败应有非零退出码及逐件结果。
- COM 按单一线程顺序调用，不跨线程共享对象。重建后重新取得实体、面、边，避免拓扑失效。`AddToDB` 等临时状态放在 `try/finally` 中恢复。
- 平面按实际特征名和草图变换确定。不能只凭包围盒最长边确定回转轴，不能把中文模板坐标当通用规则。斜轴、多轴、偏置草图不适用现成密封锥脚本时，先明确报告边界，再用变换矩阵适配。

## 最小用法

```powershell
python scripts/doctor.py
python scripts/inspect_model.py "D:\cad\part.SLDPRT" --features --edges
python scripts/render.py "D:\cad\part.SLDPRT" "D:\deliver\part.png" iso
python scripts/seal_chamfer.py "D:\cad\part.SLDPRT" --out "D:\deliver\chamfer" --width 1.5 --angle 15
python scripts/add_cone.py "D:\deliver\cone" "D:\cad\part.SLDPRT" --width 3.37 --half-angle 75 --end hi
python scripts/export_neutral.py "D:\cad\part.SLDPRT" --out "D:\deliver\neutral" --fmt x_t,step
python scripts/compare_versions.py "D:\old" "D:\new" --out "D:\deliver\diff.txt" --json "D:\deliver\diff.json"
```

批处理的通配符由导出/改型脚本展开，PowerShell 中可传带引号的 `"D:\cad\*.SLDPRT"`。先在一个有代表性的副本验证，再批量处理。

## 验证与故障处理

特征返回对象或 `True` 只是一个信号。重建后根据目标验证：

- 加料/去料：所有实体的总体积、实体数及目标位置的面/边。体积变化方向应合理，数值使用任务尺度下的容差；面数不必增加。
- 密封锥/孔/拔模：目标端或目标面的直径、角度、位置、深度；总量变化不能代替局部尺寸验证。
- 曲面、尺寸、材料、配置、外观或等体积改形：检查对应属性/拓扑/位置，体积不变不能判失败。
- 配合与工程图：核对实体引用、求解错误和需要的运动关系；尺寸/符号须同时检查值、几何关联及实际渲染，不能只凭创建返回值。
- 仿真：核对材料、载荷/约束、单位、网格和求解返回，并用解析值或其他独立证据检查量级；云图存在不能代替数值验证。
- 保存：检查 API 布尔值、错误位与警告位、文件生成，再关闭并重新打开输出核对目标指标。中性格式导出脚本只检查保存与文件生成；导入兼容性需在接收方或回读测试验证。

```python
import swlib
sw = swlib.app()
with swlib.owned_doc(sw, r"D:\cad\part.SLDPRT") as raw:
    doc = swlib.model(raw)
    print(swlib.total_volume(raw), swlib.total_faces(raw))
    for kind, name, depth in swlib.walk_features(doc):
        print(depth, kind, name)
```

失败时依次检查活动文档/配置、生成绑定签名、选择类型和 Mark、草图闭合与变换、方向和作用范围。一次只改一个有依据的因素；同一失败最多尝试两种有理由的修正，随后记录失败或切 GUI。崩溃/RPC 断连后停止本批并保留结果，由用户处理其他未保存文档后再恢复。

## 证据与交付

如果由本任务启动了独立的自动化实例，记录其进程 ID。任务结束后按 [后台实例排查](references/gui-and-tooling.md#关闭窗口后双击模型没反应) 检查是否残留；只有明确属于本任务且已关闭全部文档的实例才能正常退出。若用户要看成品，在其桌面的可见实例打开准确的输出文件，并核对图形区与特征树。

1.3.0 增加本机 SW2026 SP1.1 的螺纹、21 个配合用例、爆炸、工程图标注及基础静力实测记录，详见 [实测范围](references/runtime-validation.md)。孔表 PDF 与皮带联动为部分通过；机械配合全行程和完整生产出图仍有未验证项。仿真求解/结果回读通过，后续云图显示调整触发 SW 崩溃，已停止该批。`extended_selftest.py` 仍提供前轮 11 项可重跑的高级样例；本轮专项提供调用参考，未包装为通用自动建模脚本。通过的是给定几何与参数，不能称为全部功能认证。插件注册表只说明注册状态，不能证明许可证或模块计算通过。

交付实际输出路径、逐件成功/失败、关键前后指标、保存/回读结果和未完成验证。装配体中替换改型零件需额外检查引用、配置和配合；不能把单个零件副本当作已更新的完整装配。

按图建模时，交付尺寸清单、SW 回读和原图对应关系。1.9.0 读一张样图复建了两孔板，复建模型也重新出图，详见 [1.9.0 实机记录](references/live-validation-1.9.0.md)。1.9.3 在 SW2026 SP1.1 上以“附加现有实例”方式重跑全部现有入口（含 STEP 回导、A3 出图与图纸建模正负例），详见 [1.9.3 实机记录](references/live-validation-1.9.3.md)；新增 F10–F14 功能流程与 P02–P12 典型零件仍未实现。

齿轮实机验证范围见 [齿轮样件](references/gears.md)，既有工作流见 [1.4.1 实测](references/live-validation-1.4.1.md)。外部工程图解析以新输出目录中的结构化报告为准，不从混杂控制台日志截取 JSON。

1.10.0 新增三样：标准件参数化生成、MCP 服务、离线 CI。
1.11.0 把标准件扩到 5 族 44 个规格并全部实机自检（`标准件 --check-all` / 菜单 17），
螺栓头部与螺母两端加了 30° 锥端面倒角；新增标准件连接副样件（螺栓+垫圈+螺母）。
装饰螺纹在本机运行时接口被全部拒绝（`InsertCosmeticThread/2/3` 报“找不到成员”，
`CreateDefinition(29)` 返回 None），**不要声称能加装饰螺纹**。
已有规格的尺寸仍在人工尺寸表里，换规格仍须回读包围盒；全量结果见
[1.11.0 实机记录](references/live-validation-1.11.0.md)。
验收中修掉三个真机才暴露的问题：Flip 不改变拉伸方向、`IModelDoc2.CreateArc` 在 SW2026
类型库里只有 4 个参数（要用 `ISketchManager.CreateArc` 的 10 参数版）、`CloseDoc` 用旧标题会静默失败。
