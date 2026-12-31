"""Asset inspection and original game-format asset builders."""
# Layout references: tcrs/ra2ff (GPLv2), OpenRA VxlReader and HvaReader
# (GPL-3.0-or-later). See ACKNOWLEDGMENTS.md for sources and scope.
import io
import math
import struct
from pathlib import Path
from typing import Literal
from PIL import Image, ImageDraw
from mo_base import tool,project,source,safe,write,require,pack,slug,DEV,mo

IDENTITY=[1,0,0,0,0,1,0,0,0,0,1,0]
TAIL=struct.Struct("<3If12f6f4B")
FRAME=struct.Struct("<4HB3xIII")


def output(name,stem,ext):
    return safe(project(name),"files",slug(stem)+"."+ext)


def palette(file):
    raw=source(file).read_bytes() if file else pack(96).read("unittem.pal")
    require(len(raw)==768,"需要 256 色 PAL")
    return bytes(min(255,c*4) for c in raw)


def png(name,stem,image):
    b=io.BytesIO()
    image.thumbnail((1000,800),Image.Resampling.NEAREST)
    image.save(b,"PNG")
    return write(safe(DEV,"Preview",name,stem+".png"),b.getvalue())


def getname(b):
    return b.partition(b"\x00")[0].decode("ascii","replace")


def vxl_sections(raw):
    magic,pals,n,ntail,body=struct.unpack_from("<16sIIII",raw)
    require(magic.startswith(b"Voxel Animation") and n==ntail and 0<n<=512,"无效 VXL")
    first=32+770*pals
    pos=first+n*28+body
    return [{"name":getname(raw[first+28*i:first+28*i+16]),"dimensions":list(tail[-4:-1]),
             "normal_type":tail[-1],"scale":tail[3],"bounds":list(tail[-10:-4])}
            for i in range(n) if (tail:=TAIL.unpack_from(raw,pos+i*92))]


@tool
def asset_info(file:str,mix:int=0,frame:int=0):
    """读 VXL、HVA、SHP、PAL、CSF、PCX、PNG 元数据。传项目相对路径，或 mix=96 且 file 为已知素材名。"""
    ext=Path(file).suffix.lower()
    require(ext in (".vxl",".hva",".shp",".pal",".csf",".pcx",".png"),"不支持的格式")
    if mix:
        require(slug(file) in pack(mix),"该包里没有此素材")
        data=pack(mix).read(file)
    else:
        data=source(file).read_bytes()
    result={"file":file,"bytes":len(data)}
    if ext==".vxl":
        result["sections"]=vxl_sections(data)
    elif ext==".hva":
        frames,n=struct.unpack_from("<II",data,16)
        require(0<=frame<frames and 0<n<=512 and len(data)>=24+n*16+48*n*frames,"HVA 数据有误")
        result.update(frames=frames,transforms={getname(data[24+16*i:40+16*i]):list(struct.unpack_from("<12f",data,24+n*16+48*(n*frame+i))) for i in range(n)})
    elif ext==".shp":
        _,w,h,n=struct.unpack_from("<4H",data)
        require(0<=frame<n,"帧号越界")
        x,y,fw,fh,mode,_,_,off=FRAME.unpack_from(data,8+frame*24)
        result.update(width=w,height=h,frames=n,rect=[x,y,fw,fh],compression=mode,offset=off)
    elif ext in (".png",".pcx"):
        with Image.open(io.BytesIO(data)) as im:
            result.update(width=im.width,height=im.height,mode=im.mode)
    elif ext==".csf":
        result["labels"]=struct.unpack_from("<I",data,8)[0]
    elif ext==".pal":
        result["colors"]=len(data)//3
    return result


