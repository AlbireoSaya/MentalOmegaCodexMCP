"""MO 3.3.6 CLI and stdio MCP. Both adapters use the same typed functions."""
# MCP transport and tools use modelcontextprotocol/python-sdk (MIT). See ACKNOWLEDGMENTS.md.
import inspect
import json
import re
import sys
from pathlib import Path

from pydantic import validate_call

from mo_base import ROOT, TOOLS, tool, require, source
import mo_maps
import mo_logic
import mo_ops
import mo_art
import mo_test
import mo_kb
import mo_hdm
import mo_blueprint
import mo_match


def invoke(cmd, params):
    require(cmd in TOOLS,f"未知工具 {cmd}")
    return validate_call(TOOLS[cmd])(**params)


@tool
def batch(steps:list[dict]):
    """依次调用工具。每步 {tool:工具名,args:参数}。$0.tag 引用第 0 步 tag。首错停止，已完成操作保留。"""
    results=[]
    def resolve(obj):
        if isinstance(obj,dict):
            return {k:resolve(v) for k,v in obj.items()}
        if isinstance(obj,list):
            return [resolve(v) for v in obj]
        if isinstance(obj,str) and re.fullmatch(r"\$\d+(\.\w+)+",obj):
            parts=obj[1:].split(".")
            value=results[int(parts[0])]
            for k in parts[1:]:
                value=value[int(k)] if isinstance(value,list) else value[k]
            return value
        return obj
    for i,step in enumerate(steps):
        try:
            cmd=step["tool"]
            require(cmd!="batch","不能嵌套 batch")
            result=invoke(cmd,resolve(step.get("args",{})))
            results.append(result)
            if isinstance(result,dict) and result.get("ok") is False:
                raise ValueError(str(result))
        except Exception as e:
            raise ValueError(f"第 {i} 步失败，之前已完成 {i} 步。{e}") from e
    return {"results":results}


def serve():
    from mcp.server.fastmcp import FastMCP,Image
    mcp=FastMCP("mo336",log_level="WARNING",instructions=f"在 {ROOT.as_posix()} 开发心灵终结 3.3.6。catalog 查本地，knowledge 查资料，layout 预排，hdm 编辑地图，hdm_story 分析任务。playtest 短测，playthrough 在私桌运行至结算，match_report 查结果，see 查看 proof 图片。batch 批量操作，deliver 复用回执并打包，deploy 只作用于开发副本。")
    for fn in TOOLS.values():
        mcp.add_tool(fn)

    @mcp.tool()
    def see(file:str):
        """直接把预览 PNG 作为 MCP 图像返回。传 preview 或美术工具的 thumbnail 路径。"""
        p=source(file)
        require(p.suffix.lower()==".png" and p.stat().st_size<=4000000,"请传小于 4 MB 的预览 PNG")
        return Image(path=str(p))
    mcp.run(transport="stdio")


if __name__=="__main__":
    cmd=sys.argv[1] if len(sys.argv)>1 else "list"
    if cmd=="serve":
        serve()
    elif cmd in ("list","--help","help"):
        for key,fn in TOOLS.items():
            if len(sys.argv)<3 or sys.argv[2]==key:
                print(key,inspect.signature(fn),"\n ",fn.__doc__)
    else:
        try:
            arg=sys.argv[2] if len(sys.argv)>2 else "{}"
            text=sys.stdin.buffer.read().decode("utf-8-sig") if arg=="-" else Path(arg[1:]).read_text("utf-8-sig") if arg.startswith("@") else arg
            print(json.dumps(invoke(cmd,json.loads(text)),ensure_ascii=False,indent=2))
        except Exception as e:
            print(json.dumps({"error":str(e)},ensure_ascii=False),file=sys.stderr)
            raise SystemExit(1)
