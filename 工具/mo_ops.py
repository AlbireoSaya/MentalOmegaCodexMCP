"""Workspace-only build, deployment, local test and delivery."""
import hashlib
import io
import json
import os
import re
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Literal

from PIL import Image

from mo_base import (tool, DEV, GAME, ROOT, rel, project, config, target, safe, json_write,
                     write, source, require, slug, Ini, library)
from mo_maps import cells, overlays, coordinates, encode, mp_header, skirmish_order
from mo_desktop import is_private, private_call


def digest(data):
    return hashlib.sha256(data).hexdigest()


def payload(name):
    base=safe(project(name),"files")
    paths={}
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        entry=p.relative_to(base).as_posix()
        safe(base,entry)
        require(p.suffix.lower() in {".ini",".map",".csf",".mix",".pal",".vxl",".hva",".shp",".pcx",".png",".wav",".aud",".tmp",".tem",".des",".sno",".urb",".lun",".ubn"},
                f"files 中有非交付文件 {entry}")
        require(entry.lower() not in {"rulesmo.ini","artmo.ini","aimo.ini","soundmo.ini","spawn.ini","spawnmap.ini","ra2mo.ini","ddraw.ini"},
                f"不能直接部署 {entry}")
        require("/" not in entry or entry.lower().startswith(("maps/custom/","ini/")),"文件应在根、INI 或 Maps/Custom")
        paths[entry]=p
    require(paths and config(name)["entry"] in paths,"缺失主文件")
    return paths


