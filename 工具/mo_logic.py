"""MO map-local units, campaign entries, AI teams and triggers."""
from typing import Literal
import re
from mo_base import tool, require, Ini, library, write, target, config, project, safe, slug
from mo_maps import battle


@tool
def unit(name:str, code:str, values:dict, group:Literal["VehicleTypes","InfantryTypes","AircraftTypes","BuildingTypes"]="VehicleTypes",
         template:str="", extra:dict[str,dict]|None=None):
    """新 ID 自动登记，已有 ID 只写差异。template 可继承同类基础规则。values 传 Image、UIName、Primary 等，extra 可同时创建武器、弹头等规则节。"""
    p=target(name)
    doc=Ini(p.read_bytes())
    rules=library("rulesmo")
    require(re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,22}",code),"无效单位 ID")
    values=values.copy()
    registration={**rules[group.lower()],**doc.get(group)}
    key=next((k for k,v in registration.items() if v.lower()==code.lower()),None)
    created=key is None
    updates=dict(extra or {})
    if created:
        require(code.lower() not in rules and not doc.get(code),"ID 已被其他节使用")
        key=str(max([int(k) for k in registration if k.isdigit()]+[-1])+1)
        updates[group]={key:code}
        if template:
            require(template.lower() in [k.lower() for k in registration.values()],"模板未在同类中注册")
            original={**rules.get(template.lower(),{}),**doc.get(template)}
            values={**original,"Image":original.get("image",template),**values}
        require(any(k.lower()=="image" for k in values),"新单位应显式提供 Image 或 template")
    else:
        require(not template,"已有单位直接传需要覆盖的字段")
    # Keep case-sensitive Ares property spellings supplied by the caller, without duplicates.
    unique={k.lower():(k,v) for k,v in values.items()}
    updates[code]=dict(unique.values())
    doc.patch(updates)
    return {"file":write(p,doc.raw()),"id":code,"registered":created,"group":group,"index":key}


@tool
def mission_menu(name:str,title:str,summary:str,side:int=0,act:int=1):
    """生成本任务独立的 UTF-8 Battle.ini，side 为 0盟军、1苏联、2厄普西隆、3焚风，@ 换行。"""
    require(config(name)["kind"]=="mission" and 0<=side<=3,"需单人任务，side 0..3")
    p=safe(project(name),"files","INI","Battle.ini")
    return {"file":write(p,battle(name,title,summary.replace("\n","@"),side,act))}


def fresh(doc,n):
    used=set(doc.sections)
    for sec in ("Triggers","Tags","Events","Actions","TaskForces","TeamTypes","ScriptTypes"):
        vals=doc.get(sec)
        used.update(vals)
        used.update(v.lower() for v in vals.values())
    result=[]
    i=1000000
    while len(result)<n:
        value=f"{i:08d}"
        if value not in used:
            result.append(value)
        i+=1
    return result


def add_to(doc,key):
    return str(max([int(k) for k in doc.get(key) if k.isdigit()]+[-1])+1)


def waypoint(n):
    require(0<=n<=701,"路径点编号 0..701")
    return (chr(64+n//26) if n>=26 else "")+chr(65+n%26)


def sequence(rows):
    require(rows,"需提供至少一行")
    return str(len(rows))+","+ ",".join(",".join(str(item) for item in row) for row in rows)


def link(doc,label,owner,events,actions,levels,disabled):
    require("," not in label+owner and len(levels)==3 and set(levels)<={"0","1"},"名称和所属方不能含逗号，难度为三位 0/1")
    require(all(len(a)==8 for a in actions) and all(len(e)>=3 for e in events),"动作每行 8 个字段，事件至少 3 个")
    trigger,tag=fresh(doc,2)
    doc.patch({"Tags":{tag:f"0,{label} 1,{trigger}"},
               "Triggers":{trigger:f"{owner},<none>,{label},{int(disabled)},{','.join(levels)},0"},
               "Events":{trigger:sequence(events)},"Actions":{trigger:sequence(actions)}})
    return {"trigger":trigger,"tag":tag}


@tool
def trigger(name:str,label:str,events:list[list],actions:list[list],owner:str="UnitedStates",levels:str="111",disabled:bool=False):
    """创建触发器、事件、动作及 Tag。例 events=[[13,0,60]]，actions=[[1,0,0,0,0,0,0,"A"]]。可用 place 关联 tag。"""
    p=target(name)
    doc=Ini(p.read_bytes())
    ids=link(doc,label,owner,events,actions,levels,disabled)
    return {"file":write(p,doc.raw()),**ids}


@tool
def team(name:str,label:str,owner:str,members:dict[str,int],orders:list[list[int]],start:int=0,reinforce_at:int|None=None,flags:dict|None=None):
    """创建 TaskForce、Script、Team。例 members={"E1":3} orders=[[3,1],[11,15]]。start 是路径点，reinforce_at 是触发事件13时间参数，自动编排动作7增援。"""
    p=target(name)
    doc=Ini(p.read_bytes())
    ids=add_team(doc,label,owner,members,orders,start,reinforce_at,flags)
    return {"file":write(p,doc.raw()),**ids}


def add_team(doc,label,owner,members,orders,start=0,reinforce_at=None,flags=None):
    require(str(start) in doc.get("Waypoints"),"请先设置出发路径点")
    require(1<=len(members)<=6 and all(0<v<=255 for v in members.values()),"小队编成需 1..6 种，每种 1..255")
    require(orders and len(orders)<=50 and all(len(x)==2 for x in orders),"脚本指令应为 [动作号,参数]")
    force,script,group=fresh(doc,3)
    doc.patch({"TaskForces":{add_to(doc,"TaskForces"):force},
               "ScriptTypes":{add_to(doc,"ScriptTypes"):script},
               "TeamTypes":{add_to(doc,"TeamTypes"):group},
               force:{"Name":label+" Force","Group":-1,**{str(i):f"{n},{slug(k)}" for i,(k,n) in enumerate(members.items())}},
               script:{"Name":label+" Orders",**{str(i):f"{a},{b}" for i,(a,b) in enumerate(orders)}},
               group:{"Name":label,"House":owner,"Max":1,"Group":-1,"Priority":5,"TechLevel":0,
                      "Waypoint":waypoint(start),"VeteranLevel":1,"Full":"yes","Autocreate":"no",
                      "Reinforce":reinforce_at is not None,**(flags or {}),"TaskForce":force,"Script":script}})
    ids={}
    if reinforce_at is not None:
        require(reinforce_at>=0,"时间不能为负")
        ids=link(doc,label+" Arrive",owner,[[13,0,reinforce_at]],[[7,1,group,0,0,0,0,"A"]],"111",False)
    return {"team":group,"force":force,"script":script,**ids}


@tool
def objective(name:str,label:str,result:Literal["win","lose"],events:list[list]|None=None,house_index:int=0,
              owner:str="UnitedStates",destroy_country:str=""):
    """单人胜负。events 如 [[13,0,300]]，或 destroy_country="USSR" 自动解析 MO 内置国家号并生成全灭事件。house_index 是胜负归属方。"""
    require(config(name)["kind"]=="mission","仅用于单人任务")
    require(bool(events)!=bool(destroy_country),"请给 events 或 destroy_country 其中一项")
    if destroy_country:
        countries={v.lower():int(k) for k,v in library("rulesmo")["countries"].items() if k.isdigit()}
        require(destroy_country.lower() in countries,"自定义国家请用 events 指定实际编号")
        events=[[11,0,countries[destroy_country.lower()]]]
    return trigger(name,label,events,[[1 if result=="win" else 2,0,house_index,0,0,0,0,"A"]],owner)
