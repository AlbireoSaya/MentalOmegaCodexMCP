"""MO 3.3.6 本地开发工具。只从 Dev/Game 读基线，索引和参考件输出到 Dev/Reference。"""
# Rendering uses a local CNCMaps Renderer (zzattack/ccmaps-net). See ACKNOWLEDGMENTS.md.
import argparse
import csv
from pathlib import Path
import re
import struct
import subprocess
import zlib


DEV = Path(__file__).resolve().parents[1] / "Dev"
GAME, REF = DEV / "Game", DEV / "Reference"


def mix_id(name):
    raw = name.upper().encode("ascii")
    n = len(raw) % 4
    if n:
        raw += bytes([n]) + bytes([raw[-n]]) * (3 - n)
    return zlib.crc32(raw)


class Mix:
    """读取本安装的 expandmo95–99 普通 MIX 目录，按已知文件名定位。"""
    def __init__(self, num):
        self.path = GAME / f"expandmo{num}.mix"
        self.entries = {}
        total = self.path.stat().st_size
        with self.path.open("rb") as f:
            flags, count, _ = struct.unpack("<IHI", f.read(10))
            if flags:
                raise ValueError(f"不支持的 MIX 格式 {self.path.name}")
            start = 10 + 12 * count
            for key, offset, length in struct.iter_unpack("<III", f.read(12 * count)):
                if start + offset + length <= total:
                    self.entries[key] = (start + offset, length)

    def __contains__(self, name):
        return mix_id(name) in self.entries

    def read(self, name):
        pos, size = self.entries[mix_id(name)]
        with self.path.open("rb") as f:
            f.seek(pos)
            return f.read(size)


def ini(raw, encoding="utf-8-sig"):
    """供检索用，保留同节重复行。原始文件不经此解析器回写。"""
    sections = {}
    current = []
    for line in raw.decode(encoding, errors="replace").splitlines():
        line = line.partition(";")[0].strip()
        if line.startswith("[") and "]" in line:
            current = sections.setdefault(line[1:line.index("]")].strip().lower(), [])
        elif "=" in line:
            k, v = line.split("=", 1)
            current.append((k.strip().lower(), v.strip()))
    return sections


def strings(blob):
    """CSF 标签和 UTF-16 文本，用于按中文名检索单位。"""
    magic, _, labels, _, _, _ = struct.unpack_from("<4s5I", blob)
    if magic != b" FSC":
        raise ValueError("无效 CSF 文件头")
    p = 24
    for _ in range(labels):
        tag, count, size = struct.unpack_from("<4sII", blob, p)
        if tag != b" LBL":
            raise ValueError(f"无效 CSF 标签 {p}")
        p += 12
        key = blob[p:p+size].decode("ascii", errors="replace").lower()
        p += size
        for i in range(count):
            kind, n = struct.unpack_from("<4sI", blob, p)
            p += 8
            if i == 0 and key.startswith("name:"):
                yield key, bytes(x ^ 255 for x in blob[p:p+2*n]).decode("utf-16-le", "replace")
            p += 2 * n
            if kind == b"WRTS":
                p += 4 + struct.unpack_from("<I", blob, p)[0]


def table(filename, headers, rows):
    with (REF / filename).open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(headers.split())
        writer.writerows(rows)
    print(filename, len(rows))


def units(packs):
    names = dict(strings((GAME / "ra2md.csf").read_bytes()))
    for i in range(100):
        csf = f"stringtable{i:02d}.csf"
        pack = next((p for p in packs.values() if csf in p), None)
        if pack:
            names.update(strings(pack.read(csf)))
    rules = ini(packs[99].read("rulesmo.ini"), "latin1")
    art = ini(packs[99].read("artmo.ini"), "latin1")
    rows = []
    for group in ("InfantryTypes", "VehicleTypes", "AircraftTypes"):
        for number, code in rules[group.lower()]:
            unit = dict(rules.get(code.lower(), []))
            label = unit.get("uiname", "")
            image = unit.get("image", code)
            look = dict(art.get(image.lower(), []))
            gun = unit.get("primary", "")
            weapon = dict(rules.get(gun.lower(), []))
            rows.append([group, number, code, names.get(label.lower(), ""), unit.get("name"),
                         label, image, look.get("cameopcx", look.get("cameo")), unit.get("owner"),
                         unit.get("prerequisite"), unit.get("cost"), unit.get("strength"), gun,
                         weapon.get("projectile"), weapon.get("warhead"), unit.get("secondary")])
    table("units.csv", "注册表 序号 ID 中文名 Name UIName Image 图标 Owner Prerequisite Cost Strength Primary Projectile Warhead Secondary", rows)


