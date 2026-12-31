"""Blender startup script for ``indigo edit``: runs inside Blender.

    blender --python edit.py -- <scene.gltf> [--schema <schema.json>]
                                 [--export-to <scene.gltf>] [--check]

Opens an empty scene, imports the glTF and registers "Export to indigo"
(File > Export, and the 3D view's sidebar tab "indigo"), which writes the
scene back to the same path with the settings the importer needs: glTF
Separate (textures under ``textures/``), +Y up, custom properties, modifiers
applied, every action exported. Nothing depends on a preset in the user's
Blender config. With ``--export-to`` (and ``--background``) it exports at
once and quits: a round trip for testing.

With ``--schema`` (``conventions.schema()``, which ``indigo edit`` writes)
the sidebar also edits the active object's role and the active material's
ground as dropdowns, and "Check scene" lists custom properties the importer
would reject or ignore (unknown keys, wrong types, values out of range); export
runs the same check. ``--check`` (with ``--background``) prints it and quits.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy

ARGS = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
TARGET = Path(ARGS[0]).resolve() if ARGS else None
SCHEMA = (
    json.loads(Path(ARGS[ARGS.index("--schema") + 1]).read_text()) if "--schema" in ARGS else None
)
PROBLEMS: list[str] = []  # the last check's


def export(path: Path) -> None:
    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLTF_SEPARATE",
        export_texture_dir="textures",
        export_image_format="AUTO",
        export_extras=True,
        export_yup=True,
        export_apply=True,
        export_animations=True,
        export_animation_mode="ACTIONS",
        export_force_sampling=False,
        export_cameras=False,
        export_lights=False,
        use_selection=False,
        use_visible=False,
    )
    _strip_addon_groups(path)


def _strip_addon_groups(path: Path) -> None:
    """Drop add-ons' property groups (Poliigon's ``poliigon_props``) from the
    glTF's extras: Blender exports them as objects, and no indigo property is
    one. Rewritten in the exporter's own format, so nothing else changes."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    changed = False
    for key in ("scenes", "nodes", "materials", "meshes"):
        for item in doc.get(key, []):
            extras = item.get("extras")
            if not isinstance(extras, dict):
                continue
            groups = [k for k, v in extras.items() if isinstance(v, dict)]
            for k in groups:
                del extras[k]
            if groups and not extras:
                del item["extras"]
            changed |= bool(groups)
    if changed:
        text = json.dumps(doc, indent="\t", separators=(",", ":"), ensure_ascii=False)
        path.write_text(text + "\n", encoding="utf-8")


# ---- checking against the schema -------------------------------------------------


def _plain(v):
    """A custom property's value as plain Python (ID arrays as lists)."""
    return v.to_list() if hasattr(v, "to_list") else v


def _addon_group(v) -> bool:
    """An add-on's property group (Poliigon's ``poliigon_props``), which export drops."""
    return hasattr(v, "to_dict")


def _type_ok(v, type_: str) -> bool:
    is_int = isinstance(v, int) and not isinstance(v, bool)
    if type_ == "int":
        return is_int
    if type_ == "float":
        return is_int or isinstance(v, float)
    if type_ == "bool":
        return isinstance(v, bool) or v in (0, 1)
    if type_ == "string":
        return isinstance(v, str)
    if type_ == "string or int":
        return isinstance(v, str) or is_int
    if type_ == "names":
        return isinstance(v, str) or (isinstance(v, list) and all(isinstance(x, str) for x in v))
    if type_.startswith("int["):
        n = type_[4:-1]
        ints = isinstance(v, list) and all(isinstance(x, int) for x in v)
        return ints and (not n or len(v) == int(n))
    return True


def _check_props(what: str, extras: dict, props: list[dict], problems: list[str]) -> None:
    for p in props:
        if p["key"] not in extras:
            continue
        v = _plain(extras[p["key"]])
        if not _type_ok(v, p["type"]):
            problems.append(f"{what}: {p['key']} = {v!r} is not {p['type']}")
        elif p["values"] and isinstance(v, str | int) and p["type"] != "string or int":
            if v not in p["values"]:
                problems.append(f"{what}: {p['key']} = {v!r}: one of {p['values']}")


