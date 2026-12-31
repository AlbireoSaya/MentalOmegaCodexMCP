"""Small local format tests using a disposable project and synthetic source frames."""
import sys
import tempfile
import struct
from PIL import Image
from mo_agent import invoke
from mo_base import safe, SRC, json_write, rel, mo, Ini
from mo_maps import encode, decode


def main():
    root=safe(SRC,"公共")
    root.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=root,prefix="AssetTest") as tmp:
        p=safe(root,tmp)
        name=p.name
        json_write(p/"mo.json",{"name":name,"kind":"common","entry":"probe.ini"})
        def run(cmd,**kw):
            return invoke(cmd,dict(name=name,**kw))
        def info(file):
            return invoke("asset_info",{"file":file})
        run("edit_ini",sections={"General":{"Probe":1}})
        shape=run("voxel",stem="test",dimensions=[10,9,5],boxes=[
            {"min":[0,0,0],"max":[9,8,2],"color":15},
            {"min":[2,2,3],"max":[7,7,4],"color":60}])
        assert info(shape["vxl"])["sections"][0]["dimensions"]==[10,9,5]
        assert info(shape["hva"])["frames"]==1
        moved=run("animation",stem="test",limbs=["Body"],frames=[[[1,0,0,0,0,1,0,0,0,0,1,0]],[[1,0,0,0,0,1,0,0,0,0,1,2]]])
        assert info(moved["file"])["frames"]==2
        material=p/"materials"
        material.mkdir()
        img=Image.new("RGBA",(60,48),(0,0,0,0))
        img.paste((34,220,181,255),(3,3,28,26))
        sample=material/"source.png"
        img.save(sample)
        for fmt in ("shp","pcx"):
            out=run("sprite",stem="icon",format=fmt,images=[rel(sample)])
            assert info(out["file"])["width"]==60
        text=run("strings",labels={"NAME:MO_TEST":"演练单位"},number=81)
        assert dict(mo.strings((mo.DEV.parent/text["file"]).read_bytes()))["name:mo_test"]=="演练单位"
        (material/"a.ini").write_bytes(b"[General]\r\nA=1\r\n")
        mix=run("make_mix",stem="lab",files=["a.ini"])
        data=(mo.DEV.parent/mix["file"]).read_bytes()
        assert struct.unpack_from("<I",data,10)[0]==mo.mix_id("a.ini") and data[22:]==(material/"a.ini").read_bytes()
        print("OK VXL HVA SHP PCX CSF MIX")
        try:
            run("edit_ini",sections={"Test":{"X":1}},file="../../escape.ini")
            raise AssertionError("outside write")
        except ValueError:
            pass
    raw=b"; test\r\n[Case]\r\n  key = old  ; note\r\n[Keep]\r\nX=4\r\n"
    ini=Ini(raw)
    ini.patch({"Case":{"key":"new"}})
    assert ini.raw()==raw.replace(b"old",b"new")
    source=Ini((mo.GAME/"MapsMO/Standard/actionreaction.map").read_bytes())
    for key in ("IsoMapPack5","OverlayPack","OverlayDataPack"):
        buf=decode(source,key)
        source.replace_section(key,encode(buf,key!="IsoMapPack5"))
        assert decode(Ini(source.raw()),key)==buf
    print("OK INI format, path constraint, LZO, LCW")


if __name__=="__main__":
    main()
