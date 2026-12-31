@echo off
setlocal
chcp 65001 >nul
set "game=%~dp0Dev\Game"
if not "%~1"=="" goto render
echo.
echo   心灵终结 3.3.6   本地开发副本
echo.
echo   1  开发客户端
echo   2  地图与任务编辑器
echo   3  地图渲染器
echo   4  规则、单位、地图与任务索引
echo   5  自定义地图目录
echo   0  退出
echo.
echo   也可把 .map 文件拖到此脚本生成预览。
choice /c 123450 /n /m "选择 [1-5 / 0] "
if errorlevel 6 exit /b
if errorlevel 5 (
    start "" "%game%\Maps\Custom"
) else if errorlevel 4 (
    start "" "%~dp0Dev\Reference"
) else if errorlevel 3 (
    start "" /D "%game%\Map Renderer" "%game%\Map Renderer\CNCMaps.Renderer.GUI.exe"
) else if errorlevel 2 (
    start "" /D "%game%\Map Editor" "%game%\Map Editor\FinalAlert2MO.exe"
) else if errorlevel 1 (
    start "" /D "%game%" "%game%\MentalOmegaClient.exe"
)
exit /b

:render
python.exe -X utf8 "%~dp0工具\mo.py" render "%~f1"
if errorlevel 1 (
    pause
    exit /b 1
)
start "" "%~dp0Dev\Preview"
