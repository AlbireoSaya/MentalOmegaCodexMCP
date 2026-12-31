"""Run to a real result on a throwaway private desktop using the game's own renderer and log."""
# Screenshot hotkey behavior: FunkyFr3sh/cnc-ddraw v4.4.7.0 (MIT, CnCNet).
# Uses the local renderer and Syringe launcher. See ACKNOWLEDGMENTS.md.
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Literal

from PIL import Image
import psutil
import win32con
import win32event
import win32gui
import win32process

from mo_base import DEV, GAME, Ini, config, json_write, library, rel, require, safe, tool, write
from mo_desktop import desktop_name, is_private, private_call
from mo_logic import add_team, link
from mo_ops import digest, payload
from mo_test import own_windows

# Exact pixel fingerprints of the native 3.3.6 banners at the pinned render size.
# Never infer a win from time elapsed, the mission configuration, or merely leaving gameplay.
BANNERS={"f273255e4e2771e7aac0bc1b":"win","756406bdbce669a9b7f8f391":"lose"}
SCORE="9edd134955b6dbbad664e4de"
FATAL=re.compile(r"exception handler fired|unhandled exception|internal error encountered|fatal error",re.I)


def prepare(game):
    """Leave both executable paths stable so Windows can reuse its per-program rules."""
    require(is_private() and game==safe(DEV,"Arena"),"只允许在私桌固定目录运行")
    game.mkdir(exist_ok=True)
    for sub in ("Screenshots","Saved Games","debug"):
        safe(game,sub).mkdir(exist_ok=True)
    for p in GAME.iterdir():
        if not p.is_file() or p.suffix.lower() not in (".mix",".dll",".csf",".inj") and p.name.lower() not in ("gamemd.exe","syringe.exe"):
            continue
        safe(GAME,p.name)
        dest=safe(game,p.name)
        if dest.exists() and (p.stat().st_size,p.stat().st_mtime_ns)==(dest.stat().st_size,dest.stat().st_mtime_ns):
            continue
        tmp=safe(game,p.name+".copying")
        shutil.copy2(p,tmp)
        os.replace(tmp,dest)
    for filename,updates in [
        ("RA2MO.ini",{"Options":{"GameSpeed":0,"AutoScroll":False},
                      "Video":{"Windowed":"False","Video.Windowed":"False","ScreenWidth":1280,"ScreenHeight":720},
                      "Audio":{"SoundVolume":0,"VoiceVolume":0,"ScoreVolume":0,"InGameMusic":False}}),
        ("ddraw.ini",{"ddraw":{"renderer":"gdi","fullscreen":"false","windowed":"true","noactivateapp":"true",
                              "maxfps":60,"savesettings":0,"keyscreenshot":"0x7A","screenshotdir":"./Screenshots/"}})]:
        doc=Ini((GAME/filename).read_bytes())
        doc.patch(updates)
        write(game/filename,doc.raw())