@tool
def voxel(name:str,stem:str,dimensions:list[int],boxes:list[dict],limb:str="Body",scale:float=0.83333,pal:str=""):
    """生成原创单部件 VXL、静态 HVA 和轴测预览。dimensions=[宽,深,高]，按顺序填充或挖空 boxes=[{min:[0,0,0],max:[5,6,2],color:100,normal:1}]，上界包含，color=-1 挖空。"""
    w,d,h=dimensions
    require(all(1<=a<=255 for a in dimensions) and w*d*h<=2000000,"尺寸需为 1..255，体素网格不超过两百万")
    require(len(slug(limb))<=15 and scale>0,"部件名最长 15 字节，比例须为正")
    cells={}
    for b in boxes:
        lo,hi,c,n=b["min"],b["max"],b["color"],b.get("normal",1)
        require(len(lo)==len(hi)==3 and all(0<=a<=u<s for a,u,s in zip(lo,hi,dimensions)) and -1<=c<=255 and 0<=n<=243,"体素越界")
        for z in range(lo[2],hi[2]+1):
            for y in range(lo[1],hi[1]+1):
                for x in range(lo[0],hi[0]+1):
                    if c<0:
                        cells.pop((x,y,z),None)
                    else:
                        cells[x,y,z]=(c,n)
    require(cells,"体素为空")
    spans=bytearray()
    start,end=[],[]
    for y in range(d):
        for x in range(w):
            if not any((x,y,z) in cells for z in range(h)):
                start.append(-1)
                end.append(-1)
                continue
            start.append(len(spans))
            z=0
            while z<h:
                prev=z
                while z<h and (x,y,z) not in cells:
                    z+=1
                first=z
                while z<h and (x,y,z) in cells:
                    z+=1
                spans.extend((first-prev,z-first))
                for zz in range(first,z):
                    spans.extend(cells[x,y,zz])
                spans.append(z-first)
            end.append(len(spans)-1)
    colors=palette(pal)
    body=struct.pack(f"<{2*w*d}i",*start,*end)+spans
    header=struct.pack("<16sIIII2B",b"Voxel Animation",1,1,1,len(body),16,31)+colors
    foot=TAIL.pack(0,w*d*4,w*d*8,scale,*IDENTITY,-w/2,-d/2,0,w/2,d/2,h,w,d,h,4)
    data=header+struct.pack("<16sIII",limb.encode(),0,1,0)+body+foot
    vxl_sections(data)
    transform=hva_data([limb],[[IDENTITY]])
    im=Image.new("RGB",(6*(w+d)+24,3*(w+d)+6*h+24),(27,33,40))
    draw=ImageDraw.Draw(im)
    for x,y,z in sorted(cells,key=lambda pt:sum(pt)):
        u=12+6*(x-y+d)
        v=12+3*(x+y)+6*(h-z)
        i=3*cells[x,y,z][0]
        color=colors[i:i+3]
        for neighbor,polygon,factor in [
            ((x+1,y,z),[(0,0),(6,-3),(6,3),(0,6)],0.65),
            ((x,y+1,z),[(0,0),(-6,-3),(-6,3),(0,6)],0.85),
            ((x,y,z+1),[(0,0),(-6,-3),(0,-6),(6,-3)],1.12)]:
            if neighbor not in cells:
                draw.polygon([(u+a,v+b) for a,b in polygon],fill=tuple(min(int(t*factor),255) for t in color))
    return {"vxl":write(output(name,stem,"vxl"),data),"hva":write(output(name,stem,"hva"),transform),
            "count":len(cells),"thumbnail":png(name,stem,im)}


def hva_data(limbs,frames):
    require(0<len(limbs)<=512 and len(set(limbs))==len(limbs) and frames,"需提供不同部件名与帧")
    require(all(len(slug(s))<=15 for s in limbs),"部件名过长")
    raw=bytearray(struct.pack("<16xII",len(frames),len(limbs)))
    for limb in limbs:
        raw.extend(struct.pack("<16s",limb.encode()))
    for row in frames:
        require(len(row)==len(limbs),"帧部件数不一致")
        for matrix in row:
            require(len(matrix)==12 and all(math.isfinite(x) for x in matrix),"矩阵必须包含 12 个有限数值")
            raw.extend(struct.pack("<12f",*matrix))
    return raw


@tool
def animation(name:str,stem:str,limbs:list[str],frames:list[list[list[float]]]):
    """生成或更新 HVA。frames[帧][部件] 为按行排列的 3×4 变换矩阵。"""
    raw=hva_data(limbs,frames)
    return {"file":write(output(name,stem,"hva"),raw),"frames":len(frames)}


def indexed(image,colors):
    if image.mode=="P":
        return image.copy()
    target=Image.new("P",(1,1))
    target.putpalette(colors)
    rgba=image.convert("RGBA")
    idx=rgba.convert("RGB").quantize(palette=target,dither=Image.Dither.NONE)
    data=bytes(0 if a<128 else (c or 1) for c,a in zip(idx.tobytes(),rgba.getchannel("A").tobytes()))
    return Image.frombytes("P",image.size,data)


