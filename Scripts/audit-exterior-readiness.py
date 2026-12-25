#!/usr/bin/env python3
"""Audit the exported exterior against the project's hard production gate."""

from __future__ import annotations

import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
AIRCRAFT = REPO / "PackageSources" / "boom-overture" / "SimObjects" / "Airplanes" / "boom-overture"
MODEL = AIRCRAFT / "model"
GLTF = MODEL / "Overture_Exterior.gltf"
MODEL_XML = MODEL / "Overture_Exterior.xml"

NODE_GROUPS = {
    "windshield panes": [f"WINDSHIELD_{name}" for name in
                        ("OUTER_R", "MAIN_R", "MAIN_L", "OUTER_L")],
    "wings": ["wing_L", "wing_R", "flap_L", "flap_R", "elevon_in_L",
              "elevon_in_R", "elevon_out_L", "elevon_out_R"],
    "tail": ["fin", "rudder", "htail_L", "htail_R"],
    "engines": [f"{prefix}_{number}" for number in range(1, 5)
                for prefix in ("nacelle", "pylon", "ENGINE_Turbine", "exhaust_cone")],
    "reversers": [f"reverser_{number}" for number in range(1, 5)],
    "nose gear": ["gear_nose", "gear_nose_steer", "gear_nose_door_L", "gear_nose_door_R"],
    "main gear": [f"gear_main_{side}" for side in ("L", "R")]
                 + [f"gear_main_{side}_bogie" for side in ("L", "R")]
                 + [f"gear_main_{side}_door" for side in ("L", "R")],
    "passenger and service doors": [
        "door_passenger_L_1", "door_passenger_L_2", "door_service_L",
        "door_cargo_R_1", "door_cargo_R_2",
    ],
    "spoilers and leading devices": [
        "spoiler_L", "spoiler_R", "slat_L", "slat_R",
    ],
    "external detail": [
        "antenna_vhf_1", "antenna_vhf_2", "antenna_satcom", "probe_tat_L", "probe_tat_R",
    ],
    "engine detail": [
        f"{prefix}_{number}" for number in range(1, 5)
        for prefix in (
            "engine_intake_lip", "engine_spinner", "engine_reverser_cascade",
            "engine_bypass_exit", "engine_stator", "engine_acoustic_liner",
            "engine_fan_case", "engine_spinner_rings",
        )
    ],
    "gear detail": [
        f"gear_main_{side}_hydraulic_hose_{index}" for side in ("L", "R")
        for index in (1, 2)
    ] + [f"gear_nose_hydraulic_hose_{index}" for index in (1, 2)],
    "effect nodes": [
        f"{prefix}_{number}" for number in range(1, 5)
        for prefix in ("FX_ENGINE_HEAT", "FX_CONTRAIL")
    ] + ["FX_TIRE_SMOKE_NOSE", "FX_TIRE_SMOKE_L", "FX_TIRE_SMOKE_R"],
    "lighting nodes": [
        "LIGHT_NAV_L", "LIGHT_NAV_R", "LIGHT_STROBE_L", "LIGHT_STROBE_R",
        "LIGHT_BEACON", "LIGHT_BEACON_BELLY", "LIGHT_LANDING_L", "LIGHT_LANDING_R",
        "LIGHT_TAXI", "LIGHT_RUNWAY_TURNOFF_L", "LIGHT_RUNWAY_TURNOFF_R",
        "LIGHT_LOGO_L", "LIGHT_LOGO_R",
    ],
}

ANIMATION_PATTERNS = {
    "gear": r"^GEAR_(Center|Left|Right|Steering)$",
    "flight controls": r"^HANDLING_(Flaps_(L|R)|Elevator|Aileron_(L|R)|Rudder)$",
    "spoilers": r"^HANDLING_Spoilers$",
    "engine fans": r"^ENGINE_Turbine_[1-4]$",
    "reversers": r"^ENGINE_Reverser_[1-4]$",
    "doors": r"^DOOR_",
}


def read_node_names(document: dict) -> set[str]:
    return {str(node.get("name", "")) for node in document.get("nodes", [])}


def image_size(path: Path) -> tuple[int, int] | None:
    path = path.resolve()
    if not path.exists():
        return None
    header = path.read_bytes()[:28]
    if len(header) >= 24 and header[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack_from(">II", header, 16)
    if len(header) >= 28 and header[:4] == b"\xABKTX":
        return struct.unpack_from("<II", header, 20)
    return None


def main() -> int:
    errors: list[str] = []
    if not GLTF.exists():
        errors.append(f"Missing exported exterior: {GLTF}")
        print("\n".join(errors), file=sys.stderr)
        return 1

    document = json.loads(GLTF.read_text(encoding="utf-8"))
    nodes = read_node_names(document)
    missing_groups: dict[str, list[str]] = {}
    for group, required in NODE_GROUPS.items():
        missing = sorted(set(required) - nodes)
        if missing:
            missing_groups[group] = missing
            errors.extend(f"{group}: missing {name}" for name in missing)

    animations = {
        animation.get("name", "") for animation in document.get("animations", [])
        if animation.get("name")
    }
    missing_animations = []
    for group, pattern in ANIMATION_PATTERNS.items():
        if not any(re.search(pattern, name) for name in animations):
            missing_animations.append(group)
            errors.append(f"animation group '{group}' is missing")

    lod_files: list[str] = []
    if MODEL_XML.exists():
        root = ET.parse(MODEL_XML).getroot()
        lod_files = [lod.attrib["ModelFile"] for lod in root.findall(".//LODS/LOD")
                     if lod.get("ModelFile")]
    if len(lod_files) < 4:
        errors.append(f"LOD gate requires four exterior levels; found {len(lod_files)}")

    texture_sizes: dict[str, tuple[int, int] | None] = {}
    for image in document.get("images", []):
        uri = image.get("uri", "")
        if "OVT_" not in uri:
            continue
        size = image_size(MODEL / uri)
        if size is not None:
            texture_sizes[Path(uri).name] = size
    required_4k = ("OVT_FUSELAGE1_ALBD", "OVT_WING_ALBD", "OVT_FIN_ALBD",
                   "OVT_BELLY_ALBD", "OVT_NACELLE_ALBD")
    for prefix in required_4k:
        matching = [size for name, size in texture_sizes.items()
                    if prefix in name and size is not None]
        if not matching or max(max(size) for size in matching) < 4096:
            errors.append(f"4K texture gate is missing {prefix}")

    report = {
        "passed": not errors,
        "exported_nodes": len(nodes),
        "exported_animations": len(animations),
        "lod_files": lod_files,
        "texture_sizes": texture_sizes,
        "missing_groups": missing_groups,
        "missing_animation_groups": missing_animations,
        "errors": errors,
    }
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
