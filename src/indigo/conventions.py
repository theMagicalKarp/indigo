"""The Blender conventions: every custom property and object name a scene's
importer reads, declared once.

    role = conventions.ROLE.get(node.extras)      # the value, or its default
    conventions.by_scope(conventions.MATERIAL)    # every material property

The importer (``gltf_import``, ``model_assets``, ``player_asset``) reads its
keys, defaults and name fallbacks from here. ``update_readme`` writes the
reference tables into ``assets/README.md`` between ``<!-- BEGIN
conventions:<table> -->`` / ``<!-- END ... -->`` markers, leaving the prose
around them (``indigo docs``; a test fails while they are stale), and
``schema()`` is what ``indigo edit``'s Blender add-on validates against.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from indigo import actor_kinds, archive, game
from indigo.builder import (
    ACTOR_DEFAULTS,
    GEM_TYPES,
    HOST_LEVEL,
    LEVEL_TEXTURES,
    TRIGGER_CHARGE_HOLD,
    TRIGGER_HAZARD,
    Level,
)
from indigo.geom import player as geom_player

Vec3 = tuple[int, int, int]

SCALE = 1024  # world units per metre
ORIGIN: Vec3 = (0x10000, 0x10000, 0x2000)  # where the glTF origin lands

SCENE, OBJECT, ACTOR, MATERIAL = "scene", "object", "actor", "material"
SCOPES = (SCENE, OBJECT, ACTOR, MATERIAL)


@dataclass(frozen=True)
class Prop:
    """One custom property. ``type`` is as the README shows it: ``int``,
    ``float``, ``string``, ``bool``, ``int[3]`` (a 3-long array), ``int[]``
    (an array) or ``names`` (a list of names or one comma-separated string)."""

    scope: str
    key: str
    type: str
    doc: str
    default: Any = None  # what an absent property means (None: nothing, or required)
    values: tuple = ()  # the allowed values (empty: any of the type)
    fallback: str = ""  # what stands in for it when absent, for the docs

    def get(self, extras: Mapping[str, Any]) -> Any:
        return extras.get(self.key, self.default)


# ---- objects ---------------------------------------------------------------------


@dataclass(frozen=True)
class Role:
    """A value of an object's ``indigo`` property, and the names that imply it
    (case-insensitive, Blender's ``.001`` suffixes ignored)."""

    value: str | None  # None: no role, plain world geometry
    mesh: bool  # a mesh object (else an empty)
    becomes: str
    prefixes: tuple[str, ...] = ()
    suffixes: tuple[str, ...] = ()
    other: bool = False  # every other object of its kind without a role

    def named(self, base: str) -> bool:
        return any(base.startswith(p) for p in self.prefixes) or any(
            base.endswith(s) for s in self.suffixes
        )


ROLES = (
    Role(None, True, "world geometry: drawn and solid", other=True),
    Role("render", True, "drawn, not solid", suffixes=("-nocol", "_nocol")),
    Role("collision", True, "solid, not drawn", suffixes=("-col", "_col")),
    Role("model", True, "an actor model (not world geometry), named by actors"),
    Role(
        "spawn",
        False,
        "the player's start, standing here facing the empty's +X",
        prefixes=("spawn",),
    ),  # fmt: skip
    Role("gem", False, "a gem on the floor here, worth its `value`", prefixes=("gem",)),
    Role("actor", False, "an actor (below)"),
    Role("point", False, "a named place, for paths and `scenario.toml`", other=True),
)
ROLE_VALUES = tuple(r.value for r in ROLES if r.value is not None)


def base_name(name: str) -> str:
    """A Blender name as the fallbacks read it: lower case, ``.001`` dropped."""
    return re.sub(r"\.\d+$", "", name).lower()


def role_by_name(name: str, mesh: bool) -> str | None:
    """The role an object's name implies (``mesh``: a mesh object, else an empty)."""
    base = base_name(name)
    roles = [r for r in ROLES if r.mesh == mesh]
    for r in roles:
        if r.named(base):
            return r.value
    return next(r.value for r in roles if r.other)


# ---- materials -------------------------------------------------------------------


@dataclass(frozen=True)
class Ground:
    """A named ``indigo_ground``: the trigger region type its triangles are in
    and the region's data unless ``indigo_trigger_data`` says otherwise. A
    material whose name starts with the ground's name (``HazardWater``,
    ``booster_ramp``) has that ground without the property."""

    name: str
    type: int
    data: tuple[int, ...]
    doc: str  # what the data words do
    check: Callable[[list[int]], str | None] | None = None  # data -> a problem, or None


HAZARD_KINDS = 3  # g_anHazardEnterSpawnType / g_anHazardTimeoutSpawnType entries


def _hazard_data(data: list[int]) -> str | None:
    if len(data) != 2:
        return f"hazard data is [instant death, kind], not {data}"
    if not 0 <= data[1] < HAZARD_KINDS:
        return f"hazard kind {data[1]}: 0..{HAZARD_KINDS - 1}"
    return None


GROUNDS = {
    "hazard": Ground(
        "hazard",
        TRIGGER_HAZARD,
        (0, 0),
        "`[instant death, kind]`. Instant death 0: entering costs one health and "
        "the player has about a second to jump out (Cross) before it kills them; "
        "nonzero: entering kills. Kind 0, 1 or 2 only picks the splash and death "
        "effects (actor types 477 / 405, 363 / 364, 507 / 508).",
        _hazard_data,
    ),
    "booster": Ground(
        "booster",
        TRIGGER_CHARGE_HOLD,
        (),
        "none: a booster pad (below)",
    ),
}


def ground_by_name(name: str) -> str | None:
    """The ground a material's name implies (``Hazard...``, ``Booster...``)."""
    base = base_name(name)
    return next((g for g in GROUNDS if base.startswith(g)), None)


# ---- the properties --------------------------------------------------------------

LEVEL = Prop(SCENE, "indigo_level", "int", "the host level id, whose overlay runs the actors",
             HOST_LEVEL)  # fmt: skip
SKY = Prop(SCENE, "indigo_sky", "int[3]", "sky colour, `[r, g, b]` 0..255", Level.sky_color)
SCALE_PROP = Prop(SCENE, "indigo_scale", "float", "world units per metre", SCALE)
ORIGIN_PROP = Prop(SCENE, "indigo_origin", "int[3]",
                   "where the scene's origin lands, `[x, y, z]` world units", ORIGIN)  # fmt: skip
TEXTURES = {
    name: Prop(
        SCENE,
        f"indigo_tex_{name}",
        "string",
        f"a PNG (relative to the scene) replacing the engine's {name} texture in this level",
    )  # fmt: skip
    for name in LEVEL_TEXTURES
}
TEX_PLAYER = "indigo_tex_player"  # refused: the player's skin is shared by every level

ROLE = Prop(OBJECT, "indigo", "string", "the object's role (below)", values=ROLE_VALUES,
            fallback="its name")  # fmt: skip
GEM_VALUE = Prop(OBJECT, "value", "int", "on a `gem`: what it is worth", 1,
                 values=tuple(GEM_TYPES))  # fmt: skip
ZONE = Prop(OBJECT, "indigo_zone", "int",
            "a mesh's visibility zone (0, 1, ... with no gaps): while the camera is over "
            "a zone's ground, only the zones it sees are drawn", 0)  # fmt: skip
SEES = Prop(OBJECT, "indigo_sees", "int[]",
            "the zones drawn from this mesh's zone (the union over the zone's meshes)",
            fallback="its own zone")  # fmt: skip

TYPE = Prop(ACTOR, "type", "int", "the actor type id (required)")
MODEL = Prop(ACTOR, "model", "string",
             "what the type draws with: a model asset (`actors/walker`) or an "
             '`indigo = "model"` mesh in the scene (`WalkerModel`)',
             fallback="the type's (below)")  # fmt: skip
ANIMS = Prop(ACTOR, "anims", "names",
             'the action per model animation (`""` keeps the rest pose), padded with '
             "rest poses to the type's animation count",
             fallback="the model asset's `model.toml`")  # fmt: skip
ANIM_COUNT = Prop(ACTOR, "anim_count", "int", "the model animations the type plays",
                  fallback="the type's (below), else as many as `anims`")  # fmt: skip
PATH = Prop(ACTOR, "path", "names",
            "a path actor's route: the objects it walks between")  # fmt: skip
STATE = Prop(ACTOR, "state", "string", "any other actor's state block, as hex bytes",
             fallback="the type's (below)")  # fmt: skip
KEY = Prop(ACTOR, "key", "string", "a locked chest's key: the key actor's name",
           fallback="the scene's only key")  # fmt: skip
CUTSCENE = Prop(ACTOR, "cutscene", "bool",
                "a wisp statue's: false frees the wisp at once, without one", True)  # fmt: skip
WISP = Prop(ACTOR, "wisp", "string",
            "a wisp statue's freed wisp: a model asset, whose `model.toml`'s first "
            "action plays through the cutscene", "actors/wisp")  # fmt: skip
CAMERA = Prop(ACTOR, "camera", "string",
              "a wisp statue's cutscene camera: an animated empty, looking along its +X "
              "through its action", fallback="a swing round the wisp")  # fmt: skip
BANNER = Prop(ACTOR, "banner", "int",
              "a wisp statue's banner: which of the host game's names it shows",
                   0)  # fmt: skip
ACTOR_FIELDS = (*archive.ACTOR_BYTE_FIELDS, "flags", "ground_code")
FIELDS = {
    name: Prop(ACTOR, name, "int", "an actor record field", ACTOR_DEFAULTS.get(name, 0))
    for name in ACTOR_FIELDS
}
FIELDS["rot_z"] = Prop(ACTOR, "rot_z", "int", "an actor record field", fallback="its facing")

GROUND = Prop(MATERIAL, "indigo_ground", "string or int",
              'its triangles\' ground: `"hazard"` (below) or a trigger region type',
              values=tuple(GROUNDS), fallback="a material named `Hazard...` / `Booster...`: "
              "that ground")  # fmt: skip
TRIGGER_DATA = Prop(MATERIAL, "indigo_trigger_data", "int[]", "the trigger region's data",
                    fallback="the ground's (below); none for a type number")  # fmt: skip
COLLIDE = Prop(MATERIAL, "indigo_collide", "bool", "false: drawn, not solid", True)
RENDER = Prop(MATERIAL, "indigo_render", "bool", "false: solid, not drawn", True)

PROPS = (
    LEVEL, SKY, SCALE_PROP, ORIGIN_PROP, *TEXTURES.values(),
    ROLE, GEM_VALUE, ZONE, SEES,
    TYPE, MODEL, ANIMS, ANIM_COUNT, PATH, STATE, KEY, CUTSCENE, WISP, CAMERA, BANNER,
    GROUND, TRIGGER_DATA, COLLIDE, RENDER,
)  # fmt: skip


def by_scope(scope: str) -> list[Prop]:
    """The properties of ``scope``; an actor's record fields are ``FIELDS``."""
    return [p for p in PROPS if p.scope == scope]


# ---- the player ------------------------------------------------------------------


def player_anims() -> list[str]:
    """The player's action name per animation id (``spyro_state.h``; an id
    without a name is ``anim_<id>``)."""
    return [game.PLAYER_ANIM_IDS.get(k, f"anim_{k}") for k in range(geom_player.ANIM_COUNT)]


# ---- the README tables -----------------------------------------------------------


def _num(v: Any) -> str:
    """A number as the README writes it: big ones (world positions, flag
    words) in hex."""
    if isinstance(v, int) and abs(v) >= 0x1000:
        return f"-{-v:#x}" if v < 0 else f"{v:#x}"
    return str(v)


def _value(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return f"`{str(v).lower()}`"
    if isinstance(v, str):
        return f'`"{v}"`'
    if isinstance(v, tuple | list):
        return f"`[{', '.join(_num(x) for x in v)}]`"
    return f"`{_num(v)}`"


def _rows(head: list[str], rows: list[list[str]]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(r) + " |" for r in lines)


def _prop_table(props: list[Prop]) -> str:
    rows = []
    for p in props:
        meaning = p.doc
        if p.values and p.type != "string or int":
            meaning += f"; one of {', '.join(_value(v) for v in p.values)}"
        default = _value(p.default) if p.default not in (None, "") else p.fallback
        rows.append([f"`{p.key}`", p.type, default, meaning])
    return _rows(["Property", "Type", "Default", "Meaning"], rows)


def _roles() -> str:
    rows = []
    for r in ROLES:
        if r.other:
            name = f"any other {'mesh' if r.mesh else 'empty'}"
        else:
            name = ", ".join([f"`{p}...`" for p in r.prefixes] + [f"`...{s}`" for s in r.suffixes])
        role = f"`{r.value}`" if r.value else "(none)"
        rows.append([role, name, "mesh" if r.mesh else "empty", r.becomes])
    return _rows(["`indigo`", "Name", "Object", "Becomes"], rows)


def _fields() -> str:
    def one(p: Prop) -> str:
        return (
            f"`{p.key}` {_value(p.default)}"
            if p.default is not None
            else f"`{p.key}` ({p.fallback})"
        )

    return ", ".join(one(FIELDS[n]) for n in ACTOR_FIELDS) + "."


def _hosts(hosts: frozenset[int] | None) -> str:
    """Host level ids as runs (``10..14, 20``)."""
    if hosts is None:
        return "any"
    runs: list[list[int]] = []
    for h in sorted(hosts):
        if runs and h == runs[-1][-1] + 1:
            runs[-1].append(h)
        else:
            runs.append([h])
    return ", ".join(f"{r[0]}..{r[-1]}" if len(r) > 2 else ", ".join(map(str, r)) for r in runs)


def _kinds() -> str:
    rows = []
    for type_, k in sorted(actor_kinds.KINDS.items()):
        fields = ", ".join(f"`{n}` {_value(v)}" for n, v in k.fields.items())
        model = f"`{k.model}`" if k.model else ("resident" if k.anims == 0 else "")
        rows.append([str(type_), k.name, k.doc, str(k.anims), model, _hosts(k.hosts), fields])
    head = ["`type`", "Kind", "What", "Animations", "`model`", "Host levels", "Field defaults"]
    return _rows(head, rows)


def _grounds() -> str:
    rows = [
        [_value(g.name), str(g.type), _value(g.data), g.doc]
        for g in GROUNDS.values()
    ]  # fmt: skip
    return _rows(["`indigo_ground`", "Trigger type", "Default data", "Data"], rows)


def _player_anims() -> str:
    return ", ".join(f"`{n}`" for n in player_anims()) + "."


TABLES: dict[str, Callable[[], str]] = {
    "scene": lambda: _prop_table(by_scope(SCENE)),
    "roles": _roles,
    "object": lambda: _prop_table(by_scope(OBJECT)),
    "actor": lambda: _prop_table(by_scope(ACTOR)),
    "actor-fields": _fields,
    "actor-types": _kinds,
    "material": lambda: _prop_table(by_scope(MATERIAL)),
    "grounds": _grounds,
    "player-anims": _player_anims,
}
_SECTION = re.compile(
    r"(<!-- BEGIN conventions:(?P<name>[\w-]+) -->\n)(?P<body>.*?)"
    r"(<!-- END conventions:(?P=name) -->)",
    re.S,
)


def update_readme(text: str) -> str:
    """``text`` with every marked table regenerated."""
    seen = set()

    def fill(m: re.Match) -> str:
        name = m["name"]
        if name not in TABLES:
            raise ValueError(f"unknown conventions table {name!r}")
        seen.add(name)
        return f"{m[1]}{TABLES[name]()}\n{m[4]}"

    out = _SECTION.sub(fill, text)
    missing = sorted(set(TABLES) - seen)
    if missing:
        raise ValueError(f"no markers for conventions tables {missing}")
    return out


# ---- the Blender add-on ----------------------------------------------------------


def schema() -> dict:
    """What ``blender/edit.py`` checks a scene against, as JSON-ready data."""

    def prop(p: Prop) -> dict:
        default = list(p.default) if isinstance(p.default, tuple) else p.default
        return {"key": p.key, "type": p.type, "doc": p.doc, "default": default,
                "values": list(p.values)}  # fmt: skip

    return {
        "scopes": {s: [prop(p) for p in by_scope(s)] for s in SCOPES},
        "fields": [prop(p) for p in FIELDS.values()],
        "roles": [
            {
                "value": r.value,
                "mesh": r.mesh,
                "becomes": r.becomes,
                "prefixes": list(r.prefixes),
                "suffixes": list(r.suffixes),
                "other": r.other,
            }
            for r in ROLES
        ],  # fmt: skip
        "grounds": {g.name: {"type": g.type, "data": list(g.data)} for g in GROUNDS.values()},
        "ground_prefixes": list(GROUNDS),
        "hazard_kinds": HAZARD_KINDS,
        "actor_types": sorted(actor_kinds.KINDS),
    }
