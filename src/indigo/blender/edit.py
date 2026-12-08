"""Blender startup script for ``indigo edit``: runs inside Blender.

    blender --python edit.py -- <scene.gltf> [--export-to <scene.gltf>]

Opens an empty scene, imports the glTF and registers "Export to indigo"
(File > Export, and the 3D view's sidebar tab "indigo"), which writes the
scene back to the same path with the settings the importer needs: glTF
Separate (textures under ``textures/``), +Y up, custom properties, modifiers
applied, every action exported. Nothing depends on a preset in the user's
Blender config. With ``--export-to`` (and ``--background``) it exports at
once and quits: a round trip for testing.
"""

from __future__ import annotations

import sys
from pathlib import Path

import bpy

ARGS = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
TARGET = Path(ARGS[0]).resolve() if ARGS else None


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


class INDIGO_OT_export(bpy.types.Operator):
    """Write the scene back to its indigo glTF (glTF Separate, custom properties)"""

    bl_idname = "indigo.export"
    bl_label = "Export to indigo"

    def execute(self, context):
        if TARGET is None:
            self.report({"ERROR"}, "no target: start Blender through `indigo edit`")
            return {"CANCELLED"}
        export(TARGET)
        self.report({"INFO"}, f"exported {TARGET}")
        return {"FINISHED"}


class INDIGO_PT_panel(bpy.types.Panel):
    bl_label = "indigo"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "indigo"

    def draw(self, context):
        self.layout.label(text=TARGET.parent.name if TARGET else "no level")
        self.layout.operator(INDIGO_OT_export.bl_idname, icon="EXPORT")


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


def main() -> None:
    if TARGET is None:
        raise SystemExit("edit.py: pass the level's .gltf after --")
    bpy.ops.wm.read_homefile(use_empty=True)
    if TARGET.is_file():
        bpy.ops.import_scene.gltf(filepath=str(TARGET))
    else:
        new_level()
    bpy.utils.register_class(INDIGO_OT_export)
    bpy.utils.register_class(INDIGO_PT_panel)
    bpy.types.TOPBAR_MT_file_export.append(menu)
    if "--export-to" in ARGS:
        export(Path(ARGS[ARGS.index("--export-to") + 1]).resolve())
        bpy.ops.wm.quit_blender()


main()
