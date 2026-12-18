#!/usr/bin/env python3
"""Apply the two hand patches the raw carry cannot write, idempotently.

`horizon-port-pack carry` (pin 1d63e0a5) drops Better Desert Temples' 26 Java
structure processors and refuses its Java structure placement
(`betterdeserttemples:desert_temple`), because it has no table for this mod.
`horizon/docs/modpacks.md` says the intended result is vanilla/`horizon:` data,
and the game already reads both mechanisms, so the port writes them here:

1. `worldgen/structure_set/desert_temples.json` — `BetterDesertTemplePlacement`
   is `RandomSpreadStructurePlacement` plus one rule: no start when a river or
   ocean biome is found around the chunk's middle block at y=120, within 48
   blocks, sampling every 2 quart steps (`isPlacementChunk`).  The game's
   `horizon:avoid_biomes` exists for exactly this placement
   (`horizon-world/src/worldgen/structure/start.rs`: "YUNG's Better Desert and
   Jungle Temples' placement"), so the type becomes `minecraft:random_spread`
   with the mod's salt/spacing/separation/exclusion zone kept.

2. `worldgen/processor_list/main.json` — 22 of the 26 processors rewritten as
   `minecraft:rule` (fixed swaps, spawner block entities) and `horizon:pick`
   (one `nextFloat` per block, as `BlockStateRandomizer` draws).  The banner
   processors' per-block `patterns` NBT is written by `horizon:pick`'s `nbt`
   outcome; the three `processEntity` processors stay gaps (see `notes.md`).

3. `structure/**/*.nbt` — `minecraft:chain` → `minecraft:iron_chain`, the id
   26.3's datafixers renamed it to.  The template reader turns an unknown id
   into air, so without this the halls lose every hanging chain silently.  The
   replacement is a length-prefixed NBT string swap (15 → 20 bytes) inside the
   gzipped template, not a re-encode, so every other byte is the jar's.

4. `worldgen/structure/desert_temple.json` — the `spawn_overrides` counts in
   26.3's shape.  The jar's 1.21.1 `minCount`/`maxCount` pair is ignored by
   the pin's reader (`parse_entries` reads a `count` provider: a number, or
   `minecraft:uniform` with `min_inclusive`/`max_inclusive`), so every
   carried spawn collapsed to 1.  Converted the way `horizon-port-pack`'s
   own upgrade writes it (`spawner()`): equal bounds become the number,
   otherwise the uniform provider.  Idempotent on an already-converted file.

5. `data/minecraft/tags/worldgen/biome/has_structure/desert_pyramid.json` —
   the vanilla-pyramid disable (upstream `DisableVanillaPyramidsMixin`,
   `disableVanillaPyramids = true` by default).  The `.hmod` format refuses
   `data/minecraft/worldgen/**`, so the pyramid's structure set cannot be
   overridden; the biome tag its placement reads is a vanilla tag, and a
   `replace` with no values empties it (no start anywhere, and `/locate`
   refuses; `/place structure` ignores biomes and still places).

Usage:
    tools/apply_patches.py            # apply (re-run after every fresh carry)
    tools/apply_patches.py --check    # exit 1 unless both patches are applied
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

PORT = Path(__file__).resolve().parent.parent
CONTENT = PORT / "content"
NS = "betterdeserttemples"


def state(name: str, **properties: str) -> dict:
    """A 26.3 worldgen block state: {"id": ..., "properties": {...}}."""
    out: dict = {"id": name}
    if properties:
        out["properties"] = properties
    return out


def pick(
    block: str,
    picks: list | None = None,
    default: dict | None = None,
    *,
    keep_properties: bool = False,
) -> dict:
    out = {"processor_type": "horizon:pick", "block": block}
    out["picks"] = picks or []
    if default is not None:
        out["default"] = default
    if keep_properties:
        out["keep_properties"] = True
    return out


def below(bound: float, outcome: dict) -> dict:
    """One `horizon:pick` choice: the outcome's fields plus its bound.

    `Pick::decode` reads `below` and the outcome (`state`/`states`, `nbt`,
    `lists`) from the *same* object, so the fields are flat, not nested.
    """
    return {"below": bound, **outcome}


def outcome(states: list | dict, nbt: dict | None = None, lists: list | None = None) -> dict:
    if isinstance(states, dict):
        states = [states]
    out: dict = {"states": states} if len(states) != 1 else {"state": states[0]}
    if nbt is not None:
        out["nbt"] = nbt
    if lists:
        out["lists"] = lists
    return out


# PurpurPillarProcessor's column state: a sandstone wall posted up with no
# arms (the Java literal), as `horizon:pillar`'s trigger replacement and top.
purpur_wall = state(
    "minecraft:sandstone_wall",
    up="true",
    east="none",
    west="none",
    north="none",
    south="none",
    waterlogged="false",
)


def pillar(trigger_block: str, replacement: dict) -> dict:
    """One `horizon:pillar`: the trigger state becomes `replacement` and an
    8-cell column of it runs down through every breakable block
    (`Pillar::decode`/`process`, processor/pillars.rs: trigger match is the
    exact state, so the templates' `axis=y` is spelled out).
    """
    return {
        "processor_type": "horizon:pillar",
        "direction": "down",
        "pillar_trigger_and_replacements": [
            {"trigger": state(trigger_block, axis="y"), "replacement": replacement}
        ],
        "original_replaced_block": replacement,
        "pillar_length": 8,
        "forced_placement": True,
    }


def yung_pillar(target_block: str, column: dict) -> dict:
    """One `horizon:yung_pillar` with single-state draws: the target becomes
    `column` and the same state fills below through air and fluids
    (`YungPillar::process`, processor/pillars.rs).
    """
    draw = {"entries": [], "defaultBlockState": column}
    return {
        "processor_type": "horizon:yung_pillar",
        "target_block": {"id": target_block},
        "target_block_output": draw,
        "pillar_states": dict(draw),
    }


STAIRS = [
    state("minecraft:sandstone_stairs", facing=facing, half="top", shape="straight")
    for facing in ("north", "east", "south", "west")
]


# Banner layers.  YUNG's `Banner.Builder` writes a `patterns` list of
# `{"pattern": <registry id>, "color": <dye>}` compounds plus `id` and an empty
# `components` compound (YUNG's API `world/banner/Banner.java`, `createBannerNBT`).
# The 26.3 game reads exactly that shape (`save.rs:decode_banner` ->
# `banner_layer.rs:layers_from_nbt`).  The ids are Minecraft's BannerPatterns
# resource locations, *not* the constant names: CIRCLE_MIDDLE -> "circle",
# STRIPE_SMALL -> "small_stripes", DIAGONAL_RIGHT -> "diagonal_up_right",
# DIAGONAL_RIGHT_MIRROR -> "diagonal_right", HALF_HORIZONTAL_MIRROR ->
# "half_horizontal_bottom" (BannerPatterns.java, verified against the prepared
# 26.3 `banner_pattern/` registry).  The designs below are transcribed in order
# from LimeBannerProcessor/RedBannerProcessor at upstream commit 22dd061.
def layer(pattern: str, color: str) -> dict:
    return {"pattern": f"minecraft:{pattern}", "color": color}


def banner_outcome(base: str, layers: list[tuple[str, str]]) -> dict:
    return outcome(
        state(f"minecraft:{base}_wall_banner"),
        nbt={
            "id": "minecraft:banner",
            "patterns": [layer(pattern, color) for pattern, color in layers],
            "components": {},
        },
    )


# Each entry is (wall-banner base colour, [(pattern, dye), ...]).
LIME_BANNERS = [
    ("yellow", [("stripe_bottom", "black"), ("straight_cross", "yellow"),
                ("skull", "yellow"), ("circle", "black"), ("stripe_top", "black"),
                ("curly_border", "black")]),                                    # ANKH_BANNER_0
    ("yellow", [("stripe_bottom", "black"), ("straight_cross", "yellow"),
                ("skull", "black"), ("skull", "yellow"), ("circle", "black"),
                ("border", "yellow"), ("stripe_top", "black"),
                ("curly_border", "black")]),                                    # ANKH_BANNER_1
    ("black", [("flower", "yellow"), ("rhombus", "black"),
               ("straight_cross", "yellow"), ("skull", "yellow"),
               ("circle", "black"), ("border", "black"), ("stripe_top", "black")]),  # ANKH_BANNER_2
    ("black", [("flower", "yellow"), ("straight_cross", "yellow"),
               ("stripe_top", "black"), ("skull", "yellow"),
               ("circle", "black"), ("border", "black")]),                     # ANKH_BANNER_3
    ("black", [("stripe_top", "black"), ("triangle_top", "yellow"),
               ("curly_border", "black"), ("straight_cross", "yellow"),
               ("border", "black"), ("border", "black")]),                     # ANKH_BANNER_4
    ("yellow", [("bricks", "black"), ("half_horizontal_bottom", "yellow"),
                ("diagonal_up_right", "yellow"), ("rhombus", "yellow"),
                ("small_stripes", "yellow"), ("curly_border", "black"),
                ("triangles_top", "black"), ("square_top_left", "black"),
                ("stripe_bottom", "black"), ("mojang", "yellow")]),             # CAT_BANNER
    ("yellow", [("curly_border", "black"), ("stripe_top", "black"),
                ("circle", "black"), ("triangle_bottom", "black")]),            # EMBLEM_BANNER_0
    ("yellow", [("triangle_bottom", "blue"), ("curly_border", "blue"),
                ("stripe_top", "blue"), ("circle", "blue")]),                   # EMBLEM_BANNER_0_BLUE
    ("black", [("rhombus", "yellow"), ("flower", "black")]),                    # EMBLEM_BANNER_1
]

RED_BANNERS = LIME_BANNERS + [
    ("yellow", [("bricks", "white"), ("bricks", "yellow"),
                ("diagonal_left", "light_blue"), ("diagonal_right", "light_blue"),
                ("square_top_right", "yellow")]),                               # PYRAMID_BANNER
    ("yellow", [("half_horizontal", "yellow"), ("square_top_left", "light_blue"),
                ("curly_border", "light_blue"), ("mojang", "yellow"),
                ("triangles_top", "light_blue"),
                ("half_horizontal_bottom", "orange")]),                         # SPHINX_BANNER
]


def banner_pick(block: str, designs: list, chance: float) -> dict:
    """One `nextFloat` (as the mod draws) choosing uniform designs, else air.

    `horizon:pick` draws one float and takes the first band it falls below, so
    `chance / len(designs)` bands give the mod's uniform `nextInt(len)`.  The
    placeholder's `facing` survives through `keep_properties`.
    """
    picks = [
        below(chance * (index + 1) / len(designs), banner_outcome(base, layers))
        for index, (base, layers) in enumerate(designs)
    ]
    default = outcome(state("minecraft:air")) if chance < 1 else None
    return pick(block, picks, default, keep_properties=True)


# SpongeProcessor's `CANDLES` list (upstream commit 22dd061), in Java order.
CANDLE_IDS = [
    "minecraft:candle", "minecraft:white_candle", "minecraft:gray_candle",
    "minecraft:light_gray_candle", "minecraft:brown_candle", "minecraft:orange_candle",
]
COUNT_CHANCE = {1: 0.8, 2: 0.1, 3: 0.05, 4: 0.05}
LIT_CHANCE = {False: 0.6, True: 0.4}


def sponge_pick() -> dict:
    """The sponge processor's full joint distribution in one `horizon:pick`.

    The mod draws four values in sequence: `nextFloat() < 0.8` (candle vs
    air), then `nextFloat()` for the count (1:80%, 2:10%, 3:5%, 4:5%), then
    `nextFloat() < 0.4` for lit, then `nextInt(6)` for one of six colours.
    `horizon:pick` draws one float against all its bands, so the joint
    distribution is enumerated as 4 x 2 x 6 = 48 candle bands carrying exactly
    `0.8 x count x lit / 6` each, followed by the air band [0.8, 1).  The
    probabilities and the state set are exact; the RNG *order* is not (one
    draw here instead of four), which is recorded in notes.md.
    """
    picks: list[dict] = []
    cumulative = 0.0
    for count in (1, 2, 3, 4):
        for lit in (False, True):
            for ident in CANDLE_IDS:
                cumulative += 0.8 * COUNT_CHANCE[count] * LIT_CHANCE[lit] / len(CANDLE_IDS)
                picks.append(below(cumulative, outcome(
                    state(ident, candles=str(count), lit="true" if lit else "false")
                )))
    picks.append(below(1.0, outcome(state("minecraft:air"))))
    return pick("minecraft:sponge", picks, outcome(state("minecraft:air")))


def spawner_rule(placeholder: str, mob: dict, **fields: int) -> dict:
    """A `rule` that turns `placeholder` into a spawner holding `mob`.

    The NBT is BaseSpawner's save with the mob as its one potential, which is
    what the mod's `MobSpawnerData.save()` writes.  The numbers are JSON ints;
    `mobs/spawner.rs` reads `Delay`/`MaxSpawnDelay`/... through `number()`,
    which takes any numeric tag, so a Short in Java is an Int here.
    """
    defaults = {
        "MaxNearbyEntities": 6,
        "RequiredPlayerRange": 16,
    }
    defaults.update(fields)
    data = {"entity": mob}
    nbt = {
        "Delay": 20,
        "MinSpawnDelay": 200,
        "MaxSpawnDelay": 800,
        "SpawnCount": 4,
        "MaxNearbyEntities": defaults["MaxNearbyEntities"],
        "RequiredPlayerRange": defaults["RequiredPlayerRange"],
        "SpawnRange": 4,
        "SpawnData": data,
        "SpawnPotentials": [{"data": data, "weight": 1}],
    }
    return {
        "processor_type": "minecraft:rule",
        "rules": [
            {
                "input_predicate": {
                    "predicate_type": "minecraft:block_match",
                    "block": placeholder,
                },
                "location_predicate": {"predicate_type": "minecraft:always_true"},
                "output_state": state("minecraft:spawner"),
                "block_entity_modifier": {"type": "append_static", "data": nbt},
            }
        ],
    }


def golden_husk() -> dict:
    """`YellowWoolProcessor`'s husk: a golden sword, a shield, leather boots and
    leggings, a golden chestplate and a chainmail helmet.

    The 1.21.1 NBT put the shield's banner in `BlockEntityTag` and the leather
    colours in `display.color`; 26.3 carries both as item components, so they
    are left at their defaults here (recorded as a gap).
    """
    return {
        "id": "minecraft:husk",
        "HandItems": [
            {"id": "minecraft:golden_sword"},
            {"id": "minecraft:shield"},
            {},
        ],
        "ArmorItems": [
            {"id": "minecraft:leather_boots"},
            {"id": "minecraft:leather_leggings"},
            {"id": "minecraft:golden_chestplate"},
            {"id": "minecraft:chainmail_helmet"},
        ],
    }


def processor_list() -> dict:
    """The mod's `processor_list/main.json`, Java processors rewritten in order."""
    cut = state("minecraft:cut_sandstone")
    sandstone = state("minecraft:sandstone")
    processors = [
        # 0 PolishedDioriteProcessor: SELECTOR default sandstone, cut 0.6.
        pick(
            "minecraft:polished_diorite",
            [below(0.6, outcome(cut))],
            outcome(sandstone),
        ),
        # 1 DioriteProcessor: cut 0.25, slab 0.25, sand 0.25, else sandstone.
        pick(
            "minecraft:diorite",
            [
                below(0.25, outcome(cut)),
                below(0.5, outcome(state("minecraft:sandstone_slab"))),
                below(0.75, outcome(state("minecraft:sand"))),
            ],
            outcome(sandstone),
        ),
        # 2 SpongeProcessor: the full joint distribution (80% a candle: 1-4
        # candles, 40% lit, six colours; 20% air) as 49 cumulative bands.
        sponge_pick(),
        # 3 EndStoneBrickWallProcessor: sandstone walls with the wall's shape.
        pick(
            "minecraft:end_stone_brick_wall",
            [],
            outcome(state("minecraft:sandstone_wall")),
            keep_properties=True,
        ),
        # 4 WhiteStainedGlassProcessor: cobwebs 0.4, else air.
        pick(
            "minecraft:white_stained_glass",
            [below(0.4, outcome(state("minecraft:cobweb")))],
            outcome(state("minecraft:air")),
        ),
        # 5 LimeBannerProcessor: 10% one of nine banners, else air.  The
        # placeholder's `patterns` list is empty in every template, so the
        # `horizon:pick` name match is the same test the Java processor makes.
        banner_pick("minecraft:lime_wall_banner", LIME_BANNERS, 0.1),
        # 6 RedBannerProcessor: one of eleven banners (never air), facing kept.
        banner_pick("minecraft:red_wall_banner", RED_BANNERS, 1.0),
        # 7 PurpurPillarProcessor / 8 QuartzPillarProcessor: an 8-high column
        # from the trigger down (`for i in 0..8`, trigger cell included),
        # written unconditionally into the world.  `horizon:pillar` at
        # length 8 is exactly those cells (`closer_than` is Euclidean <
        # length); `forced_placement` goes through every breakable block,
        # as the Java safe write does.  The templates carry only axis=y
        # triggers (purpur once, quartz twice).
        pillar("minecraft:purpur_pillar", purpur_wall),
        pillar("minecraft:quartz_pillar", sandstone),
        # 9 AcaciaWoodProcessor: sandstone 0.7 (1 - 0.3), slabs 0.1 + 0.1,
        # stairs 0.025 x 4.
        pick(
            "minecraft:acacia_wood",
            [
                below(0.1, outcome(state("minecraft:sandstone_slab", type="bottom"))),
                below(0.2, outcome(state("minecraft:sandstone_slab", type="top"))),
                below(0.225, outcome(state("minecraft:sandstone_stairs", facing="north", half="top", shape="straight"))),
                below(0.25, outcome(state("minecraft:sandstone_stairs", facing="east", half="top", shape="straight"))),
                below(0.275, outcome(state("minecraft:sandstone_stairs", facing="south", half="top", shape="straight"))),
                below(0.3, outcome(state("minecraft:sandstone_stairs", facing="west", half="top", shape="straight"))),
            ],
            outcome(sandstone),
        ),
        # 10 InfestedCrackedStoneBricksProcessor: a silverfish spawner.
        spawner_rule(
            "minecraft:infested_cracked_stone_bricks",
            {"id": "minecraft:silverfish"},
            RequiredPlayerRange=24,
        ),
        # 11 BoneBlockProcessor: an unarmed skeleton spawner (`HandItems` empty).
        spawner_rule(
            "minecraft:bone_block",
            {"id": "minecraft:skeleton", "HandItems": []},
            RequiredPlayerRange=32,
        ),
        # 12 YellowWoolProcessor: a husk spawner whose husk wears the gear.
        spawner_rule(
            "minecraft:yellow_wool",
            golden_husk(),
            MaxNearbyEntities=8,
            RequiredPlayerRange=24,
        ),
        # 13 YellowConcreteProcessor / 14 BlueConcreteProcessor.
        pick("minecraft:yellow_concrete", [], outcome(state("minecraft:yellow_terracotta"))),
        pick("minecraft:blue_concrete", [], outcome(state("minecraft:blue_terracotta"))),
        # 15 GravelProcessor: a husk spawner.
        spawner_rule(
            "minecraft:gravel",
            {"id": "minecraft:husk"},
            MaxNearbyEntities=8,
            RequiredPlayerRange=24,
        ),
        # 16 TorchProcessor: 95% air, 5% the torch it was (the properties kept
        # are what makes the 5% the same wall torch).
        pick(
            "minecraft:torch",
            [below(0.95, outcome(state("minecraft:air")))],
            outcome(state("minecraft:torch")),
            keep_properties=True,
        ),
        pick(
            "minecraft:wall_torch",
            [below(0.95, outcome(state("minecraft:air")))],
            outcome(state("minecraft:wall_torch")),
            keep_properties=True,
        ),
        # 17 LitCampfireProcessor: 75% unlit, 25% as the template has it.
        pick(
            "minecraft:campfire",
            [below(0.75, outcome(state("minecraft:campfire", lit="false")))],
            outcome(state("minecraft:campfire", lit="true")),
        ),
        # 18 YellowStainedGlassProcessor: the pane becomes sandstone and
        # sandstone fills below it while the world below is air or holds a
        # fluid (the pyramid's legs, to the first solid) — `horizon:yung_pillar`
        # with single-state draws.  The Java centre-chunk guard is the
        # pillar processor's own outside-chunk test.
        yung_pillar("minecraft:yellow_stained_glass", sandstone),
        # 19 OrangeStainedGlassProcessor.
        pick(
            "minecraft:orange_stained_glass",
            [
                below(
                    0.01,
                    outcome(
                        state("minecraft:suspicious_sand"),
                        nbt={"LootTable": "minecraft:archaeology/desert_pyramid"},
                    ),
                ),
                below(0.1, outcome(state("minecraft:sand"))),
                below(0.2, outcome(sandstone)),
                below(0.45, outcome(STAIRS)),
            ],
            outcome(cut),
        ),
        # 20 RedStainedGlassProcessor.
        pick(
            "minecraft:red_stained_glass",
            [
                below(0.3, outcome(state("minecraft:sand"))),
                below(0.75, outcome(sandstone)),
            ],
            outcome(STAIRS),
        ),
        # 21 RedWoolProcessor.
        pick("minecraft:red_wool", [], outcome(state("minecraft:tnt"))),
        # 22 PotProcessor: four sherds, each the first of its bounds or brick.
        pick(
            "minecraft:decorated_pot",
            [],
            outcome(
                state("minecraft:decorated_pot"),
                lists=[
                    {
                        "key": "sherds",
                        "count": 4,
                        "values": [
                            {"below": 0.05, "value": "minecraft:archer_pottery_sherd"},
                            {"below": 0.1, "value": "minecraft:miner_pottery_sherd"},
                            {"below": 0.15, "value": "minecraft:prize_pottery_sherd"},
                            {"below": 0.2, "value": "minecraft:skull_pottery_sherd"},
                        ],
                        "default": "minecraft:brick",
                    }
                ],
            ),
        ),
        # 23 ArmorStandProcessor, 24 ItemFrameProcessor and 25 PharaohProcessor
        # are entity processors (`processEntity`), which the data API does not
        # reach: gaps.
        # 26 the mod's own vanilla rule, carried as shipped.
        {
            "processor_type": "minecraft:rule",
            "rules": [
                {
                    "input_predicate": {
                        "block": "minecraft:tinted_glass",
                        "predicate_type": "minecraft:block_match",
                    },
                    "location_predicate": {"predicate_type": "minecraft:always_true"},
                    "output_state": {"id": "minecraft:sandstone"},
                }
            ],
        },
    ]
    return {"processors": processors}


def structure_set() -> dict:
    return {
        "structures": [
            {"structure": "betterdeserttemples:desert_temple", "weight": 1}
        ],
        "placement": {
            "type": "minecraft:random_spread",
            "salt": 92746251,
            "spacing": 30,
            "separation": 20,
            "exclusion_zone": {
                "chunk_count": 6,
                "other_set": "minecraft:villages",
            },
            "horizon:avoid_biomes": {
                "biomes": ["#minecraft:is_river", "#minecraft:is_ocean"],
                "radius": 48,
                "step": 2,
                "y": 120,
            },
        },
    }


def pyramid_tag() -> dict:
    """The vanilla-pyramid disable (patch 5): empty the biome tag its
    structure set's placement reads.  `replace` drops vanilla's entry
    (`minecraft:desert`), as a data pack's replace does; no start is then
    possible anywhere, while `/place structure` (which ignores biomes) still
    places one.
    """
    return {"replace": True, "values": []}


def spawn_shape(structure: dict) -> dict:
    """`spawn_overrides` counts in 26.3's provider shape (patch 4): the
    1.21.1 `minCount`/`maxCount` pair becomes `count` — the number when the
    bounds are equal, else `minecraft:uniform` — exactly `horizon-port-pack`'s
    upgrade `spawner()`.  An already-converted entry is left alone.
    """
    out = json.loads(json.dumps(structure))
    for override in (out.get("spawn_overrides") or {}).values():
        for spawn in override.get("spawns", []):
            if "minCount" not in spawn or "maxCount" not in spawn:
                continue
            low, high = spawn.pop("minCount"), spawn.pop("maxCount")
            spawn["count"] = (
                low
                if low == high
                else {"type": "minecraft:uniform", "min_inclusive": low, "max_inclusive": high}
            )
    return out


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


CHAIN = b"\x00\x0fminecraft:chain"
IRON_CHAIN = b"\x00\x14minecraft:iron_chain"


def rename_chain(template: Path) -> bool:
    """Rewrite the palette's `minecraft:chain` to `minecraft:iron_chain`.

    NBT strings carry a two-byte length, so this replaces the whole
    length-prefixed value and re-gzips.  Returns whether it changed the file;
    an already-patched template is left alone.
    """
    raw = template.read_bytes()
    gzipped = raw[:2] == b"\x1f\x8b"
    body = gzip.decompress(raw) if gzipped else raw
    if CHAIN not in body:
        return False
    body = body.replace(CHAIN, IRON_CHAIN)
    template.write_bytes(gzip.compress(body, mtime=0) if gzipped else body)
    return True


def templates(content: Path) -> list[Path]:
    return sorted(content.glob(f"data/{NS}/structure/**/*.nbt"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="verify, do not write")
    parser.add_argument("--content", type=Path, default=CONTENT)
    args = parser.parse_args()
    content: Path = args.content
    set_path = content / "data" / NS / "worldgen" / "structure_set" / "desert_temples.json"
    list_path = content / "data" / NS / "worldgen" / "processor_list" / "main.json"
    structure_path = content / "data" / NS / "worldgen" / "structure" / "desert_temple.json"
    structure_expected = (
        spawn_shape(json.loads(structure_path.read_text(encoding="utf-8")))
        if structure_path.is_file()
        else None
    )
    wanted = {"structure_set": (set_path, structure_set()), "processor_list": (list_path, processor_list())}
    if structure_expected is not None:
        wanted["structure"] = (structure_path, structure_expected)
    wanted["pyramid_disable"] = (
        content / "data" / "minecraft" / "tags" / "worldgen" / "biome" / "has_structure" / "desert_pyramid.json",
        pyramid_tag(),
    )
    if args.check:
        bad = []
        for name, (path, expected) in wanted.items():
            if not path.is_file():
                bad.append(f"{name}: {path} is missing")
                continue
            if json.loads(path.read_text(encoding="utf-8")) != json.loads(
                json.dumps(expected, indent=2)
            ):
                bad.append(f"{name}: {path} is not the patched form")
        for path in templates(content):
            raw = path.read_bytes()
            body = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
            if CHAIN in body:
                bad.append(f"chain: {path.relative_to(content)} still names minecraft:chain")
        for problem in bad:
            print(f"FAIL: {problem}", file=sys.stderr)
        if bad:
            return 1
        print("patches: structure_set, processor_list, structure spawn_overrides, the chain rename and the vanilla-pyramid tag are applied")
        return 0
    for name, (path, data) in wanted.items():
        write_json(path, data)
        print(f"patched {name}: {path.relative_to(PORT)}")
    renamed = [path for path in templates(content) if rename_chain(path)]
    print(f"patched templates: {len(renamed)} template(s) chain -> iron_chain")
    return 0


if __name__ == "__main__":
    sys.exit(main())
