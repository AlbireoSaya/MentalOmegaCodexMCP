"""FA2sp HDM HE_1.5.3 for MO. Own a separate editor only for the duration of a private job."""
# Protocol: handama/FA2sp HE_1.5.3 (AGPLv3), CMcpServer.cpp and editor Lua APIs.
# The editor runs as a separate, user-supplied process. See ACKNOWLEDGMENTS.md.
import ctypes
import http.client
import io
import json
import os
import re
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

import psutil
import win32con
import win32event
import win32gui
import win32process
from PIL import Image

from mo_base import (DEV, GAME, ROOT, Ini, config, json_write, library, project, rel,
                     require, safe, source, target, tool, write)
from mo_desktop import desktop_name, is_private, private_call
from mo_maps import TILE, cells, encode, mp_header, skirmish_order
from mo_test import own_windows

HDM = DEV / "HDM153"
TERRAIN = ("create_slope","smooth_lat","create_shore")
DESPEC = {"inventory","graph","analyze","draft","import","report"}
SPEC = {"init","read","update_story","add_line","add_entry","update_entry","deprecate_entry",
        "link_trigger","unlink_trigger","set_status","validate"}


def caption(hwnd):
    buf=ctypes.create_unicode_buffer(1024)
    try:
        win32gui.SendMessageTimeout(hwnd,win32con.WM_GETTEXT,len(buf),ctypes.addressof(buf),2,300)
    except Exception:
        return win32gui.GetWindowText(hwnd)
    return buf.value


def dialog_controls(hwnd):
    items=[]
    def cb(c,_):
        if win32gui.GetClassName(c).lower() in ("button","static","edit") and win32gui.IsWindowVisible(c):
            items.append((win32gui.GetDlgCtrlID(c),caption(c)[:320]))
        return True
    win32gui.EnumChildWindows(hwnd,cb,None)
    return items


