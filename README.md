# LS-PrePost MCP · 4.11

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Based on lwz20210407/LS-PrePost-MCP](https://img.shields.io/badge/Based%20on-lwz20210407%2FLS--PrePost--MCP-24292f.svg)](https://github.com/lwz20210407/LS-PrePost-MCP)

> **项目来源**：本项目基于开源项目 **[lwz20210407/LS-PrePost-MCP](https://github.com/lwz20210407/LS-PrePost-MCP)**（MIT License，基线提交 [`913bb5e`](https://github.com/lwz20210407/LS-PrePost-MCP/tree/913bb5e655dcaae3c833044e40c045a085d39a25)）进行适配与精简。原项目主分支未支持 LS-PrePost 4.11，本仓库在保留原项目核心运行时（`src/ls_prepost_mcp`）与完整版权声明的基础上，补充了 Windows 平台 **Ansys 2024 R2 自带 LS-PrePost 4.11** 的适配层、von Mises 应力云图修复、持久 GUI 会话与一键配置脚本。如需使用原版或 LS-PrePost 4.12/4.13，请访问原项目 [https://github.com/lwz20210407/LS-PrePost-MCP](https://github.com/lwz20210407/LS-PrePost-MCP)。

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

## 验证

```powershell
# 仅检查 MCP 及版本，不启动 LS-PrePost
.\.venv\Scripts\python.exe tools\smoke_411.py --check
# 运行单元测试和合成数据检查
uv run --frozen python -m pytest -q
# 可选原生测试，需要交互桌面，会依次创建和关闭测试窗口
.\.venv\Scripts\python.exe tools\smoke_411.py --render --results --gui
```

实测构建为 LS-PrePost 4.11.3，Windows 文件和产品版本为 4.11.0.1。其他构建与工具目录中的全部操作尚未逐项验证。仅加载可信的输入和脚本。程序以当前用户权限运行。

## 项目来源与改动说明

- **上游原项目**：[https://github.com/lwz20210407/LS-PrePost-MCP](https://github.com/lwz20210407/LS-PrePost-MCP)（基线提交 [`913bb5e655dcaae3c833044e40c045a085d39a25`](https://github.com/lwz20210407/LS-PrePost-MCP/tree/913bb5e655dcaae3c833044e40c045a085d39a25)，MIT License）。
- **保留的上游内容**：完整保留原项目核心运行时代码 `src/ls_prepost_mcp/`、合成壳结果生成器 `tools/synthetic_shell_result.py`，以及全部上游版权与第三方许可文件（[LICENSE](LICENSE)、[NOTICE.md](NOTICE.md)、[third_party/cfile-support/LICENSE](third_party/cfile-support/LICENSE)）。
- **本仓库针对 4.11 的新增与精简**：
  - 4.11 适配入口与版本校验：[serve_411.py](tools/serve_411.py)
  - 4.11 von Mises 应力张量读取与原生着色修复：[stress_411.py](tools/stress_411.py)、[fringe_411.py](tools/fringe_411.py)
  - 跨客户端重连的持久 GUI 启动器：[gui_411.py](tools/gui_411.py)、[Start-GUI-4.11.cmd](Start-GUI-4.11.cmd)
  - Windows 一键安装、自检、示例生成与 4.11 回归测试：[Install-4.11.cmd](Install-4.11.cmd)、[setup_411.py](tools/setup_411.py)、[smoke_411.py](tools/smoke_411.py)、[demo_411.py](tools/demo_411.py)、[test_profile411.py](tests/test_profile411.py)、[test_examples.py](tests/test_examples.py)
  - 移除了上游仓库中的开发过程文档与历史规划档案，保留运行、测试与许可所需文件。

感谢原作者及上游社区对 [lwz20210407/LS-PrePost-MCP](https://github.com/lwz20210407/LS-PrePost-MCP) 的开源贡献。

## 开源协议与致谢

本项目沿用上游的 **[MIT License](LICENSE)** 开源，欢迎自由使用、修改与分发，保留原始版权与许可声明即可。第三方命令目录（`src/ls_prepost_mcp/data/commands.tsv`）的来源及 Apache-2.0 条款见 [NOTICE.md](NOTICE.md) 和 [third_party/cfile-support/LICENSE](third_party/cfile-support/LICENSE)。

- 上游核心运行时（`src/ls_prepost_mcp/`、`tools/synthetic_shell_result.py`）：来源 [lwz20210407/LS-PrePost-MCP](https://github.com/lwz20210407/LS-PrePost-MCP)（基线 `913bb5e`），`Copyright (c) 2026 LS-PrePost-MCP contributors`（MIT）
- 本仓库 4.11 适配层、应力云图与 GUI 启动器等新增代码：`Copyright (c) 2026 charmhong63`（MIT）
- 本仓库仅包含脚本生成的合成示例图（`docs/plate.png`），**不分发**上游 README 展示的第三方公开仿真数据集（如 Ansys Example Data、PyAnsys-Heart 等），亦不附带或授予任何 Ansys / LS-PrePost 软件及其商业许可证使用权。

<details>
<summary>完整 MIT 许可与版权声明</summary>

```text
MIT License

LS-PrePost-MCP (https://github.com/lwz20210407/LS-PrePost-MCP)
Copyright (c) 2026 LS-PrePost-MCP contributors

LS-PrePost-MCP-4.11 (https://github.com/charmhong63/LS-PrePost-MCP-4.11)
Copyright (c) 2026 charmhong63

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

</details>
