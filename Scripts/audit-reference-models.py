#!/usr/bin/env python3
"""Compare local and external glTF packages without copying their assets."""

from __future__ import annotations

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


DEFAULT_LOCAL = Path(r"G:\MSFS-BoomOV\PackageSources\boom-overture")
LOCAL_MODELS = ("Overture_Exterior.gltf", "Overture_Cockpit.gltf")
REFERENCE_MODELS = ("Overture.gltf", "Overture_Interior.gltf")
NODE_FAMILIES = {
    "display": r"display|screen|pfd|mfd|eicas|clock|efis|(^|_)nd(_|$)",
    "control": r"lever|knob|button|switch|stick|pedal|handle|panel",
    "airframe": r"fuselage|wing|flap|aileron|elevon|rudder|fin|stabil",
    "engine": r"engine|fan|nacelle|exhaust|pylon",
    "gear": r"gear|wheel|tire|bogie|strut",
    "lighting": r"light|nav|beacon|strobe|landing|taxi",
}


def mat_identity() -> list[list[float]]:
    return [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]


def mat_multiply(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[row][k] * b[k][col] for k in range(4)) for col in range(4)]
            for row in range(4)]


def quat_matrix(quaternion: list[float]) -> list[list[float]]:
    x, y, z, w = quaternion
    return [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 0.0],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), 0.0],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y), 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def node_matrix(node: dict[str, Any]) -> list[list[float]]:
    if "matrix" in node:
        values = node["matrix"]
        return [[float(values[col * 4 + row]) for col in range(4)] for row in range(4)]

    translation = node.get("translation", [0.0, 0.0, 0.0])
    rotation = node.get("rotation", [0.0, 0.0, 0.0, 1.0])
    scale = node.get("scale", [1.0, 1.0, 1.0])
    result = quat_matrix([float(value) for value in rotation])
    for axis in range(3):
        for row in range(4):
            result[row][axis] *= float(scale[axis])
    for axis in range(3):
        result[axis][3] = float(translation[axis])
    return result


def transform_point(matrix: list[list[float]], point: tuple[float, float, float]) -> tuple[float, float, float]:
    vector = (*point, 1.0)
    return tuple(sum(matrix[row][col] * vector[col] for col in range(4)) for row in range(3))


def scene_bounds(document: dict[str, Any]) -> tuple[list[float], list[float]] | None:
    nodes = document.get("nodes", [])
    meshes = document.get("meshes", [])
    accessors = document.get("accessors", [])
    parents = {child: index for index, node in enumerate(nodes)
               for child in node.get("children", [])}

    def world_matrix(index: int) -> list[list[float]]:
        matrix = node_matrix(nodes[index])
        if index in parents:
            return mat_multiply(world_matrix(parents[index]), matrix)
        return matrix

    points: list[tuple[float, float, float]] = []
    for index, node in enumerate(nodes):
        mesh_index = node.get("mesh")
        if mesh_index is None:
            continue
        transform = world_matrix(index)
        for primitive in meshes[mesh_index].get("primitives", []):
            attributes = primitive.get("attributes", {})
            accessor_index = attributes.get("POSITION")
            if accessor_index is None:
                continue
            accessor = accessors[accessor_index]
            minimum = accessor.get("min")
            maximum = accessor.get("max")
            if minimum is None or maximum is None:
                continue
            for x in (float(minimum[0]), float(maximum[0])):
                for y in (float(minimum[1]), float(maximum[1])):
                    for z in (float(minimum[2]), float(maximum[2])):
                        points.append(transform_point(transform, (x, y, z)))
    if not points:
        return None
    return ([min(point[axis] for point in points) for axis in range(3)],
            [max(point[axis] for point in points) for axis in range(3)])


