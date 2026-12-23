"""glTF 2.0 reader: the scene graph, meshes, materials, images and animations.

Reads ``.gltf`` (JSON, buffers as data URIs or files beside it) and ``.glb``
(binary container). No dependencies: accessors are unpacked with ``struct``,
PNG images with ``synth.png``.

``Gltf.pose(anim, t)`` evaluates an animation at time ``t`` (seconds) into
node-local transforms and morph weights; ``Gltf.world(pose)`` gives every
node's world matrix and ``Gltf.mesh_tris(node, pose)`` a node's posed
triangles in world space (morph targets and skinning applied). Matrices are
4x4 row-major nested lists; points are 3-tuples of floats. All in glTF's
own frame (metres, +Y up): ``synth.gltf_import`` maps it onto the game's.
"""

from __future__ import annotations

import base64
import json
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path

from indigo import png
from indigo.binio import FormatError, expect

Vec = tuple[float, float, float]
Quat = tuple[float, float, float, float]  # x, y, z, w
Mat = list[list[float]]

GLB_MAGIC = 0x46546C67  # "glTF"
_COMPONENT = {5120: ("b", 127), 5121: ("B", 255), 5122: ("h", 32767), 5123: ("H", 65535),
              5125: ("I", 0), 5126: ("f", 0)}  # fmt: skip
_COUNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
MODE_TRIANGLES = 4
MODE_STRIP = 5
MODE_FAN = 6

IDENTITY: Mat = [[1.0 if r == c else 0.0 for c in range(4)] for r in range(4)]


# ---- matrices ----------------------------------------------------------------


def mat_mul(a: Mat, b: Mat) -> Mat:
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


def apply(m: Mat, p: Vec) -> Vec:
    x, y, z = p
    return (
        m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
        m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
        m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3],
    )


def compose(t: Vec, r: Quat, s: Vec) -> Mat:
    """translation * rotation * scale."""
    x, y, z, w = r
    rot = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    return [[rot[r_][c] * s[c] for c in range(3)] + [t[r_]] for r_ in range(3)] + [[0, 0, 0, 1]]


def invert(m: Mat) -> Mat:
    """Inverse of an affine matrix."""
    a = [row[:3] for row in m[:3]]
    det = (
        a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1])
        - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
        + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0])
    )
    expect(abs(det) > 1e-12, "singular node matrix")
    inv = [[0.0] * 3 for _ in range(3)]
    for r in range(3):
        for c in range(3):
            r1, r2 = (c + 1) % 3, (c + 2) % 3
            c1, c2 = (r + 1) % 3, (r + 2) % 3
            inv[r][c] = (a[r1][c1] * a[r2][c2] - a[r1][c2] * a[r2][c1]) / det
    t = [-sum(inv[r][k] * m[k][3] for k in range(3)) for r in range(3)]
    return [inv[r] + [t[r]] for r in range(3)] + [[0, 0, 0, 1]]


def _slerp(a: Quat, b: Quat, u: float) -> Quat:
    d = sum(x * y for x, y in zip(a, b, strict=True))
    if d < 0:
        b, d = (-b[0], -b[1], -b[2], -b[3]), -d
    if d > 0.9995:
        q = [x + (y - x) * u for x, y in zip(a, b, strict=True)]
    else:
        th = math.acos(d)
        s = math.sin(th)
        ka, kb = math.sin((1 - u) * th) / s, math.sin(u * th) / s
        q = [ka * x + kb * y for x, y in zip(a, b, strict=True)]
    n = math.sqrt(sum(x * x for x in q)) or 1.0
    return q[0] / n, q[1] / n, q[2] / n, q[3] / n


# ---- the document --------------------------------------------------------------


@dataclass
class Material:
    name: str
    color: tuple[float, float, float, float]  # baseColorFactor
    image: int | None  # images[] index of the base colour texture
    double_sided: bool
    extras: dict


