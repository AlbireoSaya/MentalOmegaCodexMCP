"""Shared file policy, searchable references and line-preserving INI operations."""
import csv
import functools
import io
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Literal
from contextlib import redirect_stdout

import mo
from mo import DEV, GAME, REF

ROOT = DEV.parent
SRC = ROOT / "工程"
GROUP = {"map":"地图", "mission":"任务", "unit":"单位", "common":"公共"}
TOOLS = {}


def tool(fn):
    TOOLS[fn.__name__] = fn
    return fn


def require(test, message):
    if not test:
        raise ValueError(message)


def slug(value):
    require(re.fullmatch(r"[A-Za-z0-9][\w.-]{0,58}", value, re.ASCII)
            and not os.path.isreserved(value) and ".." not in value, "请用简短英文、数字、横线或下划线命名")
    return value


def safe(root, *names):
    # Local projects and deploy targets never follow junctions outside their tree.
    base = Path(root).absolute()
    p = base.joinpath(*names)
    require(p.is_relative_to(base) and p.is_relative_to(ROOT), "路径越界")
    here = ROOT
    for part in p.relative_to(ROOT).parts:
        require(part not in ("..", ".") and not os.path.isreserved(part), f"无效路径 {part}")
        here /= part
        require(not here.is_symlink() and not here.is_junction(), f"拒绝链接 {here}")
    require(p.resolve().is_relative_to(base.resolve()), "路径越界")
    return p


def rel(path):
    return path.relative_to(ROOT).as_posix()


def write(path, data):
    safe(ROOT, rel(path))
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data.encode("utf-8") if isinstance(data, str) else data)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return rel(path)


def json_write(path, data):
    return write(path, json.dumps(data, ensure_ascii=False, indent=2)+"\n")


def project(name):
    slug(name)
    found = [safe(SRC, group, name) for group in GROUP.values() if safe(SRC, group, name, "mo.json").is_file()]
    require(len(found)==1, f"项目不存在或重名 {name}")
    return found[0]


def config(name):
    return json.loads(safe(project(name), "mo.json").read_text("utf-8-sig"))


def target(name):
    p = project(name)
    return safe(p, "files", config(name)["entry"])


def source(file):
    p = safe(ROOT, file)
    require(any(p.is_relative_to(x) for x in (SRC, REF, GAME / "MapsMO", GAME / "INI", GAME / "Maps/Custom", DEV / "Preview", DEV / "HDMWork")), "只读开放工程、参考目录、地图和预览")
    require(p.is_file(), f"找不到文件 {file}")
    return p