class Editor:
    def __init__(self):
        require(is_private(),"HDM 仅能从私有桌面启动")
        self.desktop=desktop_name()
        self.listener=None
        self.index=0
        self.server={}
        self.work=safe(DEV,"HDMWork",self.desktop)
        self.path=self.work/"source.map"

    def start_editor(self):
        cfg=safe(HDM,"FinalAlert.ini")
        require(Path(Ini(cfg.read_bytes()).get("ts").get("exe",""))==GAME,"HDM 必须指向开发副本")
        require(not any(p.info["exe"] and Path(p.info["exe"]).parent==HDM for p in psutil.process_iter(["exe"])),
                "HDM 正忙，请合并成一次调用或等待其结束")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0))
            self.port=sock.getsockname()[1]
        f=safe(HDM,"FAData.ini")
        raw=f.read_bytes()
        require(b"MCP.Enable=true" in raw and b"ReloadGameFromMapFolder=false" in raw,"HDM 配置不符合工作区约定")
        raw,n=re.subn(rb"(?m)^MCP\.Port=\d+",f"MCP.Port={self.port}".encode(),raw)
        require(n==1,"未找到唯一的 HDM 端口配置")
        write(f,raw)
        startup=win32process.STARTUPINFO()
        startup.lpDesktop="WinSta0\\"+self.desktop
        exe=safe(HDM,"Syringe.exe")
        env=dict(os.environ,TMP=str(self.work),TEMP=str(self.work))
        proc,thread,_,_=win32process.CreateProcess(str(exe),f'"{exe}" "FinalAlert2YR.dat"',None,None,False,
            subprocess.CREATE_NO_WINDOW,env,str(HDM),startup)
        thread.Close()
        proc.Close()
        # Syringe exits early. Identify the actual editor by its window on this private desktop.
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            candidates={p.pid:p for p in psutil.process_iter(["name"]) if
                        (p.info["name"] or "").lower()=="finalalert2yr.dat"}
            for hwnd,title in own_windows(candidates):
                if "HDM Edition 1.5.3" not in title:
                    continue
                pid=win32process.GetWindowThreadProcessId(hwnd)[1]
                self.listener=candidates[pid]
                require(Path(self.listener.exe())==HDM/"FinalAlert2YR.dat","编辑器路径不匹配")
                if any(c.laddr.ip=="127.0.0.1" and c.laddr.port==self.port and c.status=="LISTEN"
                       for c in self.listener.net_connections(kind="tcp")):
                    self.server=self.rpc("initialize",{"protocolVersion":"2024-11-05","capabilities":{},
                                    "clientInfo":{"name":"mo336","version":"1.0"}})["serverInfo"]
                    require(self.server["name"]=="FA2sp-MCP","未知的 MCP 服务")
                    require(Path(self.call("run_lua",script="print(game_path())").strip())==GAME,"HDM 游戏目录不匹配")
                    return
            time.sleep(.25)
        raise RuntimeError("HDM 1.5.3 连接超时，见 Dev/HDM153/FA2sp.log")

    def rpc(self,method,params):
        self.index+=1
        msg=json.dumps(dict(jsonrpc="2.0",id=self.index,method=method,params=params),ensure_ascii=False).encode()
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=25)
        try:
            conn.request("POST","/",body=msg,headers={"Content-Type":"application/json"})
            res=conn.getresponse()
            obj=json.loads(res.read())
            if "error" in obj:
                raise RuntimeError(str(obj["error"])[:500])
            return obj["result"]
        finally:
            conn.close()

    def call(self,toolname,**kwargs):
        result=self.rpc("tools/call",dict(name=toolname,arguments=kwargs))
        text="\n".join(i["text"] for i in result["content"] if i["type"]=="text")
        require(not result.get("isError") and not text.startswith("Error:"),text[:500])
        return text


    def file_action(self,path,save=False):
        # Only the generated load/save operation on this job's disposable copy may be confirmed.
        require(path in (self.path,self.work/"save.map"),"只允许编辑本轮副本")
        fn="save_map" if save else "load_map"
        option=",0" if save else ""
        line=f'print({fn}("{path.as_posix()}"{option}))'
        with ThreadPoolExecutor(max_workers=1) as pool:
            f=pool.submit(self.call,"run_lua",script=line)
            while not f.done():
                for hwnd,title in own_windows({self.listener.pid}):
                    if title=="High-Risk Operation Confirmation" and any(line in s for i,s in dialog_controls(hwnd)):
                        win32gui.PostMessage(hwnd,win32con.WM_COMMAND,win32con.IDYES,0)
                time.sleep(.1)
            reply=f.result().strip()
            require(reply.endswith("true"),reply[:350] or f"{fn} 未成功")

    def load(self,doc):
        self.file_action(self.path)
        deadline=time.monotonic()+20
        fields=("width","height","player_count","waypoint_count","building_count","unit_count",
                "infantry_count","aircraft_count","terrain_count","trigger_count","tile_set_count")
        while time.monotonic()<deadline:
            text=self.call("run_lua",script='print(map_path(),theater(),'+",".join(x+"()" for x in fields)+')')
            values=text.strip().split()
            if len(values)==len(fields)+2 and Path(values[0])==self.path:
                summary=dict(zip(fields,map(int,values[2:])))
                summary["theater"]=values[1]
                if [summary["width"],summary["height"]]==list(map(int,doc.get("Map")["size"].split(",")[2:])):
                    return summary
            time.sleep(.18)
        raise RuntimeError("地图未载入或尺寸不符")

    def observe(self):
        data=json.loads(self.call("observe"))
        path=Path(data.pop("screenshot",""))
        result={"counts":{k:len(v) for k,v in data["objects"].items()},
                "view":data.get("view_bounds"),"file":json_write(self.work/"observe.json",data)}
        result["objects"]={k:v[:6] for k,v in data["objects"].items() if v}
        if path.is_file() and path.is_relative_to(self.work):
            with Image.open(safe(self.work,path)) as img:
                result["size"]=img.size
                img.thumbnail((1280,960))
                out=io.BytesIO()
                img.convert("RGB").save(out,"PNG")
                result["thumbnail"]=write(safe(DEV,"Preview","HDM",self.desktop+".png"),out.getvalue())
        else:
            result["no_preview"]=str(path)
        return result

    def footprint(self,ids):
        valid=set(library("rulesmo")["buildingtypes"].values())
        require(len(ids)<=100 and all(v in valid and re.fullmatch(r"[A-Za-z0-9_.-]+",v) for v in ids),
                "请传最多 100 个 MO 建筑 ID")
        lines=['for _,p in ipairs(get_building_cells("'+v+'")) do print("'+v+'",p[1],p[2]) end' for v in ids]
        result={v:[] for v in ids}
        for s in self.call("run_lua",script="\n".join(lines)).splitlines():
            k,x,y=s.split()
            result[k].append([int(x),int(y)])
        return result

    def finish(self,doc,terrain,rect,multi):
        if terrain:
            _,_,w,h=map(int,doc.get("Map")["size"].split(","))
            a,b,c,d=rect or (0,0,w+h-1,w+h-1)
            require(0<=a<=c<w+h and 0<=b<=d<w+h,"范围应为 [x1,y1,x2,y2]，坐标需在 iso_size 内")
            steps=[k for k in TERRAIN if k in terrain]
            require(set(steps)==set(terrain) and all(type(i) is int for i in (a,b,c,d)),"无效地形操作")
            lua="\n".join(f"{k}({a},{b},{c},{d})" for k in steps)
            reply=self.call("run_lua",script=lua+'\nredraw_window()\nupdate_minimap()\nprint("MO336_OK")')
            require("MO336_OK" in reply,reply[:500])
        saved=self.work/"save.map"
        self.file_action(saved,True)
        output=Ini(saved.read_bytes())
        # HDM rewrites unrelated sections on save. Merge only the requested packs.
        changes=0
        if terrain:
            before,tail=cells(doc)
            after,_=cells(output)
            # HDM omits default flat cells. Keep our dense grid for paint, place and check.
            for xy in before.keys() | after.keys():
                if not (a<=xy[0]<=c and b<=xy[1]<=d):
                    continue
                row=after.get(xy,[0,0,0,0])
                if before.get(xy)!=row:
                    before[xy]=row
                    changes+=1
            if changes:
                doc.replace_section("IsoMapPack5",encode(b"".join(TILE.pack(*p,*v) for p,v in before.items())+tail))
        for section in ("Preview","PreviewPack"):
            require(output.get(section),"未得到 HDM 预览")
            doc.replace_section(section,output.get(section))
        if multi:
            mp_header(doc)
            doc=skirmish_order(doc)
        return {"candidate":write(self.work/"candidate.map",doc.raw()),"changed_cells":changes if terrain else 0,
                "preview":doc.get("Preview")["size"]},doc.raw()

    def story(self,actions,title):
        results=[]
        draft=None
        for i,step in enumerate(actions):
            action=step.get("action")
            require(action in SPEC|DESPEC,"未知任务操作")
            args={k:v for k,v in step.items() if k!="map_path"}
            if action=="import" and args.get("data")=="$draft":
                require(draft is not None,"请先调用 draft")
                args["data"]=draft
            text=self.call("despec" if action in DESPEC else "spec",map_path=self.path.as_posix(),**args)
            response=json.loads(text)
            require(response.get("ok"),text[:500])
            if action=="draft":
                draft=response["data"]
                if draft.get("title")=="source":
                    draft["title"]=title
            path=json_write(self.work/f"{i:02}-{action}.json",response)
            results.append({"action":action,"file":path,"result":response if len(text)<=3000 else text[:1200]+"…"})
        return results


