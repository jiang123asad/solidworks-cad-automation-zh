# 实机验证记录 1.9.3（2026-11-30）

本记录只描述本轮在已许可本机 SolidWorks 上的实际执行结果；未执行项单独列出，不得当作通过。

## 环境与方法

- Windows 11 x64、Python 3.11.2、pywin32 早期绑定（类型库主版本 34）。
- SolidWorks 2026 SP1.1（`RevisionNumber` = 34.1.1），用户预先手动打开的单实例，PID 17520；全程未再新建实例、未强杀进程。
- 连接方式：`swlib.app()` 先 `GetActiveObject` 附加现有实例并包装为早期绑定 `ISldWorks`，仅在无实例时才创建；附加方式、PID 与版本记录在 `swlib.attached_info()`。
- 测试模型全部在隔离目录新建，结束后关闭；用户未打开任何文档，操作后 SolidWorks 保持健康状态（0 个打开文档，PID 未变）。

## 1.9.3 代码修正

1. `swlib.app()` 改为“附加优先、无实例才创建、记录归属”（此前固定走 `SldWorks()` 创建路径，且不记录实例归属）。
2. 新增 `swlib.revision()` / `swlib.title()` 兼容助手：SW2026 类型库把 `RevisionNumber` 生成为属性、`ActiveDoc.GetTitle` 为属性而 `model()` 包装为方法；统一入口与专项脚本中的 5 处 `RevisionNumber()`、8 处 `GetTitle()` 调用点已改为兼容调用，避免实机 `TypeError: 'str' object is not callable`。
3. 新增 3 项离线单元测试（附加/创建归属、属性/方法兼容）；离线测试总数 59 → 62，全部通过。

## 本轮实机结果

证据目录（与发布包分离）：`live_runs/evidence/`、`live_runs/reports/`（本机交接包外）。

| 项 | 结果 | 关键证据 |
|---|---|---|
| 最小可信链路 | 通过 | 60×40×20 拉伸体积 48000 mm³ 精确；保存→关闭→重开；包围盒/特征树一致（01-minimal-chain） |
| api_selftest.py（全量） | PASS 11 / FAIL 0 / SKIP 3 | 连接、类型库、NewPart、草图、拉伸、切除+10°拔模、抽壳、旋转切除、特征树、体积/面数；SKIP 为已知不安全项（FeatureLinearPattern4 等），按设计不重放 |
| extended_selftest.py（body+specialty） | PASS 11 / FAIL 0 | 实体复制/镜像/加厚/中性面拔模/实体阵列、孔向导 ISO 沉孔（半径 3.3/7.2735）、筋、材料 AISI 1020（7900 kg/m³）、外观 RGB、装配干涉 12000 mm³ 判据 |
| 中文入口 doctor | 通过 | 不启动 SW；Python/依赖/类型库检查 |
| 板件 plate | 通过 | 120×80×12、孔 Ø8@(25,25)、Ø12@(90,52)；体积与解析值 113239.646 mm³ 一致；孔贯通 rim z=[0,12]；重开一致 |
| 检查 inspect --edges | 通过 | 1 实体 8 面；包围盒 [0,120]×[0,80]×[0,12]；圆柱/圆边几何精确回读 |
| 截图 render | 通过 | 等轴 PNG 206 KB，目检为真实图形区视图 |
| 中性导出 export | 通过 | x_t/step/igs 非空（8679/26265/64452 B）；脚本自身保存检查通过 |
| 两端倒角 chamfer | 通过 | Ø30×100 轴副本，2×45°；ΔV −360.236 mm³ 与理论 360.2 一致 |
| 密封锥 cone | 通过 | 高端宽 3、半角 30°；ΔV −685.616 mm³，端部锥面校验通过 |
| 齿轮 gear helical | 通过（review） | m2/z20/宽20/孔Ø15/螺旋15°；齿顶径 45.411、20 齿、z=20 相位 14.831°（误差 0.002°）、重开一致；STEP 902 KB（仅保存检查） |
| 花键 spline | 通过（review） | m2/z16/长40/轴颈Ø24；齿顶/齿根径、轴颈区间 [-15,0]/[40,55] 回读一致；**STEP 回导**后几何与原生一致 |
| 目录对比 compare | 通过 | 倒角前后目录 METRICS_DIFFER 检出体积差异 |
| 装配检查 assembly-check | 通过（review） | 2 组件、rebuilt=True、无轻化/缺件、干涉 1 处 = 12000 mm³、配合 0 错误 |
| 板件出图 plate-drawing | 通过（review） | GB A3 第一角模板；3 视图（主+俯+侧，第一角布置）、9 个关联尺寸、0 悬空、比例 1:1；PDF 渲染目检无重叠/越界；重开引用一致 |
| 图纸建模 drawing-intake | 通过（review） | 以本机生成的 plate.pdf 为原图构造清单：正常清单建模成功（孔位/体积与解析一致）；未确认状态、错误 SHA、blockers 三类非法输入均被拒绝 |

