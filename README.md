# LS-PrePost MCP · 4.11

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

在 Windows 上通过 MCP 操作 **Ansys 2024 R2 自带的 LS-PrePost 4.11**。可以检查 K 文件、读取 d3plot、导出 von Mises 云图和逐单元 CSV，也可以在同一个 GUI 窗口中连续操作。

![开孔板合成应力场，第 3 态](docs/plate.png)

图中为 9,360 个实体单元的合成示例，数值由脚本指定，未运行求解器。

## 安装

1. 先启动一次本机 LS-PrePost 4.11，完成初始化后关闭。安装 [uv](https://docs.astral.sh/uv/) 并确保终端能找到 `uv.exe`。
2. 下载仓库，解压到固定目录。建议使用较短的英文路径。在根目录打开 PowerShell，执行以下命令。

```powershell
.\Install-4.11.cmd
```

脚本按 `uv.lock` 安装 Python 3.12 环境，读取 `AWP_ROOT242`，在 `.runtime` 中生成私有配置副本，并检查 MCP 连接。原用户偏好保持不变。自定义安装可传入 `--executable`、`--python-home` 和 `--config-source`，详见 [setup_411.py](tools/setup_411.py)。内嵌解释器使用 Ansys 自带的 64 位 CPython 3.10。

3. 按客户端格式，把下表中的服务项合并到已有配置，重新加载客户端。

| 客户端 | 生成的文件 | 合并的设置 |
|---|---|---|
| JSON | `config.local.411.json` | `mcpServers.lspp411` |
| Codex TOML | `config.local.411.toml` | `[mcp_servers.lspp411]` 及其 `env` 表 |

配置包含本机绝对路径。移动项目后需重新生成环境和配置。已有文件内容不同时，安装脚本会停止，请先备份并移开旧的两份配置和 `.runtime/lspp411/lsppconf`。

## 试一次应力出图

在项目根目录生成示例数据。生成器只写新目录。

```powershell
.\.venv\Scripts\python.exe tools\demo_411.py workspace\plate411
```

然后告诉已接入的助手：

> 用 lspp411 打开 plate411/d3plot，输出第 3 态实体单元的 von Mises 云图、逐单元 CSV 和应力极值。

预期范围约为 **18.8183 至 319.3302**。输出文件位于 `workspace/jobs/<job_id>/snapshot.png` 和 `field.csv`。MCP 客户端可用 `lspp_find_operations` 搜索，`lspp_describe_operation` 查看参数，再向 `lspp_run_operation` 传入以下 JSON。

```json
{
  "operation": "render_snapshot",
  "execution": "direct",
  "arguments": {
    "model": "plate411/d3plot",
    "file_type": "d3plot",
    "state": 3,
    "entity_type": "solid",
    "fringe_code": 9
  }
}
```

- 默认只允许读取 `workspace`。请把 d3plot 主文件和编号分卷放在同一目录。其他可信目录可通过 `LSPP_ALLOWED_ROOTS` 指定，Windows 使用分号分隔绝对路径。
- 4.11 的原生有效应力色标和部分壳积分点查询可能异常。此入口用 LASSO 2.0.4 读取应力张量，按单元编号映射到 LS-PrePost 着色。默认取每个单元已保存积分点的最大等效应力，不做单位换算。状态和保存点均从 1 开始，指定保存点用 `integration_point: "2"` 等。混合网格分别选择 `solid` 或 `shell`。
- 有物理删除表时默认剔除已删除单元，缺表时保留原始记录并提示。GUI 的 `render_gui_field` 支持 `validity_policy="alive"` 严格检查，也可选部件和固定色标。工程使用前请核对单位、保存点顺序和物理删除规则。

## 持久 GUI

需要跨客户端重启保留窗口时，在交互式 Windows 桌面双击 **[Start-GUI-4.11.cmd](Start-GUI-4.11.cmd)**，然后让助手列出会话并使用目标窗口。只在当前连接里操作时也可直接调用 `start_gui_session`。有些客户端退出时会同时关闭其启动的子进程。

| 操作 | execution | 传参位置 |
|---|---|---|
| `list_gui_sessions`、`start_gui_session` | `direct` | `arguments` 为空对象 |
| `open_in_gui_session` | `direct` | `arguments` 中传 `session_id`、`path`、`file_type` |
| `render_snapshot`、`render_gui_field` | `gui` | 顶层传 `session_id`，`arguments` 中省略模型路径和文件类型 |
| `inspect_gui_session`、`checkpoint_gui_session`、`close_gui_session` | `direct` | `arguments` 中传 `session_id` |

只接管本适配器创建的窗口。更换模型前保存修改过的 K 文件。应力出图会停止动画、更新部件和可见单元并适配视图。换状态后重新调用渲染操作。队列模式、自适应网格及自定义应力场动画未纳入此版本验证。

## 验证与来源

```powershell
# 仅检查 MCP 及版本，不启动 LS-PrePost
.\.venv\Scripts\python.exe tools\smoke_411.py --check
# 运行单元测试和合成数据检查
uv run --frozen python -m pytest -q
# 可选原生测试，需要交互桌面，会依次创建和关闭测试窗口
.\.venv\Scripts\python.exe tools\smoke_411.py --render --results --gui
```

实测构建为 LS-PrePost 4.11.3，Windows 文件和产品版本为 4.11.0.1。其他构建与工具目录中的全部操作尚未逐项验证。仅加载可信的输入和脚本。程序以当前用户权限运行。

基于 [lwz20210407/LS-PrePost-MCP](https://github.com/lwz20210407/LS-PrePost-MCP/tree/913bb5e655dcaae3c833044e40c045a085d39a25) 的独立适配版，保留上游运行源码和第三方许可。入口为 [serve_411.py](tools/serve_411.py)。不附带 Ansys 软件或许可证。

## 开源协议

本项目基于 **[MIT License](LICENSE)** 开源，欢迎自由使用、修改与分发，保留原始版权与许可声明即可。

- 4.11 适配层、应力云图与 GUI 启动器等新增代码：`Copyright (c) 2026 charmhong63`（MIT）
- 上游运行源码（`src/ls_prepost_mcp`）：`Copyright (c) 2026 LS-PrePost-MCP contributors`（MIT）
- 第三方许可与来源声明（含 Apache-2.0 的命令目录 `third_party/cfile-support/LICENSE`）：见 [NOTICE.md](NOTICE.md)
- 本项目不附带、也不授予任何 Ansys / LS-PrePost 软件及其商业许可证使用权。
