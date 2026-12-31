"""Read-only adapters for ansiyao/MO-AI-Knowledge-Base v1.0.0 and HDM 1.5.3."""
# User-supplied data and scripts retain their own terms. See ACKNOWLEDGMENTS.md.
import csv
import io
import json
import math
import re
import zipfile
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Literal

from mo_base import DEV, Ini, config, library, require, safe, target, tool, write
from mo_maps import cells, overlays

ARCHIVE=DEV/"Upstream/MO_KB_v1.zip"
HDM=DEV/"HDM153"
TABLES={
    "fields":"INI字段词典.csv", "assets":"素材总索引.csv", "footprints":"HDM建筑占格表.csv",
    "missions":"战役任务地图对照.csv","maps":"玩家地图对照.csv","modes":"地图模式对照.csv",
    "ids":"MOidcode.csv","models":"对象模型对照.csv","files":"模型文件清单.csv",
    "metrics":"map_metrics.csv","balance":"asymmetry_metrics.json","resources":"resource_fields.json",
    "shape":"shape_metrics.json","mix":"MIX条目索引.csv","archives":"MIX压缩包索引.csv",
    "ares":"Ares3.0官方文档-字段索引.csv","ares_cn":"Ares中文手册-字段索引.csv",
    "icons":"图标文件清单.csv","gamefiles":"游戏实体文件索引.csv"
}
DOCUMENTS=("guides","hdm","scripts","tools")
KEYS=("字段","注册码","素材ID","中文名","任务代码","显示名","实际地图文件","file","name","名称或哈希","文件名")


@lru_cache(maxsize=1)
def bundle():
    require(ARCHIVE.is_file(),"缺少 Dev/Upstream/MO_KB_v1.zip，见代理工具速查")
    return zipfile.ZipFile(safe(DEV,ARCHIVE))


@lru_cache(maxsize=1)
def members():
    return {n.split("/",1)[1]:n for n in bundle().namelist() if "/" in n and not n.endswith("/")}


def read_member(name):
    return bundle().read(members()[name]).decode("utf-8-sig").replace("\r\r\n","\n").replace("\r\n","\n")


@lru_cache(maxsize=None)
def table(kind):
    filename=TABLES[kind]
    name=next(x for x in members() if x.endswith("/"+filename))
    text=read_member(name)
    if filename.endswith(".csv"):
        rows=list(csv.DictReader(io.StringIO(text,newline="")))
    else:
        rows=json.loads(text)
        if isinstance(rows,dict):
            rows=[{"file":k,**v} for k,v in rows.items()]
    for row in rows:
        path=row.pop("path",None)
        if path:
            row.setdefault("filename",Path(path).name)
    return rows


@lru_cache(maxsize=None)
def keyed(kind):
    return {r["注册码"].upper():r for r in table(kind) if r.get("注册码")}


def related(code):
    if not ARCHIVE.exists():
        return {}
    out={}
    for k in ("assets","footprints","models","ids"):
        row=keyed(k).get(code.upper())
        if row:
            out[k]={a:b for a,b in row.items() if b}
    return out


@lru_cache(maxsize=1)
def field_index():
    return {row["字段"].casefold():row for row in table("fields")}


def explain_fields(values):
    result={}
    for key in values:
        row=field_index().get(key.casefold())
        if row:
            result[key]={k:row[k] for k in ("字段","中文释义","状态","来源","官方文档出处","中文手册出处") if row[k]}
    return result


def documents(kind):
    if kind in ("guides","tools"):
        for path in members():
            if kind=="guides" and path.endswith((".md",".rst")) and (
                    path.startswith(("03_学习插件与知识库/plugin/learnings/","04_公共素材库/","02_知识库入口"))):
                yield path,read_member(path)
            if kind=="tools" and (path.endswith("/工具索引.md") or re.fullmatch(r"05_[^/]+/tools/[^/]+\.py",path)):
                yield path,read_member(path)
    else:
        base=HDM/("mcp" if kind=="hdm" else "Scripts")
        for p in sorted(base.rglob("*")):
            if p.suffix.lower() not in (".md",".lua",".fscript") or p.name.startswith("."):
                continue
            raw=p.read_bytes()
            try:
                text=raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text=raw.decode("gbk","replace")
            yield p.relative_to(HDM).as_posix(),text