def textval(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    value = str(value)
    require(not re.search(r"[\r\n\0]", value), "INI 值不能跨行")
    return value


def codec(raw):
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        raw.decode("utf-8")
        return "utf-8" if not raw.isascii() else "gbk"
    except UnicodeDecodeError:
        return "gbk"


class Ini:
    def __init__(self, raw=b""):
        self.enc = codec(raw)
        self.nl = b"\r\n" if b"\r\n" in raw or not raw else b"\n"
        self.bom = b"\xef\xbb\xbf" if self.enc=="utf-8-sig" else b""
        if self.bom:
            self.enc="utf-8"
        self.lines = raw[len(self.bom):].splitlines(keepends=True)
        self.reindex()

    def raw(self):
        return self.bom+b"".join(self.lines)

    def reindex(self):
        self.sections = {}
        self.ends = {}
        section = None
        for i,line in enumerate(self.lines):
            s=line.partition(b";")[0].strip()
            if s.startswith(b"[") and b"]" in s:
                self.ends[section]=i
                section=s[1:s.index(b"]")].decode(self.enc,"replace").strip().casefold()
                self.sections.setdefault(section,{})
            elif section is not None and b"=" in s:
                k,v=s.split(b"=",1)
                self.sections[section][k.decode(self.enc,"replace").strip().casefold()] = (i,v.strip().decode(self.enc,"replace"))
        self.ends[section]=len(self.lines)

    def get(self, section):
        return {k:v for k,(_,v) in self.sections.get(section.casefold(),{}).items()}

    def patch(self, sections):
        # Apply all edits against the same line index, including large compressed sections.
        insert={}
        changes=0
        for name, pairs in sections.items():
            require(re.fullmatch(r"[^\[\];\r\n\0]+",name) and isinstance(pairs,dict), "无效节或键值对")
            sec=name.casefold()
            existing=self.sections.get(sec,{})
            extra=[]
            for key,value in pairs.items():
                key=str(key)
                require(re.fullmatch(r"[^=;\r\n\0]+",key), "无效 INI 键")
                old=existing.get(key.casefold())
                val=textval(value).encode(self.enc) if value is not None else None
                if old:
                    at, _ = old
                    line=self.lines[at]
                    if val is None:
                        self.lines[at]=b""
                    else:
                        left,_,right=line.partition(b"=")
                        before,marker,comment=right.partition(b";")
                        trail=before[len(before.rstrip()):]
                        leading=before[:len(before)-len(before.lstrip(b" \t"))] if before.strip() else b""
                        self.lines[at]=left+b"="+leading+val+trail+marker+comment
                    changes+=1
                elif val is not None:
                    extra.append(key.encode(self.enc)+b"="+val+self.nl)
                    changes+=1
            if extra:
                if sec not in self.sections:
                    extra.insert(0,self.nl+b"["+name.encode(self.enc)+b"]"+self.nl)
                insert.setdefault(self.ends.get(sec,len(self.lines)),[]).extend(extra)
        for idx in sorted(insert,reverse=True):
            if idx and not self.lines[idx-1].endswith((b"\n",b"\r")):
                insert[idx].insert(0,self.nl)
            self.lines[idx:idx]=insert[idx]
        self.reindex()
        return changes

    def replace_section(self, section, pairs):
        updates = {k:None for k in self.get(section)}
        updates.update(pairs)
        self.patch({section:updates})


@functools.lru_cache(maxsize=6)
def library(name):
    require(name in {"rulesmo","artmo","aimo","evamo","soundmo","missionmo"}, "未知参考库")
    return {k:dict(v) for k,v in mo.ini((REF/"INI"/(name+".ini")).read_bytes(),"latin1").items()}


@functools.lru_cache(maxsize=5)
def pack(n):
    require(n in range(95,100),"可用资源包编号为 95 至 99")
    return mo.Mix(n)


@tool
def catalog(query:str="", kind:Literal["all","units","missions","maps","triggers","rulesmo","artmo","soundmo","aimo","buildings","overlays","fields","assets","guides","hdm","metrics"]="all", limit:int=12, offset:int=0):
    """查本地 ID、地图、关卡、触发器。指定 fields、assets、guides、hdm 或 metrics 可联查知识库。"""
    if kind in ("fields","assets","guides","hdm","metrics"):
        from mo_kb import knowledge
        return knowledge(query,kind,min(limit,40),offset)
    results=[]
    tokens=query.casefold().split()
    def add(k,row):
        if all(x in " ".join(str(v) for v in row.values()).casefold() for x in tokens):
            results.append({"source":k,**row})
    for k in ("units","missions","maps","triggers"):
        if kind in ("all",k):
            with (REF/(k+".csv")).open(encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    add(k,row)
    if kind in ("buildings","overlays"):
        rules=library("rulesmo")
        for no,key in rules[{"buildings":"buildingtypes","overlays":"overlaytypes"}[kind]].items():
            add(kind,{"index":no,"id":key,"name":rules.get(key.lower(),{}).get("name","")})
    if kind.endswith("mo"):
        for key,vals in library(kind).items():
            hits=[f"{a}={v}" for a,v in vals.items() if any(t in (a+"="+v).lower() for t in tokens)]
            add(kind,{"section":key,"matches":" | ".join(hits)[:500]})
    require(offset>=0 and 1<=limit<=100,"limit 1..100, offset >=0")
    return {"total":len(results),"items":results[offset:offset+limit]}


@tool
def lookup(section:str, book:Literal["rulesmo","artmo","aimo","evamo","soundmo","missionmo"]="rulesmo", trace:bool=True,explain:bool=False):
    """查本地节，追踪武器、美术、MIX 和知识库模型。explain=true 附字段中文释义和来源。"""
    lib=library(book)
    data=lib.get(section.lower())
    require(data is not None,"没有这个节，先用 catalog 查询")
    out={"section":section,"values":data}
    if explain:
        from mo_kb import explain_fields
        out["fields"]=explain_fields(data)
    if trace and book=="rulesmo":
        refs={}
        for k,v in data.items():
            if re.fullmatch(r"(elite)?(primary|secondary|weapon\d+)|warhead|projectile|deathweapon",k):
                d=lib.get(v.lower(),{})
                refs[v]=d
                for field in ("projectile","warhead"):
                    if d.get(field):
                        refs[d[field]]=lib.get(d[field].lower(),{})
        image=data.get("image",section)
        art=library("artmo").get(image.lower(),{})
        files=[image+ext for ext in (".shp",".vxl",".hva","tur.vxl","barl.vxl")]
        files.extend(v for k,v in art.items() if k in ("cameopcx","altcameopcx"))
        out.update(references=refs, image=image, art=art,
                   assets={f:nums for f in files if (nums:=[n for n in range(99,94,-1) if f in pack(n)])})
        from mo_kb import related
        if match:=related(section):
            out["knowledge"]=match
    return out


@tool
def refresh():
    """从开发副本重建中文索引及只读参考集。"""
    with redirect_stdout(io.StringIO()) as log:
        mo.index()
    library.cache_clear()
    pack.cache_clear()
    return {"index":log.getvalue().splitlines()}


@tool
def reference_mission(scenario:str, mix:int=97):
    """按 missions 索引中的 Scenario 取一份只读分析样本，按来源包分开。"""
    with redirect_stdout(io.StringIO()):
        try:
            mo.mission(scenario,mix)
        except SystemExit as e:
            raise ValueError(str(e))
    return {"file":rel(REF/"Missions"/f"expandmo{mix}"/(scenario.upper().removesuffix(".MAP")+".MAP"))}


@tool
def read_ini(file:str, section:str="", offset:int=0, limit:int=80):
    """按工作区相对路径读 .map 或 .ini。省略 section 列出各节和数量。"""
    p=source(file)
    require(p.suffix.lower() in (".map",".ini"),"仅支持 INI 和 MAP")
    ini=Ini(p.read_bytes())
    rows=ini.get(section) if section else {k:len(v) for k,v in ini.sections.items()}
    require(0<=offset and 1<=limit<=500,"无效分页")
    return {"count":len(rows),"data":dict(list(rows.items())[offset:offset+limit])}


@tool
def edit_ini(name:str, sections:dict[str,dict], file:str=""):
    """批量改项目内 INI/地图。sections 如 {"MTNK":{"Cost":730,"OldKey":null}}，null 删除键。file 相对项目 files。"""
    p=safe(project(name),"files",file) if file else target(name)
    require(p.suffix.lower() in (".map",".ini"),"仅支持 INI 和 MAP")
    ini=Ini(p.read_bytes() if p.exists() else (b"\xef\xbb\xbf" if p.name.lower()=="battle.ini" else b""))
    count=ini.patch(sections)
    return {"file":write(p,ini.raw()),"keys":count}


@tool
def projects():
    """列出工作区项目、主文件和当前部署状态。"""
    return {"projects":[{"name":p.parent.name,"path":rel(p.parent),"deployed":(DEV/"Deploy"/(p.parent.name+".json")).exists()}
                        for p in SRC.glob("*/*/mo.json")]}
