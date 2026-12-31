"""Run the upstream planner on a private desktop. Map its result to mo336 project edits."""
# Planner: ansiyao/MO-AI-Knowledge-Base v1.0.0. No upstream scripts are
# bundled or relicensed here. See ACKNOWLEDGMENTS.md before redistributing.
import hashlib
import io
import sys
import tempfile
from collections import Counter
from contextlib import redirect_stdout
from pathlib import Path

from mo_base import DEV, Ini, rel, require, safe, target, tool, write
from mo_desktop import desktop_name, is_private, private_call
from mo_hdm import publish
from mo_kb import bundle, members, occupancy, read_member
from mo_maps import apply_objects, apply_strokes, cells

# Load unmodified modules from the user's local v1.0.0 bundle only, never from submitted plans.
MODULES={
    "map_grid.py":"0c206f728e52797f31bdf89a19bc46a78a7b629b6b315031add8238e37dca2ee",
    "map_blueprint.py":"3a78ec79e79dadd1c3c89b225bbc0e573d6810eb1a6d6e42624e9656d6f4f61f",
    "check_blue_coverage.py":"a61eff3a478a0797da11defa18a7eaa63950704242b2557437946165c882ffa4",
}
LIB="04_公共素材库/心灵终结3.3.6/"
TILES={"TEMPERATE":{"darkgrass":131,"sand":493,"stone":418,"road":534,"water":314},
       "DESERT":{"darkgrass":131,"sand":461,"stone":386,"road":502,"water":286,"dirt":1322}}
KINDS={"building":"Structures","waypoint":"Waypoints","infantry":"Infantry",
       "vehicle":"Units","aircraft":"Aircraft","terrain":"Terrain"}


def planner(root):
    for name,digest in MODULES.items():
        raw=bundle().read(members()["05_工具与脚本/tools/"+name])
        require(hashlib.sha256(raw).hexdigest()==digest,"蓝图模块与 v1.0.0 不匹配 "+name)
        write(safe(root,name),raw)
    for table in ("索引/素材总索引.csv","格子与坐标/HDM建筑占格表.csv"):
        write(safe(root,table),bundle().read(members()[LIB+table]))
    sys.path.insert(0,str(root))
    import map_blueprint
    import check_blue_coverage
    map_blueprint.LIB=root
    return map_blueprint,check_blue_coverage


def translate(parsed,origin,theater):
    strokes,objects,smudges=[],[],[]
    skipped=Counter()
    for (r,c),cell in parsed.items():
        x,y=origin[0]+c,origin[1]+r
        op={"points":[[x,y]]}
        if cell.get("tile"):
            op.update(tile=cell["tile"]["tile"],subtile=cell["tile"]["sub"])
        elif cell["ground"]!="grass":
            tile=TILES.get(theater,{}).get(cell["ground"])
            require(tile is not None,f'{theater} 没有已确认的 {cell["ground"]} 地块，请改用明确坡块编号')
            op.update(tile=tile,subtile=0)
        if cell["height"]:
            op["z"]=cell["height"]
        slot=0
        for layer in cell["layers"]:
            k=layer["kind"]
            code=layer.get("value")
            if k in ("gem","ore","overlay"):
                code=code or {"gem":"GEM04","ore":"TIB11"}[k]
                op.update(overlay=code,data=11 if code.startswith(("GEM","TIB")) else 0)
            elif k=="smudge":
                smudges.append(f"{code},{x},{y},0")
            elif k in KINDS:
                obj=dict(x=x,y=y,kind=KINDS[k],id=code)
                if "house" in layer:
                    obj["owner"]=layer["house"]
                if k=="infantry":
                    obj["slot"]=slot
                    slot+=1
                objects.append(obj)
            else:
                skipped[k]+=1
        if len(op)>1:
            strokes.append(op)
    return strokes,objects,smudges,dict(skipped)


