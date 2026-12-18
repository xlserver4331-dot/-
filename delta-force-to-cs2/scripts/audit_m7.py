"""仅供学习参考。只读核对 M7 白钻 11491 / M4A4 工程的导出、回读记录和交付文件。"""
import argparse
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import struct
import sys
import zipfile

from loose import compare, file_hash, zip_hashes


BODY = "weapons/models/m7white/m7_white_body.vmdl"
ALIASES = [BODY, "weapons/models/m4a4/weapon_rif_m4a4.vmdl", "weapons/models/m4a4/m7_white_world.vmdl"]
INSPECT = "lookat01_m4a4"
TAKES = {
    "idle_m4a4": "Hold_CQR", "draw_m4a4": "Draw", "m7_draw_initial": "DrawInitial",
    INSPECT: "Inspect", "reload_m4a4": "ReloadTactical", "reload_silent_m4a4": "ReloadSilent",
    "m7_reload_empty": "ReloadEmpty", "shoot1_m4a4": "Fire",
    "m7_fire_loop": "FireLoop", "m7_fire_end": "FireEnd",
}
MOUNTS = {
    "riser": ("receiver", "Mou_point"),
    "microriser": ("riser", "Sco_point"),
    "vmx": ("microriser", "Riser_point"),
    "foregrip": ("handguard", "For_point"),
    "muzzle": ("barrel", "Muzzle_point"),
    "magazine": ("receiver", "Mag_point"),
}
MARKER = "cfg/m7white_build.cfg"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def glb_nodes(path):
    with path.open("rb") as stream:
        magic, version, length, size, kind = struct.unpack("<4sIII4s", stream.read(20))
        require(magic == b"glTF" and version == 2 and kind == b"JSON", f"GLB 格式错误 {path.name}")
        require(length == path.stat().st_size and 0 < size <= length - 20, f"GLB 长度错误 {path.name}")
        doc = json.loads(stream.read(size))
    return {node.get("name", "").lower() for node in doc["nodes"]}


def check_inputs(project):
    data = project / "BuildData"
    source = (project / "Exports/Models").resolve()
    appearance = read(data / "appearance-11491.json")
    require(str(appearance["SkinAppearanceId"]) == "11491", "外观 ID 应为 11491")
    parts = read(data / "assembly.json")
    materials = read(data / "materials.json")
    mounts = {}
    for part in parts:
        view, role = part["view"], part["role"]
        mesh = (source / (part["mesh"] + ".glb")).resolve()
        require(mesh.is_relative_to(source), f"网格超出导出目录 {role}")
        nodes = glb_nodes(mesh)
        sockets = {record["SocketName"].lower() for record in part["sockets"]}
        require((view, role) not in mounts, f"装配表内角色重复 {view}/{role}")
        mounts[view, role] = nodes | sockets
        if role == "receiver":
            require(str(part["id"]) == "18010000016", f"{view} 机匣 ID 异常")
        for slot in part["materials"]:
            require(slot["render"] in materials, f"缺少材质 {view}/{role}/{slot['slot']}")
    for view in ("fp", "world"):
        for child, (parent, socket) in MOUNTS.items():
            require((view, child) in mounts, f"{view} 缺少 {child}")
            require(socket.lower() in mounts[view, parent], f"{view}/{parent} 缺少 {socket}")
        for role, name in (("foregrip", "HandIKPoint"), ("vmx", "Center"), ("muzzle", "MuzzleFlashSocket01")):
            require(name.lower() in mounts[view, role], f"{view}/{role} 缺少 {name}")
    print(f"输入通过。{len(parts)} 条装配记录，{len(materials)} 条材质记录，已核对主要挂点。")