@dataclass
class Primitive:
    positions: list[Vec]
    tris: list[tuple[int, int, int]]
    colors: list[tuple[float, float, float, float]] | None  # COLOR_0
    uvs: list[tuple[float, float]] | None  # TEXCOORD_0
    material: int | None
    targets: list[list[Vec]]  # morph target position deltas
    joints: list[tuple[int, int, int, int]] | None
    weights: list[tuple[float, float, float, float]] | None
    normals: list[Vec] | None = None  # NORMAL


@dataclass
class Node:
    name: str
    children: list[int]
    mesh: int | None
    skin: int | None
    matrix: Mat | None  # an explicit matrix (never animated); else TRS
    translation: Vec
    rotation: Quat
    scale: Vec
    weights: list[float] | None
    extras: dict


@dataclass
class Channel:
    node: int
    path: str  # translation / rotation / scale / weights
    times: list[float]
    values: list[tuple[float, ...]]  # CUBICSPLINE: (in tangent, value, out tangent) triples
    interpolation: str


@dataclass
class Animation:
    name: str
    channels: list[Channel]

    @property
    def duration(self) -> float:
        return max((c.times[-1] for c in self.channels if c.times), default=0.0)

    def times(self) -> list[float]:
        """Every keyframe time of every channel, sorted."""
        return sorted({t for c in self.channels for t in c.times})


@dataclass
class Skin:
    joints: list[int]
    inverse_bind: list[Mat]


@dataclass
class Pose:
    """Node-local transforms (and morph weights) at one instant."""

    local: dict[int, Mat] = field(default_factory=dict)
    weights: dict[int, list[float]] = field(default_factory=dict)


@dataclass
class Gltf:
    nodes: list[Node]
    meshes: list[tuple[str, list[Primitive], list[float] | None]]  # name, prims, weights
    materials: list[Material]
    images: list[tuple[int, int, list[png.Rgba]] | None]  # None: not a PNG
    animations: list[Animation]
    skins: list[Skin]
    scene: list[int]  # root nodes
    extras: dict  # the scene's extras

    def node(self, name: str) -> int:
        """The index of the node called ``name``."""
        for k, n in enumerate(self.nodes):
            if n.name == name:
                return k
        raise FormatError(f"glTF has no node {name!r}")

    def animation(self, name: str) -> Animation:
        for a in self.animations:
            if a.name == name:
                return a
        raise FormatError(f"glTF has no animation {name!r}")

    def parents(self) -> dict[int, int]:
        return {c: k for k, n in enumerate(self.nodes) for c in n.children}

    def pose(self, anim: Animation | None = None, t: float = 0.0) -> Pose:
        """Every node's local transform at ``t`` (rest pose without ``anim``)."""
        p = Pose()
        trs: dict[int, list] = {}
        for k, n in enumerate(self.nodes):
            if n.weights is not None:
                p.weights[k] = list(n.weights)
            elif n.mesh is not None and self.meshes[n.mesh][2] is not None:
                p.weights[k] = list(self.meshes[n.mesh][2] or [])
            trs[k] = [n.translation, n.rotation, n.scale]
        for c in anim.channels if anim else []:
            v = _sample(c, t)
            if c.path == "weights":
                p.weights[c.node] = list(v)
            else:
                idx = ("translation", "rotation", "scale").index(c.path)
                trs[c.node][idx] = tuple(v)
        for k, n in enumerate(self.nodes):
            p.local[k] = n.matrix if n.matrix is not None else compose(*trs[k])
        return p

    def pose_at(self, t: float) -> Pose:
        """Every node's at ``t`` with all the animations playing together."""
        channels = [c for a in self.animations for c in a.channels]
        return self.pose(Animation("", channels), t)

    def world(self, pose: Pose | None = None) -> dict[int, Mat]:
        pose = pose or self.pose()
        out: dict[int, Mat] = {}

        def walk(k: int, parent: Mat) -> None:
            out[k] = mat_mul(parent, pose.local[k])
            for c in self.nodes[k].children:
                walk(c, out[k])

        for root in self.scene:
            walk(root, IDENTITY)
        return out

    def scene_nodes(self) -> list[int]:
        """Nodes of the scene, depth first."""
        out: list[int] = []

        def walk(k: int) -> None:
            out.append(k)
            for c in self.nodes[k].children:
                walk(c)

        for root in self.scene:
            walk(root)
        return out

    def posed_positions(
        self, node: int, prim: Primitive, pose: Pose, world: dict[int, Mat]
    ) -> list[Vec]:
        """A primitive's vertices in world space: morph targets, then the skin
        (joint matrices) or the node's own world matrix."""
        weights = pose.weights.get(node, [])
        pos = list(prim.positions)
        for w, target in zip(weights, prim.targets, strict=False):
            if w:
                pos = [
                    (p[0] + w * d[0], p[1] + w * d[1], p[2] + w * d[2])
                    for p, d in zip(pos, target, strict=True)
                ]
        n = self.nodes[node]
        if n.skin is None or prim.joints is None or prim.weights is None:
            m = world[node]
            return [apply(m, p) for p in pos]
        skin = self.skins[n.skin]
        mats = [mat_mul(world[j], ib) for j, ib in zip(skin.joints, skin.inverse_bind, strict=True)]
        out = []
        for p, js, ws in zip(pos, prim.joints, prim.weights, strict=True):
            acc = [0.0, 0.0, 0.0]
            total = sum(ws) or 1.0
            for j, w in zip(js, ws, strict=True):
                if w:
                    q = apply(mats[j], p)
                    for a in range(3):
                        acc[a] += q[a] * w / total
            out.append((acc[0], acc[1], acc[2]))
        return out