def publish(path,original,raw,desktop):
    require((path.read_bytes() if path.exists() else None)==original,"源文件已变化，保留候选，不覆盖")
    result={}
    if original is not None:
        result["backup"]=write(safe(ROOT,"备份","HDM",desktop,path.name),original)
    result["applied"]=write(path,raw)
    return result


def relocate_spec(raw,old,new):
    # Keep story prose intact, even when it mentions the scenario filename.
    for prefix,suffix in ((b"> map: ",b"  |"),(b'"map_path":"',b'"')):
        raw=raw.replace(prefix+old.encode()+suffix,prefix+new.encode()+suffix)
    return raw


def execute_hdm(name="",file="",terrain=None,rect=None,observe=False,buildings=None,save=False,apply=False,actions=None):
    require(bool(name)!=bool(file),"请提供工程 name 或只读 file，二选一")
    require(not apply or name,"只读输入不可回写")
    editor=Editor()
    p=target(name) if name else source(file)
    require(p.suffix.lower() in {".map",".yrm",".mpr"},"需要地图")
    original=p.read_bytes()
    write(editor.path,original)
    doc=Ini(original)
    require(doc.get("Map") and doc.get("IsoMapPack5"),"不支持的地图")
    editor.start_editor()
    result={"server":editor.server,"source":rel(p),"map":editor.load(doc)}
    if actions:
        spec=safe(project(name),"mission.spec.md") if name else None
        staged=editor.path.with_suffix(".spec.md")
        before=spec.read_bytes() if spec and spec.exists() else None
        if before is not None:
            write(staged,relocate_spec(before,config(name)["entry"],editor.path.as_posix()))
        result["story"]=editor.story(actions,name or p.stem)
        if staged.exists():
            result["spec"]=rel(staged)
            if apply:
                raw=relocate_spec(staged.read_bytes(),editor.path.as_posix(),config(name)["entry"])
                if before!=raw:
                    result.update(publish(spec,before,raw,editor.desktop))
        report=editor.path.with_suffix(".despec.md")
        if report.exists():
            result["report"]=rel(report)
    else:
        if buildings:
            result["footprints"]=editor.footprint(buildings)
        if save or terrain:
            multi=config(name)["kind"]!="mission" if name else bool(doc.get("Header"))
            candidate,raw=editor.finish(doc,terrain,rect,multi)
            result.update(candidate)
            if apply:
                result.update(publish(p,original,raw,editor.desktop))
        if observe:
            result["observe"]=editor.observe()
    return result