def plan(doc,squads):
    """Recruit only existing player units. No spawns, rule edits, reveals, or win/lose actions."""
    house=doc.get("Basic")["player"]
    owner=doc.get(house).get("country",house.removesuffix(" House"))
    points={int(k):(int(v)%1000,int(v)//1000) for k,v in doc.get("Waypoints").items() if k.isdigit() and v.isdigit() and int(k)<=701}
    require(points,"测试队伍需要路径点")
    available=Counter()
    enemies=[]
    allies={house,*[s.strip() for s in doc.get(house).get("allies","").split(",")]}
    rules=library("rulesmo")
    for section in ("Units","Infantry","Aircraft","Structures"):
        for row in doc.get(section).values():
            h,code,_,x,y,*_=row.split(",")
            if h==house and section!="Structures":
                available[code]+=1
            elif h not in allies and doc.get(h).get("country",h.split(" ")[0]).lower() not in ("neutral","special"):
                enemies.append((int(x),int(y)))
    if not squads:
        members={k:min(255,v) for k,v in available.items() if
                 (doc.get(k).get("primary") or rules.get(k.lower(),{}).get("primary","")).lower() not in ("","none","<none>")}
        require(members,"没有可自动编队的武装单位。可指定 squads 或使用 observe")
        route=[]
        if enemies:
            x,y=enemies[0]
            route=[min(points,key=lambda n:(points[n][0]-x)**2+(points[n][1]-y)**2)]
        squads=[{"members":dict(list(members.items())[i:i+6]),"route":route} for i in range(0,len(members),6)]
    result=[]
    require(len(squads)<=30,"每次最多 30 支测试队伍")
    for i,squad in enumerate(squads):
        require(set(squad)<={"members","route","delay","attack"},"小队参数只接受 members、route、delay、attack")
        members=squad["members"]
        route=squad.get("route",[])
        delay=squad.get("delay",3)
        attack=squad.get("attack",1)
        require(isinstance(members,dict) and all(type(n) is int and 0<n<=available[k] for k,n in members.items()),
                f"第 {i+1} 队超出现有玩家兵力")
        available.subtract(members)
        require(all(type(n) is int and n in points for n in route),"路径点不存在")
        require(type(delay) is int and 0<=delay<=9999 and type(attack) is int and 0<=attack<=12,"无效时间或攻击类别")
        label=f"MO336 Patrol {i+1}"
        ids=add_team(doc,label,owner,members,[[3,n] for n in route]+[[0,attack],[11,15]],start=min(points),
                     flags={"Priority":10,"Suicide":True,"Aggressive":True,"LooseRecruit":True,"Recruiter":True})
        link(doc,label+" Start",owner,[[13,0,delay]],[[4,1,ids["team"],0,0,0,0,"A"]],"111",False)
        result.append(dict(label=label,members=members,route=route,delay=delay,attack=attack))
    return result


def stage(game,cfg,files,driver,squads,speed,difficulty,side,enemy,seed):
    for filename,raw in files.items():
        dest=safe(game,filename)
        require(not dest.exists(),"资源与运行底包重名 "+filename)
        write(dest,raw)
    mission=cfg["kind"]=="mission"
    entry=cfg["entry"]
    scenario=entry if mission else "spawnmap.ini"
    active=Ini(files[entry])
    teams=[]
    settings=Ini()
    if mission:
        if driver=="squads":
            teams=plan(active,squads)
            write(safe(game,entry),active.raw())
        settings.patch({"Settings":{"Scenario":scenario,"CampaignID":-1,"GameSpeed":speed,
                        "IsSinglePlayer":True,"Side":side,"BuildOffAlly":True,"SidebarHack":True,
                        "DifficultyModeHuman":difficulty,"DifficultyModeComputer":2-difficulty}})
    else:
        settings.patch({"Settings":{"Scenario":scenario,"Name":"MODev","Side":side,"Color":0,
                    "PlayerCount":1,"IsSpectator":False,"Seed":seed,"UIGameMode":"Standard",
                    "UIMapName":cfg["name"],"ConYardStart":True,"MultiEngineer":True,
                    "AIPlayers":1,"ShortGame":True,"Bases":True,"MCVRedeploy":True,
                    "BuildOffAlly":True,"Crates":False,"AlliesAllowed":True,"UnitCount":0,
                    "GameSpeed":speed,"Credits":10000,"TechLevel":10,"FogOfWar":False,"WriteStatistics":True},
                    "HouseHandicaps":{"Multi2":difficulty},"HouseCountries":{"Multi2":enemy},
                    "HouseColors":{"Multi2":1},"SpawnLocations":{"Multi1":0,"Multi2":1}})
        for folder,file in (("Map Code","Standard.ini"),("Game Options","ConYard Start.ini")):
            extra=Ini((GAME/"INI"/folder/file).read_bytes())
            active.patch({section:extra.get(section) for section in extra.sections})
        write(game/scenario,active.raw())
    write(game/"spawn.ini",settings.raw())
    return scenario,teams,digest(active.raw())


def native_frame(hwnd,pid,game):
    # cnc-ddraw writes the game primary surface. Never use desktop/DC capture or global input.
    require(is_private() and win32process.GetWindowThreadProcessId(hwnd)[1]==pid,"私桌窗口已失效")
    folder=game/"Screenshots"
    try:
        win32gui.SendMessageTimeout(hwnd,win32con.WM_KEYUP,0x7A,1,2,650)
    except win32gui.error:
        return None
    frames=sorted(folder.glob("mental_omega-*.png"))
    if not frames:
        return None
    p=frames[-1]
    try:
        raw=p.read_bytes()
        with Image.open(p) as src:
            if src.size!=(1280,720):
                return None
            image=src.convert("RGB")
        for f in frames:
            f.unlink(missing_ok=True)
        if not image.getbbox():
            return None
        crop=lambda box:digest(image.crop(box).tobytes())[:24]
        return raw,BANNERS.get(crop((346,297,766,390))),crop((890,599,1020,634))==SCORE
    except OSError:
        return None


def interpret(log,scenario,mission):
    opened=bool(re.search(r"Reading scenario:\s*"+re.escape(scenario)+r"\s*$",log,re.I|re.M))
    frames=re.findall(r"^Frame (\d+), BorrowedTime == \d+",log,re.M)
    state={"scenario_read":opened,"frame":int(frames[-1]) if frames else None,
           "fatal":bool(FATAL.search(log)),"winner":None}
    if not mission and opened and "Sending game results.  SawCompletion=1" in log:
        found=re.search(r"^MODev: (Winner|Loser)\s*$",log,re.M|re.I)
        if found:
            state["winner"]="win" if found[1].lower()=="winner" else "lose"
            state["stats"]={k.lower():int(n) for k,n in re.findall(r"^ (Lost|Kills|Built|Score) = (\d+)",log[found.end():].split("\n\n")[0],re.M)[:4]}
    return state


def monitor(game,scenario,seconds,report,out,images):
    require(is_private() and game==safe(DEV,"Arena"),"只允许在私桌固定目录运行")
    mission=report["mode"]=="mission"
    si=win32process.STARTUPINFO()
    si.lpDesktop="WinSta0\\"+desktop_name()
    command=f'"{game / "Syringe.exe"}" "gamemd.exe" -SPAWN -CD -SPEEDCONTROL -LOG -AFFINITY:255'
    start=time.monotonic()
    handle,thread,pid,_=win32process.CreateProcess(None,command,None,None,False,
                           subprocess.CREATE_NO_WINDOW,None,str(game),si)
    thread.Close()
    gameproc=None
    hwnd=None
    logfile=game/"debug/debug.log"
    seen=set()
    last=""
    next_shot=0
    activated=False
    banner=None
    finish=None
    last_frame=None
    report.update(outcome="timeout",proof={},timeline=[])
    def mark(label):
        if label not in seen:
            seen.add(label)
            report["timeline"].append([round(time.monotonic()-start,2),label])
    def save(key,raw):
        report["proof"][key]=write(images/(key+".png"),raw)
    try:
        while time.monotonic()-start<seconds:
            now=time.monotonic()
            if gameproc is None:
                for proc in psutil.process_iter(["name"]):
                    if (proc.info["name"] or "").lower()=="gamemd.exe":
                        try:
                            if Path(proc.exe())==game/"gamemd.exe":
                                gameproc=proc
                                break
                        except psutil.NoSuchProcess:
                            pass
            if gameproc and not hwnd:
                for h,title in own_windows({gameproc.pid}):
                    if title=="Mental Omega":
                        hwnd=h
                        mark("private_window")
            if logfile.is_file():
                last=logfile.read_text("utf-8",errors="replace")
            state=interpret(last,scenario,mission)
            if state["fatal"]:
                report["outcome"]="crash"
                break
            if state["scenario_read"]:
                mark("scenario_read")
            if "Entering Create_Connections" in last:
                mark("loaded")
            if "SAVING GAME" in last and " - Complete" in last:
                mark("mission_start")
            for squad in report["squads"]:
                if "Creating a new team named '"+squad["label"]+"'" in last:
                    mark(squad["label"])
            if state["frame"] is not None:
                mark("end_signal")
                if finish is None:
                    finish=now
                    next_shot=0
            if gameproc and not gameproc.is_running():
                mark("game_exit")
                report["outcome"]="exited"
                break
            if hwnd and not activated and now-start>=5:
                win32gui.PostMessage(hwnd,win32con.WM_ACTIVATEAPP,1,0)
                win32gui.PostMessage(hwnd,win32con.WM_ACTIVATE,1,0)
                win32gui.PostMessage(hwnd,win32con.WM_SETFOCUS,0,0)
                activated=True
            if hwnd and activated and now>=next_shot and "loaded" in seen:
                next_shot=now+(.6 if finish else 4)
                shot=native_frame(hwnd,gameproc.pid,game)
                if shot:
                    raw,verdict,score=shot
                    last_frame=raw
                    if verdict and mission:
                        banner=verdict
                        if "banner" not in report["proof"]:
                            save("banner",raw)
                            mark("banner_"+verdict)
                    elif score and finish:
                        save("score",raw)
                        mark("score")
                    elif finish is None:
                        save("start" if "start" not in report["proof"] else "playing",raw)
            if finish is not None:
                if mission and banner and (("score" in seen and now-finish>9) or (banner=="lose" and now-finish>5)):
                    break
                if not mission and state["winner"] and "score" in seen and now-finish>8:
                    break
                if now-finish>14:
                    report["outcome"]="unrecognized"
                    break
            time.sleep(.22)
        if last_frame is not None and "score" not in report["proof"]:
            save("last",last_frame)
    finally:
        report["elapsed"]=round(time.monotonic()-start,2)
        handle.Close()
        if gameproc and gameproc.is_running():
            try:
                gameproc.terminate()
                gameproc.wait(4)
            except psutil.NoSuchProcess:
                pass
        if logfile.exists():
            last=logfile.read_text("utf-8",errors="replace")
            report["log"]=write(out/"engine.log",last)
        if (game/"stats.dmp").exists():
            report["stats_file"]=write(out/"stats.dmp",(game/"stats.dmp").read_bytes())
    state=interpret(last,scenario,mission)
    report.update(scenario_read=state["scenario_read"],end_frame=state["frame"])
    if state["fatal"]:
        report["outcome"]="crash"
    elif state["scenario_read"] and state["frame"] is not None:
        result=banner if mission else state["winner"]
        report["outcome"]=result or "unrecognized"
        if "stats" in state:
            report["stats"]=state["stats"]
    report["evidence"]=[s for s in last.splitlines() if re.search(
        r"^Frame \d+,|Reading scenario:|SawCompletion|^MODev:|Flag_To_|Creating a new team named 'MO336|Exception handler fired",s)][-15:]


def transient_paths(game,cfg,raw):
    return [safe(game,p) for p in (*raw,"spawn.ini","spawnmap.ini","debug/debug.log","stats.dmp",
                                   "Saved Games/"+cfg["name"]+".sav")]


def clear_run(game,files):
    # Also used to recover a run which was killed by the outer job deadline.
    for p in files:
        safe(game,p).unlink(missing_ok=True)
    for p in (game/"Screenshots").glob("mental_omega-*.png"):
        safe(game,p).unlink(missing_ok=True)
    (game/".running.json").unlink(missing_ok=True)


def execute_match(name,driver,seconds,expect,squads,speed,difficulty,side,enemy,seed,min_frames):
    require(is_private(),"仅私桌")
    work=safe(DEV,"Arena")
    cfg=config(name)
    mission=cfg["kind"]=="mission"
    out=safe(DEV,"Tests",desktop_name())
    images=safe(DEV,"Preview","Matches",desktop_name())
    raw={k:p.read_bytes() for k,p in payload(name).items()}
    report=dict(name=name,desktop=desktop_name(),mode="mission" if mission else "skirmish",
                driver=driver,expect=expect,min_frames=min_frames,seconds=seconds,speed=speed,difficulty=difficulty,
                side=side,enemy=enemy,seed=seed,files={k:digest(v) for k,v in raw.items()},ok=False)
    teams=[]
    pending=[]
    try:
        require(not any(p.info["exe"] and Path(p.info["exe"]).parent==work for p in psutil.process_iter(["exe"])),
                "固定测试目录正在使用")
        prepare(work)
        marker=safe(work,".running.json")
        if marker.exists():
            clear_run(work,[safe(work,p) for p in json.loads(marker.read_text("utf-8"))])
        paths=transient_paths(work,cfg,raw)
        require(not any(p.exists() for p in paths),"测试目录有同名文件，保留原件")
        require(not any((work/"Screenshots").glob("mental_omega-*.png")),"测试目录中有未归档的截图")
        json_write(marker,[p.relative_to(work).as_posix() for p in paths])
        pending=paths
        scenario,teams,version=stage(work,cfg,raw,driver,squads,speed,difficulty,side,enemy,seed)
        report.update(scenario=scenario,squads=teams,scenario_sha256=version,executable=rel(work/"gamemd.exe"))
        monitor(work,scenario,seconds,report,out,images)
    except Exception as exc:
        report.update(outcome="error",reason=str(exc)[:400])
    finally:
        if pending:
            try:
                clear_run(work,pending)
                report["cleanup"]=True
            except OSError as exc:
                report.update(cleanup=False,cleanup_error=str(exc))
    report["completed"]=report["outcome"] in ("win","lose")
    issues=[]
    if report.get("cleanup") is False:
        issues.append("清理未完成，下次运行将按清单恢复")
    if not report["completed"]:
        issues.append("没有足够的本局结算证据")
    elif expect!="either" and report["outcome"]!=expect:
        issues.append("实测胜负与预期不符")
    if report["completed"] and report["end_frame"]<min_frames:
        issues.append(f"过早结算，未达到 {min_frames} 帧")
    seen={e[1] for e in report.get("timeline",[])}
    if any(t["label"] not in seen for t in teams):
        issues.append("存在尚未派出的测试小队")
    report.update(issues=issues,ok=not issues,receipt=rel(out/"result.json"))
    json_write(out/"result.json",report)
    return report


@tool
def playthrough(name:str,driver:Literal["auto","observe","squads"]="auto",
                expect:Literal["win","lose","either"]|None=None,seconds:int=100,
                squads:list[dict]|None=None,speed:int=0,difficulty:int=1,side:int=0,enemy:int=3,
                seed:int=3362026,min_frames:int=1):
    """私桌跑到胜负结算。单人 auto 在临时地图指挥已有兵力，默认预期胜利。squads 例 [{"members":{"MTNK":1},"route":[1],"delay":3,"attack":1}]。observe 不改任务。遭遇战为对电脑防守观察，默认接受两种结果。秒数 10..1200，返回 outcome、证据图、日志和回执。"""
    kind=config(name)["kind"]
    require(kind in ("map","unit","mission"),"需要地图、单位或任务工程")
    mission=kind=="mission"
    if driver=="auto":
        driver="squads" if mission else "observe"
    require(mission or driver=="observe","遭遇战只支持观察")
    require(not squads or driver=="squads","自定义小队需要 squads 驱动")
    require(10<=seconds<=1200 and 0<=speed<=6 and 0<=difficulty<=2 and min_frames>=0,"时限、速度、难度或最小帧数无效")
    require(0<=side<=11 and 0<=enemy<=11 and 0<=seed<=2147483647,"阵营或随机种子超范围")
    lock=win32event.CreateMutex(None,False,r"Local\MO336_Arena")
    try:
        require(win32event.WaitForSingleObject(lock,0) in (0,0x80),"已有对局正在运行")
        try:
            return private_call("match",name=name,driver=driver,seconds=seconds,expect=expect or ("win" if mission else "either"),
                                squads=squads,speed=speed,difficulty=difficulty,side=side,enemy=enemy,seed=seed,min_frames=min_frames)
        finally:
            win32event.ReleaseMutex(lock)
    finally:
        lock.Close()