def shp_frame(image):
    rows=bytearray()
    pixels=image.tobytes()
    for y in range(image.height):
        row=pixels[y*image.width:(y+1)*image.width]
        line=bytearray()
        x=0
        while x<len(row):
            if row[x]:
                line.append(row[x])
                x+=1
            else:
                count=1
                while count<255 and x+count<len(row) and not row[x+count]:
                    count+=1
                line.extend((0,count))
                x+=count
        rows.extend(struct.pack("<H",len(line)+2)+line)
    return rows


@tool
def sprite(name:str,stem:str,images:list[str],format:Literal["shp","pcx"]="shp",pal:str=""):
    """从工程内 PNG/PCX 帧序列写 TS 格式 SHP 或单帧 PCX。索引图保留色号，RGBA 透明转色号 0，可给 PAL 路径。"""
    require(1<=len(images)<=8192 and (format!="pcx" or len(images)==1),"帧数不符")
    colors=palette(pal)
    frames=[]
    for file in images:
        p=source(file)
        require(p.suffix.lower() in (".png",".pcx"),"需要 PNG 或 PCX")
        with Image.open(p) as image:
            require(image.width<=8192 and image.height<=8192,"帧尺寸过大")
            frames.append(indexed(image,colors))
    w,h=frames[0].size
    require(all(im.size==(w,h) for im in frames),"画布尺寸不一致")
    for frame in frames:
        frame.putpalette(colors)
    if format=="shp":
        header=bytearray(struct.pack("<4H",0,w,h,len(images)))
        body=bytearray()
        for frame in frames:
            header.extend(FRAME.pack(0,0,w,h,3,0,0,8+24*len(frames)+len(body)))
            body.extend(shp_frame(frame))
        data=bytes(header+body)
    else:
        buf=io.BytesIO()
        frames[0].save(buf,"PCX")
        data=buf.getvalue()
    return {"file":write(output(name,stem,format),data),"frames":len(images),"thumbnail":png(name,stem,frames[0])}


@tool
def strings(name:str,labels:dict[str,str],number:int=80):
    """从完整的自定义键值表编译独立 Ares stringtableNN.csf。可用中文。重写项目同号文件。"""
    require(0<=number<=99 and labels and len(set(k.casefold() for k in labels))==len(labels),"表号或标签有误")
    file=f"stringtable{number:02}.csf"
    require(not any(file in pack(n) for n in range(95,100)),"该编号已被 MO 占用")
    raw=bytearray(struct.pack("<4sIIIIi",b" FSC",3,len(labels),len(labels),0,-1))
    for label,value in labels.items():
        key=label.lower().encode("ascii")
        require(0<len(key)<=31,"标签限 1..31 个 ASCII 字符")
        raw.extend(struct.pack("<4sII",b" LBL",1,len(key))+key)
        data=value.encode("utf-16-le")
        raw.extend(struct.pack("<4sI",b" RTS",len(data)//2)+bytes(b^255 for b in data))
    return {"file":write(safe(project(name),"files",file),bytes(raw)),"labels":len(labels)}


@tool
def make_mix(name:str,stem:str,files:list[str]):
    """将本项目自制资源打成普通 YR MIX。files 为项目 materials 下的相对路径，包内按文件名索引。不会覆盖游戏包。"""
    require(files and len(files)<65536,"需要 1..65535 个文件")
    items={}
    for file in files:
        path=safe(project(name),"materials",file)
        require(path.suffix.lower() in {".ini",".vxl",".hva",".shp",".pal",".pcx",".csf",".map",".wav",".aud",".tem",".urb",".des",".sno",".lun",".ubn"},"不支持此格式")
        key=mo.mix_id(path.name)
        require(key not in items,"包内文件名或 ID 冲突")
        items[key]=path
    index=bytearray()
    body=bytearray()
    for key in sorted(items,key=lambda v:v if v<2**31 else v-2**32):
        entry=items[key].read_bytes()
        index.extend(struct.pack("<III",key,len(body),len(entry)))
        body.extend(entry)
    data=struct.pack("<IHI",0,len(items),len(body))+index+body
    return {"file":write(output(name,stem,"mix"),data),"files":len(items)}
