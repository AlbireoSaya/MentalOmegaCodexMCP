"""Two original fixtures. Use an unused prefix to create a fresh pair."""
import sys
import random
from mo_agent import invoke
from mo_base import slug


def crossing(name):
    print(invoke("create_project",dict(name=name,title="(2) Switchyard")))
    strokes=[]
    objects=[]
    rng=random.Random(336)
    def disk(x,y,r,tile,**extra):
        strokes.append({"shape":"disk","points":[[x,y]],"radius":r,"tile":tile,**extra})
    def path(points,r,tile):
        strokes.append({"shape":"line","points":points,"radius":r,"tile":tile})
    for x,y in [(30,59),(60,30),(90,61),(60,90),(36,50),(84,70),(48,83),(72,37)]:
        disk(x,y,7,131)
        for _ in range(12):
            objects.append(dict(kind="Terrain",id=f"TREE{rng.randint(2,8):02}",x=x+rng.randint(-5,5),y=y+rng.randint(-5,5)))
    for x,y in [(41,80),(80,41),(60,60)]:
        disk(x,y,9,418)
        disk(x,y,7,534)
    main=[[41,80],[41,62],[59,62],[59,42],[80,42]]
    alt=[[80,41],[80,59],[62,59],[62,79],[41,79]]
    for r,t in [(3,418),(1,534)]:
        for road in (main,alt):
            path(road,r,t)
        path([[42,42],[60,60],[78,78]],r,t)
    for x,y in [(46,70),(75,51),(31,75),(90,46),(68,83),(53,38)]:
        disk(x,y,6,418)
        disk(x,y,4,418,overlay="TIB01",data=10)
    for x,y in [(46,46),(74,74)]:
        disk(x,y,4,131,overlay="GEM01",data=10)
    for x,y,code in [(39,52,"CAOILD"),(80,67,"CAOILD"),(60,60,"CACOMN"),(56,65,"CABUNK01"),(65,56,"CABUNK02")]:
        objects.append(dict(kind="Structures",id=code,x=x,y=y))
    print(invoke("paint",dict(name=name,strokes=strokes)))
    invoke("place",dict(name=name,objects=objects))
    print(invoke("check",dict(name=name)))
    print(invoke("embed_preview",dict(name=name)))


def exercise(name):
    steps=[]
    def step(tool,**args):
        steps.append(dict(tool=tool,args=dict(name=name,**args)))
    step("create_project",kind="mission",title="Range Test",width=48,height=48)
    step("mission_menu",title="试验场 · 增援",summary="工具验证关。等待援军，消灭敌方小队。")
    step("unit",code="MOLSCOUT",values=dict(Name="Field Scout",UIName="NOSTR:Field Scout",Image="GTNK",
        Owner="UnitedStates",Speed=7,TechLevel=-1,Strength=580,Cost=680,Primary="105mmR",Category="AFV",
        MovementZone="Normal",SpeedType="Track",Turret=True,Armor="medium",
        Locomotor="{4A582741-9839-11d1-B709-00A024DDAFD1}"))
    step("place",objects=[dict(kind="Units",id="MOLSCOUT",owner="UnitedStates House",x=60,y=33),
        dict(kind="Units",id="MTNK",owner="UnitedStates House",x=58,y=33),
        dict(kind="Infantry",id="E2",owner="USSR House",x=34,y=60),
        dict(kind="Infantry",id="E2",owner="USSR House",x=35,y=61)])
    step("team",label="Reserve",owner="UnitedStates",members={"E1":3},orders=[[3,0],[11,15]],start=0,reinforce_at=10)
    step("objective",label="Win",result="win",destroy_country="USSR")
    step("objective",label="Lose",result="lose",destroy_country="UnitedStates")
    step("check")
    step("preview",starts=False)
    print(invoke("batch",dict(steps=steps))["results"][-2:])


if __name__=="__main__":
    prefix=slug(sys.argv[1]) if len(sys.argv)>1 else "MOLab"
    crossing(prefix+"01")
    exercise(prefix+"02")
