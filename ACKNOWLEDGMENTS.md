# 致谢与第三方许可

感谢为《红色警戒 2》《尤里的复仇》和《心灵终结》积累资料、开发编辑器、记录文件格式的作者和社区。这里按实际使用方式列出来源。版本号用于定位参考内容，用户本机组件的条款请以该版本附带的许可为准。

[MIT](LICENSE) 覆盖 MentalOmegaCodexMCP 的原创代码与文档。本仓库只发布工具源码、启动脚本、依赖清单和说明。下列第三方源码、二进制、资料、图像及游戏文件均未打包进仓库，其原有许可保持不变。

## 编辑器与社区知识库

### handama / FA2sp HDM Edition

感谢 [handama](https://github.com/handama/FA2sp) 在 [secsome / FA2sp](https://github.com/secsome/FA2sp) 基础上提供的 **HE_1.5.3 MentalOmega** 版本和内置 MCP。

- [mo_hdm.py](工具/mo_hdm.py) 对照 [CMcpServer.cpp](https://github.com/handama/FA2sp/blob/HE_1.5.3/FA2sp/ExtraWindow/CLuaConsole/CMcpServer.cpp) 的接口，作为客户端通过本机 HTTP 与独立编辑器进程通信。地形处理、观察、预览和 `despec` / `spec` 任务分析由编辑器执行。
- [setup_integrations.py](工具/setup_integrations.py) 使用用户自行取得的 [HDM 发布包](https://github.com/handama/FA2sp/releases/tag/HE_1.5.3)，设置开发副本路径与 MCP 参数。未移植上游服务端或捆绑编辑器。
- [HE_1.5.3 的源码许可为 GNU AGPL v3](https://github.com/handama/FA2sp/blob/HE_1.5.3/LICENSE)。[原 FA2sp 项目许可](https://github.com/secsome/FA2sp/blob/master/LICENSE)与发布包内第三方组件的许可须分别保留。不要将编辑器、FinalAlert 2 或其他随包组件视为本项目的 MIT 代码。

### ansiyao / MO-AI-Knowledge-Base

感谢 [ansiyao](https://github.com/ansiyao/MO-AI-Knowledge-Base) 整理的 [v1.0.0 社区知识库](https://github.com/ansiyao/MO-AI-Knowledge-Base/releases/tag/v1.0.0)、实测占格和[工具索引](https://github.com/ansiyao/MO-AI-Knowledge-Base/blob/main/工具索引.md)。本项目没有获得官方制作组背书。

- [mo_kb.py](工具/mo_kb.py) 从用户本地 ZIP 查询字段词典、素材索引、模型、地图统计和建筑占格。[mo_base.py](工具/mo_base.py) 和 [mo_ops.py](工具/mo_ops.py) 将这些结果接入检索与布局检查。
- [mo_blueprint.py](工具/mo_blueprint.py) **直接调用上游原版脚本**。从本机 ZIP 校验并临时加载 `map_blueprint.py`（解析与预览）、`map_grid.py`（规划格与坐标）、`check_blue_coverage.py`（蓝框覆盖）。本仓库负责将规划结果转换为地图操作。`sample=true` 的示例也从本机知识库读取。
- 参考上游记录的 HDM 用法。本项目自行实现 MCP 客户端，未复制其 `hdm_mcp.py`。
- 在核对的仓库与 v1.0.0 发布资料中，未找到覆盖整套知识库和上述三个规划模块的统一开源许可。部分子目录另有许可，适用范围各自独立。请按[原作者的说明](https://github.com/ansiyao/MO-AI-Knowledge-Base/blob/main/README.md)从上游获取。公开可下载不等于获得再分发授权。请勿把脚本、表格、缩略图或示例作为本项目的一部分再次发布。

## 文件格式和渲染

| 来源 | 在本项目中的用途 | 上游许可 |
| --- | --- | --- |
| shiny 的 [Red Alert 2 File Format Guide](https://github.com/tcrs/ra2ff/blob/master/ra2ff.txt)，由 tcrs 托管 | [mo_maps.py](工具/mo_maps.py) 和 [mo_art.py](工具/mo_art.py) 参考地图打包、体素、变换矩阵与精灵文件布局。读写逻辑用 Python 实现 | [项目 README](https://github.com/tcrs/ra2ff/blob/master/README) 说明采用 [GPLv2](https://github.com/tcrs/ra2ff/blob/master/LICENCE)。未收录原文或 C++ 工具 |
| The OpenRA Developers and Contributors | [mo_art.py](工具/mo_art.py) 参考 [VxlReader.cs](https://github.com/OpenRA/OpenRA/blob/bleed/OpenRA.Mods.Cnc/FileFormats/VxlReader.cs) 和 [HvaReader.cs](https://github.com/OpenRA/OpenRA/blob/bleed/OpenRA.Mods.Cnc/FileFormats/HvaReader.cs) 核对分段、体素列与矩阵顺序 | 两文件头标明 [GPL-3.0-or-later](https://github.com/OpenRA/OpenRA/blob/bleed/COPYING)。未引入 OpenRA 代码或引擎 |
| Frank Razenberg / [CNCMaps Renderer](https://github.com/zzattack/ccmaps-net/tree/v2.4.0) | [mo.py](工具/mo.py) 调用本机渲染器。[mo_maps.py](工具/mo_maps.py) 通过独立 PowerShell 进程调用本地 `CNCMaps.FileFormats.dll` 的 [Format5.Encode](https://github.com/zzattack/ccmaps-net/blob/v2.4.0/CNCMaps.FileFormats/Encodings/Format5.cs)，以标准流交换字节 | [v2.4.0 README](https://github.com/zzattack/ccmaps-net/blob/v2.4.0/README.md#license) 对无冲突部分采用 MIT，其他文件适用各自条款。另见 [COPYING](https://github.com/zzattack/ccmaps-net/blob/v2.4.0/COPYING) 与 [MiniLZO.cs](https://github.com/zzattack/ccmaps-net/blob/v2.4.0/CNCMaps.FileFormats/Encodings/MiniLZO.cs) 的 GPL-2.0-or-later 声明 |
| CnCNet / [cnc-ddraw v4.4.7.0](https://github.com/FunkyFr3sh/cnc-ddraw/tree/v4.4.7.0) | [mo_match.py](工具/mo_match.py) 对照[热键处理](https://github.com/FunkyFr3sh/cnc-ddraw/blob/v4.4.7.0/src/wndproc.c)和[截图实现](https://github.com/FunkyFr3sh/cnc-ddraw/blob/v4.4.7.0/src/screenshot.c)，使用本机渲染器生成的游戏截图识别结果 | [MIT，Copyright (c) 2020 CnCNet](https://github.com/FunkyFr3sh/cnc-ddraw/blob/v4.4.7.0/LICENSE) |

## 本地游戏与启动环境

感谢 [Mental Omega 制作组及贡献者](https://mentalomega.com/index.php?page=credits)、Westwood Studios、Electronic Arts 和社区工具作者。游戏、模组、客户端、资源与商标归各自权利人。本工具与上述项目无官方隶属关系。

[mo_test.py](工具/mo_test.py) 和 [mo_match.py](工具/mo_match.py) 启动用户副本中已有的客户端或引擎。以下链接用于识别相关上游，实际文件以本机随附版本为准。

- [CnCNet Client](https://github.com/CnCNet/xna-cncnet-client) 的上游[源码许可为 GPLv3](https://github.com/CnCNet/xna-cncnet-client/blob/develop/LICENSE)。MO 客户端及随附资源另依各自条款。
- [Ares](https://github.com/Ares-Developers/Ares) 的[源码许可](https://github.com/Ares-Developers/Ares/blob/master/src/LICENSE)包含署名、广告声明和不得背书等条款。向 Ares Contributors 致谢，原声明为 “This product includes software developed by the Ares Contributors.” 本仓库未包含 Ares 程序。
- [Syringe](https://github.com/Ares-Developers/Syringe) 各版许可有差异。旧标签 [v0.7.0.3 的 license.txt](https://github.com/Ares-Developers/Syringe/blob/v0.7.0.3/license.txt) 标明 CC BY-NC-SA 3.0 与附加说明。主分支另有 [LGPLv3](https://github.com/Ares-Developers/Syringe/blob/master/LICENSE) 及[历史声明](https://github.com/Ares-Developers/Syringe/blob/master/license.txt)。不要用主分支的标签替代本机程序的条款。

## Python 依赖

感谢下列维护者。依赖由用户通过 [requirements-mo.txt](工具/requirements-mo.txt) 安装。下表记录直接依赖，转依赖及各发行包中的其他组件见对应包的 `LICENSE`、`licenses/` 和元数据。

| 项目 | 功能 | 许可或声明 |
| --- | --- | --- |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | [FastMCP 服务](工具/mo_agent.py)和 [stdio 集成测试](工具/test_integration.py) | [MIT，Copyright (c) 2024 Anthropic, PBC](https://github.com/modelcontextprotocol/python-sdk/blob/v1.30.0/LICENSE) |
| [Pydantic](https://github.com/pydantic/pydantic) | 调用参数校验 | [MIT](https://pypi.org/project/pydantic/2.14.4/) |
| [lzokay-rs](https://github.com/encounter/lzokay-rs) | LZO 地图数据解压 | [MIT](https://pypi.org/project/lzokay/2.1.0/) |
| [Pillow](https://github.com/python-pillow/Pillow) | 图像转换、预览和结果判读 | [MIT-CMU](https://pypi.org/project/pillow/13.0.0/) |
| [psutil](https://github.com/giampaolo/psutil) | 跟踪本机编辑器和测试进程 | [BSD-3-Clause](https://pypi.org/project/psutil/7.2.2/) |
| [pywin32](https://github.com/mhammond/pywin32) | Win32 私有桌面、作业和窗口管理 | [发行元数据标注 PSF](https://pypi.org/project/pywin32/312/)，另见发行包内 `licenses/win32/License.txt` 等分组件声明 |

如果计划另外发布含有第三方组件的安装包，请逐项查阅实际版本的许可，保留适用的版权声明和许可原文，并落实相应源码提供等义务。知识库输出、生成地图引用的第三方素材和本地截图也需要单独确认使用权限。
