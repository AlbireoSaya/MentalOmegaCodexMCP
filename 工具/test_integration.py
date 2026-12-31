"""Run from a private desktop only. A disposable project keeps the two lab fixtures intact."""
import asyncio
import json
from pathlib import Path
import tempfile
import tomllib

from mo_base import DEV, ROOT, SRC, config, json_write, safe, target, write
from mo_desktop import desktop_name, is_private, private_call


async def exercise(mode):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    cfg=tomllib.loads((ROOT/".codex/config.toml").read_text("utf-8"))["mcp_servers"]["mo336"]
    params=StdioServerParameters(**{k:cfg[k] for k in ("command","args","cwd")})
    report={}
    async with stdio_client(params) as (r,w),ClientSession(r,w) as session:
        await session.initialize()
        tools={t.name for t in (await session.list_tools()).tools}
        report["tool_count"]=len(tools)
        assert {"hdm","hdm_story","knowledge","knowledge_asset","layout","blueprint"}<=tools
        async def call(key,**args):
            response=await session.call_tool(key,args)
            assert not response.isError,(key,str(response.content)[:550])
            item=response.content[0]
            return item.mimeType if key=="see" else json.loads(item.text)
        if mode=="smoke":
            # A clean checkout has no game, local projects or upstream archives.
            assert {"projects","batch","playthrough","match_report","deliver","see"}<=tools
            result=await call("batch",steps=[{"tool":"projects"}])
            report["project_count"]=len(result["results"][0]["projects"])
            report["ok"]=True
            return report
        if mode=="deliver":
            assert "deliver" in tools
            version="test-"+desktop_name()
            summary=await call("match_report",name="MOLab02")
            assert summary["current"] and summary["result"]["outcome"]=="win"
            prior=summary["result"]["receipt"]
            denied=await call("deliver",name="MOLab02",version=version,mode="reuse",expect="lose")
            assert not denied["ok"] and not (ROOT/"成品"/"MOLab02"/version).exists()
            result=await call("deliver",name="MOLab02",version=version)
            assert result["ok"] and result["reused"] and result["receipt"]==prior,result
            archive=safe(ROOT/"成品"/"MOLab02"/version,ROOT/result["archive"])
            try:
                report["delivery"]=run_suite(mode="delivery",archive=result["archive"])
                report["receipt"]=prior
                report["expect_mismatch_blocked"]=True
            finally:
                archive.unlink(missing_ok=True)
                archive.parent.rmdir()
            with tempfile.TemporaryDirectory(dir=SRC/"任务",prefix="NoMatch") as tmp:
                name=Path(tmp).name
                json_write(Path(tmp)/"mo.json",{**config("MOLab02"),"name":name,"entry":name+".map"})
                write(target(name),target("MOLab02").read_bytes())
                missing=await call("deliver",name=name,version=version,mode="reuse")
                assert not missing["ok"] and not missing["launched"]
                report["missing_receipt_blocked"]=True
        if mode in ("match","duel","campaign","fixed"):
            assert {"playthrough","match_report"}<=tools
            def verify_arena(result):
                assert result["executable"]=="Dev/Arena/gamemd.exe" and result["cleanup"],result
                assert not any((DEV/"Arena"/p).exists() for p in
                               (".running.json","spawn.ini","spawnmap.ini","stats.dmp",*result["files"]))
            if mode in ("match","duel"):
                with tempfile.TemporaryDirectory(dir=SRC/"任务",prefix="Timeout") as tmp:
                    name=Path(tmp).name
                    json_write(Path(tmp)/"mo.json",{**config("MOLab02"),"name":name,"entry":name+".map"})
                    write(target(name),target("MOLab02").read_bytes())
                    timed=await call("playthrough",name=name,driver="observe",seconds=13)
                    assert not timed["ok"] and timed["outcome"]=="timeout",timed
                    verify_arena(timed)
                    assert timed["scenario_sha256"]==timed["files"][name+".map"]
                    await call("edit_ini",name=name,sections={"Basic":{"Name":"revision"}})
                    assert not (await call("match_report",name=name))["current"]
                    report["timeout"]=timed["receipt"]
            if mode in ("match","duel","fixed"):
                duel=await call("playthrough",name="MOLab01",seconds=60,difficulty=0,expect="lose")
                verify_arena(duel)
                assert duel["ok"] and duel["outcome"]=="lose",duel
                report["duel"]=duel
            if mode in ("match","campaign","fixed"):
                before=target("MOLab02").read_bytes()
                win=await call("playthrough",name="MOLab02",seconds=95,min_frames=100)
                verify_arena(win)
                assert win["ok"] and win["outcome"]=="win",win
                assert (await call("match_report",name="MOLab02",receipt=win["receipt"]))["current"]
                assert before==target("MOLab02").read_bytes()
                assert await call("see",file=win["proof"]["banner"])=="image/png"
                report["campaign"]=win
        if mode in ("all","kb"):
            report["tables"]=(await call("knowledge"))["tables"]
            field=await call("catalog",kind="fields",query="Strength")
            assert field["items"][0]["data"]["中文释义"]=="生命值"
            linked=await call("lookup",section="MTNK",explain=True)
            assert linked["knowledge"]["assets"]["模型基名"]=="GTNK" and "strength" in linked["fields"]
            image=await call("knowledge_asset",code="MTNK")
            assert await call("see",file=image["thumbnail"])=="image/png"
            report["gallery"]=image["thumbnail"]
            report["hits"]={}
            for kind,query in (("hdm","create_slope"),("guides","地图"),("scripts","触发"),("tools","blue_rect"),
                               ("all","骑士中型坦克"),("resources","actionreaction.map"),("mix","gtnk.vxl")):
                result=await call("knowledge",kind=kind,query=query,limit=1)
                report["hits"][kind]=result["total"]
                assert result["total"],(kind,query)
            summary=await call("layout",name="MOLab01",buildings=[dict(id="CAOILD",x=39,y=52)])
            report["layout"]=summary
            assert summary["conflicts"]>=4 and summary["standard"]["sample_count"]>0
        if mode in ("all","plan"):
            output=await call("blueprint",name="MOLab01",sample=True,origin=[44,40])
            assert output["ok"] and output["candidate"] and output["objects"]>10,output
            assert await call("see",file=output["thumbnail"])=="image/png"
            report["plan"]=output
            tiny=await call("blueprint",name="MOLab01",origin=[58,46],rows=["路|路|矿","建:CAOILD|·|水晶","·|·|·"])
            assert tiny["ok"] and tiny["objects"]==1,tiny
        if mode in ("all","story"):
            with tempfile.TemporaryDirectory(dir=SRC/"任务",prefix="HDMstory") as tmp:
                name=Path(tmp).name
                cfg={**config("MOLab02"),"name":name,"entry":name+".map"}
                json_write(Path(tmp)/"mo.json",cfg)
                original=target("MOLab02").read_bytes()
                write(target(name),original)
                story=await call("hdm_story",name=name,apply=True,actions=[{"action":"inventory"},{"action":"graph"},
                    {"action":"analyze","trigger_id":"01000003"},{"action":"draft"},{"action":"import","data":"$draft"},
                    {"action":"update_story","text":"测试增援及胜负条件。"},{"action":"validate"}])
                spec=(ROOT/story["applied"]).read_text("utf-8")
                assert "测试增援" in spec and cfg["entry"] in spec and "HDMWork" not in spec,spec[:250]
                assert original==target(name).read_bytes()
            assert story["story"][0]["result"]["counts"]["triggers"]==3
            assert not story["story"][-1]["result"]["issues"]
            report["story"]=[story["desktop"],story["spec"]]
        if mode in ("all","hdm","game"):
            with tempfile.TemporaryDirectory(dir=SRC/"地图",prefix="HDMtmp") as tmp:
                name=Path(tmp).name
                cfg={**config("MOLab01"),"name":name,"entry":f"Maps/Custom/{name}.map"}
                json_write(Path(tmp)/"mo.json",cfg)
                data=target("MOLab01").read_bytes()
                write(target(name),data)
                blue=await call("blueprint",name=name,origin=[58,46],rows=["路|路|矿","建:CAOILD|·|水晶","·|·|·"],apply=True)
                assert blue["layout"]["conflicts"]==0 and (ROOT/blue["backup"]).read_bytes()==data
                data=target(name).read_bytes()
                result=await call("hdm",name=name,buildings=["CAOILD","GACNST"],observe=True,
                                  terrain=["create_slope","smooth_lat","create_shore"],apply=True)
                assert result["map"]["building_count"]==6
                assert (ROOT/result["backup"]).read_bytes()==data
                assert len(result["footprints"]["GACNST"])==16
                assert await call("see",file=result["observe"]["thumbnail"])=="image/png"
                check=await call("check",name=name)
                assert check["ok"] and check["cells"]==7112,check
                report["hdm"]={k:result[k] for k in ("desktop","server","map","candidate","changed_cells")}
                report["hdm"]["thumbnail"]=result["observe"]["thumbnail"]
                if mode!="hdm":
                    started=await call("playtest",name=name,mode="skirmish",seconds=18)
                    report["game"]={k:started.get(k) for k in ("ok","receipt","scope","scenario_read","units_generated","desktop","cleanup")}
                    assert not (await call("deploy",name=name))["deployed"]
                    assert started["ok"],report["game"]
    return report


