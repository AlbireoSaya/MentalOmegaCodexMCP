"""Run graphical tools in a short-lived, non-input Win32 desktop and job."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback
import uuid

import win32api
import win32con
import win32event
import win32job
import win32process
import win32service

from mo_base import DEV, require, safe


def desktop_name():
    return win32service.GetUserObjectInformation(win32service.GetThreadDesktop(win32api.GetCurrentThreadId()),2)


def is_private():
    actual=desktop_name()
    return actual.startswith("MO336_") and actual==os.environ.get("MO336_DESKTOP")


def private_call(command, **args):
    """No fallback to the interactive desktop, even if desktop creation fails."""
    name="MO336_"+uuid.uuid4().hex[:14]
    work=safe(DEV,"Runtime")
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work,prefix="job") as folder:
        task=safe(work,folder,"request.json")
        result=task.with_name("result.json")
        task.write_text(json.dumps({"command":command,"args":args}),"utf-8")
        desktop=win32service.CreateDesktop(name,0,0x01ff,None)
        job=win32job.CreateJobObject(None,name+"_job")
        try:
            policy=win32job.QueryInformationJobObject(job,win32job.JobObjectExtendedLimitInformation)
            policy["BasicLimitInformation"]["LimitFlags"]|=win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(job,win32job.JobObjectExtendedLimitInformation,policy)
            si=win32process.STARTUPINFO()
            si.lpDesktop="WinSta0\\"+name
            cmd=subprocess.list2cmdline([sys.executable,"-X","utf8",str(Path(__file__).resolve()),str(task),name])
            proc,thread,_,_=win32process.CreateProcess(sys.executable,cmd,None,None,False,
                subprocess.CREATE_NO_WINDOW|win32con.CREATE_SUSPENDED,None,str(DEV.parent),si)
            try:
                win32job.AssignProcessToJobObject(job,proc)
                win32process.ResumeThread(thread)
                budget=170
                if command=="match":
                    budget=min(1320,max(budget,int(args.get("seconds",100))+100))
                wait=win32event.WaitForSingleObject(proc,budget*1000)
                require(wait==win32event.WAIT_OBJECT_0,"私有桌面作业超时")
                require(result.is_file(),f"私桌进程未返回结果，退出码 {win32process.GetExitCodeProcess(proc)}")
                report=json.loads(result.read_text("utf-8"))
                if "error" in report:
                    raise RuntimeError(report["error"])
                return report
            finally:
                if win32event.WaitForSingleObject(proc,0)!=win32event.WAIT_OBJECT_0:
                    win32process.TerminateProcess(proc,1)
                thread.Close()
                proc.Close()
        finally:
            job.Close()
            desktop.CloseDesktop()


def execute(task,name):
    os.environ["MO336_DESKTOP"]=name
    require(is_private(),"没有进入指定私有桌面，停止测试")
    data=json.loads(task.read_text("utf-8"))
    command=data["command"]
    if command=="probe":
        return {"desktop":desktop_name(),"worker_pid":os.getpid()}
    if command=="hdm":
        from mo_hdm import execute_hdm
        result=execute_hdm(**data["args"])
    elif command=="blueprint":
        from mo_blueprint import compile_plan
        result=compile_plan(**data["args"])
    elif command=="integration":
        from test_integration import run_suite
        result=run_suite(**data["args"])
    elif command=="preview":
        from mo_ops import preview
        result=preview(**data["args"])
    elif command=="playtest":
        from mo_test import playtest
        result=playtest(**data["args"])
    elif command=="match":
        from mo_match import execute_match
        result=execute_match(**data["args"])
    elif command=="launch":
        from mo_ops import launch
        result=launch(**data["args"])
    else:
        raise ValueError(command)
    result["desktop"]=desktop_name()
    return result


if __name__=="__main__":
    task=Path(sys.argv[1])
    try:
        outcome=execute(task,sys.argv[2])
    except Exception:
        outcome={"error":traceback.format_exc()[-2200:]}
    task.with_name("result.json").write_text(json.dumps(outcome),"utf-8")
