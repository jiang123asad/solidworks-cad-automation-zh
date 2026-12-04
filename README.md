# 中文 SolidWorks 自动建模与出图 · 1.11.0

[![offline-ci](https://github.com/jiang123asad/solidworks-cad-automation-zh/actions/workflows/ci.yml/badge.svg)](https://github.com/jiang123asad/solidworks-cad-automation-zh/actions/workflows/ci.yml)

**中文菜单和命令，连接本机 SolidWorks；从核对尺寸到原生模型、工程图和 PDF。**

可以在 Windows 上双击中文菜单，也可以交给支持 Skills 的 AI 使用。已有 PDF 或图片时，先对照原图核对尺寸清单；规则矩形圆通孔板可直接复建，再生成 A3 三视图、关联名义尺寸和 PDF。其他零件和工程图可按需参考专项做法。

独立社区项目，与 Dassault Systèmes / SOLIDWORKS 无官方关联或背书。需要合法许可的本机 SolidWorks；本包不附带软件、模型或官方模板。新增及有权授权的修改使用 [MIT](LICENSE)，已知上游及原包来源限制见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 最快开始

1. 将本文件夹放到可写位置。已安装 Windows Python 3.9+ 时，双击 **启动助手.cmd**。
2. 首次选“环境检查”；若缺依赖，双击 **安装基础环境.cmd**，在本文件夹创建独立 `.venv`，安装 pywin32/Pillow。该安装步骤会联网，不修改系统 Python 或宿主配置。
3. 再打开助手，按中文菜单选任务，填写已保存且已关闭的输入文件与一个全新的输出文件夹。没有 Python 时按 [INSTALL.md](INSTALL.md) 手动准备。
4. 完成后查看终端显示的报告目录：中文摘要、JSON 记录与执行日志。失败或中断后先检查状态，不直接重复改型。

也可以让 AI 使用 [SKILL.md](SKILL.md)，或直接执行：

```powershell
python -X utf8 -B scripts/cad_assistant.py 能力
python -X utf8 -B scripts/cad_assistant.py 诊断
python -X utf8 -B scripts/cad_assistant.py 检查 "D:\cad\轴.SLDPRT" --plan
python -X utf8 -B scripts/cad_assistant.py 检查 "D:\cad\轴.SLDPRT"
python -X utf8 -B scripts/cad_assistant.py 导出 "D:\cad\轴.SLDPRT" --out "D:\deliver\neutral" --formats step,x_t
```

安装独立环境后，命令中的 `python` 可替换为 `.venv\Scripts\python.exe`。`--plan` 仅检查参数并显示执行计划，不启动 SW。

## 从读图到出图

1. **核对尺寸。** 按[图纸到模型](references/drawing-intake.md)记录尺寸、原图出处和缺项。影响几何的缺项先澄清。
2. **复建原生零件。** 规则矩形圆通孔板选菜单 **15 图纸建模**，或直接输入尺寸选 **12 通孔板**，保存后重开核对几何。
3. **生成并复查工程图。** 选 **13 通孔板出图**生成原生工程图和 PDF。核对实际 PDF、尺寸关联和图纸方向；加工前还需补齐材料、公差、技术要求和标题栏。

## 可运行的功能与专项参考

| 能力 | 当前交付 | 关键范围 |
|---|---|---|
| 中文入口与结果摘要 | 双击菜单、中文命令别名、环境检查、任务记录 | 安装器不会自动安装 SW 或配置 AI 宿主 |
| 零件检查、图形区图像、导出与对比 | 本地可执行脚本 | 导出仅校验保存/非空文件；对比不是几何等价证明 |
| 倒角与指定端密封锥 | 副本输出，明确填写尺寸 | 只适用脚本规定的轴对齐几何 |
| 外斜/直齿圆柱齿轮与 90° 直齿锥齿轮 | [齿轮样件](references/gears.md)，菜单 10 或 `齿轮` 命令，输出原生零件 | 齿形演示，需人工复核；直齿无变位/根切修正；不覆盖配对啮合、制造齿根和公差 |
| 外渐开线花键轴 | [花键样件](references/splines.md)，菜单 11 或 `花键` 命令，输出原生轴和可选 STEP | 直齿外花键，固定 30° 压力角，两端同径；不校验标准配合 |
| 矩形板与圆形通孔 | [通孔板](references/plates.md)，菜单 12 或 `板件` 命令 | 支持任意孔坐标和独立孔径；重开回读，不生成工程图 |
| 通孔板出图 | [A3 三视图及全套名义尺寸](references/plate-drawing.md)，菜单 13 | 规则板件，不替代制造公差与标题栏审查 |
| 阶梯轴 / 法兰 / L 支架 | `build_shaft.py` / `build_flange.py` / `build_bracket.py`，单实体回读验证 | 演示零件族；无键槽、密封面、筋等结构 |
| 通用三视图 v1 | `part_drawing.py`：A3 第一角三视图 + PDF | 无自动尺寸/剖视/BOM/公差 |
| 单实体静力 FEA | `fea_static.py`：端面约束+压力（幅值可写）+网格/求解/位移回读 | 不含接触/疲劳/非线性/运动 |
| 装配套件 v1 | `build_assembly.py` 插装+同轴/重合+干涉+爆炸；`mate_travel.py` 限位距离全行程 | 两件样件；机械齿轮/铰链旋转行程未含 |
| 装配 BOM 出图 | `assembly_drawing.py` 等轴测视图+BOM 表+PDF | 表头已插入；行填充受 IBomTable 运行时接口阻塞，需目检/后续修复 |
| 现有装配检查 | [引用、配合错误与静态干涉](references/assembly-mates.md)，菜单 14 | 只检查活动配置，不创建配合或验证机构行程 |
| 按图纸建模 | [读图、建模、回读](references/drawing-intake.md)，菜单 15 | 需先复核清单；自动建模限矩形圆通孔板 |
| 国标标准件 | [螺栓/螺母/垫圈/平键/圆柱销](references/stdparts.md)，菜单 16 或 `标准件` 命令；菜单 17 / `--check-all` 全量自检 | 5 族 44 规格实机自检通过；螺栓/螺母有 30° 锥端面倒角；尺寸表人工录入、未逐条核对纸质国标；装饰螺纹本机接口被拒，未实现 |
| 标准件连接副 | `build_fastener_joint.py`（螺栓+垫圈+螺母，M8 样件） | 同轴配合、干涉 0、重开核对；轴向由插入坐标给定，未含螺纹啮合与 BOM 出图 |
| MCP 服务 | `scripts/mcp_server.py`，10 个工具，零第三方依赖；[接入示例](references/mcp-setup.md) | 只转发统一入口的动作，不另开执行路径；宿主 python 需能 import pythoncom |
| 螺纹、配合、爆炸、图纸标注与仿真 | [专项实测索引](references/threads-mates-drawings-simulation.md) | 未统一封装为通用命令；部分项目仍有验收缺口 |
| 扩展工程图后端 | 固定提交的本机 CLI 适配器 | 自行安装与配置；基础三视图、保存重开与 PDF 已联调，完整尺寸仍需人工验收 |

机器可读范围见 [capabilities.json](capabilities.json)，每个文件的用途见 [文件说明.md](文件说明.md)。详细命令见 [中文使用指南](中文使用指南.md)；完整流程的覆盖和待补功能见 [日常工作评估](references/daily-work.md)。

## 让结果更可靠的措施

统一入口通过同一用户的排他锁避免本包的多个入口同时操作 SW，记录输入 SHA256 与预期输出，并在失败/中断后保留待确认状态。它不能锁住用户手动操作、其他 CAD 程序或绕过入口的旧脚本。运行期间不要并行编辑任务模型。

入口不设置“超时就重跑”的写操作逻辑；COM 调用超时不代表修改已经停止。执行完成也不等于生产验收，具体尺寸、工程图和仿真按任务核对。详情见 [执行与恢复](references/execution-and-recovery.md)。

如果关闭窗口后，双击零件只在已经打开 SolidWorks 时有效，先查是否残留自动化实例。处理步骤与实测见 [GUI 协同](references/gui-and-tooling.md#关闭窗口后双击模型没反应)。

## 验证范围

**1.11.0 的标准件已在 SW2026 SP1.1 实机验收。** 五族共 **44 个规格全部实机生成**，
用「包围盒 + 解析体积」双重核对，全部通过（体积最大偏差 0.015%，只是显示取整）。
新增的螺栓头部 / 螺母两端 30° 锥倒角也在全量自检里逐件核对；
装饰螺纹在本机运行时接口被全部拒绝，**不实现、不宣称**（证据见
[1.11.0 实机记录](references/live-validation-1.11.0.md)）。

下表为 1.11.0 抽检的五个规格（体积含端面倒角），全量 44 规格结果见
[1.11.0 实机记录](references/live-validation-1.11.0.md)。

| 族 | 规格 | 包围盒实测 | 体积实测 / 解析 |
|---|---|---|---|
| 六角头螺栓 | M8×30 | 13 × 15.01 × 35.3 | 2276.5 / 2276.5 |
| 六角螺母 | M10 | 16 × 18.48 × 8.4 | 1175.9 / 1175.9 |
| 平垫圈 | M8 | 16 × 16 × 1.6 | 233.0 / 233.0 |
| 普通平键 A 型 | 8×7×32 | 32 × 8 × 7 | 1695.9 / 1695.9 |
| 圆柱销（带倒角） | Φ6×30 | 30 × 6 × 6 | 824.7 / 824.7 |

圆柱销倒角 c 已按 GB/T 119.1 表核对（Φ6 为 1.2）；螺栓/螺母端面倒角与
44 规格全量核对见 [1.11.0 实机记录](references/live-validation-1.11.0.md)。

1.10.0 验收过程中修掉三个真机才暴露的问题：`FeatureExtrusion2` 的 Flip 参数不改变方向、
`IModelDoc2.CreateArc` 在 SW2026 类型库里只有 4 个参数、`CloseDoc` 用旧标题会静默失败。
详见 [1.10.0 实机验收](references/live-validation-1.10.0.md)。
其余功能沿用各版本所列的实测范围。离线部分 `python tests/run_offline.py` 通过 92 项。

1.9.7 装配 BOM 升级为**关联式明细表**：`InsertBomTable2` 须用 `BomType=PartsOnly(1)`（TopLevelOnly 只出表头），数据行自动跟随模型；表注记用“强转 ITableAnnotation + RowCount 属性”读回（GetTypeInfo 本机失效）。齿轮/铰链**旋转驱动**在本机已判定不可行并给出证据链（角度配合尺寸可写不驱动、EditMate 后重建触发文档断开、铰链创建被拒），`gear_travel.py` 仅保留安全探测路径。

1.9.6 出图与齿轮配合：法兰族出图支持 A-A 轴截面剖视（水平剖切线）与 2:1 局部图（视图内圈选）；齿轮配合 2:1 创建并做实体核验后保存（旋转驱动在本会话未通过，如实记录）。新增“同名标题已打开（错误码 65536）”陷阱说明与唯一命名策略；SW 会话文档管理退化时以 ExitApp 重启恢复。

1.9.5 装配 BOM 明细表完成：关联式 InsertBomTable2 在本机被运行时接口拒绝且会留下幽灵表，改用 `InsertTableAnnotation2` 手工明细表（项目号/零件号/数量），逐格写入后用 `ITableAnnotation.Text` 读回核对，PDF 文本与目检双验证。附 `RowCount` 为属性、单元格写入需原始 PROPERTYPUT 等调用要点。

1.9.4 出图成品与装配试点：法兰族自动尺寸+对称公差；两件插装+同轴/重合配合+干涉+单步爆炸；限位距离配合全行程驱动（20–60mm 精确步进，首区间残余与 1.5mm 系统偏移如实记录）；装配图等轴测视图+BOM 表头（行填充受运行时接口阻塞）。旧版 1.9.2 备份于 `backup/`。

1.9.3 修复 SW2026 绑定差异（附加现有实例、RevisionNumber/GetTitle 兼容），齿轮支持直齿与外挂结构（轮毂/减重孔/凹腔/安装孔/倒角），新增阶梯轴/法兰/L 支架零件族、通用三视图 v1 和单实体静力 FEA（载荷幅值写入闭环，位移对照 0.285%）；详见 [1.9.3 实机记录](references/live-validation-1.9.3.md)。旧版 1.9.2 以备份 ZIP 存放于 `backup/`。

1.9.2 整理中文功能入口，并补充双击打开排查。SW2026 SP1.1 已验证：正常退出本任务启动的空后台实例，确认没有 SW 进程后，从资源管理器双击原生零件可自动启动并显示实体与特征树。本版未改运行脚本；建模、工程图和仿真沿用各版本所列的实测范围。

1.9.1 补充了 [SW 窗口找不到、打开后为空的处理步骤](references/gui-and-tooling.md)。本次只更新文档，运行脚本和实机验证范围沿用 1.9.0。

1.9.0 在 SW2026 SP1.1 按一张 PDF 样图复建通孔板。重开零件核对外形、孔位、直径和贯通；用复建件重新出图后，9 个关联尺寸均已核对。见 [1.9.0 实机记录](references/live-validation-1.9.0.md)。

1.8.0 在 SW2026 SP1.1 复测中文入口，并补齐通孔板的出图与现有装配的检查功能。详见 [1.8.0 实机验收与未完成项](references/live-validation-1.8.0.md)。

1.7.0 在 SW2026 SP1.1 通过中文入口生成了矩形通孔板及无孔板。原生重开后核对三轴外形、孔径、孔位、贯穿情况与解析体积；通孔板的检查、STEP 和 Parasolid 导出及样件回导通过。50 项离线测试通过。

1.6.0 在 SW2026 SP1.1 生成了 [取芯钻机外花键轴样件](references/splines.md)，通过原生重开、尺寸与齿形回读和 STEP 回导。另用另一组齿数和轴长核对中文入口。

1.5.0 在 SW2026 SP1.1 生成了两件[取芯钻机传动样件](references/gears.md)，验证了原生零件重开、齿线采样和 STEP 回导；45 项离线回归通过。验证对应所列样件参数，未做啮合或制造验收。

1.4.1 的工作流、安装、工程图后端联调结果见 [1.4.1 实机验证](references/live-validation-1.4.1.md)。工程图后端打通了基础三视图、原生重开及 PDF，完整尺寸仍需人工验收。其他专题见 [历史实测](references/runtime-validation.md)，本轮沿用原有验收范围。

不收集遥测或主动上传 CAD；环境安装会访问 pip 索引，外部后端及 AI 宿主的行为另行核查。日志、截图和模型仍可能包含敏感内容，见 [PRIVACY.md](PRIVACY.md)。
