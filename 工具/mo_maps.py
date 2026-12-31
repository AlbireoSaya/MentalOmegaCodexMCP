"""Native YR packed maps. Cell coordinates use the engine's X,Y axes, not screen pixels."""
# Format reference: shiny's RA2 file format guide (tcrs/ra2ff, GPLv2).
# Local encoder: zzattack/ccmaps-net, version 2.4.0. See ACKNOWLEDGMENTS.md.
import base64
import math
import re
import struct
import subprocess
from collections import Counter
from typing import Literal

import lzokay
from mo_base import (Ini, SRC, GROUP, tool, require, slug, write, rel, json_write, safe, source,
                     target, pack, mo, library, project, config)

TILE=struct.Struct("<HHIBBB")
THEATERS={"TEMPERATE":"temperat","SNOW":"snow","URBAN":"urban","NEWURBAN":"urbann","DESERT":"desert","LUNAR":"lunar"}


def lcw(block, size):
    out=bytearray()
    p=0
    while p<len(block):
        c=block[p]
        p+=1
        if c==128:
            break
        if c<128:
            count=(c>>4)+3
            at=len(out)-((c&15)*256+block[p])
            p+=1
        elif c<192:
            n=c&63
            out.extend(block[p:p+n])
            p+=n
            continue
        else:
            count=(c&63)+3
            if c>=254:
                count=struct.unpack_from("<H",block,p)[0]
                p+=2
            if c==254:
                out.extend(bytes([block[p]])*count)
                p+=1
                continue
            at=struct.unpack_from("<H",block,p)[0]
            p+=2
        require(0<=at<len(out) and len(out)+count<=size,"损坏的 LCW 引用")
        for i in range(count):
            out.append(out[at+i])
    require(len(out)==size,"LCW 数据长度异常")
    return out


def lcw_store(block):
    data=bytearray()
    at=0
    while at<len(block):
        end=at+1
        while end<len(block) and block[end]==block[at]:
            end+=1
        if end-at>=4:
            data.extend(struct.pack("<BHB",254,end-at,block[at]))
            at=end
        else:
            end=at+1
            while end<min(at+63,len(block)) and not (end+4<=len(block) and block[end:end+4]==block[end:end+1]*4):
                end+=1
            data.append(128+end-at)
            data.extend(block[at:end])
            at=end
    data.append(128)
    return data


def decode(ini, section):
    pairs=ini.get(section)
    data=base64.b64decode("".join(pairs[k] for k in sorted(pairs,key=int)))
    out=bytearray()
    pos=0
    while pos<len(data):
        n,l=struct.unpack_from("<HH",data,pos)
        pos+=4
        require(n and 0<l<=8192 and pos+n<=len(data) and len(out)<8000000,"压缩块异常")
        chunk=data[pos:pos+n]
        out.extend(lcw(chunk,l) if section.lower().startswith("overlay") else lzokay.decompress(chunk,l))
        pos+=n
    return out


