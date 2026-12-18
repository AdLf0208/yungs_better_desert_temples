# Licence notice — YUNG's Better Desert Temples, Horizon port

This package is the data half of **YUNG's Better Desert Temples**, carried to
Horizon (Minecraft Java 26.3) by the ATM10 → Horizon porting campaign.

## What this package is

- **Upstream mod:** YUNG's Better Desert Temples
  (`betterdeserttemples`), version **1.21.1-NeoForge-4.1.5**.
- **Upstream authors:** YUNGNICKYOUNG, Tera.
- **Upstream source:** <https://github.com/YUNG-GANG/YUNGs-Better-Desert-Temples>
  (branch `1.21.1`, commit `22dd0615a196c18057cf3baeb2ee1e9f1c420fb9`).
- **Upstream page:** <https://www.curseforge.com/minecraft/mc-mods/yungs-better-desert-temples-neoforge>
- **Jar this package was carried from:** `YungsBetterDesertTemples-1.21.1-NeoForge-4.1.5.jar`,
  905,839 B, SHA-1 `90529257dbd92558998c65178294bc7b2fd16a64` (equal to the jar
  All the Mods 10 ships), SHA-256
  `2c3191ad447092cc7873a06e92f16bd3e2ff9dc31e93268b8893d06dd89e1fd6`.
- **Required upstream library:** YUNG's API (`yungsapi`), version
  1.21.1-NeoForge-5.1.4 or later. Its structure and element types are read by
  Horizon itself (`horizon_world::worldgen::structure::jigsaw`); no file of that
  library is copied here.

## Licence

The mod's own `META-INF/neoforge.mods.toml` declares `license="LGPLv3"`, and the
jar ships the GNU Lesser General Public License version 3 as
`LICENSE_YungsBetterDesertTemples` (reproduced here as `LICENSE`). The LGPL
version 3 incorporates the GNU General Public License version 3 by reference,
reproduced here as `LICENSE-GPL-3.0`.

Every file of the mod's data and assets in this package (`data/**`,
`assets/**`) is carried from that jar. Files written by the port itself are
`horizon-mod.toml`, `worldgen/structure_set/desert_temples.json` and
`worldgen/processor_list/main.json` (see the port's `notes.md`), and are
released under the same licence, as the LGPL requires of a work based on it.

**The complete corresponding source of this package** is the jar named above
plus the campaign's port directory (`content/`, `tools/apply_patches.py`), which
regenerates every carried file from it. Redistribution is permitted under
LGPL-3.0 with that source; the campaign still asks the maintainer before it
publishes (ARCHITECTURE.md §8).