def run_suite(mode="all",archive=""):
    assert is_private()
    if mode=="arena":
        from unittest.mock import patch
        from mo_match import execute_match
        from mo_ops import digest
        expected=safe(DEV,"Arena","gamemd.exe")
        before=expected.stat().st_ino
        seen=[]
        def no_launch(game,scenario,seconds,report,out,images):
            assert game/"gamemd.exe"==expected and (game/"spawn.ini").exists()
            assert digest((game/scenario).read_bytes())==report["scenario_sha256"]
            seen.append([report["name"],report["executable"],report["scenario_sha256"]])
            report["outcome"]="not_launched"
        # Mirror staging on the same path without launching the game or publishing a result.
        with patch("mo_match.monitor",no_launch),patch("mo_match.json_write",side_effect=lambda p,v: json_write(p,v) if p.name==".running.json" else None):
            for name,driver in (("MOLab01","observe"),("MOLab02","squads")):
                result=execute_match(name,driver,60,"either",None,0,1,0,3,3362026,1)
                assert result.get("cleanup") and result.get("outcome")=="not_launched",result
                assert not (expected.parent/result["scenario"]).exists()
                assert not (expected.parent/".running.json").exists()
        assert len(seen)==2 and expected.stat().st_ino==before
        return {"staged":seen,"cleanup":True,"game_launched":False}
    if mode=="delivery":
        import zipfile
        from mo_ops import digest,payload
        with zipfile.ZipFile(safe(ROOT/"成品",ROOT/archive)) as package:
            meta=json.loads(package.read("playthrough.json"))
            files=json.loads(package.read("manifest.json"))
            assert meta["files"]==files=={k:digest(p.read_bytes()) for k,p in payload(meta["name"]).items()}
            assert {k:digest(package.read("files/"+k)) for k in files}==files
            assert set(package.namelist())=={"manifest.json","README.md","playthrough.json",*("files/"+k for k in files)}
            return {"ok":True,"metadata":meta}
    if mode=="setup":
        from setup_integrations import prepare
        with tempfile.TemporaryDirectory(dir=DEV/"Runtime") as folder:
            dest=Path(folder)/"HDM153"
            result=prepare(dest)
            assert (dest/"FinalAlert2YR.dat").exists() and b"MCP.Enable=true" in (dest/"FAData.ini").read_bytes()
            return result
    try:
        report=asyncio.run(exercise(mode))
    except BaseExceptionGroup as error:
        while isinstance(error,BaseExceptionGroup):
            error=error.exceptions[0]
        raise error from None
    report["desktop"]=desktop_name()
    json_write(safe(DEV,"Tests",desktop_name()+"-integration.json"),report)
    return report


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="在独立私桌验证 mo336 MCP")
    parser.add_argument("mode",nargs="?",default="all",
                        choices=("smoke","all","kb","plan","story","hdm","game","fixed","deliver"))
    print(json.dumps(private_call("integration",mode=parser.parse_args().mode),ensure_ascii=False,indent=2))