def check_review(project):
    data = project / "BuildData"
    review = read(data / "ue4-source/review.json")
    imported = read(data / "ue4-source/ue-import.json")
    mounts = {entry["item"]: (entry["parent"], entry["socket"]) for entry in review["mounts"]}
    for child, pair in MOUNTS.items():
        require(mounts[child] == pair, f"装配链错误 {child} 应接 {pair}")
    actions = review["actions"]
    for folder, names in [
        ("Animation", {info["arm"] for info in actions.values()} | {"AR_M_3P_MCX_Idle"}),
        ("PartAnimation", {name for info in actions.values() for name in info["parts"].values()}),
        ("UE4Review", {info["grip"] for info in actions.values() if info["grip"]} | {"AR_M_3P_FroGPose02"}),
    ]:
        available = {path.stem for path in (project / "Exports" / folder).rglob("*.ueanim")}
        require(names <= available, f"{folder} 缺失动作 {sorted(names - available)}")
    for action, info in actions.items():
        clip = imported["actions"][action]
        require(clip["rig"] == imported["skeleton"], f"UE4 骨架不匹配 {action}")
        require(abs(clip["length"] - info["seconds"]) < .001, f"UE4 时长偏差 {action}")
    for action, state in (("Hold_CQR", "Default"), ("Inspect", "Inspect")):
        sequence, = read(data / f"skin-sequencer-{state}.json")
        expected = {}
        for param in sequence["Properties"]["Params"]:
            keys = param["CurveFloat"]["EditorCurveData"]["Keys"]
            expected[param["ParamName"]] = [[key["Time"], key["Value"]] for key in keys]
        actual = imported["actions"][action]["display_curves"]["keys"]
        require(set(expected) == {"View", "Fade"} and actual == expected, f"UE4 曲线偏差 {action}")
    print(f"UE4 记录通过。{len(actions)} 个动作，已比较持枪与检视两组曲线。")
    return actions


def check_motion(report, actions):
    clips = report["clips"]
    require(set(clips) == TAKES.keys(), "第一人称发布片段应为十条，仅含满弹检视")
    for name, action in TAKES.items():
        clip = clips[name]
        ref = actions[action]
        require(clip["bones"] == 58 and clip["arms"]["bones"] == 56, f"轨道数异常 {name}")
        require(clip["frames"] == ref["frames"] == clip["arms"]["frames"], f"帧数异常 {name}")
        require(abs(clip["seconds"] - ref["seconds"]) < .001, f"时长偏差 {name}")
        for section in (clip, clip["arms"]):
            require(section["max_rotation_error_deg"] < .1, f"旋转编码偏差 {name}")
            require(section["max_translation_error_inches"] < .01, f"位置编码偏差 {name}")
    for name in ("idle_m4a4", INSPECT):
        rotors = clips[name]["rotating_parts"]
        turns = []
        for bone in ("m7_barrel_bone002", "m7_handguard_bone002"):
            row = rotors[bone]
            angle = row["signed_degrees"]
            require(abs(angle - row["source_signed_degrees"]) <= .1, f"转子角度异常 {name}/{bone}")
            turns.append(angle)
        require(turns[0] * turns[1] < 0 and min(map(abs, turns)) >= 1440, f"检查转子方向与转数 {name}")
    inspection = clips[INSPECT]
    graph = report["inspection_graph"]
    require(graph["stock_loop_edges_removed"] == 2, "检查检视重播条件")
    require(abs(graph["source_clip_seconds"] - inspection["seconds"]) < .001, "检视图与片段时长不符")
    switches = inspection["visibility_switch_frames"]
    side = switches["m7_ui_receiver_rec"]
    rear = switches["m7_ui_receiver_screen"]
    require(len(side) == 14 and len(rear) == 2, "侧屏或后屏显隐次数异常")
    for name, frames in switches.items():
        require(frames and frames == sorted(set(frames)) and 0 < frames[0] <= frames[-1] < inspection["frames"],
                f"切换帧越界或乱序 {name}")
        if name.startswith("m7_ui_"):
            expected = rear if name in {"m7_ui_receiver_number", "m7_ui_receiver_screen"} else side
            require(frames == expected, f"屏幕未同步 {name}")
    expected_panels = {
        "receiver_com", "receiver_rec", "receiver_screen", "receiver_number",
        "handguard_com", "handguard_number", "handguard_han", "light_com", "light_power",
        "magazine_number", "magazine_mag",
    }
    expected = {"m7_ui_" + panel for panel in expected_panels}
    expected.update({"m7_receiver_bullet01", "m7_receiver_bullet02"})
    require(switches.keys() == expected, "检视需回读 11 组显示面及两条子弹轨道")
    print(f"第一人称记录通过。{len(clips)} 条动作，检视 {inspection['seconds']:.4f} 秒。")


