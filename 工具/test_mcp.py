"""Exercise the workspace MCP config using the official SDK over stdio."""
import asyncio
import json
from pathlib import Path
import tomllib
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT=Path(__file__).resolve().parents[1]


async def main():
    config=tomllib.loads((ROOT/".codex/config.toml").read_text("utf8"))["mcp_servers"]["mo336"]
    params=StdioServerParameters(**{k:config[k] for k in ("command","args","cwd")})
    async with stdio_client(params) as (r,w),ClientSession(r,w) as session:
        hello=await session.initialize()
        names=[x.name for x in (await session.list_tools()).tools]
        print(hello.serverInfo.name,len(names),names)
        async def call(tool,**args):
            response=await session.call_tool(tool,args)
            assert not response.isError,str(response.content)[:500]
            return response.content[0]
        hit=json.loads((await call("catalog",query="骑士中型坦克",kind="units")).text)
        assert hit["items"][0]["ID"]=="MTNK"
        print("MTNK OK")
        projects=json.loads((await call("projects")).text)
        if any(x["name"]=="MOLab01" for x in projects["projects"]):
            result=json.loads((await call("preview",name="MOLab01")).text)
            picture=await call("see",file=result["thumbnail"])
            print("preview",result["size"],picture.mimeType,len(picture.data))
            assert picture.mimeType=="image/png"


if __name__=="__main__":
    asyncio.run(main())