def battles():
    menu = ini((GAME / "INI/BattleClient.ini").read_bytes())
    for _, name in menu["battles"]:
        detail = dict(menu.get(name.lower(), []))
        if detail.get("scenario"):
            yield name, detail


def index():
    packs = {n: Mix(n) for n in range(99, 94, -1)}
    out = REF / "INI"
    out.mkdir(exist_ok=True, parents=True)
    for file in ("rulesmo.ini", "artmo.ini", "aimo.ini", "soundmo.ini", "evamo.ini", "missionmo.ini"):
        (out / file).write_bytes(packs[99].read(file))
    units(packs)
    missions = []
    brief = ini(packs[99].read("missionmo.ini"), "latin1")
    for name, section in battles():
        file = section["scenario"]
        hits = [p.path.name for p in packs.values() if file in p]
        missions.append([name, section.get("description"), section.get("sidename"), section.get("act"),
                         file, dict(brief.get(file.lower(), [])).get("briefing"), " | ".join(hits)])
    table("missions.csv", "菜单段 任务名 阵营 幕 Scenario Briefing 含同名文件的包", missions)
    menu = ini((GAME / "INI/MentalOmegaMaps.ini").read_bytes())
    registered = {v.lower() for _, v in menu["multimaps"]}
    maps = []
    for path in sorted((GAME / "MapsMO").rglob("*.map")):
        file = path.relative_to(GAME)
        key = str(file.with_suffix("")).lower()
        info = dict(menu.get(key, []))
        maps.append([file, "是" if key in registered else "否", info.get("description"),
                     info.get("maxplayers"), info.get("gamemodes"), info.get("iscoopmission")])
    table("maps.csv", "相对路径 已登记 菜单名 MaxPlayers GameModes IsCoopMission", maps)
    data = ini((GAME / "Map Editor/fadata.ini").read_bytes(), "gbk")
    codes = [[group, k, v.partition(",")[0]] for group in ("EventsRA2", "ActionsRA2", "ScriptsRA2")
             for k, v in data[group.lower()] if k.isdigit()]
    table("triggers.csv", "类型 编号 编辑器名称", codes)


def mission(name, num):
    file = name.upper().removesuffix(".MAP") + ".MAP"
    if not re.fullmatch(r"[A-Z0-9_-]+\.MAP", file) or file not in {s["scenario"].upper() for _, s in battles()}:
        raise SystemExit("请使用 missions.csv 中的 Scenario 文件名。")
    pack = Mix(num)
    if file not in pack:
        raise SystemExit(f"{pack.path.name} 未收录 {file}，请按 missions.csv 选择 --mix。")
    out = REF / "Missions" / pack.path.stem / file
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(pack.read(file))
    print(out)


def render(path):
    source = Path(path).resolve(strict=True)
    if source.suffix.lower() != ".map":
        raise SystemExit("需要 .map 文件")
    renderer = GAME / "Map Renderer"
    dest = DEV / "Preview"
    dest.mkdir(exist_ok=True)
    result = dest / (source.stem + ".png")
    previous = result.stat().st_mtime_ns if result.exists() else None
    with (dest / (source.stem + ".log")).open("wb") as log:
        run = subprocess.run([renderer / "CNCMaps.Renderer.exe", "-Y", "-m", GAME, "-M", "mo_config.xml",
                              "-i", source, "-d", dest, "-o", source.stem, "-p"], cwd=renderer,
                             stdout=log, stderr=subprocess.STDOUT)
    if run.returncode or not result.exists() or result.stat().st_mtime_ns == previous:
        raise SystemExit(f"未生成新预览，请查看 {log.name}")
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("index", help="刷新规则参考文件与中文索引")
    sample = commands.add_parser("mission", help="按 Scenario 提取一份本地任务参考")
    sample.add_argument("scenario")
    sample.add_argument("--mix", type=int, choices=range(95, 100), default=97)
    commands.add_parser("render", help="使用开发副本生成 PNG 预览").add_argument("map")
    args = parser.parse_args()
    if args.action == "index":
        index()
    elif args.action == "mission":
        mission(args.scenario, args.mix)
    else:
        render(args.map)
