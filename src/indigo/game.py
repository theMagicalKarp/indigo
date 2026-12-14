"""What indigo knows about the engine (open-spyro's SCUS_942.28 and its WAD layout).

Facts about the EXE that indigo's builder and headless runs need: RAM
addresses, state and animation names, and the WAD's slots.
"""

# PS1 address of each main-EXE global the headless runs read from RAM dumps.
SYMBOLS: dict[str, int] = {
    "g_abWorldChunkDrawn": 0x800771C8,
    "g_anSpyroWorldPosBlock": 0x80078A58,
    "g_nActiveLevelId": 0x8007596C,
    "g_nCameraVisZone": 0x80076E24,
    "g_nExtraLives": 0x8007582C,
    "g_nGamestate": 0x800757D8,
    "g_nLevelKeyState": 0x80075830,
    "g_nTotalTreasureCollected": 0x80075860,
    "g_pActorListBase": 0x80075828,
    "g_nTotalDragonsRescued": 0x80075750,
}

# The top-level mode (g_nGamestate, GS_*): value -> name.
GAMESTATES: dict[int, str] = {
    0: "GAMEPLAY",
    1: "LEVEL_LOAD",
    2: "PAUSE_MENU",
    3: "INVENTORY",
    4: "RESPAWN",
    5: "GAME_OVER",
    7: "FLIGHT_RESULTS",
    8: "DRAGON_RESCUE",
    9: "ARRIVAL_CAMERA",
    10: "MENU_TRANSITION",
    11: "SAVE_MENU",
    12: "ACTOR_CUTSCENE",
    13: "TITLE",
    14: "CUTSCENE",
    15: "CREDITS",
}

# The player's state machine (SPYRO_ST_*): value -> name.
PLAYER_STATES: dict[int, str] = {
    0: "IDLE",
    1: "WALK",
    2: "RUN",
    3: "STOP",
    4: "TURN_AROUND",
    5: "JUMP",
    6: "FALL",
    7: "HURT_TINT",
    8: "FACE_TARGET",
    9: "SIDESTEP_L1",
    10: "SIDESTEP_R1",
    11: "CHARGE",
    12: "CHARGE_BONK",
    13: "TEETER",
    14: "HURT",
    15: "GLIDE",
    16: "GLIDE_DROP",
    17: "LIFT",
    18: "FIDGET_0",
    19: "SLIDE",
    20: "CHARGE_AIR",
    21: "JOG",
    22: "KNOCKBACK",
    23: "GLIDE_SLOW",
    24: "SUPERCHARGE_AIR",
    25: "HURT_PINNED",
    26: "SCRIPTED_WALK",
    27: "HURT_LONG",
    28: "KNOCKBACK_2",
    29: "HAZARD",
    30: "DEATH",
    31: "DEATH_PINNED",
    32: "FLY",
    33: "FLY_CLIMB",
    34: "FLY_DIVE",
    35: "SCRIPTED_HOLD",
    36: "FIDGET_1",
    37: "FIDGET_2",
    38: "FIDGET_3",
    39: "FIDGET_4",
    40: "FIDGET_5",
    41: "FIDGET_6",
    42: "FIDGET_7",
    43: "FIDGET_8",
    44: "SUPERCHARGE",
}

# The player's animation ids (SPYRO_ANIMID_*, lower case): id -> name.
PLAYER_ANIM_IDS: dict[int, str] = {
    0: "idle",
    1: "walk",
    2: "run",
    3: "stop",
    4: "turn_around",
    5: "jump",
    6: "fall",
    8: "hurt_tint",
    9: "face_target",
    10: "sidestep_l1",
    11: "sidestep_r1",
    12: "charge",
    13: "charge_bonk",
    14: "teeter",
    15: "hurt",
    16: "glide",
    17: "glide_drop",
    18: "lift",
    19: "fidget_0",
    20: "slide",
    21: "charge_air",
    22: "jog",
    23: "knockback",
    24: "glide_slow",
    25: "supercharge_air",
    26: "hurt_pinned",
    27: "scripted_walk",
    28: "hurt_long",
    29: "knockback_2",
    30: "hazard",
    31: "death",
    32: "death_pinned",
    33: "fly",
    34: "fly_climb",
    35: "fly_dive",
    36: "scripted_hold",
    37: "fidget_1",
    38: "fidget_2",
    39: "fidget_3",
    40: "fidget_4",
    41: "fidget_5",
    42: "fidget_6",
    43: "fidget_7",
    44: "fidget_8",
    45: "supercharge",
    46: "count",
}

# Actor type names (ACTOR_TYPE_*, lower case) of the resident model slots.
RESIDENT_ACTOR_TYPES: dict[int, str] = {
    34: "dragon_egg",
    58: "hud_lives_icon",
    75: "glyph_bang",
    76: "glyph_comma",
    83: "gem_1",
    84: "gem_2",
    85: "gem_5",
    86: "gem_10",
    87: "gem_25",
    173: "key",
    260: "gem_digit_0",
    272: "glyph_percent",
    277: "glyph_slash",
    278: "glyph_question",
    327: "glyph_period",
    426: "letter_a",
    471: "hud_gem_icon",
    506: "hud_dragon_icon",
}

PETE_SLOT = 8  # the resident mesh directory


def level_index(level_id: int) -> int:
    """level_id.h LEVEL_SLOT: 10 -> 0, 11 -> 1, ..., 64 -> 34."""
    return (level_id // 10 - 1) * 6 + level_id % 10


def data_slot(level_id: int) -> int:
    """WAD slot of level ``level_id``'s data (its overlay is the slot before)."""
    return 10 + 2 * level_index(level_id)


LEVEL_COUNT = 35


def overlay_slot(index: int) -> int:
    """WAD slot of level index ``index``'s overlay."""
    return 9 + 2 * index


def level_index_of_slot(slot: int) -> int | None:
    """The level index whose data is WAD slot ``slot``, or None (not a level data slot)."""
    index, odd = divmod(slot - 10, 2)
    return index if slot >= 10 and not odd and index < LEVEL_COUNT else None


# Frames per player animation id: g_abSpyroAnimDescTable's count + 1
# (``geom.player.frame_counts`` reads it from a native run's RAM dump, which
# ``indigo check`` compares with this).
PLAYER_ANIM_FRAMES: tuple[int, ...] = (
    23, 21, 21, 16, 16, 13, 25, 10, 34, 11, 21, 21, 22, 13, 28, 29, 11, 17, 19, 44, 18, 13, 21,
    41, 18, 18, 12, 27, 39, 20, 27, 26, 36, 11, 11, 11, 13, 28, 43, 20, 29, 37, 29, 29, 29, 13,
)  # fmt: skip