@lru_cache(maxsize=None)
def records(kind):
    rows=[]
    if kind in TABLES:
        for i,row in enumerate(table(kind),1):
            keys={str(row[k]).casefold() for k in KEYS if row.get(k)}
            text=" ".join(str(v) for v in row.values() if v).casefold()
            rows.append((keys,text,i,row))
    else:
        for path,text in documents(kind):
            lines=text.splitlines()
            block=[]
            start=1
            size=0
            for i,line in enumerate(lines,1):
                if size>850 or (size>240 and line.startswith("#")):
                    rows.append(({Path(path).stem.casefold()},(path+"\n"+"\n".join(block)).casefold(),start,
                                 {"file":path,"text":"\n".join(block)}))
                    block=[]
                    start=i
                    size=0
                block.append(line[:2400])
                size+=len(line)+1
            if block:
                rows.append(({Path(path).stem.casefold()},(path+"\n"+"\n".join(block)).casefold(),start,
                             {"file":path,"text":"\n".join(block)}))
    return rows


@tool
def knowledge(query:str="",kind:Literal["all","fields","assets","footprints","missions","maps","modes",
              "ids","models","files","metrics","balance","resources","shape","mix","archives","ares",
              "ares_cn","icons","gamefiles","guides","hdm","scripts","tools"]="all",
              limit:int=6,offset:int=0,filters:dict|None=None):
    """多关键词搜索知识库表格、地图统计、教程、HDM API、脚本示例和上游工具。filters 精确匹配列值，如 {"max_player":2,"theater":"URBAN"}。空查询列出各库数量。资料为社区快照，以实际开发副本为准。"""
    require(1<=limit<=40 and offset>=0,"limit 1..40，offset >=0")
    terms=query.casefold().split()
    kinds=(*TABLES,*DOCUMENTS) if kind=="all" else [kind]
    if not terms and not filters and kind=="all":
        return {"tables":{k:len(table(k)) for k in TABLES},"documents":list(DOCUMENTS),
                "version":"ansiyao v1.0.0 / HDM HE_1.5.3"}
    hits=[]
    for k in kinds:
        if filters and k not in TABLES:
            continue
        for keys,text,number,row in records(k):
            if filters and not all(str(row.get(f,"")).casefold()==str(v).casefold() for f,v in filters.items()):
                continue
            if not all(t in text for t in terms):
                continue
            rank=0 if query.casefold() in keys else 1 if any(t in keys for t in terms) else 2
            hits.append((rank,k,number,row))
    hits.sort(key=lambda x:x[0])
    items=[]
    for _,k,n,row in hits[offset:offset+limit]:
        if k in TABLES:
            items.append({"kind":k,"source":TABLES[k],"record":n,
                          "data":{a:b for a,b in row.items() if b not in ("",None)}})
        else:
            items.append({"kind":k,"line":n,**row})
    return {"total":len(hits),"items":items}


@tool
def knowledge_asset(code:str,preview:bool=True):
    """按 MO 注册码查素材、模型和所属归档、建筑占格。图鉴缩略图可交给 see，仅供本地参考。"""
    data=related(code)
    require(data,"未找到该注册码，可先用 knowledge 搜中文名")
    data["files"]=[r for r in table("files") if r["注册码"].upper()==code.upper()]
    picture=data.get("assets",{}).get("图片")
    if preview and picture:
        entry=members().get("04_公共素材库/心灵终结3.3.6/"+picture.replace("\\","/"))
        if entry and entry.endswith(".png"):
            raw=bundle().read(entry)
            if raw.startswith(b"\x89PNG\r\n\x1a\n"):
                data["thumbnail"]=write(safe(DEV,"Preview","Knowledge",f"{bundle().getinfo(entry).header_offset}.png"),raw)
    return data