def compile_plan(name,rows,plan,sample,origin,apply):
    require(is_private(),"蓝图只在私桌处理")
    desktop=desktop_name()
    work=safe(DEV,"HDMWork",desktop)
    docpath=target(name)
    original=docpath.read_bytes()
    doc=Ini(original)
    _,_,bw,bh=map(int,doc.get("Map")["size"].split(","))
    theater=doc.get("Map")["theater"].upper()
    require(sum(map(bool,(rows,plan,sample)))==1,"请给 rows、plan 或 sample，三选一")
    if sample:
        plan=read_member(next(n for n in members() if n.endswith("/示例-16x16双人遭遇战.md")))
    if rows:
        plan=(f"[meta]\nplan_width={len(rows[0].split('|'))}\nplan_height={len(rows)}\n"
              f"build_width={bw}\nbuild_height={bh}\ntheater={theater}\n[grid]\n"+
              "\n".join(f"R{r:02}: {s}" for r,s in enumerate(rows)))
    require(len(plan)<=2000000,"文字稿过大")
    path=work/"plan.md"
    write(path,plan)
    image=safe(DEV,"Preview","Blueprint",desktop+".png")
    image.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DEV/"Runtime") as tmp,redirect_stdout(io.StringIO()):
        upstream,coverage=planner(Path(tmp))
        meta,w,h,_=upstream.parse_plan(path)
        require(1<=w<=240 and 1<=h<=240,"规划尺寸应在 1..240")
        require(meta.get("theater",theater).upper()==theater,"蓝图与目标地图地形集不同")
        errors,warnings,parsed,indexes,*_=upstream.check_plan(path)
        if errors:
            return {"ok":False,"errors":errors[:25],"plan":rel(path)}
        if origin is None:
            x,y=upstream.map_grid.core_origin(bw,bh)
            origin=[x+(bw-w)//2,y+(bh-h)//2]
        require(len(origin)==2,"origin 需要 [x,y]")
        for entry in (layer for cell in parsed.values() for layer in cell["layers"]):
            code=entry.get("value")
            for index in indexes.values():
                pic=index.get(code,{}).get("图片")
                if pic and LIB+pic in members():
                    dest=safe(Path(tmp),pic)
                    if not dest.exists():
                        write(dest,bundle().read(members()[LIB+pic]))
        upstream.preview(path,image)
        local=tuple(map(int,doc.get("Map")["localsize"].split(",")))
        left,top,right,bottom=coverage.blue_rect(bw,bh,local)
        edge=0
        for r,c in parsed:
            sx,sy=coverage.cell_screen(origin[0]+c,origin[1]+r,bw,bh)
            edge+=int(not (left+30<=sx<=right-30 and top+15<=sy<=bottom-15))
    strokes,objects,smudges,skipped=translate(parsed,origin,theater)
    if strokes:
        apply_strokes(doc,strokes)
    if objects:
        apply_objects(doc,objects)
    if smudges:
        start=1+max((int(k) for k in doc.get("Smudge") if k.isdigit()),default=-1)
        doc.patch({"Smudge":{str(i):v for i,v in enumerate(smudges,start)}})
    grid,_=cells(doc)
    layout=occupancy(doc,grid,[])
    if layout["conflicts"] or layout["outside_count"]:
        warnings.append("蓝图与已有建筑或边界重叠，见 layout")
    if skipped:
        warnings.append("规划占位和未定型桥梁只显示在蓝图中")
    result={"ok":True,"size":[w,h],"origin":origin,"blue_edge_cells":edge,"thumbnail":rel(image),
            "objects":len(objects)+len(smudges),"painted":len(strokes),"skipped":skipped,
            "warnings":warnings[:15],"plan":rel(path),"layout":layout,
            "candidate":write(work/"candidate.map",doc.raw())}
    if apply:
        result.update(publish(docpath,original,doc.raw(),desktop))
    return result


@tool
def blueprint(name:str,rows:list[str]|None=None,plan:str="",sample:bool=False,
              origin:list[int]|None=None,apply:bool=False):
    """用知识库原版规划器生成图纸预览和地图候选。rows 如 ["路|路|矿","建:CAOILD|·|水晶","·|·|·"]，或 plan 传完整 [meta]/[grid] 文字稿，sample 读内置 16×16 示例。origin=[x,y] 默认居中，空地保留原图。apply=true 才备份回写，随后用 hdm 刷新地形和预览。"""
    return private_call("blueprint",name=name,rows=rows,plan=plan,sample=sample,origin=origin,apply=apply)
