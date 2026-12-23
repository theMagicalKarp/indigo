"""Hand-written glTF documents shared by the tests."""

import base64
import json
import math
import struct

from indigo import gltf
from indigo.gltf import Gltf

FLOAT, USHORT, UBYTE = 5126, 5123, 5121


class Doc:
    """A glTF document under construction, one embedded buffer."""

    def __init__(self) -> None:
        self.buf = bytearray()
        self.d: dict = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": []}],
            "nodes": [],
            "meshes": [],
            "materials": [],
            "accessors": [],
            "bufferViews": [],
        }

    def acc(self, kind: str, values: list, ctype: int = FLOAT, **extra) -> int:
        fmt = {FLOAT: "f", USHORT: "H", UBYTE: "B"}[ctype]
        flat = [x for v in values for x in (v if isinstance(v, (tuple, list)) else (v,))]
        data = struct.pack(f"<{len(flat)}{fmt}", *flat)
        self.buf += bytes(-len(self.buf) % 4)
        self.d["bufferViews"].append(
            {"buffer": 0, "byteOffset": len(self.buf), "byteLength": len(data)}
        )
        self.buf += data
        a = {
            "bufferView": len(self.d["bufferViews"]) - 1,
            "componentType": ctype,
            "count": len(values),
            "type": kind,
            **extra,
        }
        self.d["accessors"].append(a)
        return len(self.d["accessors"]) - 1

    def mesh(self, positions: list, tris: list, material: int | None = None, **attrs) -> int:
        prim: dict = {
            "attributes": {"POSITION": self.acc("VEC3", positions), **attrs},
            "indices": self.acc("SCALAR", [i for t in tris for i in t], USHORT),
        }
        if material is not None:
            prim["material"] = material
        self.d["meshes"].append({"primitives": [prim]})
        return len(self.d["meshes"]) - 1

    def node(self, root: bool = True, **n) -> int:
        self.d["nodes"].append(n)
        k = len(self.d["nodes"]) - 1
        if root:
            self.d["scenes"][0]["nodes"].append(k)
        return k

    def gltf(self) -> Gltf:
        doc = dict(self.d)
        uri = "data:application/octet-stream;base64," + base64.b64encode(self.buf).decode()
        doc["buffers"] = [{"byteLength": len(self.buf), "uri": uri}]
        return gltf.parse(json.loads(json.dumps(doc)))


def floor(doc: Doc, half: float, y: float = 0.0, **prim) -> int:
    """A square facing +Y (glTF up), counter-clockwise seen from above."""
    pos = [(-half, y, -half), (-half, y, half), (half, y, half), (half, y, -half)]
    return doc.mesh(pos, [(0, 1, 2), (0, 2, 3)], **prim)


def level_doc() -> Doc:
    doc = Doc()
    doc.d["materials"] = [
        {"name": "Grass", "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1]}},
        {"name": "Hazard.001"},
        {"name": "Glass", "doubleSided": True, "extras": {"indigo_collide": False}},
    ]
    doc.node(name="Ground", mesh=floor(doc, 1.5, material=0))
    doc.node(name="Pool", mesh=floor(doc, 0.5, y=0.5, material=1), translation=[2, 0, 0])
    doc.node(name="Pane", mesh=floor(doc, 0.5, y=1.0, material=2))
    doc.node(name="Fence-col", mesh=floor(doc, 0.5, y=2.0))
    doc.node(name="spawn.001", rotation=[0, math.sin(math.pi / 4), 0, math.cos(math.pi / 4)])
    doc.node(name="Gem", extras={"indigo": "gem", "value": 5}, translation=[1, 0, -1])
    doc.node(name="Mark", translation=[0, 0, -3])
    return doc


def box_doc() -> Doc:
    """A unit cube standing on its origin (glTF +Y up), counter-clockwise outside."""
    doc = Doc()
    pos = [(x, y, z) for y in (0, 1) for z in (-0.5, 0.5) for x in (-0.5, 0.5)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (1, 5, 7, 3), (3, 7, 6, 2), (2, 6, 4, 0)]
    tris = [t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))]
    doc.node(name="Box", mesh=doc.mesh(pos, tris), extras={"indigo": "model"})
    doc.node(name="Spawn")
    return doc


def actor_doc(**extras) -> Doc:
    doc = box_doc()
    doc.node(name="Ground", mesh=floor(doc, 4.0))
    doc.node(name="P1", translation=[2, 0, 0])
    yaw = [0, math.sin(math.pi / 4), 0, math.cos(math.pi / 4)]  # +X turned to world +y
    doc.node(name="Walker", translation=[1, 0, 0], rotation=yaw,
             extras={"indigo": "actor", "type": 114, **extras})  # fmt: skip
    return doc


def sphere(doc: Doc, radius: float, rings: int = 8, segs: int = 16, **prim) -> int:
    """A latitude-longitude sphere round the origin, its vertex colours (COLOR_0)
    blending from blue at the bottom to white at the top (glTF +Y up)."""
    pos, cols = [], []
    for i in range(rings + 1):
        lat = math.pi * (i / rings - 0.5)
        for j in range(segs):
            lon = 2 * math.pi * j / segs
            ring, up = radius * math.cos(lat), radius * math.sin(lat)
            # rounded, so the poles' points coincide
            pos.append(tuple(round(c, 9) for c in (ring * math.cos(lon), up, ring * math.sin(lon))))
            t = i / rings
            cols.append((t, t, 1.0, 1.0))
    tris = []
    for i in range(rings):
        for j in range(segs):
            a, b = i * segs + j, i * segs + (j + 1) % segs
            c, d = a + segs, b + segs
            tris += [t for t in ((a, b, d), (a, d, c)) if len({pos[k] for k in t}) == 3]
    return doc.mesh(pos, tris, COLOR_0=doc.acc("VEC4", cols), **prim)