def offsets(code):
    row=keyed("footprints").get(code.upper())
    if row and row["状态"]=="ok":
        return [tuple(map(int,x.split(","))) for x in row["占格偏移"].split(";") if x]
    return []


def occupancy(doc,grid,proposed):
    # check_blue_coverage.py projects a flat diamond into the editor's LocalSize frame.
    _,_,w,h=map(int,doc.get("Map")["size"].split(","))
    left,top,width,height=map(int,doc.get("Map")["localsize"].split(","))
    def blue(x,y):
        return 2*left+2<=y+w-x<=2*(left+width) and w+2*top-4<=x+y<=w+2*(top+height)+2
    buildings={}
    for key,row in doc.get("Structures").items():
        fields=row.split(",")
        buildings[key]=(fields[1],int(fields[3]),int(fields[4]))
    for i,item in enumerate(proposed):
        key=str(item.get("key",f"+{i}"))
        if item.get("delete"):
            buildings.pop(key,None)
        else:
            buildings[key]=(item["id"],item["x"],item["y"])
    used=defaultdict(list)
    offmap=[]
    border=[]
    unknown=set()
    for key,(code,x,y) in buildings.items():
        shape=offsets(code)
        if not shape:
            unknown.add(code)
        label=f"{key}:{code}"
        for dx,dy in shape or [(0,0)]:
            point=(x+dx,y+dy)
            used[point].append(label)
            if point not in grid:
                offmap.append([label,*point])
            elif not blue(*point):
                border.append([label,*point])
    overlap=[[*p,labels] for p,labels in used.items() if len(labels)>1]
    return {"buildings":len(buildings),"occupied_cells":len(used),"unknown_anchor_only":sorted(unknown),
            "conflicts":len(overlap),"overlap":overlap[:40],"outside_count":len(offmap),"outside":offmap[:40],
            "blue_edge_count":len(border),"blue_edge":border[:25]}


@tool
def layout(name:str,buildings:list[dict]|None=None,compare:bool=True):
    """用 HDM 真实占格分析工程建筑重叠、边界和出生点到矿区的直线距离。可预排 buildings=[{id,x,y}]，不写图。与同人数标准地图资源量比较。"""
    doc=Ini(target(name).read_bytes())
    grid,_=cells(doc)
    return inspect_layout(name,doc,grid,overlays(doc)[0],buildings,compare)


def inspect_layout(name,doc,grid,ids,buildings=None,compare=False):
    result=occupancy(doc,grid,buildings or [])
    known={v.upper():int(k) for k,v in library("rulesmo")["overlaytypes"].items() if k.isdigit()}
    kinds={v:"gems" if k.startswith("GEM") else "ore" for k,v in known.items() if re.fullmatch(r"(TIB|GEM)\d+",k)}
    resources={"ore":[],"gems":[]}
    for x,y in grid:
        kind=kinds.get(ids[y*512+x])
        if kind:
            resources[kind].append((x,y))
    result["resource_cells"]={k:len(v) for k,v in resources.items()}
    if config(name)["kind"]!="mission":
        starts={k:(int(v)%1000,int(v)//1000) for k,v in doc.get("Waypoints").items() if k in "01234567" and len(k)==1}
        result["nearest_cells"]={k:{t:round(min(math.dist(p,q) for q in coords),2) if coords else None
                               for t,coords in resources.items()} for k,p in starts.items()}
        if compare:
            import statistics
            samples=[r for r in table("metrics") if r["category"]=="MapsMO/Standard" and r["max_player"]==str(len(starts))]
            if samples:
                result["standard"]={"sample_count":len(samples),"players":len(starts),
                    "median_cells":{k:statistics.median(int(r[c]) for r in samples)
                                    for k,c in [("ore","ore_cells"),("gems","gem_cells")]}}
    return result