def _sample(c: Channel, t: float) -> tuple[float, ...]:
    ts = c.times
    cubic = c.interpolation == "CUBICSPLINE"

    def value(k: int) -> tuple[float, ...]:
        return c.values[3 * k + 1] if cubic else c.values[k]

    if t <= ts[0]:
        return value(0)
    if t >= ts[-1]:
        return value(len(ts) - 1)
    k = max(i for i in range(len(ts)) if ts[i] <= t)
    dt = ts[k + 1] - ts[k]
    u = (t - ts[k]) / dt if dt else 0.0
    if c.interpolation == "STEP":
        return value(k)
    if cubic:
        p0, m0 = c.values[3 * k + 1], c.values[3 * k + 2]
        p1, m1 = c.values[3 * (k + 1) + 1], c.values[3 * (k + 1)]
        u2, u3 = u * u, u * u * u
        h = (2 * u3 - 3 * u2 + 1, u3 - 2 * u2 + u, -2 * u3 + 3 * u2, u3 - u2)
        v = tuple(
            h[0] * a + h[1] * dt * b + h[2] * c_ + h[3] * dt * d
            for a, b, c_, d in zip(p0, m0, p1, m1, strict=True)
        )
        if c.path == "rotation":
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            v = tuple(x / n for x in v)
        return v
    a, b = value(k), value(k + 1)
    if c.path == "rotation":
        return _slerp((a[0], a[1], a[2], a[3]), (b[0], b[1], b[2], b[3]), u)
    return tuple(x + (y - x) * u for x, y in zip(a, b, strict=True))


# ---- loading -------------------------------------------------------------------


def load(path: Path) -> Gltf:
    """The document at ``path`` (.gltf or .glb); a missing, broken or half-written
    file, or one beside it, is a FormatError."""
    try:
        data = path.read_bytes()
        if data[:4] == struct.pack("<I", GLB_MAGIC):
            doc, glb = _split_glb(data)
        else:
            doc, glb = _json(path, data), None
        return parse(doc, glb, path.parent)
    except FormatError:
        raise
    except (OSError, ValueError, LookupError, struct.error) as e:
        raise FormatError(f"{path}: {e}") from e


def _json(path: Path, data: bytes) -> dict:
    try:
        return json.loads(data)
    except ValueError as e:
        raise FormatError(f"{path}: not glTF JSON ({e})") from e