def request_editor(**args):
    # The editor stores its port and last files in a single installation-wide INI.
    mutex=win32event.CreateMutex(None,False,r"Local\MO336_HDM153")
    try:
        require(win32event.WaitForSingleObject(mutex,30000) in (win32event.WAIT_OBJECT_0,0x80),"HDM 正忙")
        try:
            return private_call("hdm",**args)
        finally:
            win32event.ReleaseMutex(mutex)
    finally:
        mutex.Close()


@tool
def hdm(name:str="",file:str="",terrain:list[Literal["create_slope","smooth_lat","create_shore"]]|None=None,
        rect:list[int]|None=None,observe:bool=False,buildings:list[str]|None=None,save:bool=False,apply:bool=False):
    """私桌 HDM 1.5.3 打开工程 name 或只读地图 file，查实机建筑占格、observe 视野。terrain 依次生成坡、过渡、岸线，可指定 rect=[x1,y1,x2,y2]。save 或 terrain 生成带预览候选，apply=true 才备份并回写工程。"""
    require(not rect or terrain,"rect 需要 terrain")
    return request_editor(name=name,file=file,terrain=terrain,rect=rect,observe=observe,
                        buildings=buildings,save=save or apply,apply=apply)


@tool
def hdm_story(actions:list[dict],name:str="",file:str="",apply:bool=False):
    """私桌批量调用 HDM despec 和 spec，每步 {action:inventory|graph|draft|analyze|import|report|init|read|update_story|add_line|add_entry|update_entry|deprecate_entry|link_trigger|unlink_trigger|set_status|validate,...}。analyze 传 trigger_id。import 可传 data="$draft"。apply 仅保存工程 mission.spec.md，不改地图。"""
    require(1<=len(actions)<=40,"一次提供 1..40 步任务操作")
    return request_editor(name=name,file=file,actions=actions,apply=apply)
