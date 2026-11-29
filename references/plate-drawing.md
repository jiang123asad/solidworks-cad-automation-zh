# 通孔板 A3 工程图

双击启动助手，选 **13 通孔板出图**。输入用菜单 12 创建的 `plate.SLDPRT` 和 `plate-report.json`，再选本机空白单页 A3 横向第一角投影 `.drwdot`。路径不是固定写死的；本机实测模板为随 SW 安装提供的 A3 国标模板。输出目录须是新的。

```powershell
python -X utf8 -B scripts/cad_assistant.py 板件出图 "D:\cad\plate\plate.SLDPRT" --plate-report "D:\cad\plate\plate-report.json" --template "D:\templates\A3-first-angle.drwdot" --out "D:\cad\plate-drawing"
```

- 限长 15–150 mm、宽 15–95 mm、厚 1–25 mm，最多 4 个圆形通孔；本轮实测一件不对称两孔板。近孔、相同坐标或不同公司图框的布局仍需人工确认。添加 `--plan` 能先检查范围并列出预期名义尺寸，不启动 SW。
- 输出 `plate.SLDDRW`、`plate.pdf`、`plate-drawing-report.json`。检查板模型仍与报告一致，再添加来自模型边的尺寸：外形、厚度、每件孔的直径及距左、下边的两个位置尺寸。保存重开核对比例、视图引用、尺寸读数和悬空状态。
- 原生图引用输入零件。移动或对外交付时把零件与工程图一起打包并核对引用；本入口不自动做 Pack and Go。
- 最后查看 PDF 的箭头、直径符号、重叠和边界，填写标题栏，并按项目输入补材料、公差、表面与其他制造要求。输出状态为“需要人工检查”。孔表是独立工作流，不能用这里的单孔标注宣称孔表已通过。
