"""Short bounded offline tests. Manage only processes started by this test."""
# Runs the user's local MO client and Syringe. Version-specific terms are in
# ACKNOWLEDGMENTS.md. No game or launcher binaries are included.
import json
import os
from pathlib import Path
import re
import subprocess
import time
from typing import Literal

import psutil
import win32api
import pywintypes
import win32con
import win32gui
import win32process
import win32service
from mo_desktop import is_private, private_call, desktop_name

from mo_base import tool, require, GAME, DEV, safe, config, rel, json_write, Ini, target, write
from mo_ops import deploy, logs


def own_windows(procs):
    found=[]
    require(is_private(),"仅枚举本次私桌")
    desk=win32service.OpenDesktop(desktop_name(),0,False,win32con.DESKTOP_READOBJECTS|win32con.DESKTOP_ENUMERATE)
    try:
        win32api.SetLastError(0)
        try:
            windows=desk.EnumDesktopWindows()
        except pywintypes.error as exc:
            # Empty desktops report FALSE with an unchanged last-error value.
            if exc.winerror==0:
                return []
            raise
        for hwnd in windows:
            if win32gui.IsWindow(hwnd) and win32gui.IsWindowVisible(hwnd):
                _,pid=win32process.GetWindowThreadProcessId(hwnd)
                if pid in procs:
                    found.append((hwnd,win32gui.GetWindowText(hwnd)))
    finally:
        desk.CloseDesktop()
    return found


def running():
    return [p for p in psutil.process_iter(["name","exe","ppid","create_time"])
            if (p.info["name"] or "").lower() in {"gamemd.exe","mentalomegaclient.exe","clientdx.exe","clientogl.exe","clientxna.exe","syringe.exe","fa2mo.dat","finalalert2mo.exe","cncmaps.renderer.gui.exe"}]


def observe(args,seconds,cwd=GAME):
    require(is_private(),"测试只允许在私有桌面执行")
    start=time.time()
    si=win32process.STARTUPINFO()
    si.lpDesktop="WinSta0\\"+desktop_name()
    si.dwFlags|=subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow=win32con.SW_SHOWNORMAL
    command=subprocess.list2cmdline(args) if isinstance(args,list) else args
    handle,thread,pid,_=win32process.CreateProcess(None,command,None,None,False,
                           subprocess.CREATE_NO_WINDOW,None,str(cwd),si)
    thread.Close()
    try:
        owned={pid:psutil.Process(pid)}
    except psutil.NoSuchProcess:
        owned={}
    keys={pid}
    titles=set()
    names=set()
    try:
        until=time.monotonic()+seconds
        while time.monotonic()<until:
            for proc in running():
                if (proc.info["ppid"] in keys and proc.info["create_time"]>=start-1 and
                        Path(proc.info["exe"] or "").is_relative_to(GAME)):
                    owned[proc.pid]=proc
                    keys.add(proc.pid)
                    names.add(proc.info["name"])
            titles.update(title for _,title in own_windows(owned) if title)
            time.sleep(0.4)
    finally:
        for hwnd,_ in own_windows({pid for pid,p in owned.items() if p.is_running()}):
            win32gui.PostMessage(hwnd,win32con.WM_CLOSE,0,0)
        _,left=psutil.wait_procs(list(owned.values()),timeout=2)
        for proc in left:
            try:
                if proc.is_running() and Path(proc.exe()).is_relative_to(GAME):
                    proc.terminate()
            except psutil.NoSuchProcess:
                pass
        psutil.wait_procs(left,timeout=2)
        handle.Close()
    return {"processes":sorted(names),"titles":sorted(titles)[:10],"start":start,
            "desktop":desktop_name(),"private_window_seen":bool(titles)}


def game_log(result,scenario):
    logfile=GAME/"debug/debug.log"
    lines=[]
    if logfile.exists() and logfile.stat().st_mtime>=result["start"]:
        lines=logfile.read_text("utf-8",errors="replace").splitlines()
    # 3.3.6 emits these diagnostics in stock runs too. Preserve their count separately.
    pointers=sum("[Developer fatal]Pointer " in s for s in lines)
    other=[s for s in lines if "[Developer fatal]Pointer " not in s]
    related=[s for s in other if scenario.lower() in s.lower() or
             re.search(r"^Frame \d+,|Game loop finished|SAVING GAME .*Complete|Finished unit generation|Entering Create_Connections",s)]
    opened=any(scenario.lower() in s.lower() and "read" in s.lower() for s in related)
    framed=any(re.match(r"Frame \d+,",s) for s in related)
    units=any("Finished unit generation" in s for s in related)
    connections=any("Entering Create_Connections" in s for s in related)
    saved=any("SAVING GAME" in s and " - Complete" in s for s in related)
    skirmish=result["mode"]=="skirmish"
    # Frame ... BorrowedTime is an end-of-game signal. A continuing mission may only log its initial save.
    result.update(scope="skirmish_start" if skirmish else "mission_start",scenario_lines=related[-12:],
                  scenario_read=opened,frame_logged=framed,units_generated=units,pointer_diagnostics=pointers,
                  initial_save=saved,ok=opened and connections and (units if skirmish else saved or framed))
    return other