def check_grip(report):
    checks = report["grip_checks"]
    required = {name for name in TAKES if "draw" in name or "reload" in name or name == INSPECT}
    require(checks.keys() == required, "缺少回握记录")
    for name, phases in checks.items():
        for phase in (("entry", "return") if "reload" in name else ("return",)):
            error = phases[phase]
            require(error["max_position_cm"] <= .04 and error["max_orientation_deg"] <= .15,
                    f"回握超差 {name}/{phase}")
    world = report["world_clips"]
    require(len(world) == 8 and sum(row["frames"] for row in world.values()) == 468, "第三人称时序有变")
    for name, row in world.items():
        require(row["bones"] == 58 and row["max_anchor_drift_inches"] <= .001, f"第三人称武器轨道异常 {name}")
    absolute = report["world_grip"]
    require(len(absolute) == 9, "第三人称握持记录缺失")
    for name, result in absolute.items():
        for side in ("L", "R"):
            hand = result[side]
            require(hand["held_frames"] > 0 and hand["max_wrist_error_cm"] <= .02 * 2.54
                    and hand["max_wrist_or_finger_error_deg"] <= .15, f"第三人称握持超差 {name}/{side}")
    print("握持记录通过。6 组回握，8 条世界武器动画，9 条世界绝对姿势。")


def check_effects(data, report):
    effects = report["effects"]
    events = [row for row in read(data / "inspect-event-map.json") if not row["name"].endswith("_F")]
    cues = effects["inspect"]
    duration = report["clips"][INSPECT]["seconds"]
    require(len(events) == len(cues) == 5 and {row["name"] for row in events} == cues.keys(), "满弹检视通知缺失")
    for row in events:
        event = cues[row["name"]]
        end = min(duration, row["start"] + row["duration"])
        require(abs(event["start"] - row["start"]) < .001 and abs(event["end"] - end) < .001,
                f"粒子起止超差 {row['name']}")
    require(sum(cue["layers"] for cue in cues.values()) == 21, "检视粒子层数异常")
    require(effects["endpoint_layers"] == 19 and len(effects["moving_trails"]) == 3, "曳光终点层或拖尾缺失")
    require(math.isclose(effects["ribbon_seconds"], .025, abs_tol=.0001), "曳光带寿命有变")
    passes = effects["impact_passes"]
    require(passes["m7_epic_emblem_outline"] > passes["m7_epic_emblem_fill"], "命中标记轮廓偏暗")
    print("特效记录通过。5 组检视通知，21 层检视粒子，19 层终点粒子。")