## 未执行 / 未覆盖

- 扩展工程图后端（wzyn-drawing）：本机未配置固定提交与独立环境，按规则记未执行，未静默换后端。
- 装配负例（缺件、轻化、配合错误）：本轮只验证正常路径与干涉判据。
- 爆炸视图、运动/机构、工程图剖视/局部/BOM 专项：历史状态维持“部分通过”，本轮未重跑。
- 齿轮 STEP 仅保存未回导；花键 STEP 已回导。
- F10–F14 功能流程与 P02–P12 典型零件：仍为流程草案，未实现、未验证，能力状态未提升。
- `capabilities.json` 各能力状态未因本轮升级；“已实测”仍指既有历史样件 + 本轮新增证据。

## 附：SOLIDWORKS Simulation 探测（2026-11-30）

- 本机 `Simulation\` 目录含完整求解器文件，但插件未列入 `HKLM\SOFTWARE\SolidWorks\Addins`；`sw.LoadAddIn('SldWorks.Simulation')` 返回 3，`GetAddInObject` 回调对象只有 `CosmosWorks`（dispid 99）可解析，真正的应用对象在其后。
- 经 add-in 回调 → CosmosWorks → `CWModelDoc.StudyManager` 链路，本机实际跑通：新建静力算例（返回 0）、固定约束与压力（错误码 0）、网格（CreateMesh=0、MeshState=1）、求解（RunAnalysis=0）、结果回读 `GetMinMaxDisplacement(3, 0, None, 0)`。
- 结果证据：杆 10×10×100 mm、AISI 1020、默认 1 Pa 压力下 `Disp(3)`=4.9858e-10 m；与解析 pL/E=5e-10 m 相对差 0.285%，与历史 10 MPa 样件记录一致。
- 受限项：压力幅值写入（`Unit`/`Value` 与 `PressureBeginEdit/EndEdit`）在本机返回 `DISP_E_PARAMNOTOPTIONAL`/`DISP_E_BADPARAMCOUNT`，幅值维持默认值；GUI 双击载荷项未打开属性面板。载荷幅值 COM 写入未完成，`.NET` 示例 `Disp = GetMinMaxDisplacement(3, 0, Nothing, 0, errCode)` 的 `Disp(3)` 语义与单位（米）已确认。
- 结论：网格/求解/结果读取链路本机可用；任意载荷幅值写入仍为未解决项，基础静力维持“部分通过”，不得写成完整 FEA 自动化已通过。

## 附：直齿圆柱齿轮扩展与毕设试点（2026-11-30）

- `齿轮` 生成器新增直齿支持（`--helix 0`），齿数范围放宽到 12–96；斜齿仍限 5–30°，直齿无变位/根切修正。离线测试 62→63 项全部通过。
- 实机生成并验证 4 件：60T（Ø124）/15T（Ø34）/39T（Ø82）/19T（Ø42），齿数、齿顶径、齿宽、孔径、重开回读全部通过（`live_runs/evidence/17-thesis-pilot/`）。
- 毕设试点（宫岩松 21110100037 3.5.3 一级直齿传动）：独立复算说明书公式，T1、d1min、Ft、σF、[σF] 五项与原文一致；接触 1046.8<1150、弯曲 118.45<423.53 通过。
- 对照参考模型检出参数漂移：说明书 z=15/60，三维模型实测约 z=19/39（齿顶 Ø82.68/42.48）；参考件附加轮毂/凹腔/减重孔未含在生成件中（体积差 25–35%）。
- 判定：齿体参数化生成+回读验证闭环可用；轮毂/凹腔/减重孔/倒角需各加一个可复用模板。

## 附：外挂结构模板（轮毂/减重孔/倒角，2026-11-30）

- `齿轮` 新增可选参数：`--hub-diameter/--hub-length`（背面轮毂）、`--hole-count/--hole-circle/--hole-diameter`（辐板减重孔）、`--chamfer`（轴孔两端与轮毂外缘 45° 倒角）。加轮毂时轴孔自动双向贯穿（FeatureCut4 需 Sd=False 才启用 T2 端）。
- 实机样件：60T/m2/宽28/孔Ø40 + 轮毂 Ø70×10 + 6×Ø14@Ø93 + 0.5×45° 倒角，一次生成通过：轮毂加料 38484.51 mm³、减重孔去料 25861.59 mm³、轴孔贯穿 47752.21 mm³ 与解析值一致；孔角度 [0,60,120,180,240,300]° 精确；轴向范围 −10…28 mm；重开复测一致（`live_runs/evidence/18-gear-web/`）。
- 离线测试 63→64 项（新增外挂参数校验），全部通过。参考件（约 39 齿）的端面凹腔与毂部安装孔未纳入模板，仍属人工复核项。


## 附：第二轮四项攻坚（2026-11-30 晚）

1. **FEA 载荷幅值写入——已解决**。根因：Simulation 插件必须经“工具→插件”对话框正式注册（勾活动插件+启动）；仅 `LoadAddIn` 名称调用返回 3（文件未找到）。注册后 `LoadAddIn(...\Simulation\cosworks.dll)` 返回 0。载荷须在 `PressureBeginEdit()` 会话内写 `Value`（默认单位 Pa），`PressureEndEdit()` 提交；结果 `Disp(3)` 在 NUnits=0 时为 mm。`scripts/fea_static.py` 实机：10MPa、AISI 1020、10×10×100 杆，URES=0.0049857558 mm vs 解析 0.005 mm（0.285%），全程 4.9 s（证据 `live_runs/evidence/16-feabar/`）。
2. **齿轮端面凹腔 + 毂部安装孔**：新增 `--recess-diameter/--recess-depth`、`--hub-bolt-count/--hub-bolt-circle/--hub-bolt-diameter`。实机 60T+轮毂Ø70×10+6×Ø14@Ø93+凹腔Ø48×3+6×Ø6@Ø56+倒角：凹腔侧壁 z=[25,28]、安装孔角度 60° 均布、加料/去料五项与解析一致（轮毂 38484.51、减重孔 25861.59、安装孔 6446.55、凹腔 1658.76、倒角 59.04 mm³），重开一致（`19-gear-full/`）。凹腔盲切方向需 `Dir=False`（顶部偏移平面实测组合）。
3. **零件族扩充**：新增 `build_shaft.py`（阶梯轴 2–12 段+两端倒角）、`build_flange.py`（盘+轮毂+轴孔+螺栓孔圈+倒角）、`build_bracket.py`（L 支架+四孔）。实机样件均单实体、包围盒/圆柱/孔位/体积/重开通过（`20-shaft/`、`21-flange/`、`22-bracket/`）。
4. **通用三视图出图 v1**：`part_drawing.py` 对任意单实体零件生成 A3 第一角三视图+PDF（视图越界/空视图拒绝）。法兰样件实测：3 视图可见边 9/4/4，PDF 渲染目检合格（`23-flange-drawing/`）。自动尺寸/剖视/BOM/公差不在 v1 范围。
- 离线测试 64→71 项（新增轴/法兰/支架参数校验与解析位移），全部通过。


## 附：第三轮——出图成品与装配试点（2026-12-01 凌晨）

### 通用出图 v2（自动尺寸+公差，法兰族已通）
- `part_drawing.py --spec <flange-report.json> --tolerance 0.05`：法兰样件自动生成 5 个尺寸——外径 Ø120、轴孔 Ø40、螺栓孔 Ø11、分布圆 90、厚度 12，全部带 ±0.05 对称公差（`IDimension.SetToleranceType(4)+SetToleranceValues`），值经 `dim_read` 与设计值逐一核对，PDF 目检合格（`live_runs/evidence/24-flange-drawing-dims/`）。
- 工程要点：法兰侧视轮廓是整圆投影（无实体竖边），厚度用前后圆边投影线标注；`line_edges` 只适用平板类。
- 剖视/局部：`IDrawingDoc.CreateSectionViewAt5/CreateDetailViewAt4` 存在，但需在父视图内画剖切/局部圆草图，视图内草图坐标系未标定——列为下一步。
- BOM：`IView.InsertBomTable2/3` 存在，需装配图视图路径；随装配线推进。

### 装配 v1（插装+同轴/重合配合+干涉+爆炸，两件样件已通）
- `build_assembly.py`（轴+法兰）：插入→配合→干涉→爆炸→保存→重开复测全部通过：配合 2 个（coaxial+coincident）、干涉 0、配合后轴平移 [0,0,13.5] mm、爆炸视图"爆炸视图1"、重开 2 组件 2 步（`26-assembly/`）。
- 本机会话实测坑（已写入脚本）：
  1. 新 SW 会话中 `AddComponent5` 需先 `OpenDoc6` 预打开零件，否则静默返回 None；
  2. 同心配合用圆柱面-面在本机不接受，改用**圆棱边-棱边**成功；
  3. `FixComponent` 返回不可靠（记录为 False 但装配仍可解）；重合配合后轴向位置由求解得出，按实测记录；
  4. `IConfiguration.AddExplodeStep2(0.08, 2, ...)` 请求 80 mm，实际移动 135.4 mm——SW 行为偏差已记录在报告 note，未强行对齐。
- 未含：机械配合（齿轮/铰链）全行程、BOM 表、多件插装。

## 附：第四轮——机械配合全行程与 BOM（2026-12-01）

- **限位距离配合全行程**：`mate_travel.py` 在装配副本上，删除重合配合解锁轴向，创建限位距离配合（10–60mm）并驱动尺寸逐步回读。实测：20→60mm 五个区间**每步精确 10mm**、方向一致、末端干涉 0、重开 2 组件/1 配合组（`27-mate-travel/`）。已知偏差（如实记录）：首个大跳变命令延迟一步生效（首区间 −15mm 残余）；距离-位置映射存在 1.5mm 系统偏移（疑与端部倒角面相选择有关）；配合尺寸驱动需 `EditRebuild3` 并双次提交。
- **装配 BOM 出图**：`assembly_drawing.py` 生成等轴测视图 + `InsertBomTable2` 明细表 + PDF（`28b-assembly-bom/`）。视图与表头（项目号/零件号）已渲染；**数据行填充与自动读表被运行时 `IBomTable` 接口阻塞**（Attach/GetRowCount 均报"找不到成员"），已列为待修复项，当前以 PDF 目检替代。
- 装配侧本机会话坑补充：`AddComponent5` 需预打开零件；同心配合用棱边对；`EditDelete` 返回 None 但生效；配合特征名不可靠，需按 `MateGroup` 子树类型定位。
- 版本 1.9.4；离线测试 71 项不变；新增脚本 3 个（build_assembly/mate_travel/assembly_drawing）。

## 附：BOM 明细表完成（1.9.5）

- 关联式 `InsertBomTable2` 在本机会话中调用返回对象但**不落入视图/图纸注记**，且失败尝试会在图纸上留下幽灵表（PDF 可见重复表头）。
- 现方案：`InsertTableAnnotation2` 创建手工明细表（3 列：项目号/零件号/数量），用 `ITableAnnotation.Text(Row, Col)` 写格（`RowCount`/`ColumnCount` 是**属性**；单元格写入需回退原始 `IDispatch` `DISPATCH_PROPERTYPUT`），随后读回全部单元格核对组件名与数量。样本：flange/shaft 两行，PDF 文本含 "项目号/零件号/数量/flange/shaft"，渲染目检无幽灵表（`28h-assembly-bom/`）。
- 限制：手工表**非关联**（模型变更不自动更新）；球标/重量列未含。关联式 BOM 的阻塞为运行时绑定问题，待后续版本或 GUI 路线解决。
- 附：本会话后段 `CloseDoc` 对引用态文档静默失效（GetDocuments 可见 3 个任务自有文档无法关闭），出图脚本已对"装配已打开"做容忍复用。

## 附：第五轮——剖视/局部与齿轮配合（2026-12-01）

### 剖视/局部视图（法兰族出图已通）
- `part_drawing.py --section --detail`：**A-A 轴截面**（图纸层水平剖切线跨过侧视图 → 选中线段 → 非对齐 `CreateSectionViewAt4(…,1,…)` 自由放置 ×0.335,0.195）+ **2:1 局部图**（**在主视图内**用模型坐标画圈 → 射线/对象选中 → `CreateDetailViewAt4` 比例 2:1 标签 I）。成品：A3 图含 5 尺寸±0.05、A-A 剖面线截面、局部图，PDF 目检无重叠越界（`33-section-detail-v3/`）。
- 关键实测：① 剖切线须为**图纸层**草图（视图激活时画的线不被识别）；② 局部圈须为**视图内**草图（图纸层圆圈不生效），视图内草图坐标=模型坐标；③ 视图名在本机不稳定（`*Front` 偶发失败，需回退 `*前视`/`*右视` 等中文名）；④ 对齐剖视锁定在父视图下方且会越界，必须用非对齐选项自由放置。

### 齿轮配合（创建核验通过，旋转驱动未通过）
- `gear_travel.py`：生成 24T/48T 直齿轮（唯一文件名防同名锁）→ 装配（中心距 72mm）→ 重合(背面)+齿轮配合(2:1, MateGearDim)+角度配合(MatePlanarAngleDim, 齿轮上视面 vs 装配上视面，法线夹角可随 Z 旋转变化）；**三个配合均创建成功，配合实体经 `IMate2.MateEntity` 核验归属正确**，成品 `gear-pair.SLDASM` 保存并可重开（2 组件）。
- **限制**：旋转驱动探测未通过——角度配合尺寸写入后读回正确（40°），但 `EditRebuild3/ForceRebuild3` 均不驱动组件旋转（同会话中限位**距离**配合可精确驱动，角度配合不可）。齿轮-角度组合为全约束，求解器不响应。齿轮联动旋转验收需 GUI 旋转工具或后续 API 路线，已如实记录（`34-gear-travel/`）。

### 会话运维经验（新增）
- 错误码 **65536 = swFileWithSameTitleAlreadyOpen：SW 按“标题”锁定文档**——证据目录里多份同名 SLDPRT 会互相阻塞打开。策略：证据文件用**唯一文件名**（含运行令牌）；交付脚本新增“文档已打开则复用”容忍路径。
- SW 会话文档管理退化（CloseDoc/CloseAllDocuments 静默失效、OpenDoc6 拒绝）时：`ExitApp()` → 自动/手动重启 → 恢复打开的历史文档（本机恢复策略会重开上次文档，均为任务自有证据文件）。

## 附：第六轮——关联式 BOM 与旋转驱动判定（2026-12-01）

### 关联式 BOM 行填充——已解决
- 根因：`InsertBomTable2` 的 `BomType` 用 **TopLevelOnly(2) 时只生成表头**（1 行×2 列）；改 **PartsOnly(1)** 后数据行自动填充（3 行×3 列：项目号/零件号/数量，flange/shaft 各 1）。
- 读回：`GetTypeInfo` 在本机对所有注记失效；改用“**强转 ITableAnnotation + `RowCount` 属性**（不是方法调用）”在图纸层注记里定位表格并逐格 `Text(r,c)` 读取。`IBomTable` 的 Attach3/GetRowCount 运行时缺失的旧结论保留（不影响此路线）。
- 验证：`35-bom-assoc/`——读回 ok、PDF 文本含组件名、渲染目检无幽灵表。

### 齿轮/铰链旋转驱动——本机判定不可行（证据链）
- 齿轮配合 2:1（`MateGearDim`）创建、`IMate2.MateEntity` 实体核验、保存重开均通过（`38-gear-travel-final/`）。
- 三条驱动路径实测：
  1. 角度配合（`MatePlanarAngleDim`，齿轮上视面×装配上视面）尺寸写入读回正确（40°）但组件零位移；
  2. `EditMate5` 直接编辑角度配合后再重建触发 **文档断开（RPC_E_DISCONNECTED）**——先保存含齿轮配合成品并删除配合后重建同样断开；判定平面角度配合的重建求值为本机崩溃点，脚本已移除该路径以免击穿 SW；
  3. 铰链配合（type 22）在轴+法兰上以“2 棱边+2 面”创建被拒，实体/标记组合待查。
- 对照：同会话限位**距离**配合可精确驱动（1.9.4 记录），故“配合尺寸驱动”通道本身可用，受限的是角度求解。
- 结论：齿轮联动旋转行程未完成；脚本保留安全探测并如实输出 `travel.works=false` 与原因。

## 版本说明

版本号 1.9.3 仅表示上述代码修正与重新验证；不代表未执行项通过，也不改变各能力既有边界。