def _base_name(name: str) -> str:
    head, dot, tail = name.rpartition(".")
    return (head if dot and tail.isdigit() else name).lower()


def role_of(ob) -> str | None:
    """The object's role: its ``indigo`` property, or what its name implies."""
    if "indigo" in ob:
        return str(ob["indigo"])
    mesh = ob.type == "MESH"
    base = _base_name(ob.name)
    roles = [r for r in SCHEMA["roles"] if r["mesh"] == mesh]
    for r in roles:
        if any(base.startswith(p) for p in r["prefixes"]) or any(
            base.endswith(s) for s in r["suffixes"]
        ):
            return r["value"]
    return next(r["value"] for r in roles if r["other"])


def _ground(mat) -> object:
    g = mat.get("indigo_ground")
    if g is None:
        base = _base_name(mat.name)
        return next((p for p in SCHEMA["ground_prefixes"] if base.startswith(p)), None)
    return _plain(g)


def _has_image(mat) -> bool:
    """Whether ``mat``'s nodes sample an image (the exporter's base-colour texture)."""
    nodes = mat.node_tree.nodes if mat.node_tree else []
    return any(n.type == "TEX_IMAGE" and n.image is not None for n in nodes)


def check_scene(scene) -> list[str]:
    """What the importer would reject, or silently ignore, in ``scene``."""
    sc = SCHEMA["scopes"]
    out: list[str] = []
    known = {p["key"] for p in sc["scene"]}
    for k in scene.keys():
        if k.startswith("indigo") and k not in known:
            out.append(f"scene: unknown property {k}")
    _check_props("scene", scene, sc["scene"], out)
    obj_keys = {p["key"] for p in sc["object"]}
    actor_keys = {p["key"] for p in sc["actor"] + SCHEMA["fields"]} | {"indigo"}
    hazard_users: dict[str, list[str]] = {}
    for ob in scene.objects:
        what = f"object {ob.name!r}"
        if ob.type not in ("MESH", "EMPTY"):
            continue
        role = role_of(ob)
        values = [r["value"] for r in SCHEMA["roles"] if r["value"]]
        if "indigo" in ob and role not in values:
            out.append(f"{what}: unknown role {role!r} (one of {values})")
            continue
        for k in ob.keys():
            if k.startswith("indigo") and k not in obj_keys:
                out.append(f"{what}: unknown property {k}")
        _check_props(what, ob, sc["object"], out)
        if role == "actor":
            if "type" not in ob:
                out.append(f"{what}: an actor needs a type")
            keys = {k for k in ob.keys() if not _addon_group(ob[k])}
            unknown = sorted(keys - actor_keys - {"_RNA_UI"})
            if unknown:
                out.append(f"{what}: unknown actor properties {unknown}")
            _check_props(what, ob, sc["actor"] + SCHEMA["fields"], out)
        if role == "portal" and "level" not in ob:
            out.append(f"{what}: a portal needs a level (the level id it leads to)")
        if role == "sky" and ob.type != "MESH":
            out.append(f"{what}: a sky must be a mesh (its vertices' directions from the origin)")
        if role == "sky" and ob.type == "MESH":
            for slot in ob.material_slots:
                if slot.material is not None and _has_image(slot.material):
                    out.append(f"{what}: material {slot.material.name!r} has an image "
                               "texture; a sky draws its vertex colours only")  # fmt: skip
        if ob.type == "MESH":
            for slot in ob.material_slots:
                if slot.material is not None and _ground(slot.material) is not None:
                    hazard_users.setdefault(slot.material.name, []).append(role or "")
    for mat in bpy.data.materials:
        what = f"material {mat.name!r}"
        for k in mat.keys():
            if k.startswith("indigo") and k not in {p["key"] for p in sc["material"]}:
                out.append(f"{what}: unknown property {k}")
        _check_props(what, mat, sc["material"], out)
        ground = _ground(mat)
        if isinstance(ground, str) and ground not in SCHEMA["grounds"]:
            out.append(f"{what}: unknown ground {ground!r} (one of {list(SCHEMA['grounds'])})")
        if ground == "hazard" and "indigo_trigger_data" in mat:
            data = _plain(mat["indigo_trigger_data"])
            if not isinstance(data, list) or len(data) != 2:
                out.append(f"{what}: hazard data is [instant death, kind], not {data!r}")
            elif isinstance(data[1], int) and not 0 <= data[1] < SCHEMA["hazard_kinds"]:
                out.append(f"{what}: hazard kind {data[1]}: 0..{SCHEMA['hazard_kinds'] - 1}")
        if ground is not None:
            if not mat.get("indigo_collide", True):
                out.append(f"{what}: ground {ground!r} on a material that is not solid: no effect")
            if "render" in hazard_users.get(mat.name, []):
                out.append(f"{what}: ground {ground!r} on a render-only object: no effect there")
    return out


