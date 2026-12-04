# MCP 接入（Claude Desktop / Cursor / Qoder）

`scripts/mcp_server.py` 是 stdio MCP 服务，零第三方依赖，只转发统一入口
`cad_assistant.py` 的动作。10 个工具：`sw_capabilities` `sw_doctor` `sw_inspect`
`sw_export` `sw_render` `sw_plate` `sw_gear` `sw_assembly_check` `sw_stdparts` `sw_run`。

## 前置条件

1. Windows 10/11 + 已许可的 SolidWorks；MCP 宿主启动本服务用的 Python 必须能
   `import pythoncom`（只读工具不需要 SW，但建模/导出需要）。
2. 如果宿主默认 Python 与装 pywin32 的 Python 不是同一个，设置环境变量
   `SW_CAD_PYTHON` 指向正确的解释器；服务会用它在子进程里跑统一入口。

## 配置模板

把下面 JSON 里的 `C:\\path\\to\\solidworks-cad-automation` 换成包的实际路径，
命令行的 Python 换成你的解释器（例如 `D:\\python\\python.exe`）：

```json
{
  "mcpServers": {
    "solidworks-cad-assistant": {
      "command": "D:\\python\\python.exe",
      "args": ["-X", "utf8", "-B", "C:\\path\\to\\solidworks-cad-automation\\scripts\\mcp_server.py"],
      "env": {"SW_CAD_PYTHON": "D:\\python\\python.exe"}
    }
  }
}
```

可直接复制仓库里的示例：

| 宿主 | 文件 | 放置位置 |
|---|---|---|
| Claude Desktop | `examples/mcp/claude_desktop_config.example.json` | `%APPDATA%\Claude\claude_desktop_config.json` 的 `mcpServers` 段 |
| Cursor | `examples/mcp/cursor_mcp.example.json` | 项目内 `.cursor/mcp.json` 或全局 MCP 设置 |
| 其它支持 stdio MCP 的宿主 | `examples/mcp/generic_stdio.example.json` | 按宿主要求粘贴 stdio 配置（Qoder 在设置 → MCP 服务器中新增） |

改完配置后重启宿主；用 `sw_capabilities` 验证连通（不启动 SW），
再用 `sw_doctor` 查环境。命令行也可自检：

```
python -X utf8 -B scripts/mcp_server.py --list-tools
```

## 超时与长任务

- MCP 层每次工具调用默认超时 **1800 秒**（`_dispatch` 的 timeout）。
- `sw_stdparts` 的 `check_all=true` 是**全规格真机自检**（44 件，约 4–8 分钟），
  建议宿主端超时也放宽到 10 分钟以上；报告写在 `out/check-all.json`。
- 写操作没有"超时自动重跑"：超时只表示调用方没等到返回，不代表 SW 已停止。
  失败或中断后先 `sw_run` 调 `resolve-pending --confirm 已核对SW状态`，不要直接重跑。

## 安全边界

- `sw_run` 只透传白名单动作（`menu`/`setup` 不开放）。
- 排他锁、`--plan` 预演、任务记录、失败待确认状态都由统一入口继承，
  MCP 不另开执行路径。
- 运行期间不要并行编辑任务模型或绕过入口直接操作 SW。
