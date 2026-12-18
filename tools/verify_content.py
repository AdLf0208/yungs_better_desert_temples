#!/usr/bin/env python3
"""Static fidelity check: the carried content mod against the ATM10 jar and 26.3.

A data-tier port's failure modes are silent: an unknown block id becomes air, a
pool element whose template is missing stops the structure, a structure set of
an unknown placement type is dropped whole.  This compares the carried folder
mod with the jar it came from and with the prepared 26.3 tables, and fails on
the first difference that would change what generates.

    tools/verify_content.py [--content DIR] [--jar PATH] [--resources DIR]

Exit 0 prints `PASS: …`; anything else is a failure with the reason.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import zipfile
from pathlib import Path

PORT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PORT / "tools"))

import nbt  # noqa: E402  (the port's own NBT reader)

NS = "betterdeserttemples"
DEFAULT_JAR = PORT.parent / "_shared/licence-cache/betterdeserttemples-1.21.1-NeoForge-4.1.5.jar"
DEFAULT_RES = Path("/home/adlf/Desktop/horizon/.local/horizon-client/26.3")
CHAIN = b"\x00\x0fminecraft:chain"
IRON_CHAIN = b"\x00\x14minecraft:iron_chain"

# The processor types the 26.3 game reads (horizon-world/src/.../processor.rs).
PROCESSORS = {"minecraft:rule", "horizon:pick", "horizon:pillar", "horizon:yung_pillar"}


class Failure(Exception):
    pass


def need(condition: bool, message: str) -> None:
    if not condition:
        raise Failure(message)


def known_blocks(resources: Path) -> dict[str, dict[str, set[str]]]:
    facts = json.loads((resources / "facts.json").read_text(encoding="utf-8"))
    out: dict[str, dict[str, set[str]]] = {}
    for row in facts["states"]:
        name = row[0]
        props = row[4].get("properties", {})
        entry = out.setdefault(name, {})
        for key, value in props.items():
            entry.setdefault(key, set()).add(value)
    return out


def templates(content: Path) -> list[Path]:
    return sorted(content.glob(f"data/{NS}/structure/**/*.nbt"))


def count_worldgen(content: Path) -> dict[str, int]:
    root = content / "data" / NS / "worldgen"
    counts: dict[str, int] = {}
    for path in sorted(root.rglob("*.json")):
        kind = path.relative_to(root).parts[0]
        counts[kind] = counts.get(kind, 0) + 1
    return counts


def jar_counts(jar: zipfile.ZipFile) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in jar.namelist():
        prefix = f"data/{NS}/worldgen/"
        if name.startswith(prefix) and name.endswith(".json"):
            kind = name[len(prefix) :].split("/")[0]
            counts[kind] = counts.get(kind, 0) + 1
    return counts


def check_templates(content: Path, jar: zipfile.ZipFile, blocks: dict) -> int:
    paths = templates(content)
    renamed = 0
    for path in paths:
        rel = str(path.relative_to(content))
        try:
            original = jar.read(rel)
        except KeyError:
            raise Failure(f"{rel} is not in the jar") from None
        body = gzip.decompress(original)
        if CHAIN in body:
            renamed += 1
            body = body.replace(CHAIN, IRON_CHAIN)
        # Compare decompressed bodies, not the gzip bytes: the rename is a
        # length-prefixed string swap inside the existing stream, and the
        # gzip encoding (zlib level/OS byte) legitimately differs between
        # the machine that ran apply_patches.py and a hosted runner — the
        # content is what must match, byte for byte after the rename.
        raw = path.read_bytes()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        need(
            raw == body,
            f"{rel} differs from the jar by more than the chain rename",
        )
        template = nbt.load(str(path))
        for entry in template["palette"]:
            name = entry["Name"]
            need(name in blocks, f"{rel}: block {name} is unknown to 26.3")
            for key, value in entry.get("Properties", {}).items():
                need(
                    key in blocks[name] and value in blocks[name][key],
                    f"{rel}: {name} has no {key}={value} in 26.3",
                )
        for entity in template.get("entities", []):
            ident = entity.get("nbt", {}).get("id")
            need(ident is not None, f"{rel}: an entity has no id")
    return renamed


DYES = {
    "white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray",
    "light_gray", "cyan", "purple", "blue", "brown", "green", "red", "black",
}
# (block, number of designs, total chance, has an air default)
BANNER_WANT = {
    "minecraft:lime_wall_banner": (9, 0.1, True),
    "minecraft:red_wall_banner": (11, 1.0, False),
}

# SpongeProcessor (upstream commit 22dd061): `Blocks.CANDLE, WHITE_CANDLE,
# GRAY_CANDLE, LIGHT_GRAY_CANDLE, BROWN_CANDLE, ORANGE_CANDLE` — six ids, in
# that order.  80% a candle (count 1:80%, 2:10%, 3:5%, 4:5%; lit 40%), 20% air.
CANDLE_IDS = [
    "minecraft:candle", "minecraft:white_candle", "minecraft:gray_candle",
    "minecraft:light_gray_candle", "minecraft:brown_candle", "minecraft:orange_candle",
]
COUNT_CHANCE = {1: 0.8, 2: 0.1, 3: 0.05, 4: 0.05}
LIT_CHANCE = {False: 0.6, True: 0.4}
SPONGE_PICKS = 1 + len(CANDLE_IDS) * len(COUNT_CHANCE) * len(LIT_CHANCE)  # air + 48


def sponge_want() -> list[tuple[float, str, str | None, str | None]]:
    """The exact joint distribution, in the order `apply_patches.py` writes it.

    One `nextFloat` selects the first band it falls below.  The 48 candle
    bands carry the mod's full joint probability (0.8 x count x lit / 6), so
    the air band is [0.8, 1).  The mod instead draws four values in sequence
    (0.8, count, lit, colour); the RNG-order difference is recorded in notes.md.
    """
    out: list[tuple[float, str, str | None, str | None]] = []
    cumulative = 0.0
    for count in (1, 2, 3, 4):
        for lit in (False, True):
            for ident in CANDLE_IDS:
                cumulative += 0.8 * COUNT_CHANCE[count] * LIT_CHANCE[lit] / len(CANDLE_IDS)
                out.append((cumulative, ident, str(count), "true" if lit else "false"))
    assert abs(cumulative - 0.8) < 1e-9, cumulative
    out.append((1.0, "minecraft:air", None, None))
    return out


def check_sponge_pick(processor: dict, blocks: dict) -> None:
    """The sponge processor must express all four counts, six colours and lit."""
    need(processor["processor_type"] == "horizon:pick", "sponge: not a horizon:pick")
    need(processor.get("block") == "minecraft:sponge", "sponge: the pick names another block")
    picks = processor["picks"]
    want = sponge_want()
    need(len(picks) == len(want),
         f"sponge: {len(picks)} picks, expected {len(want)} (48 candle outcomes + air)")
    for index, ((bound, ident, count, lit), pick) in enumerate(zip(want, picks)):
        need(abs(pick["below"] - bound) < 1e-5,
             f"sponge pick {index}: below {pick['below']} is not {bound:.8f}")
        state = pick["state"]
        need(state["id"] == ident,
             f"sponge pick {index}: outcome {state['id']} is not {ident}")
        props = state.get("properties", {})
        if ident == "minecraft:air":
            need(not props, f"sponge pick {index}: air carries properties {props}")
        else:
            need(props.get("candles") == count,
                 f"sponge pick {index}: candles {props.get('candles')} is not {count}")
            need(props.get("lit") == lit,
                 f"sponge pick {index}: lit {props.get('lit')} is not {lit}")
            need(ident in blocks, f"sponge pick {index}: {ident} is unknown to 26.3")
            for key, value in props.items():
                need(key in blocks[ident] and value in blocks[ident][key],
                     f"sponge pick {index}: {ident} has no {key}={value} in 26.3")
    need(processor.get("default", {}).get("state", {}).get("id") == "minecraft:air",
         "sponge: the tail default is not air")


# Pillar columns (upstream commit 22dd061): PurpurPillarProcessor and
# QuartzPillarProcessor write 8 cells from the trigger down
# (`for i in 0..8: setBlockStateSafe(mutable); mutable.move(DOWN)`), the
# trigger cell included.  `horizon:pillar` reads that back: trigger states
# become `original_replaced_block`, and the column of `replacement` fills
# while `closer_than(at, origin, pillar_length)` holds (pillars.rs), so
# length 8 is exactly cells 0..-7 below the trigger; `forced_placement`
# goes through every breakable block, as the Java safe write does.
# YellowStainedGlassProcessor instead fills sandstone below each yellow
# pane while the world below is air or holds a fluid: `horizon:yung_pillar`
# (target -> output, column through air/fluids to the first solid).
PURPUR_WALL = {
    "id": "minecraft:sandstone_wall",
    "properties": {
        "up": "true", "east": "none", "west": "none",
        "north": "none", "south": "none", "waterlogged": "false",
    },
}
# trigger block -> replacement state (the only states the templates carry:
# purpur_pillar[axis=y] once, quartz_pillar[axis=y] twice, verified against
# the palettes).
PILLAR_WANT = {
    "minecraft:purpur_pillar": PURPUR_WALL,
    "minecraft:quartz_pillar": {"id": "minecraft:sandstone"},
}


def check_pillar_processors(processors: list) -> None:
    pillars = [p for p in processors if p["processor_type"] == "horizon:pillar"]
    need(len(pillars) == 2, f"{len(pillars)} horizon:pillar processors, expected 2 (purpur, quartz)")
    found = {}
    for proc in pillars:
        need(proc.get("direction") == "down", "pillar: direction is not down")
        need(proc.get("pillar_length") == 8,
             f"pillar: length {proc.get('pillar_length')}, expected 8")
        need(proc.get("forced_placement") is True,
             "pillar: forced_placement is not set (the Java write is unconditional)")
        need("pillar_processor_list" not in proc and "pillar_state_randomizer" not in proc,
             "pillar: an unexpected nested list/randomizer changes the column")
        triggers = proc["pillar_trigger_and_replacements"]
        need(len(triggers) == 1, f"pillar: {len(triggers)} triggers, expected 1")
        trigger = triggers[0]["trigger"]
        ident = trigger["id"]
        need(ident in PILLAR_WANT, f"pillar: unexpected trigger {ident}")
        want = PILLAR_WANT[ident]
        need(trigger.get("properties") == {"axis": "y"},
             f"{ident}: trigger {trigger.get('properties')}, expected axis=y (the templates' only state)")
        need(triggers[0]["replacement"] == want,
             f"{ident}: replacement {triggers[0]['replacement']}, expected {want}")
        need(proc.get("original_replaced_block") == want,
             f"{ident}: the trigger cell is not written as the column's top state")
        found[ident] = processors.index(proc)
    need(set(found) == set(PILLAR_WANT), f"pillar triggers missing: {sorted(set(PILLAR_WANT) - set(found))}")
    need(found["minecraft:purpur_pillar"] < found["minecraft:quartz_pillar"],
         "pillar order changed: purpur must precede quartz (the Java list order)")

    legs = [p for p in processors if p["processor_type"] == "horizon:yung_pillar"]
    need(len(legs) == 1, f"{len(legs)} horizon:yung_pillar processors, expected 1 (yellow glass legs)")
    leg = legs[0]
    need(leg.get("target_block", {}).get("id") == "minecraft:yellow_stained_glass",
         f"legs: target {leg.get('target_block')}, expected yellow stained glass")
    sandstone = {"entries": [], "defaultBlockState": {"id": "minecraft:sandstone"}}
    need(leg.get("target_block_output") == sandstone,
         f"legs: output {leg.get('target_block_output')}, expected plain sandstone")
    need(leg.get("pillar_states") == sandstone,
         f"legs: column {leg.get('pillar_states')}, expected plain sandstone")
    need(processors.index(leg) > found["minecraft:quartz_pillar"],
         "legs: the yellow-glass processor moved before the pillar processors (Java order)")


def check_spawn_overrides(structure: dict) -> None:
    """`spawn_overrides` in the shape the pin's reader (`parse_entries`,
    horizon-client-render/src/biome.rs) actually counts: a `count` provider
    (number, or uniform min/max), never the 1.21.1 `minCount`/`maxCount`
    pair, which the reader ignores and every spawn collapses to 1.
    """
    overrides = structure.get("spawn_overrides", {})
    want = {
        "monster": [("minecraft:husk", 100, {"type": "minecraft:uniform", "min_inclusive": 10, "max_inclusive": 32})],
        "creature": [
            ("minecraft:cat", 100, 4),
            ("minecraft:rabbit", 100, 4),
        ],
    }
    need(set(overrides) == set(want), f"spawn_overrides categories {sorted(overrides)}, expected {sorted(want)}")
    for category, entries in want.items():
        block_box = overrides[category]
        need(block_box.get("bounding_box") == "piece",
             f"spawn_overrides.{category}: bounding_box is {block_box.get('bounding_box')!r}, expected 'piece'")
        spawns = block_box.get("spawns", [])
        need(len(spawns) == len(entries),
             f"spawn_overrides.{category}: {len(spawns)} spawns, expected {len(entries)}")
        for spawn, (ident, weight, count) in zip(spawns, entries):
            need("minCount" not in spawn and "maxCount" not in spawn,
                 f"spawn_overrides.{category}: {ident} still carries minCount/maxCount, which the pin's reader ignores")
            need(spawn.get("type") == ident and spawn.get("weight") == weight,
                 f"spawn_overrides.{category}: {spawn}, expected {ident} weight {weight}")
            need(spawn.get("count") == count,
                 f"spawn_overrides.{category}: {ident} count {spawn.get('count')}, expected {count}")


def check_banner_pick(processor: dict, block: str, patterns: set[str]) -> None:
    """The banner processors write `patterns` NBT through `horizon:pick`'s nbt.

    The pin reads `pick.nbt` as a full compound and writes it as the placed
    block entity's NBT (`processor.rs:Pick::decode`/`apply`, `world.set_block_entity`);
    `save.rs:decode_banner` reads `patterns` with `pattern`/`color` strings.
    """
    count, chance, air = BANNER_WANT[block]
    need(processor["processor_type"] == "horizon:pick", f"{block}: not a horizon:pick")
    need(processor.get("block") == block, f"{block}: the pick names another block")
    need(processor.get("keep_properties") is True, f"{block}: facing is not kept")
    picks = processor["picks"]
    need(len(picks) == count, f"{block}: {len(picks)} designs, expected {count}")
    for index, pick in enumerate(picks):
        want = chance * (index + 1) / count
        need(abs(pick["below"] - want) < 1e-6,
             f"{block} design {index}: bound {pick['below']} is not {want}")
        state = pick["state"]["id"]
        need(state in {"minecraft:yellow_wall_banner", "minecraft:black_wall_banner"},
             f"{block} design {index}: outcome {state} is not a wall banner")
        nbt = pick["nbt"]
        need(nbt.get("id") == "minecraft:banner" and nbt.get("components") == {},
             f"{block} design {index}: the banner block entity is not written")
        layers = nbt["patterns"]
        need(1 <= len(layers) <= 10, f"{block} design {index}: {len(layers)} pattern layers")
        for layer in layers:
            ident, color = layer.get("pattern"), layer.get("color")
            need(ident in patterns, f"{block} design {index}: unknown banner pattern {ident!r}")
            need(color in DYES, f"{block} design {index}: unknown dye {color!r}")
    if air:
        need(processor["default"]["state"]["id"] == "minecraft:air",
             f"{block}: the 90% outcome is not air")
    else:
        need("default" not in processor, f"{block}: a red banner must always be replaced")


def check_worldgen(content: Path, blocks: dict, items: dict, resources: Path) -> dict:
    root = content / "data" / NS / "worldgen"
    structure_dir = content / "data" / NS / "structure"

    # 1. The structure itself: YUNG's type, a pool that exists, its biome tag.
    structure = json.loads((root / "structure" / "desert_temple.json").read_text())
    need(
        structure["type"] == "yungsapi:yung_jigsaw",
        f"the structure type is {structure['type']}, not yungsapi:yung_jigsaw",
    )
    need(structure["biomes"] == f"#{NS}:has_structure/better_desert_temple", "biome tag changed")
    (root / "template_pool" / "starts.json").read_text()
    for key in ("start_pool", "start_jigsaw_name", "size", "start_height", "project_start_to_heightmap"):
        need(key in structure, f"the structure lost {key}")
    check_spawn_overrides(structure)

    # 2. Every pool element's template is carried, and every pool exists.
    pools = {}
    for path in sorted((root / "template_pool").glob("*.json")):
        pools[path.stem] = json.loads(path.read_text())
    used_templates = set()
    for name, pool in pools.items():
        for entry in pool["elements"]:
            element = entry["element"]
            if "elements" in element:
                elements = element["elements"]
            else:
                elements = [element]
            for one in elements:
                location = one.get("location")
                if isinstance(location, dict):
                    # A versioned `yungsapi`/vanilla element: take the 26.3 entry.
                    location = location.get("1_21_6") or location.get("1_21_5") or location.get("1_21_4")
                if not location:
                    continue
                path = structure_dir / f"{location.split(':', 1)[1]}.nbt"
                need(path.is_file(), f"pool {name} names {location}, which is not carried")
                used_templates.add(str(path))
    unused = {str(p) for p in templates(content)} - used_templates
    # The jar ships one template no worldgen file names
    # (`hall_room/crushing_corridor.nbt`): carried because the jar has it, and
    # asserted here so a future orphan is noticed.
    orphan = {Path(p).name for p in unused}
    need(
        orphan <= {"crushing_corridor.nbt"},
        f"unreferenced templates: {sorted(orphan)}",
    )

    # 3. The processor list: only types 26.3 reads, and the translated ones present.
    processors = json.loads((root / "processor_list" / "main.json").read_text())["processors"]
    for processor in processors:
        need(
            processor["processor_type"] in PROCESSORS,
            f"{processor['processor_type']} is not a processor type 26.3 reads",
        )
    spawners = 0
    picks = 0
    for processor in processors:
        if processor["processor_type"] == "horizon:pick":
            picks += 1
            need(processor["block"].startswith("minecraft:"), "a pick names a block badly")
        if processor["processor_type"] == "minecraft:rule":
            for rule in processor["rules"]:
                output = rule["output_state"]["id"]
                need(output in blocks, f"a rule outputs {output}, unknown to 26.3")
                if output == "minecraft:spawner":
                    spawners += 1
                    data = rule["block_entity_modifier"]["data"]
                    need(
                        data["SpawnData"]["entity"]["id"] in
                        {"minecraft:husk", "minecraft:skeleton", "minecraft:silverfish"},
                        "a spawner rule holds an unexpected mob",
                    )
    need(spawners == 4, f"{spawners} spawner rules, expected 4 (gravel, bone, wool, infested)")
    sponge = [p for p in processors if p.get("block") == "minecraft:sponge"]
    need(len(sponge) == 1, f"{len(sponge)} sponge processors, expected 1")
    check_sponge_pick(sponge[0], blocks)
    need(picks == 17, f"{picks} pick processors, expected 17 (14 swaps + the two banners + sponge)")
    check_pillar_processors(processors)
    patterns = set()
    for path in (resources / "data/minecraft/banner_pattern").glob("*.json"):
        patterns.update((path.stem, f"minecraft:{path.stem}"))
    need(len(patterns) >= 40, f"only {len(patterns)} banner patterns in the prepared 26.3 resources")
    found = set()
    for processor in processors:
        block = processor.get("block")
        if processor["processor_type"] == "horizon:pick" and block in BANNER_WANT:
            check_banner_pick(processor, block, patterns)
            found.add(block)
    need(found == set(BANNER_WANT), f"banner processors missing: {sorted(set(BANNER_WANT) - found)}")

    # 4. The structure set: random spread with the mod's numbers and its avoid rule.
    structure_set = json.loads((root / "structure_set" / "desert_temples.json").read_text())
    placement = structure_set["placement"]
    need(placement["type"] == "minecraft:random_spread", f"placement {placement['type']}")
    want = {"salt": 92746251, "spacing": 30, "separation": 20}
    for key, value in want.items():
        need(placement[key] == value, f"placement {key} is {placement[key]}, not {value}")
    need(
        placement["exclusion_zone"] == {"chunk_count": 6, "other_set": "minecraft:villages"},
        "the villages exclusion zone changed",
    )
    avoid = placement["horizon:avoid_biomes"]
    need(
        avoid == {
            "biomes": ["#minecraft:is_river", "#minecraft:is_ocean"],
            "radius": 48,
            "step": 2,
            "y": 120,
        },
        f"horizon:avoid_biomes is {avoid}",
    )

    # 4b. The vanilla pyramid disable (upstream DisableVanillaPyramidsMixin).
    # The `.hmod` format refuses `data/minecraft/worldgen/**` (only vanilla
    # tags/atlases may use the `minecraft` namespace,
    # horizon-mod-package/src/content.rs check_namespace), so the pyramid's
    # structure set cannot be overridden; the biome tag its placement reads is
    # a vanilla tag, and a `replace` with no values empties it.
    tag = content / "data/minecraft/tags/worldgen/biome/has_structure/desert_pyramid.json"
    need(
        tag.is_file(),
        "the vanilla-pyramid disable tag is missing: "
        "data/minecraft/tags/worldgen/biome/has_structure/desert_pyramid.json",
    )
    doc = json.loads(tag.read_text(encoding="utf-8"))
    need(
        doc == {"replace": True, "values": []},
        f"the vanilla-pyramid disable tag is {doc}, expected a replace with no values",
    )
    vanilla_tag = resources / "data/minecraft/tags/worldgen/biome/has_structure/desert_pyramid.json"
    need(vanilla_tag.is_file(), f"{vanilla_tag} is not in the prepared 26.3 resources")
    values = json.loads(vanilla_tag.read_text(encoding="utf-8")).get("values", [])
    need(
        "minecraft:desert" in values,
        f"the vanilla pyramid tag does not name minecraft:desert ({values}): emptying it would prove nothing",
    )

    # 5. Loot: every table a chest names is carried, every item resolves.
    loot_root = content / "data" / NS / "loot_table"
    loot_tables = {str(p.relative_to(loot_root).with_suffix("")) for p in loot_root.rglob("*.json")}
    chests = 0
    for path in templates(content):
        for block in nbt.load(str(path)).get("blocks", []):
            table = block.get("nbt", {}).get("LootTable")
            if not table:
                continue
            chests += 1
            ident = table.split(":", 1)[1]
            need(
                ident in loot_tables or table.startswith("minecraft:"),
                f"{table} is named by a template and not carried",
            )
    need(chests > 0, "no template names a loot table")

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("name", "item", "id") and isinstance(value, str) and value.startswith("minecraft:"):
                    if key != "id" or "pools" not in node:
                        yield value
                yield from walk(value)
        elif isinstance(node, list):
            for value in node:
                yield from walk(value)

    loot_items = 0
    for path in (content / "data" / NS / "loot_table").rglob("*.json"):
        table = json.loads(path.read_text())
        for item in walk(table.get("pools", [])):
            if item in {"minecraft:air"}:
                continue
            need(item in items, f"{path.name}: loot item {item} is unknown to 26.3")
            loot_items += 1

    return {
        "pools": len(pools),
        "templates": len(list(templates(content))),
        "templates_named": len(used_templates),
        "processors": len(processors),
        "picks": picks,
        "spawner_rules": spawners,
        "chests": chests,
        "loot_items": loot_items,
    }


def check_advancements(content: Path) -> int:
    """Every carried advancement criterion must be in the 26.3 predicate shape.

    The engine's data-file validator (`registry_graph/fields.rs` at 0b14f8a) reads
    an `EntityPredicate` entry only when it has a string `type` key: "26.3
    predicates dispatch on `type`", and the old `condition: minecraft:…` shape is
    "a codec failure". The predicate's fields are namespaced too
    (`minecraft:entity_type`, `minecraft:location`, `minecraft:equipment`), as
    vanilla 26.3's own advancements (e.g. `adventure/kill_a_mob.json`) show.
    A package the server refuses must not pass this check.
    """
    files = sorted((content / "data" / NS / "advancement").rglob("*.json"))
    old_fields = {"type", "location", "equipment"}
    for path in files:
        rel = path.relative_to(content)
        data = json.loads(path.read_text(encoding="utf-8"))
        for name, crit in data.get("criteria", {}).items():
            conditions = crit.get("conditions", {})
            for slot in ("player", "entity"):
                if slot not in conditions:
                    continue
                entries = conditions[slot] if isinstance(conditions[slot], list) else [conditions[slot]]
                for index, entry in enumerate(entries):
                    where = f"{rel}: criteria[{name}].conditions.{slot}[{index}]"
                    if "condition" in entry:
                        raise Failure(
                            f"{where}: 26.3 predicates dispatch on `type`, the old "
                            f"`condition` key is refused ({entry['condition']!r})"
                        )
                    kind = entry.get("type")
                    need(
                        isinstance(kind, str) and kind,
                        f"{where}: no `type` key; the engine refuses the file with "
                        "'No key type in predicate'",
                    )
                    if kind != "minecraft:entity_properties":
                        continue
                    predicate = entry.get("predicate")
                    need(isinstance(predicate, dict), f"{where}: `predicate` is not an object")
                    for old in sorted(old_fields & predicate.keys()):
                        raise Failure(
                            f"{where}: predicate key `{old}` is not namespaced; 26.3 "
                            f"reads `minecraft:{old}`"
                        )
    return len(files)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--content", type=Path, default=PORT / "content")
    parser.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    parser.add_argument("--resources", type=Path, default=DEFAULT_RES)
    args = parser.parse_args()
    content: Path = args.content
    try:
        need(content.is_dir(), f"{content} is not a folder mod")
        need(args.jar.is_file(), f"{args.jar} is not the cached jar")
        need((args.resources / "facts.json").is_file(), f"{args.resources} has no facts.json")
        blocks = known_blocks(args.resources)
        items = json.loads((args.resources / "items.json").read_text(encoding="utf-8"))
        with zipfile.ZipFile(args.jar) as jar:
            carried = count_worldgen(content)
            expected = jar_counts(jar)
            need(
                carried == expected,
                f"worldgen counts {carried} differ from the jar's {expected}",
            )
            renamed = check_templates(content, jar, blocks)
            loot = len(list((content / "data" / NS / "loot_table").rglob("*.json")))
            need(loot == 10, f"{loot} loot tables, the jar has 10")
            tags = len(list((content / "data" / NS / "tags").rglob("*.json")))
            need(tags == 3, f"{tags} tags, the jar has 3")
            advancements = check_advancements(content)
            need(advancements == 3, f"{advancements} advancements, the jar has 3")
            langs = len(list((content / "assets" / NS / "lang").glob("*.json")))
            need(langs == 4, f"{langs} languages, the jar has 4")
            # The hosted package build packs assets/ + data/ only (the port
            # root's copies are injected by tools/notice.py, which the hosted
            # workflow does not run): the licence texts must travel inside the
            # packed tree, or the delivered archive carries none.
            packed = ("license.txt", "license-gpl-3.0.txt", "license-notice.md")
            missing = [n for n in packed if not (content / "assets" / NS / n).is_file()]
            need(not missing, f"the packed licence texts are missing from assets/{NS}/: {missing}")
        summary = check_worldgen(content, blocks, items, args.resources)
    except Failure as failure:
        print(f"FAIL: {failure}", file=sys.stderr)
        return 1
    print(
        "PASS: "
        f"{summary['templates']} templates ({summary['templates_named']} named by a pool, "
        f"{renamed} with the chain rename), "
        f"{summary['pools']} template pools, {summary['processors']} processors "
        f"({summary['picks']} horizon:pick — 14 swaps plus the lime and red banner "
        f"processors with 9+11 NBT designs, and the sponge processor's "
        f"{SPONGE_PICKS} joint-distribution bands; 2 horizon:pillar 8-high columns; "
        f"1 horizon:yung_pillar leg fill — {summary['spawner_rules']} spawner rules), "
        f"10 loot tables ({summary['chests']} chests in templates, "
        f"{summary['loot_items']} item entries resolve), 3 tags, 3 advancements, "
        "4 languages; the structure is yungsapi:yung_jigsaw and its set is a random "
        "spread with the mod's numbers and horizon:avoid_biomes, and the vanilla "
        "pyramid's biome tag is emptied (replace, no values)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