# ---- sidebar dropdowns ------------------------------------------------------------


def _enum(owner, key: str, items: list[str]) -> int:
    v = owner.get(key)
    return items.index(v) if isinstance(v, str) and v in items else 0


def role_items() -> list[str]:
    return [""] + [r["value"] for r in SCHEMA["roles"] if r["value"]]


def _get_role(ob) -> int:
    return _enum(ob, "indigo", role_items())


def _set_role(ob, i: int) -> None:
    if i == 0:
        ob.pop("indigo", None)
    else:
        ob["indigo"] = role_items()[i]


def ground_items() -> list[str]:
    return [""] + list(SCHEMA["grounds"])


def _get_ground(mat) -> int:
    return _enum(mat, "indigo_ground", ground_items())


def _set_ground(mat, i: int) -> None:
    if i == 0:
        mat.pop("indigo_ground", None)
    else:
        mat["indigo_ground"] = ground_items()[i]


def _flag(key: str):
    """A material toggle backed by a custom property that defaults to true
    (only a false one is stored)."""

    def get(mat) -> bool:
        return bool(mat.get(key, True))

    def set_(mat, v: bool) -> None:
        if v:
            mat.pop(key, None)
        else:
            mat[key] = False

    return get, set_


def register_props() -> None:
    by_value = {r["value"]: r["becomes"] for r in SCHEMA["roles"]}
    bpy.types.Object.indigo_role = bpy.props.EnumProperty(
        name="Role",
        items=[(v or "NONE", v or "(by name)", by_value.get(v or None, "")) for v in role_items()],
        get=_get_role,
        set=_set_role,
    )
    bpy.types.Material.indigo_ground_kind = bpy.props.EnumProperty(
        name="Ground",
        items=[(g or "NONE", g or "(none)", "") for g in ground_items()],
        get=_get_ground,
        set=_set_ground,
    )
    for attr, key, label in (("indigo_solid", "indigo_collide", "Solid"),
                             ("indigo_drawn", "indigo_render", "Drawn")):  # fmt: skip
        get, set_ = _flag(key)
        setattr(bpy.types.Material, attr, bpy.props.BoolProperty(name=label, get=get, set=set_))


# ---- operators and the panel ------------------------------------------------------


class INDIGO_OT_export(bpy.types.Operator):
    """Write the scene back to its indigo glTF (glTF Separate, custom properties)"""

    bl_idname = "indigo.export"
    bl_label = "Export to indigo"

    def execute(self, context):
        if TARGET is None:
            self.report({"ERROR"}, "no target: start Blender through `indigo edit`")
            return {"CANCELLED"}
        export(TARGET)
        if SCHEMA is not None:
            PROBLEMS[:] = check_scene(context.scene)
            if PROBLEMS:
                self.report(
                    {"WARNING"}, f"exported {TARGET}; {len(PROBLEMS)} problem(s), see sidebar"
                )
                return {"FINISHED"}
        self.report({"INFO"}, f"exported {TARGET}")
        return {"FINISHED"}


class INDIGO_OT_check(bpy.types.Operator):
    """List custom properties the indigo importer would reject or ignore"""

    bl_idname = "indigo.check"
    bl_label = "Check scene"

    def execute(self, context):
        if SCHEMA is None:
            self.report({"ERROR"}, "no schema: start Blender through `indigo edit`")
            return {"CANCELLED"}
        PROBLEMS[:] = check_scene(context.scene)
        level = "WARNING" if PROBLEMS else "INFO"
        self.report({level}, f"{len(PROBLEMS)} problem(s)" if PROBLEMS else "no problems")
        return {"FINISHED"}


