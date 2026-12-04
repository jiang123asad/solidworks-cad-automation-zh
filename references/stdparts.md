# 标准件：能做什么、不能做什么

## 先划清定位

「大国工匠」那类插件的价值，**七成在数据，三成在界面**。所以本包不做两件事：
不复刻它的插件面板（我们是 skill / MCP，不是 SW add-in），不复制它的零件文件（版权）。
本包做的是**可编程的参数化生成 + 每次生成自动回读验证**。

两者的差别在用法：

| | 插件 | 本包 |
|---|---|---|
| 谁来用 | 设计师点鼠标 | agent 写调用 |
| 选型 | 面板里翻规格表 | 按装配关系批量算（"这个轴承位配 4 套 M8"） |
| 正确性 | 靠库本身 | 每次生成比对包围盒，不对就报错 |
| 扩展 | 等作者更新 | 改 `data/stdparts.json` 一行 |

## 已实现五族

| 族 | 依据 | 图元 | 判定 |
|---|---|---|---|
| `bolt_hex` 六角头螺栓 | GB/T 5782 近似 | 六边形拉伸 + 头部 30° 锥倒角 + 圆拉伸 | 包围盒 = [s, s/cos30, k+l] |
| `nut_hex` 1 型六角螺母 | GB/T 6170 近似 | 六边形拉伸 + 两端 30° 锥倒角 + 通孔切除 | 包围盒 = [s, s/cos30, m] |
| `washer_flat` 平垫圈 A 级 | GB/T 97.1 近似 | 同心双圆一次拉伸 | 包围盒 = [d2, d2, h] |
| `key_parallel` 普通平键 | GB/T 1096 近似 | A 型：两圆弧 + 两直线；B 型：矩形 | 包围盒 = [L, b, h] |
| `pin_cyl` 圆柱销 | GB/T 119.1 近似 | 圆柱沿 X 拉伸 + 两端 45° 旋转切除 | 包围盒 = [L, d, d] |

规格：螺栓/螺母/垫圈 M6~M30（8 个）；平键 6x6~32x18（12 个）；圆柱销 Φ4~Φ20（8 个）。

```bash
python scripts/stdparts.py --list
python scripts/stdparts.py --check-table
python scripts/stdparts.py bolt_hex M8 --length 30 --out out/M8x30.SLDPRT
python scripts/stdparts.py nut_hex M10
python scripts/stdparts.py washer_flat M8
python scripts/stdparts.py key_parallel 8x7 --length 32
python scripts/stdparts.py key_parallel 10x8 --form B        # 双平头
python scripts/stdparts.py pin_cyl 6 --length 30
python scripts/stdparts.py pin_cyl 6 --no-chamfer            # 光杆
python scripts/stdparts.py --check-all --out out/check-all   # 全部规格真机自检
```

`--check-all` 在一个 SW 会话里生成全部 44 件，逐件核对包围盒与解析体积，
报告写 `out/check-all.json`；统一入口（`标准件 --check-all`）、菜单 17 和
MCP `sw_stdparts` 的 `check_all=true` 都走同一实现。

端面倒角说明：螺栓头部与螺母两端按「端面圆直径 = 对边距 s，30° 锥面切到外接圆」
近似（深度 0.134s），体积核对用独立的数值积分；这不是标准原文规定的唯一倒角形状，
但和常见成品外观一致。装饰螺纹**未实现**：本机 SW2026 SP1.1 运行时对
`InsertCosmeticThread / 2 / 3` 一律报“找不到成员”，`CreateDefinition(29)` 返回 None，
证据见 [live-validation-1.11.0.md](live-validation-1.11.0.md)。

MCP 侧对应 `sw_stdparts`（`form` / `no_chamfer` / `check_all` 可选参数）。

### 两个容易写错的地方

**1. 六边形的包围盒不是 `[s, s, ...]`。** phase=30° 时 X 向是对边距 s，
Y 向是**标称对角距 2R = s/cos30 ≈ 1.155s**。数据表里的 `e` 是国标给的
「对角距**最小值**」（扳手间隙用），比标称小 1~2mm，拿它当包围盒会误判失败。
测试 `test_六边形包围盒是s乘对角距` 守着这条。