def check_loose(archive, report):
    files = zip_hashes(archive)
    require(len(files) == report["files"], "独立包文件数与发布记录不符")
    require(not any(name.lower().startswith(("maps/", "agents/", "characters/")) for name in files),
            "独立包混入地图或角色")
    required = {name + "_c" for name in report["surfaces"]}
    required.add("weapons/models/m4a4/weapon_rif_m4a4_mag.vmdl_c")
    required.update(f"animation/anims/viewmodel/rifle/rifle_m4a4/{name}.vnmclip_c" for name in TAKES)
    world = set(report["world_clips"]) | set(report["world_grip"])
    world |= {name.replace(".vnmclip+non_additive", "") for name in world}
    require(len(world) == 12, "世界动作文件组合异常")
    required.update(f"animation/anims/world/rifle/rifle_m4a4/{name}" for name in world)
    required.update(f"sounds/m7_white/fire_{i:02}.vsnd_c" for i in range(1, 7))
    required.update(f"particles/m7_white/{name}.vpcf_c" for name in ("case_fp", "muzzle_fp", "tracer"))
    required.update({
        MARKER, "scripts/items/items_game.txt", "scripts/weapons.vdata_c",
        "animation/skeletons/weapons/m4a4.vnmskel_c",
        "animation/graphs/viewmodel/viewmodel_gun.vnmgraph+m4a4.vnmgraph_c",
        "animation/graphs/viewmodel/viewmodel_inspects.vnmgraph+m4a4.vnmgraph_c",
        "sounds/m7_white/inspect.vsnd_c", "soundevents/soundevents_addon.vsndevts_c",
        "soundevents/game_sounds_weapons.vsndevts_c",
    })
    require(required <= files.keys(), f"缺少发布文件 {sorted(required - files.keys())[:5]}")
    # Windows 版打包器按 Path 顺序排序，标记文件本身不参加摘要。
    signature = hashlib.sha256()
    for name in sorted(files.keys() - {MARKER}, key=PureWindowsPath):
        signature.update(name.encode("utf-8") + b"\0")
        signature.update(bytes.fromhex(files[name]))
    marker = "M7WHITE_BUILD_" + signature.hexdigest()[:20]
    require(marker == report["runtime_marker"], "松散文件内容与构建标记不符")
    with zipfile.ZipFile(archive) as source:
        require(source.read("csgo/" + MARKER).decode("ascii").strip() == "echo " + marker, "包内标记错误")
    print(f"独立 ZIP 通过。{len(files)} 项，{len(world)} 条第三人称资源，{marker}。")
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="含 Exports、BuildData 的 M7 工程根目录")
    parser.add_argument("--review", action="store_true", help="同时核对 UE4 对照场景记录")
    parser.add_argument("--release", action="store_true", help="同时核对 UE4、发布回读记录与单文件 VPK 摘要")
    parser.add_argument("--loose", type=Path, help="额外核对独立松散 ZIP，隐含 --release")
    parser.add_argument("--receipt", action="store_true", help="将安装清单与 --loose 的每个受管文件比对")
    args = parser.parse_args()
    if args.receipt and not args.loose:
        parser.error("--receipt 需要 --loose")
    check_inputs(args.project)
    if not (args.review or args.release or args.loose):
        return
    actions = check_review(args.project)
    if not (args.release or args.loose):
        return
    data = args.project / "BuildData"
    report = read(data / "weaponmodels/package.json")
    vpk = args.project / "Delivery/M7_white_M4A4_WeaponModels.vpk"
    require(file_hash(vpk) == report["sha256"], "发布 VPK 摘要不符")
    require(report["m4a4_slot"] == 16 and report["entry_model"] == BODY, "M4A4 槽位或模型入口异常")
    require(report["map_resources"] == report["character_resources"] == 0, "发布记录混入地图或角色")
    triangles = read(data / "assembled-fp.json")["triangles"]
    for name in ALIASES:
        surface = report["surfaces"][name]
        require(surface["meshes"] == 1 and surface["triangles"] == triangles and surface["attachments"] == 20,
                f"模型入口缺少网格或挂点 {name}")
    check_motion(report, actions)
    check_grip(report)
    check_effects(data, report)
    print(f"发布记录通过。VPK SHA-256 {report['sha256']}")
    if args.loose:
        files = check_loose(args.loose, report)
        if args.receipt:
            installed = read(data / "weaponmodels/installed.json")
            require(installed["release"] == report["sha256"] and installed["model"] == BODY, "安装清单版本不符")
            require(installed["media"], "安装清单为空")
            extra = compare(installed["media"], files, allow_extra=True)
            print(f"安装清单与 ZIP 一致。受管 {len(installed['media'])} 项，清单外 {extra} 项。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, struct.error, zipfile.BadZipFile, NotImplementedError) as error:
        sys.exit(f"核验失败。{error}")