class INDIGO_PT_panel(bpy.types.Panel):
    bl_label = "indigo"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "indigo"

    def draw(self, context):
        layout = self.layout
        layout.label(text=TARGET.parent.name if TARGET else "no level")
        layout.operator(INDIGO_OT_export.bl_idname, icon="EXPORT")
        if SCHEMA is None:
            return
        ob = context.active_object
        if ob is not None and ob.type in ("MESH", "EMPTY"):
            box = layout.box()
            box.label(text=ob.name, icon="OBJECT_DATA")
            box.prop(ob, "indigo_role")
            if "indigo" not in ob:
                box.label(text=f"by name: {role_of(ob) or 'world geometry'}")
            mat = ob.active_material
            if mat is not None and ob.type == "MESH":
                box = layout.box()
                box.label(text=mat.name, icon="MATERIAL")
                box.prop(mat, "indigo_ground_kind")
                ground = _ground(mat)
                if ground is not None and "indigo_ground" not in mat:
                    box.label(text=f"by name: {ground}")
                elif isinstance(ground, int):
                    box.label(text=f"trigger type {ground}")
                row = box.row()
                row.prop(mat, "indigo_solid")
                row.prop(mat, "indigo_drawn")
        layout.operator(INDIGO_OT_check.bl_idname, icon="CHECKMARK")
        for p in PROBLEMS:
            layout.label(text=p, icon="ERROR")


def menu(self, context):
    self.layout.operator(INDIGO_OT_export.bl_idname)


def new_level() -> None:
    """A starting point: the host level, a sky colour, a 16 m ground of 2 m
    tiles and the spawn point at its centre."""
    scene = bpy.context.scene
    scene["indigo_level"] = 10
    scene["indigo_sky"] = [110, 150, 210]
    n, tile = 8, 2.0
    half = n * tile / 2
    verts = [(-half + i * tile, -half + j * tile, 0.0) for j in range(n + 1) for i in range(n + 1)]
    w = n + 1
    faces = [(j * w + i, j * w + i + 1, (j + 1) * w + i + 1, (j + 1) * w + i)
             for j in range(n) for i in range(n)]  # fmt: skip
    me = bpy.data.meshes.new("Ground")
    me.from_pydata(verts, [], faces)
    mat = bpy.data.materials.new("Ground")
    mat.use_backface_culling = True
    mat.use_nodes = True  # Blender 4 starts a new material without its node tree
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.3, 0.6, 0.25, 1)
    me.materials.append(mat)
    ground = bpy.data.objects.new("Ground", me)
    spawn = bpy.data.objects.new("Spawn", None)
    spawn.empty_display_type = "ARROWS"  # the player faces the empty's +X
    spawn["indigo"] = "spawn"
    for ob in (ground, spawn):
        scene.collection.objects.link(ob)


def setup() -> None:
    if TARGET.is_file():
        bpy.ops.import_scene.gltf(filepath=str(TARGET))
    else:
        new_level()
    bpy.utils.register_class(INDIGO_OT_export)
    bpy.utils.register_class(INDIGO_OT_check)
    bpy.utils.register_class(INDIGO_PT_panel)
    bpy.types.TOPBAR_MT_file_export.append(menu)
    if SCHEMA is not None:
        register_props()
    if "--check" in ARGS:
        for p in check_scene(bpy.context.scene):
            print(f"indigo check: {p}")
    if "--export-to" in ARGS:
        export(Path(ARGS[ARGS.index("--export-to") + 1]).resolve())
    if "--check" in ARGS or "--export-to" in ARGS:
        bpy.ops.wm.quit_blender()


def main() -> None:
    if TARGET is None:
        raise SystemExit("edit.py: pass the level's .gltf after --")
    if "--check" in ARGS and SCHEMA is None:
        raise SystemExit("edit.py: --check needs --schema")
    bpy.ops.wm.read_homefile(use_empty=True)
    # With a UI, reloading the home file leaves this script's context without
    # a window (so no scene, view layer or active object), which importing an
    # armature and exporting both need.
    windows = bpy.context.window_manager.windows
    with bpy.context.temp_override(window=windows[0] if windows else None):
        setup()


main()