@tool
def playtest(name:str,mode:Literal["client","mission","skirmish"]="client",seconds:int=20):
    """离线短测。client 查菜单或缓存，mission 直接进单人关，skirmish 直接开双人遭遇战对电脑。收集本轮日志、关闭本轮进程、撤回临时文件。未测试胜负。"""
    if not is_private():
        return private_call("playtest",name=name,mode=mode,seconds=seconds)
    require(5<=seconds<=60,"时间限制 5..60 秒")
    cfg=config(name)
    require(cfg["kind"] in ("unit","map","mission"),"此项目没有可启动地图")
    require(mode!="mission" or cfg["kind"]=="mission","直接进关仅限单人项目")
    require(mode!="skirmish" or cfg["kind"] in ("map","unit"),"需要遭遇战图或单位工程")
    require(not running(),"已存在客户端或游戏进程，避免打断正在进行的游戏")
    require(not deploy(name)["deployed"],"请先撤回手动部署，或使用 launch 进行交互测试")
    paths=[safe(GAME,"Client","custom_map_cache")]
    if mode!="client":
        paths=[safe(GAME,"spawn.ini")]
        if mode=="skirmish":
            paths.append(safe(GAME,"spawnmap.ini"))
        else:
            paths.append(safe(GAME,"Saved Games",name+".sav"))
    backups={p:p.read_bytes() if p.exists() else None for p in paths}
    result={"name":name,"mode":mode}
    deploy(name,"install")
    try:
        if mode=="client":
            args=[GAME/"MentalOmegaClient.exe"]
        else:
            settings=Ini()
            if mode=="mission":
                scenario=cfg["entry"]
                settings.patch({"Settings":{"Scenario":scenario,"CampaignID":-1,"GameSpeed":2,
                               "IsSinglePlayer":True,"Side":0,"BuildOffAlly":True,"SidebarHack":True,
                               "DifficultyModeHuman":1,"DifficultyModeComputer":1}})
            else:
                scenario="spawnmap.ini"
                settings.patch({"Settings":{"Scenario":scenario,"Name":"MODev","Side":0,"Color":0,
                                "PlayerCount":1,"IsSpectator":False,"Seed":3362026,"UIGameMode":"Standard",
                                "UIMapName":name,"ConYardStart":True,"MultiEngineer":True,
                                "AIPlayers":1,"ShortGame":True,"Bases":True,"MCVRedeploy":True,
                                "BuildOffAlly":True,"Crates":False,"AlliesAllowed":True,"UnitCount":0,
                                "GameSpeed":2,"Credits":10000,"TechLevel":10,"FogOfWar":False},
                                "HouseHandicaps":{"Multi2":2},"HouseCountries":{"Multi2":3},
                                "HouseColors":{"Multi2":1},"SpawnLocations":{"Multi1":0,"Multi2":1}})
                active=Ini(target(name).read_bytes())
                for folder,file in (("Map Code","Standard.ini"),("Game Options","ConYard Start.ini")):
                    extra=Ini((GAME/"INI"/folder/file).read_bytes())
                    active.patch({section:extra.get(section) for section in extra.sections})
                write(paths[1],active.raw())
            write(paths[0],settings.raw())
            # This MO launcher requires quotes even when gamemd.exe has no spaces.
            args=f'"{GAME / "Syringe.exe"}" "gamemd.exe" -SPAWN -CD -SPEEDCONTROL -LOG -AFFINITY:255'
        result.update(observe(args,seconds))
        if mode=="client":
            client=logs(limit=150)
            lines=client.get("lines",[]) if client.get("mtime",0)>=result["start"] else []
            result["menu_parsed"]=any("Finished parsing INI/Battle.ini" in s for s in lines)
            cache=paths[0].read_text(encoding="utf-8-sig") if paths[0].exists() else ""
            result["in_cache"]=cfg["entry"].split("/")[-1].lower() in cache.lower()
            result["ok"]=result["menu_parsed"] if cfg["kind"]=="mission" else result["in_cache"]
            result["scope"]="menu_file_parser" if cfg["kind"]=="mission" else "custom_map_cache"
        else:
            lines=game_log(result,scenario)
        result["diagnostics"]=[s for s in lines if re.search(r"(?i)exception\b|fatal|error|invalid|failed",s)][-10:]
        if any(re.search("fatal|unhandled exception|exception handler fired",s,re.I) for s in lines+result["titles"]):
            result["ok"]=False
    finally:
        for p,raw in backups.items():
            if raw is None:
                p.unlink(missing_ok=True)
            else:
                write(p,raw)
        result["cleanup"]=deploy(name,"restore")
    result["receipt"]=rel(safe(DEV,"Tests",f"{name}-{mode}-{time.time_ns()}.json"))
    json_write(safe(DEV,result["receipt"].split("/",1)[1]),result)
    return result