@tool
def check(name:str):
    """只读检查地图压缩数据、出生点、对象、注册项、任务及队伍引用。不代替游戏实测。"""
    files=payload(name)
    p=target(name)
    errors=[]
    warnings=[]
    result={"files":list(files),"errors":errors,"warnings":warnings}
    if p.suffix.lower()==".map":
        doc=Ini(p.read_bytes())
        grid,_=cells(doc)
        ids,_=overlays(doc)
        _,_,w,h=map(int,doc.get("Map")["size"].split(","))
        require(1<=w<=512 and 1<=h<=512,"尺寸越界")
        result["cells"]=len(grid)
        from mo_kb import ARCHIVE, inspect_layout
        if ARCHIVE.exists() and doc.get("Map").get("localsize"):
            try:
                details=inspect_layout(name,doc,grid,ids)
                result["layout"]=details
                if details["conflicts"] or details["outside_count"]:
                    warnings.append(f'建筑有 {details["conflicts"]} 格重叠、{details["outside_count"]} 格越界，见 layout')
            except (ValueError,IndexError,KeyError) as exc:
                warnings.append(f"未能计算占格或资源距离 {exc}")
        if grid.keys()!=set(coordinates(w,h)):
            warnings.append("存在稀疏或非标准地块，请看预览")
        points=doc.get("Waypoints")
        for key,val in points.items():
            if not val.isdigit() or (int(val)%1000,int(val)//1000) not in grid:
                errors.append(f"路径点 {key} 越界")
        if config(name)["kind"]=="mission":
            menu=Ini(files["INI/Battle.ini"].read_bytes())
            scenarios=[menu.get(key).get("scenario","").lower() for key in menu.get("Battles").values()]
            if p.name.lower() not in scenarios:
                errors.append("Battle.ini 没有指向主地图")
            if doc.get("Basic").get("player") not in doc.get("Houses").values():
                errors.append("Player 与 Houses 不匹配")
            if not doc.get("Triggers"):
                warnings.append("尚未定义任务触发器")
        else:
            if not doc.get("PreviewPack") or not doc.get("Header"):
                warnings.append("缺少内嵌预览或地图头。用 embed_preview 补齐再开局。")
            starts=[points.get(str(i)) for i in range(int(doc.get("Basic").get("maxplayer",2)))]
            if None in starts or len(set(starts))<len(starts):
                errors.append("出生点缺失或重叠")
        for idx in doc.get("Triggers"):
            for section in ("Events","Actions"):
                row=doc.get(section).get(idx,"").split(",")
                if len(row)<2 or not row[0].isdigit() or (section=="Actions" and len(row)!=1+8*int(row[0])):
                    errors.append(f"{section} {idx} 缺失或长度不符")
        for idx,row in doc.get("Tags").items():
            if row.rsplit(",",1)[-1].lower() not in doc.get("Triggers"):
                errors.append(f"Tag {idx} 引用无效")
        for key in doc.get("TeamTypes").values():
            for field in ("taskforce","script"):
                if not doc.get(doc.get(key).get(field,"")):
                    errors.append(f"{key} 缺少 {field}")
        rules=library("rulesmo")
        if config(name)["kind"]=="mission":
            countries={doc.get(h).get("country","").casefold() for h in doc.get("Houses").values()}
            for key,val in doc.get("Events").items():
                m=re.fullmatch(r"1,11,0,(\d+)",val)
                if m and (country:=rules["countries"].get(m[1])) and country.casefold() not in countries:
                    warnings.append(f"触发器 {key} 判定 {country} 全灭，但未找到该国家所属方，可能开局触发")
        for section,reg in (("Units","vehicletypes"),("Infantry","infantrytypes"),("Aircraft","aircrafttypes"),("Structures","buildingtypes")):
            registered=rules[reg].copy()
            for idx,val in doc.get(reg).items():
                if idx in registered and registered[idx].lower()!=val.lower():
                    warnings.append(f"{reg} {idx} 覆盖已有项 {registered[idx]}")
                registered[idx]=val
            ids={s.upper() for s in registered.values()}
            for key,row in doc.get(section).items():
                fields=row.split(",")
                if len(fields)<5 or (int(fields[3]),int(fields[4])) not in grid:
                    errors.append(f"{section} {key} 坐标无效")
                elif fields[1].upper() not in ids:
                    warnings.append(f"{section} {key} 未识别 ID {fields[1]}")
    result["ok"]=not errors
    return result


@tool
def preview(name:str,starts:bool=True,ore:bool=False,full:bool=False):
    """用 MO 自带渲染器生成 PNG 和适合 AI 观察的缩略图。地图可标出生点、矿物，默认裁至可玩区。"""
    if not is_private():
        return private_call("preview",name=name,starts=starts,ore=ore,full=full)
    path=target(name)
    require(path.suffix.lower()==".map","需要地图工程")
    renderer=GAME/"Map Renderer"
    dest=safe(DEV,"Preview",name)
    dest.mkdir(parents=True,exist_ok=True)
    out=dest/(name+".png")
    log=dest/"render.log"
    args=[renderer/"CNCMaps.Renderer.exe","-Y","-m",GAME,"-M","mo_config.xml","-i",path,"-d",dest,"-o",name,"-p"]
    if starts:
        args.extend(["--mark-start-pos","--start-pos-circled"])
    if ore:
        args.append("-r")
    if full:
        args.append("-F")
    before=out.stat().st_mtime_ns if out.exists() else None
    run=subprocess.run(args,cwd=renderer,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                       timeout=150,creationflags=subprocess.CREATE_NO_WINDOW)
    write(log,run.stdout)
    require(run.returncode==0 and out.exists() and out.stat().st_mtime_ns!=before, f"渲染失败 {rel(log)}")
    with Image.open(out) as image:
        size=image.size
        image.thumbnail((1100,760))
        buf=io.BytesIO()
        image.save(buf,"PNG")
    return {"image":rel(out),"size":list(size),"thumbnail":write(dest/"small.png",buf.getvalue()),"log":rel(log)}


def manifest(name):
    slug(name)
    return safe(DEV,"Deploy",name+".json")


@tool
def embed_preview(name:str):
    """用私桌渲染项目遭遇战图，把无标记 RGB 预览嵌回 PreviewPack 并同步出生点头信息。"""
    require(config(name)["kind"] in ("map","unit"),"仅用于遭遇战")
    data=preview(name,starts=False)
    path=target(name)
    doc=Ini(path.read_bytes())
    mp_header(doc)
    w,h=map(int,doc.get("Map")["localsize"].split(",")[-2:])
    width,height=2*w-1,h
    with Image.open(source(data["image"])) as full:
        rgb=full.convert("RGB").resize((width,height),Image.Resampling.LANCZOS).tobytes()
    doc.patch({"Preview":{"Size":f"0,0,{width},{height}"}})
    doc.replace_section("PreviewPack",encode(rgb))
    return {**data,"file":write(path,skirmish_order(doc).raw()),"embedded":[width,height]}


def restore(name):
    record=manifest(name)
    if not record.exists():
        return {"restored":[],"retained":[]}
    files=json.loads(record.read_text("utf-8"))
    retained={}
    removed=[]
    for entry,expected in files.items():
        p=safe(GAME,entry)
        if not p.exists():
            continue
        if digest(p.read_bytes())==expected:
            p.unlink()
            removed.append(entry)
        else:
            retained[entry]=expected
    if retained:
        json_write(record,retained)
    else:
        record.unlink()
    return {"restored":removed,"retained":list(retained)}


@tool
def deploy(name:str, action:Literal["install","restore","status"]="status"):
    """部署到 Dev/Game 或按清单撤回。已有文件不覆盖，回退保留已被改动的文件。修改后先 restore 再 install。"""
    record=manifest(name)
    if action=="restore":
        return restore(name)
    if action=="status":
        rows=json.loads(record.read_text("utf-8")) if record.exists() else {}
        return {"deployed":record.exists(),"files":list(rows),
                "changed":[k for k,v in rows.items() if not safe(GAME,k).is_file() or digest(safe(GAME,k).read_bytes())!=v]}
    require(not record.exists(),"已有部署。请先 restore")
    report=check(name)
    require(report["ok"],str(report["errors"]))
    items=payload(name)
    for k in items:
        require(not safe(GAME,k).exists(),f"已有文件，未覆盖 {k}")
    record.parent.mkdir(parents=True,exist_ok=True)
    with record.open("x",encoding="utf-8") as f:
        f.write("{}")
    installed={}
    try:
        for k,p in items.items():
            dst=safe(GAME,k)
            dst.parent.mkdir(parents=True,exist_ok=True)
            data=p.read_bytes()
            with dst.open("xb") as f:
                f.write(data)
            installed[k]=digest(data)
            json_write(record,installed)
    except BaseException:
        restore(name)
        raise
    return {"installed":list(installed),"warnings":report["warnings"]}


@tool
def launch(app:Literal["client","editor","renderer"]="client",seconds:int=8):
    """在独立私有桌面短时启动客户端、编辑器或渲染器，返回窗口证据后关闭。不切换到用户桌面。"""
    if not is_private():
        return private_call("launch",app=app,seconds=seconds)
    from mo_test import observe, running
    require(3<=seconds<=60 and not running(),"需 3..60 秒且客户端、游戏均已关闭")
    path=safe(GAME,{"client":"MentalOmegaClient.exe","editor":"Map Editor/FinalAlert2MO.exe",
                    "renderer":"Map Renderer/CNCMaps.Renderer.GUI.exe"}[app])
    if app=="editor":
        require(Ini((path.parent/"FinalAlert.ini").read_bytes()).get("TS").get("exe","").rstrip("\\")==str(GAME),"编辑器路径未指向开发副本")
    return observe([path],seconds,cwd=path.parent)


@tool
def logs(which:Literal["client","engine","editor","launcher"]="client", contains:str="", limit:int=30):
    """取开发副本日志末尾或筛选报错。不会读取原版、聊天和用户设置。"""
    p=safe(GAME,{"client":"Client/client.log","engine":"debug/debug.log","editor":"Map Editor/finalalert2log.txt","launcher":"syringe.log"}[which])
    if not p.is_file():
        return {"log":rel(p),"found":False}
    with p.open("rb") as f:
        f.seek(max(0,p.stat().st_size-1024*1024))
        lines=f.read().decode("utf-8","replace").splitlines()
    rows=[s[:400] for s in lines if contains.lower() in s.lower() and not re.search(r"(?i)password|token|private|secret|chat|cookie|login|nickname|auth|email|playername",s)]
    return {"log":rel(p),"mtime":p.stat().st_mtime,"lines":rows[-max(1,min(limit,150)):]}


def load_result(name,receipt):
    p=safe(DEV/"Tests",ROOT/receipt)
    require(p.name=="result.json" and p.is_file(),"请指定 playthrough 的 receipt")
    result=json.loads(p.read_text("utf-8"))
    require(result.get("name")==name,"回执不属于这个项目")
    return result


def latest_result(name):
    for p in sorted((DEV/"Tests").glob("MO336_*/result.json"),key=lambda f:f.stat().st_mtime_ns,reverse=True):
        result=json.loads(safe(DEV/"Tests",p).read_text("utf-8"))
        if result.get("name")==name:
            return result
    return None


@tool
def match_report(name:str,receipt:str=""):
    """读最近一次对局或指定 receipt。列出测试后改过的项目文件，复用同版证据，无需重跑。"""
    result=load_result(name,receipt) if receipt else latest_result(name)
    require(result,"该项目还没有对局回执")
    current={k:digest(p.read_bytes()) for k,p in payload(name).items()}
    then=result["files"]
    changed=sorted(k for k in current.keys()|then.keys() if current.get(k)!=then.get(k))
    return {"current":not changed,"changed":changed,"result":result}


@tool
def package(name:str,version:str,notes:str="",dependencies:str="Mental Omega 3.3.6",receipt:str=""):
    """打包工程增量、清单和安装说明。可用 receipt 附同版通过的对局摘要，无日志、截图及测试脚本。每版独立保存。"""
    slug(version)
    report=check(name)
    require(report["ok"],str(report["errors"]))
    files=payload(name)
    out=safe(ROOT/"成品",name,version)
    require(not out.exists(),"版本已存在，请使用新版本号")
    contents={k:p.read_bytes() for k,p in files.items()}
    info={k:digest(data) for k,data in contents.items()}
    summary=None
    if receipt:
        tested=load_result(name,receipt)
        require(tested["files"]==info,"工程内容与回执不符，不能附上旧的测试摘要")
        require(tested.get("ok") and tested.get("completed"),"该回执未满足预期")
        summary={k:tested[k] for k in ("name","mode","driver","expect","outcome","end_frame","files","scenario_sha256")}
    readme=(f"# {name} {version}\n\n需要 {dependencies}。\n\n{notes}\n\n"
            "退出游戏和客户端，将 files 中的内容按相对路径放入独立游戏副本。如已有同名文件，先备份并合并所需条目。重启客户端。\n\n"
            "卸载时只移除本包新增的文件，恢复合并前的备份。\n\n"+"\n".join("- "+k for k in contents)+"\n")
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.md",readme.encode())
        archive.writestr("manifest.json",json.dumps(info,indent=2,ensure_ascii=False))
        if summary:
            archive.writestr("playthrough.json",json.dumps(summary,indent=2,ensure_ascii=False))
        for k,data in contents.items():
            archive.writestr("files/"+k,data)
    out.mkdir(parents=True,exist_ok=False)
    file=write(out/f"{name}-{version}.zip",buf.getvalue())
    return {"archive":file,"sha256":digest(buf.getvalue()),"files":list(contents),"warnings":report["warnings"]}


@tool
def deliver(name:str,version:str,notes:str="",mode:Literal["auto","reuse","fresh"]="auto",
            expect:Literal["win","lose","either"]|None=None,seconds:int=100,min_frames:int=1):
    """一次完成实测和本地打包。auto 优先复用同版最近一次达标回执，reuse 绝不启动游戏，fresh 强制重测。默认任务须胜，遭遇战须结算。不会上传或覆盖历史成品。"""
    from mo_match import playthrough
    slug(version)
    cfg=config(name)
    require(cfg["kind"] in ("mission","map","unit"),"仅支持可启动的项目")
    require(not safe(ROOT/"成品",name,version).exists(),"版本已存在，请使用新版本号")
    require(10<=seconds<=1200 and min_frames>=0,"时限或最小帧数无效")
    mission=cfg["kind"]=="mission"
    goal=expect or ("win" if mission else "either")
    previous=latest_result(name) if mode!="fresh" else None
    current={k:digest(p.read_bytes()) for k,p in payload(name).items()}
    same=bool(previous and previous.get("files")==current and
              previous.get("mode")==("mission" if mission else "skirmish") and
              previous.get("scenario")== (cfg["entry"] if mission else "spawnmap.ini"))
    if same:
        result=previous
    elif mode=="reuse":
        return {"ok":False,"launched":False,"reason":"没有当前版本的回执，未启动游戏或生成包"}
    else:
        result=playthrough(name,expect=goal,seconds=seconds,min_frames=min_frames)
    outcome=result["outcome"]
    report={"reused":same,"receipt":result["receipt"],"driver":result.get("driver"),
            "outcome":outcome,"end_frame":result.get("end_frame"),"expected":goal}
    if not (result.get("ok") and result.get("completed") and (goal=="either" or outcome==goal)
            and result["end_frame"]>=min_frames):
        return {**report,"ok":False,"issues":result.get("issues",[]),
                "reason":"本版最近一次结果未达标，未打包。需要重测时用 fresh"}
    return {**report,"ok":True,**package(name,version,notes,receipt=result["receipt"])}