def encode(data,overlay=False):
    stream=bytearray()
    if not overlay:
        # The bundled MiniLZO decoder loses bytes with some otherwise valid LZO streams.
        # Use the editor distribution's own Format5 encoder, through a binary stdio pipe.
        cmd="""$ErrorActionPreference='Stop'
        [void][Reflection.Assembly]::LoadFrom((Join-Path (Get-Location).Path 'CNCMaps.FileFormats.dll'))
        $src=[IO.MemoryStream]::new()
        [Console]::OpenStandardInput().CopyTo($src)
        $b=[CNCMaps.FileFormats.Encodings.Format5]::Encode($src.ToArray(),5)
        [Console]::OpenStandardOutput().Write($b,0,$b.Length)"""
        run=subprocess.run(["powershell.exe","-NoLogo","-NoProfile","-NonInteractive","-Command",cmd],
                           input=data,capture_output=True,cwd=mo.GAME/"Map Renderer",timeout=20,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        require(run.returncode==0 and run.stdout,"原生 Format5 编码失败")
        stream=run.stdout
    else:
        for i in range(0,len(data),8192):
            raw=bytes(data[i:i+8192])
            compressed=lcw_store(raw)
            stream.extend(struct.pack("<HH",len(compressed),len(raw)))
            stream.extend(compressed)
    text=base64.b64encode(stream).decode("ascii")
    return {str(i//70+1):text[i:i+70] for i in range(0,len(text),70)}


def coordinates(width,height):
    for y in range(height):
        for x in range(2*width-1):
            yield 1+(x+1)//2+y, width-x//2+y


def position(x,y):
    return y*1000+x


def mp_header(ini):
    view=list(map(int,ini.get("Map")["localsize"].split(",")))
    w=int(ini.get("Map")["size"].split(",")[2])
    starts=ini.get("Waypoints")
    count=int(ini.get("Basic")["maxplayer"])
    header={"StartX":256-w//2+view[0],"StartY":w//2+view[1],
            "Width":view[2],"Height":view[3],"NumberStartingPoints":count}
    for n in range(8):
        y,x=divmod(int(starts.get(str(n),"0")),1000)
        header["Waypoint"+str(n+1)]=f"{256+(x-y)//2},{(x+y)//2}" if n<count and x else "0,0"
    ini.patch({"Header":header})


def skirmish_order(doc):
    """Preserve original line bytes and case. MO reads the multiplayer header early."""
    order=["header","preview","previewpack","basic","isomappack5","lighting","map","overlaydatapack","overlaypack"]
    parts=re.split(rb"(?m)(?=^\[)",doc.raw())
    prefix=parts.pop(0)
    def priority(part):
        s=part.split(b"]",1)[0][1:].decode("ascii","replace").lower()
        return order.index(s) if s in order else len(order)+int(s=="waypoints")
    prefix=prefix if prefix.strip() else b""
    return Ini(prefix+doc.nl.join(x.rstrip(b"\r\n")+doc.nl for x in sorted(parts,key=priority)))


def multiplayer(ini):
    # YR skirmish map house slots are placeholders, not campaign trigger owners.
    names="Americans Alliance French Germans British Africans Arabs Confederation Russians YuriCountry GDI Nod Neutral Special".split()
    ini.patch({"Houses":{str(i):value for i,value in enumerate(names)},
               "SpecialFlags":{"TiberiumGrows":True,"TiberiumSpreads":True,"MCVDeploy":False,
                               "DestroyableBridges":True,"FixedAlliance":False,"FogOfWar":False}})
    ini.patch({s:{"IQ":0,"Country":s,"Allies":s,"Color":"Grey" if s in names[-2:] else "Gold",
                  "PlayerControl":False,"Credits":0,"TechLevel":1,"NodeCount":0,"Edge":"North"} for s in names})
    mp_header(ini)


def cells(ini):
    raw=decode(ini,"IsoMapPack5")
    require(len(raw)>0 and len(raw)%11 in (0,4),"不支持的地图单元格式")
    return {(x,y):[t,s,z,i] for x,y,t,s,z,i in TILE.iter_unpack(raw[:len(raw)//11*11])},raw[len(raw)//11*11:]


def overlays(ini):
    result=[]
    for name,default in (("OverlayPack",255),("OverlayDataPack",0)):
        data=decode(ini,name) if ini.get(name) else bytearray([default])*262144
        require(len(data)==262144,"覆盖物应为 512×512")
        result.append(data)
    return result


def make_map(name, title, w,h,theater, count,mission):
    require(24<=w<=240 and 24<=h<=240 and w+h<=480 and 2<=count<=8,"宽高 24..240，人数 2..8")
    require(theater in THEATERS,"未知地形")
    ini=Ini()
    points={}
    for i in range(count):
        a=i*math.tau/count
        c=round((w-1)*(1+0.62*math.cos(a)))
        r=round((h-1)*(0.5+0.28*math.sin(a)))
        points[str(i)]=position(1+(c+1)//2+r,w-c//2+r)
    raw=b"".join(TILE.pack(x,y,0,0,0,0) for x,y in coordinates(w,h))
    ini.patch({"Basic":{"Name":title or name,"NewINIFormat":4,"MultiplayerOnly":int(not mission),
                        "GameMode":"Standard","MaxPlayer":count,"MinPlayer":1 if mission else 2,
                        "HomeCell":98,"AltHomeCell":99,"Official":"no","InitTime":10000,
                        "TiberiumGrowthEnabled":"yes","EndOfGame":"no","Percent":0},
               "Map":{"Size":f"0,0,{w},{h}","LocalSize":f"2,4,{w-4},{h-6}","Theater":theater},
               "Lighting":{"Ambient":"1.0","Red":1,"Green":1,"Blue":1,"Ground":0,"Level":0},
               "Waypoints":points,"IsoMapPack5":encode(raw),
               "OverlayPack":encode(b"\xff"*262144,True),"OverlayDataPack":encode(bytes(262144),True)})
    if mission:
        house_list=["UnitedStates","USSR","Neutral","Special"]
        ini.patch({"Houses":{str(i):v+" House" for i,v in enumerate(house_list)},
                   "Countries":{str(i):v for i,v in enumerate(house_list)},
                   "Basic":{"Player":"UnitedStates House","OneTimeOnly":"yes"},
                   "Waypoints":{"98":points["0"],"99":points["1"]}})
        for i,country in enumerate(house_list):
            color=["AlliedLoad","SovietLoad","Grey","Grey"][i]
            ini.patch({country+" House":{"Country":country,"Color":color,"IQ":0,"TechLevel":10,
                                        "Allies":country+" House","NodeCount":0,"PercentBuilt":100,
                                        "PlayerControl":i==0,"Credits":50,"Edge":"West" if i==0 else "East"},
                       country:{"ParentCountry":country,"Name":country,"Color":color,
                                "Side":library("rulesmo").get(country.lower(),{}).get("side","Civilian")}})
    else:
        multiplayer(ini)
        ini=skirmish_order(ini)
    return ini


def battle(name,title,summary,side,act):
    menu=Ini(b"\xef\xbb\xbf")
    menu.nl=b"\r\n"
    label="MO_"+name.upper()
    menu.patch({"Battles":{label:label},label:{"CD":2,"BuildOffAlly":True,"Scenario":name+".map",
               "Description":title,"LongDescription":summary,"Side":0,"SideName":["Allies","Soviets","Epsilon","Foehn"][side],
               "Act":act,"FinalMovie":""}})
    return menu.raw()


@tool
def create_project(name:str,kind:Literal["map","mission","unit","common"]="map",title:str="",width:int=64,height:int=56,
                   theater:str="TEMPERATE",players:int=2,from_map:str=""):
    """新建独立工程。name 用英文短名。map、unit 都带可运行测试地图，mission 带单人菜单，common 保存 INI。from_map 可导入工作区 .map。"""
    slug(name)
    require(len(name)<=30 and "." not in name and not any(safe(SRC,g,name).exists() for g in GROUP.values()),"名称已用、太长或含点")
    home=safe(SRC,GROUP[kind],name)
    entry=name+".map"
    if kind in ("map","unit"):
        entry="Maps/Custom/"+entry
    if kind=="common":
        entry=name+".ini"
        data=b""
    elif from_map:
        p=source(from_map)
        require(p.suffix.lower()==".map","仅导入 .map")
        doc=Ini(p.read_bytes())
        cells(doc)
        require((doc.get("basic").get("multiplayeronly","0").lower() in ("0","no","false"))==(kind=="mission"),"源图模式不匹配")
        if title:
            doc.patch({"Basic":{"Name":title}})
        data=doc.raw()
    else:
        data=make_map(name,title,width,height,theater.upper(),players,kind=="mission").raw()
    files={entry:data}
    if kind=="mission":
        files["INI/Battle.ini"]=battle(name,title or name,"",0,1)
    info={"name":name,"kind":kind,"entry":entry,"base":"MO 3.3.6","source":from_map}
    for file,raw in files.items():
        write(safe(home,"files",file),raw)
    json_write(safe(home,"mo.json"),info)
    if kind in ("map","unit") and not from_map:
        # Loading a skirmish without the early preview block can fail before spawning.
        from mo_ops import embed_preview
        embed_preview(name)
    return {**info,"file":rel(home/"files"/entry)}


@tool
def tilesets(theater:str="TEMPERATE",query:str=""):
    """查地形 tile 编号区间，可搜索 road、water、cliff 等，subtile 由具体 TMP 决定。"""
    require(theater.upper() in THEATERS,"未知地形")
    groups=mo.ini(pack(99).read(THEATERS[theater.upper()]+"mo.ini"),"latin1")
    start=0
    found=[]
    for key,pairs in groups.items():
        if not key.startswith("tileset"):
            continue
        row=dict(pairs)
        n=int(row.get("tilesinset",0))
        if n and query.lower() in (str(row.get("setname"))+" "+str(row.get("filename"))).lower():
            found.append({"set":key,"name":row.get("setname"),"file":row.get("filename"),"first":start,"last":start+n-1})
        start+=n
    return {"theater":theater,"total_tiles":start,"sets":found}


@tool
def map_info(file:str, x:int=-1,y:int=-1,radius:int=2):
    """读取工作区 .map，返回范围、出生点、对象数量、常见地块，指定原生 x,y 可查看附近 tile/subtile/z/ice/overlay/data。"""
    p=source(file)
    require(p.suffix.lower()==".map","需要地图")
    ini=Ini(p.read_bytes())
    grid,_=cells(ini)
    result={"basic":ini.get("Basic"),"map":ini.get("Map"),"cells":len(grid),
            "objects":{k:len(ini.get(k)) for k in ("Units","Structures","Infantry","Aircraft","Terrain","Triggers","TeamTypes")},
            "points":{k:[int(v)%1000,int(v)//1000] for k,v in ini.get("Waypoints").items() if v.isdigit()},
            "tiles":Counter(t[0] for t in grid.values()).most_common(16)}
    if x>=0:
        require(0<=radius<=12,"半径 0..12")
        ids,data=overlays(ini)
        result["near"]=[[a,b,*v,ids[b*512+a],data[b*512+a]] for (a,b),v in grid.items() if max(abs(x-a),abs(y-b))<=radius]
    return result


def line(a,b):
    x,y=a
    dx,dy=b[0]-x,b[1]-y
    n=max(abs(dx),abs(dy),1)
    require(n<=512,"线段越界")
    return [(round(x+dx*i/n),round(y+dy*i/n)) for i in range(n+1)]


@tool
def paint(name:str, strokes:list[dict]):
    """按顺序批量画地块、道路、矿区。每笔 {"points":[[x,y],...],"shape":"point|line|rect|disk","radius":0,"tile":0,"subtile":0,"z":0,"overlay":27,"data":11}。rect 取两角。overlay 可填名称、255 清空。只改指定字段。"""
    path=target(name)
    ini=Ini(path.read_bytes())
    count=apply_strokes(ini,strokes)
    return {"file":write(path,ini.raw()),"cells":count}


def apply_strokes(ini,strokes):
    grid,tail=cells(ini)
    ids,data=overlays(ini)
    known={v.upper():int(k) for k,v in library("rulesmo")["overlaytypes"].items() if k.isdigit()}
    changed=set()
    terrain=overlay=False
    for row in strokes:
        pts=[tuple(pt) for pt in row["points"]]
        require(pts and all(len(p)==2 and all(isinstance(t,int) and 0<=t<512 for t in p) for p in pts),"坐标应为 [x,y]")
        shape=row.get("shape","point")
        r=row.get("radius",0)
        require(0<=r<=100,"半径不在 0..100")
        if shape=="line":
            require(len(pts)>1,"线段需两个以上坐标")
            pts=[p for a,b in zip(pts,pts[1:]) for p in line(a,b)]
        elif shape=="rect":
            (a,b),(c,d)=pts
            pts=[(x,y) for x in range(min(a,c),max(a,c)+1) for y in range(min(b,d),max(b,d)+1)]
        elif shape=="disk":
            require(len(pts)==1 and r>0,"圆形需要单个圆心和半径")
        else:
            require(shape=="point","未知笔刷")
        if r:
            require(len(pts)*(2*r+1)**2<3000000,"请分批绘制")
            pts={(x+i,y+j) for x,y in pts for i in range(-r,r+1) for j in range(-r,r+1) if i*i+j*j<=r*r}
        require(any(k in row for k in ("tile","subtile","z","ice","overlay","data")),"未给绘制内容")
        for point in pts:
            require(point in grid,f"越界 {point}，本批未写入")
            x,y=point
            for n,key in enumerate(("tile","subtile","z","ice")):
                if key in row:
                    v=row[key]
                    require(0<=v<=(65535,255,14,255)[n],f"{key} 超范围")
                    grid[point][n]=v
                    terrain=True
            idx=y*512+x
            if "overlay" in row:
                value=row["overlay"]
                ids[idx]=known[value.upper()] if isinstance(value,str) else value
                data[idx]=row.get("data",0)
                overlay=True
            if "data" in row:
                data[idx]=row["data"]
                overlay=True
            changed.add(point)
    if terrain:
        ini.replace_section("IsoMapPack5",encode(b"".join(TILE.pack(*xy,*v) for xy,v in grid.items())+tail))
    if overlay:
        ini.replace_section("OverlayPack",encode(ids,True))
        ini.replace_section("OverlayDataPack",encode(data,True))
    return len(changed)


@tool
def place(name:str, objects:list[dict]):
    """批放对象。每项 {kind:Units|Infantry|Structures|Aircraft|Terrain|Waypoints|CellTags,id:内部名或路径点号,x:整数,y:整数,owner:所属方,health:256,facing:64,tag:None,order:Guard,slot:0}。指定 key 可覆盖，delete:true 按 key 删除。"""
    p=target(name)
    ini=Ini(p.read_bytes())
    placed=apply_objects(ini,objects)
    return {"file":write(p,ini.raw()),"placed":placed}


def apply_objects(ini,objects):
    grid,_=cells(ini)
    edits={}
    result=[]
    for obj in objects:
        kind=obj["kind"]
        require(kind in ("Units","Infantry","Structures","Aircraft","Terrain","Waypoints","CellTags"),"未知对象种类")
        updates=edits.setdefault(kind,{})
        existing=ini.get(kind)
        if obj.get("delete"):
            key=str(obj["key"])
            require(key in existing or key in updates,"对象不存在")
            updates[key]=None
            continue
        x,y=obj["x"],obj["y"]
        require((x,y) in grid,f"坐标越界 {(x,y)}")
        ident=str(obj["id"])
        if kind in ("Terrain","CellTags"):
            key,val=str(position(x,y)),ident
        elif kind=="Waypoints":
            require(ident.isdigit(),"路径点编号需为数字")
            key,val=ident,position(x,y)
        else:
            nextkey=max([int(i) for i in (*existing,*updates) if i.isdigit()]+[-1])+1
            key=str(obj.get("key",nextkey))
            owner=obj.get("owner","Neutral House" if "Neutral House" in ini.get("houses").values() else "Neutral")
            hp,face,tag,order=obj.get("health",256),obj.get("facing",64),obj.get("tag","None"),obj.get("order","Guard")
            fields=[owner,ident,hp,x,y]
            if kind=="Structures":
                fields.extend([face,tag,1,0,1,0,0,"None","None","None",0,0])
            elif kind=="Infantry":
                fields.extend([obj.get("slot",0),order,face,tag,0,-1,0,1,0])
            elif kind=="Aircraft":
                fields.extend([face,order,tag,0,-1,0,1,0])
            else:
                fields.extend([face,order,tag,0,-1,0,-1,1,0])
            require(all("," not in str(v) for v in fields),"字段不能含逗号")
            val=",".join(map(str,fields))
        updates[key]=val
        result.append([kind,key])
    ini.patch(edits)
    if "Waypoints" in edits and ini.get("Header"):
        mp_header(ini)
    return result
