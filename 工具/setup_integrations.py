"""Restore the independent HDM installation from the two local upstream archives."""
# Local releases: handama/FA2sp HE_1.5.3 and ansiyao/MO-AI-Knowledge-Base
# v1.0.0. No archives are distributed here. See ACKNOWLEDGMENTS.md.
import hashlib
import re
import subprocess
import tempfile
from pathlib import Path

from mo_base import DEV, GAME, rel, require, safe, write

DIST=safe(DEV,"Upstream","FA2SP_HDM_Edition_1.5.3_MentalOmega.7z")
KB=safe(DEV,"Upstream","MO_KB_v1.zip")


def prepare(dest):
    dest=safe(DEV,dest)
    require(not dest.exists(),f"{dest} 已存在，保留现有版本")
    require((GAME/"gamemd.exe").is_file(),"请先部署 Dev/Game 开发副本")
    for pkg,expected in ((DIST,"d929dbfdc536be2e479856744ceb6836ac8255f3a1581e5d4995019357ab1078"),
                         (KB,"25d6b33bf143cf4c9360e598be476fea80fc47cbcdb38b502ba14c7acf06d711")):
        with pkg.open("rb") as f:
            require(hashlib.file_digest(f,"sha256").hexdigest()==expected,f"包版本不匹配 {pkg.name}")
    with tempfile.TemporaryDirectory(dir=DEV,prefix="HDMsetup") as tmp:
        stage=Path(tmp)/"HDM153"
        stage.mkdir()
        subprocess.run(["tar.exe","-xf",str(DIST),"-C",str(stage)],check=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        data=stage/"FAData.ini"
        raw=data.read_bytes()
        for key,state in {"MCP.Enable":True,"SkipTipsOfTheDay":True,"ReloadGameFromMapFolder":False,
                          "SaveMap.AutoSave":False,"SaveMap.KeepComments":True,
                          "SaveMap.PreserveINISorting":True,"DisableLuaConsoleSafetyCheck":False}.items():
            raw,count=re.subn(rb"(?m)^"+re.escape(key.encode())+rb"=(?:true|false)",
                              f"{key}={str(state).lower()}".encode(),raw)
            require(count==1,f"找不到唯一的选项 {key}")
        write(data,raw)
        ini=("[FinalSun]\nLanguage=English\nLanguageSP=English\nFileSearchLikeTS=yes\n\n"
             f"[TS]\nExe={GAME}\\\n\n[Tip]\nStartUp=0\n\n[UserInterface]\nEasyView=0\n"
             "NoSounds=1\nDisableAutoLat=0\nShowBuildingCells=0\n")
        write(stage/"FinalAlert.ini",ini.replace("\n","\r\n").encode("gbk"))
        stage.rename(dest)
    return {"editor":rel(dest),"knowledge":rel(KB)}


if __name__=="__main__":
    print(prepare(DEV/"HDM153"))