def primitive_counts(document: dict[str, Any]) -> tuple[int, int]:
    triangles = 0
    primitives = 0
    accessors = document.get("accessors", [])
    for mesh in document.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            primitives += 1
            index = primitive.get("indices")
            position = primitive.get("attributes", {}).get("POSITION")
            accessor_index = index if index is not None else position
            if accessor_index is None:
                continue
            count = int(accessors[accessor_index].get("count", 0))
            mode = primitive.get("mode", 4)
            if mode == 4:
                triangles += count // 3
            elif mode == 5:
                triangles += max(count - 2, 0)
            elif mode == 6:
                triangles += max(count - 2, 0)
    return primitives, triangles


def model_summary(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    names = [str(node.get("name", "")) for node in document.get("nodes", [])]
    families = {
        family: sum(bool(re.search(pattern, name, re.IGNORECASE)) for name in names)
        for family, pattern in NODE_FAMILIES.items()
    }
    primitives, triangles = primitive_counts(document)
    bounds = scene_bounds(document)
    dimensions = None if bounds is None else [
        round(bounds[1][axis] - bounds[0][axis], 4) for axis in range(3)
    ]
    return {
        "file": path.name,
        "bytes": path.stat().st_size + (
            path.with_suffix(".bin").stat().st_size if path.with_suffix(".bin").exists() else 0
        ),
        "nodes": len(names),
        "meshes": len(document.get("meshes", [])),
        "primitives": primitives,
        "triangles": triangles,
        "materials": len(document.get("materials", [])),
        "images": len(document.get("images", [])),
        "animations": len(document.get("animations", [])),
        "animation_names": sorted(
            animation.get("name", "") for animation in document.get("animations", [])
            if animation.get("name")
        ),
        "extensions_used": sorted(document.get("extensionsUsed", [])),
        "node_families": families,
        "bounds": bounds,
        "dimensions_xyz": dimensions,
    }


def animation_names(model_dir: Path) -> list[str]:
    names: set[str] = set()
    for xml_path in model_dir.glob("*.xml"):
        try:
            root = ET.parse(xml_path).getroot()
        except ET.ParseError:
            continue
        names.update(element.attrib["name"] for element in root.findall(".//Animation")
                     if "name" in element.attrib)
    return sorted(names)


def inspect_package(root: Path, model_names: tuple[str, str]) -> dict[str, Any]:
    model_dir = root / "SimObjects" / "Airplanes" / "boom-overture" / "model"
    missing = [name for name in model_names if not (model_dir / name).exists()]
    if missing:
        raise FileNotFoundError(f"Missing model files below {model_dir}: {missing}")
    return {
        "root": str(root),
        "models": [model_summary(model_dir / name) for name in model_names],
        "xml_animation_names": animation_names(model_dir),
        "config_files": sorted(path.name for path in
                               (root / "SimObjects" / "Airplanes" / "boom-overture").glob("*.cfg")),
    }


def comparison(local: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    metrics = ("nodes", "meshes", "primitives", "triangles", "materials", "images", "animations")
    result: dict[str, Any] = {}
    for model_index, label in enumerate(("exterior", "interior")):
        local_model = local["models"][model_index]
        reference_model = reference["models"][model_index]
        result[label] = {
            metric: {
                "local": local_model[metric],
                "reference": reference_model[metric],
                "gap": reference_model[metric] - local_model[metric],
            }
            for metric in metrics
        }
    local_animations = set(local["xml_animation_names"])
    reference_animations = set(reference["xml_animation_names"])
    for model in local["models"]:
        local_animations.update(model["animation_names"])
    for model in reference["models"]:
        reference_animations.update(model["animation_names"])
    result["animation_names_only_in_reference"] = sorted(reference_animations - local_animations)
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, default=DEFAULT_LOCAL)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    local = inspect_package(args.local.resolve(), LOCAL_MODELS)
    reference = inspect_package(args.reference.resolve(), REFERENCE_MODELS)
    report = {
        "purpose": "Clean-room structural reference only; no external assets are copied.",
        "local": local,
        "reference": reference,
        "comparison": comparison(local, reference),
    }
    text = json.dumps(report, indent=2, allow_nan=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


if __name__ == "__main__":
    main()