**2. 平键 A 型的圆弧方向。** `CreateArc(圆心, 起点, 终点)` 走哪一侧由方向决定，
180° 时两种走法都是半圆，但一个在外侧一个在内侧。方向反了轮廓闭合不上，
拉伸直接失败。`--form B` 是矩形兜底，一定能成。

## ⚠ 数据必须核对

`data/stdparts.json` 里的尺寸是**人工录入的常用规格子集，未逐条核对现行国标版本**。
文件里 `data_status` 和 `disclaimer` 两个字段就是为此存在的，测试会断言它们不被删掉。

**首次使用请做两件事**：

1. 抽检 2~3 个关键尺寸（对边 s、头高 k、螺母厚 m、垫圈外径 d2）与纸质/电子版国标核对
2. 看生成后的回读包围盒是否等于 `expected_bbox_mm`

发现偏差**改数据文件，不要改代码**。代码里没有任何一个硬编码尺寸。

`--check-table` 会做形状常识校验，能抓录入错误：

- `e/s ≈ 1.155`（六边形对边距与对角距的几何关系）
- `k/d`、`m/d`、`d2/d1` 落在常识区间
- 主要尺寸随 `d` 单调递增

它**不能**代替国标核对 —— 一条数值自洽但整体偏 0.5mm 的表照样能通过。

### 2026-12-04 全规格核对

五族共 32 个规格已在 SW2026 SP1.1 全部实机生成（默认长度），包围盒全部一致，
体积与解析公式最大偏差 0.015%。逐条对照 GB/T 5782 / 6170 / 97.1 / 1096 / 119.1
常用值审查时发现并修正一处录入错误：

- **圆柱销倒角 c** 原按 0.15d 手填（0.6/0.8/1.0/1.2/1.5/1.8），与 GB/T 119.1-2000
  的 c≈ 表（0.63/0.8/1.2/1.6/2/2.5，《机械设计手册》表 6-3-5 同值）不符。
  已按标准值修正，并新增 `test_圆柱销倒角符合国标表` 防止回退。

其余四族的 s/k/m/d1/d2/h 与键的 b×h 与现行常用值一致。全量结果见
[live-validation-1.10.0.md](live-validation-1.10.0.md#全规格实机核对2026-12-04)。

## 刻意没做的，以及原因

| 没做 | 原因 |
|---|---|
| 深沟球轴承 | 钢球需要圆周阵列，而**阵列 API 在本机不可用**（21 种组合全 None）。要做只能走 GUI，不适合做成批量工具 |
| 真实螺纹 | 扫描切除，慢、易失败、文件大；工业上本来就用简化表示 |
| 装饰螺纹 | `InsertCosmeticThread` 不在本包已验证能力清单里，标了没验证就写进去是撒谎 |
| 螺栓头部倒角 / 螺母两端倒角 | 需要按几何选边，选错就倒到别的边上 |
| 链轮 / 同步带 | 齿形是滚子链啮合曲线，做简化实体可以，但**不能宣称是生产齿形** |
| O 圈 / 挡圈 | 需要旋转或环形扫描，等 `FeatureRevolve2` 的真机参数确认后再加 |

## 怎么扩一族

1. 在 `data/stdparts.json` 的 `families` 里加一个族，写好 `standard` / `params` / `defaults` / `sizes`
2. 在 `checks` 里加三项：`sort_by`（按哪个字段排序）、`monotonic`（哪些尺寸必须随主尺寸递增）、
   至少一条 `X_over_Y` 比值区间。没有比值规则就等于没校验，别偷懒
3. 在 `scripts/stdparts.py` 写一个 `build_xxx(sw, size, length=None, **opts)`，只用已验证图元；
   可选参数通过 `**opts` 接（参考 `key_parallel` 的 `form`、`pin_cyl` 的 `chamfer`）
4. 注册进 `BUILDERS`
5. 跑 `python scripts/stdparts.py --check-table` 和 `python -m unittest discover -s tests`
6. 真机跑一次，看 `bbox_matches_expected`，通过了再把 `capabilities.yaml` 里的
   `status` 从 `untested` 改成 `verified`

**第 6 步不能跳。** 代码写完不等于能建出来 —— 六边形包围盒那个 bug 就是这么暴露的。