def _split_glb(data: bytes) -> tuple[dict, bytes | None]:
    _, version, length = struct.unpack_from("<III", data)
    expect(version == 2, f"GLB version {version}")
    p, doc, binary = 12, None, None
    while p < min(length, len(data)):
        n, kind = struct.unpack_from("<II", data, p)
        body = data[p + 8 : p + 8 + n]
        if kind == 0x4E4F534A:  # JSON
            doc = json.loads(body)
        elif kind == 0x004E4942:  # BIN
            binary = body
        p += 8 + n
    if doc is None:
        raise FormatError("GLB without a JSON chunk")
    return doc, binary


def _uri(uri: str, base: Path) -> bytes:
    if uri.startswith("data:"):
        return base64.b64decode(uri.split(",", 1)[1])
    return (base / uri).read_bytes()


def parse(doc: dict, glb: bytes | None = None, base: Path = Path(".")) -> Gltf:
    expect(str(doc.get("asset", {}).get("version", "")).startswith("2"), "not glTF 2.0")
    for ext in doc.get("extensionsRequired", []):
        raise FormatError(f"glTF extension {ext} is required but not supported")
    buffers = []
    for k, b in enumerate(doc.get("buffers", [])):
        if "uri" in b:
            buffers.append(_uri(b["uri"], base))
        else:
            expect(k == 0 and glb is not None, "buffer without a uri outside a GLB")
            buffers.append(glb or b"")
    views = doc.get("bufferViews", [])

    def view(k: int) -> tuple[bytes, int]:
        v = views[k]
        buf = buffers[v["buffer"]]
        o = v.get("byteOffset", 0)
        return buf[o : o + v["byteLength"]], v.get("byteStride", 0)

    accessors = doc.get("accessors", [])

    def acc(k: int) -> list[tuple[float, ...]]:
        a = accessors[k]
        fmt, norm = _COMPONENT[a["componentType"]]
        n = _COUNT[a["type"]]
        size = struct.calcsize("<" + fmt)
        expect("sparse" not in a, "sparse accessors are not supported")
        if "bufferView" not in a:
            return [(0.0,) * n] * a["count"]
        data, stride = view(a["bufferView"])
        stride = stride or size * n
        o = a.get("byteOffset", 0)
        out = []
        for i in range(a["count"]):
            vals = struct.unpack_from(f"<{n}{fmt}", data, o + i * stride)
            if a.get("normalized") and norm:
                vals = tuple(max(v / norm, -1.0) for v in vals)
            out.append(vals)
        return out

    def ints(k: int) -> list[int]:
        return [int(v[0]) for v in acc(k)]

    images: list[tuple[int, int, list[png.Rgba]] | None] = []
    for im in doc.get("images", []):
        raw = _uri(im["uri"], base) if "uri" in im else view(im["bufferView"])[0]
        images.append(png.decode(raw) if raw[:8] == png.SIGNATURE else None)
    textures = doc.get("textures", [])
    materials = []
    for k, m in enumerate(doc.get("materials", [])):
        pbr = m.get("pbrMetallicRoughness", {})
        tex = pbr.get("baseColorTexture")
        image = textures[tex["index"]].get("source") if tex else None
        color = tuple(pbr.get("baseColorFactor", (1.0, 1.0, 1.0, 1.0)))
        materials.append(
            Material(
                m.get("name", f"material{k}"),
                (color[0], color[1], color[2], color[3]),
                image,
                bool(m.get("doubleSided")),
                m.get("extras") or {},
            )
        )
    meshes = []
    for k, m in enumerate(doc.get("meshes", [])):
        prims = []
        for p in m["primitives"]:
            at = p["attributes"]
            pos = [(v[0], v[1], v[2]) for v in acc(at["POSITION"])]
            idx = ints(p["indices"]) if "indices" in p else list(range(len(pos)))
            prims.append(
                Primitive(
                    pos,
                    _triangles(idx, p.get("mode", MODE_TRIANGLES)),
                    [(c[0], c[1], c[2], c[3] if len(c) > 3 else 1.0) for c in acc(at["COLOR_0"])]
                    if "COLOR_0" in at
                    else None,
                    [(v[0], v[1]) for v in acc(at["TEXCOORD_0"])] if "TEXCOORD_0" in at else None,
                    p.get("material"),
                    [[(v[0], v[1], v[2]) for v in acc(t["POSITION"])] for t in p.get("targets", [])
                     if "POSITION" in t],
                    [(int(v[0]), int(v[1]), int(v[2]), int(v[3])) for v in acc(at["JOINTS_0"])]
                    if "JOINTS_0" in at
                    else None,
                    [(v[0], v[1], v[2], v[3]) for v in acc(at["WEIGHTS_0"])]
                    if "WEIGHTS_0" in at
                    else None,
                    [(v[0], v[1], v[2]) for v in acc(at["NORMAL"])] if "NORMAL" in at else None,
                )
            )  # fmt: skip
        meshes.append((m.get("name", f"mesh{k}"), prims, m.get("weights")))
    nodes = []
    for k, n in enumerate(doc.get("nodes", [])):
        mat = None
        if "matrix" in n:
            v = n["matrix"]  # column-major
            mat = [[v[c * 4 + r] for c in range(4)] for r in range(4)]
        t = n.get("translation", (0.0, 0.0, 0.0))
        r = n.get("rotation", (0.0, 0.0, 0.0, 1.0))
        s = n.get("scale", (1.0, 1.0, 1.0))
        nodes.append(
            Node(
                n.get("name", f"node{k}"),
                list(n.get("children", [])),
                n.get("mesh"),
                n.get("skin"),
                mat,
                (t[0], t[1], t[2]),
                (r[0], r[1], r[2], r[3]),
                (s[0], s[1], s[2]),
                n.get("weights"),
                n.get("extras") or {},
            )
        )
    skins = []
    for s in doc.get("skins", []):
        if "inverseBindMatrices" in s:
            ibs = [[[v[c * 4 + r] for c in range(4)] for r in range(4)]
                   for v in acc(s["inverseBindMatrices"])]  # fmt: skip
        else:
            ibs = [IDENTITY] * len(s["joints"])
        skins.append(Skin(list(s["joints"]), ibs))
    animations = []
    for k, a in enumerate(doc.get("animations", [])):
        chans = []
        for c in a["channels"]:
            tgt = c["target"]
            if "node" not in tgt:
                continue
            smp = a["samplers"][c["sampler"]]
            times = [v[0] for v in acc(smp["input"])]
            values = acc(smp["output"])
            interp = smp.get("interpolation", "LINEAR")
            if tgt["path"] == "weights":  # one flat scalar list: split per key (and tangent)
                groups = len(times) * (3 if interp == "CUBICSPLINE" else 1)
                per = len(values) // groups
                values = [
                    tuple(v[0] for v in values[i * per : (i + 1) * per]) for i in range(groups)
                ]
            chans.append(Channel(tgt["node"], tgt["path"], times, values, interp))
        animations.append(Animation(a.get("name", f"animation{k}"), chans))
    scenes = doc.get("scenes", [{"nodes": list(range(len(nodes)))}])
    scene = scenes[doc.get("scene", 0)]
    return Gltf(
        nodes,
        meshes,
        materials,
        images,
        animations,
        skins,
        list(scene.get("nodes", [])),
        scene.get("extras") or {},
    )


def _triangles(idx: list[int], mode: int) -> list[tuple[int, int, int]]:
    if mode == MODE_TRIANGLES:
        return [(idx[k], idx[k + 1], idx[k + 2]) for k in range(0, len(idx) - 2, 3)]
    if mode == MODE_STRIP:
        return [
            (idx[k], idx[k + 1], idx[k + 2]) if k % 2 == 0 else (idx[k + 1], idx[k], idx[k + 2])
            for k in range(len(idx) - 2)
        ]
    if mode == MODE_FAN:
        return [(idx[0], idx[k], idx[k + 1]) for k in range(1, len(idx) - 1)]
    raise FormatError(f"glTF primitive mode {mode} (points/lines) has no faces")
