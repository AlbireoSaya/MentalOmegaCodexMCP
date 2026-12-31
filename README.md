# MentalOmegaCodexMCP

用自然语言给《心灵终结》3.3.6 做单位、地图和任务。`mo336` 为 Codex 和其他支持 stdio 的 MCP 客户端提供 **42 个工具**，也能直接从 PowerShell 调用。

> An unofficial Windows MCP server and CLI for Mental Omega 3.3.6 modding. Bring your own game files. [Credits and licenses](ACKNOWLEDGMENTS.md) · [MIT](LICENSE)

可以先让 Codex 完成一项具体工作。

> 新建一张双人遭遇战地图，在两侧出生点附近各布置一片矿区，中间放一座可占领的钻油井。检查建筑有没有重叠，给我看预览。确认前先别启动游戏。

| 要做的事 | 从这些工具开始 |
| --- | --- |
| 查单位中文名、武器、弹头与图像引用 | `catalog`、`lookup`、`knowledge` |
| 编辑地图，检查建筑占格，生成预览 | `create_project`、`paint`、`place`、`layout`、`blueprint`、`hdm` |
| 设计任务，编排增援和胜负条件 | `mission_menu`、`team`、`objective`、`hdm_story` |
| 制作体素、动画、图标和文本 | `voxel`、`animation`、`sprite`、`strings`、`make_mix` |
| 在独立桌面实测，按结果打包 | `playtest`、`playthrough`、`match_report`、`deliver` |

[工具速查与批处理示例](工具/代理工具.md) · [示例工程生成器](工具/example.py) · [致谢与第三方许可](ACKNOWLEDGMENTS.md)

## 安装

使用 Windows 10/11 交互式会话、64 位 Python 3.14 和 PowerShell。建议放在短英文路径，便于旧版编辑器读取。以下命令在仓库根目录运行。

```powershell
py -3.14 -m venv Dev\Python
.\Dev\Python\Scripts\python.exe -m pip install -r 工具\requirements-mo.txt
.\Dev\Python\Scripts\python.exe -X utf8 工具\setup_mcp.py
.\Dev\Python\Scripts\python.exe -X utf8 工具\test_integration.py smoke
```

最后一条命令在私有桌面通过 MCP 发起一次批量查询。无需安装游戏，返回 `ok: true` 和 `tool_count: 42` 即可。首次使用 Codex 时，在受信任的项目中打开本目录并新建会话。配置脚本使用当前解释器和仓库的绝对路径，生成本机 `.codex/config.toml`。已有配置不会被覆盖。移动目录后重新运行脚本，按提示更新配置段。

其他 MCP 客户端可使用 `Dev\Python\Scripts\python.exe` 的绝对路径作为命令，依次传入 `-X`、`utf8`、`工具\mo_agent.py` 的绝对路径和 `serve`。工作目录设成仓库根目录，长对局建议允许 1340 秒的调用时间。

## 接入游戏

将自己可用的《心灵终结》3.3.6 **独立副本**放入 `Dev\Game`。请勿使用指向原安装的链接。开发副本需要包含游戏、客户端、`INI`、`MapsMO`、`Map Editor` 和 `Map Renderer`。确认 `Dev\Game\gamemd.exe`、`expandmo99.mix` 与 `ra2md.csf` 位于同一层。原安装和存档请留在原处。

在副本中关闭自动更新和自动登录。使用手动编辑器之前，将副本中 `Map Editor\FinalAlert.ini` 的 `[TS] Exe` 和 `Map Renderer\gui_settings.xml` 的游戏目录指向该副本。用以下命令建立索引并检索一辆坦克。

```powershell
.\mo.cmd refresh
.\mo.cmd projects
'{"section":"MTNK"}' | .\mo.cmd lookup -
```

第一次试做可以生成一张双人图和一关单人任务。演练任务会引入一个侦察单位、安排增援并设置胜负条件。

```powershell
.\Dev\Python\Scripts\python.exe -X utf8 工具\example.py
'{"name":"MOLab02"}' | .\mo.cmd check -
'{"name":"MOLab02","expect":"win"}' | .\mo.cmd playthrough -
'{"name":"MOLab02","version":"r01","mode":"reuse"}' | .\mo.cmd deliver -
```

- `playthrough` 会启动游戏。单人自动演练在运行副本里指挥已有部队，适合验证特定目标。遭遇战默认观察电脑对手。判定依赖兼容的渲染器、画面和日志，无法保证任意任务自动通关。
- `deliver` 的 `reuse` 模式只使用与当前工程匹配的回执，缺少回执或结果不符就停止。只想生成增量包时用 `package`。成品留在 `成品/`，不会自动上传。
- 源工程保存在 `工程/`，索引、预览和测试记录保存在 `Dev/`。私桌作业使用 `Dev/Game` 或 `Dev/Arena` 下的固定程序路径。私桌隔离窗口，系统音频和 Windows 权限提示仍可能影响当前用户。`开发工具.cmd` 供手动启动桌面程序。

## 可选的编辑器和知识库

[HDM HE_1.5.3 MentalOmega](https://github.com/handama/FA2sp/releases/tag/HE_1.5.3) 提供原生地图编辑和任务分析。[MO-AI-Knowledge-Base v1.0.0](https://github.com/ansiyao/MO-AI-Knowledge-Base/releases/tag/v1.0.0) 提供字段解释、占格数据和蓝图规划器。请按各自许可从上游取得所需文件。

1. 单独使用知识库时，按[上游说明](https://github.com/ansiyao/MO-AI-Knowledge-Base/blob/main/下载与合并说明.md)合并分卷，将完整 ZIP 命名为 `Dev\Upstream\MO_KB_v1.zip`。`blueprint` 会校验并在本地运行其中三个 Python 模块。
2. 一并部署 HDM 时，将 `FA2SP_HDM_Edition_1.5.3_MentalOmega.7z` 也放入 `Dev\Upstream`。运行 `.\Dev\Python\Scripts\python.exe -X utf8 工具\setup_integrations.py`，脚本核对两份原包，调用 `tar.exe` 解包到独立的 `Dev\HDM153`。已有目录会被保留。

## 致谢

感谢 **handama 与 secsome 的 FA2sp、ansiyao 的 MO-AI-Knowledge-Base**，以及 shiny / tcrs、OpenRA、CNCMaps、CnCNet、Ares、Syringe、MCP Python SDK 和各 Python 依赖的贡献者。每个项目在工具里承担的工作、参考的源码位置、具体版本和许可均列在[致谢与第三方许可](ACKNOWLEDGMENTS.md)。

## 许可

本仓库的原创工具代码、示例生成器和说明采用 [MIT](LICENSE)。项目为社区非官方工具。游戏、模组、商标、外部编辑器、上游脚本、知识库和素材的权利归各自权利人。仓库不附带这些内容。发布自制作品前，请单独确认所用素材和第三方组件的分发权限。
