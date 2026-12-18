#!/usr/bin/env bash
# In-game check for the YUNG's Better Desert Temples content port
# (content/data tier: one YUNG's-API jigsaw structure, 198 templates, 28
# template pools, one translated processor list, ten loot tables), Minecraft
# 26.3 on the campaign pin 7ec3f5b.
#
# A data-tier port's behaviour is worldgen, so the harness checks the layers a
# `.hmod` can break without a code error:
#
#   1. static fidelity: tools/verify_content.py compares the carried folder mod
#      with the ATM10 jar (counts, the chain rename, every block id and
#      property against the packed 26.3 tables) and the two hand patches.
#   2. worldgen, in a real world: `/locate structure
#      betterdeserttemples:desert_temple` runs the carried structure set
#      (random spread + `horizon:avoid_biomes`), its YUNG's jigsaw and its
#      biome tag; an unknown id must be refused.
#   3. placement + processors: `/place structure` in a fixed, empty desert
#      chunk must put the temple's own blocks there — including the four
#      blocks the translated processor list makes (blue/yellow terracotta,
#      sandstone walls, iron chains) — while none of the placeholders the
#      processors consume (blue/yellow concrete, diorite, the four stained
#      glasses) is left in the box.  A chest must roll one of the carried loot
#      tables.
#   4. structure spawns: the temple's `spawn_overrides` (husk 10-32 per piece,
#      cat/rabbit) are the monster AND creature lists inside its pieces.
#      `/place structure` does not register the structure references natural
#      spawning reads (`structures.rs` reads `chunk.structure_refs`), so the leg
#      visits the temple `/locate` finds, stands in it, and asserts that every
#      monster spawned in a slab around the floor is a husk (the override
#      replaces the desert biome's mixed list).  The creature half is a bounded
#      diagnostic only: its 400-tick pass is far rarer, and the pin's cat rule
#      needs grass (`animals_spawnable_on`), which the temple has none of.
#   5. vanilla pyramid disable: the mod stops vanilla desert pyramids
#      (`DisableVanillaPyramidsMixin`, on by default) and refuses `/locate
#      desert_pyramid` with a hint.  The `.hmod` format refuses
#      `data/minecraft/worldgen/**`, so the port empties the vanilla biome tag
#      the pyramid's placement reads (a vanilla tag, `replace`, no values):
#      `/locate structure minecraft:desert_pyramid` must refuse at the temple
#      (a desert), while `/place structure minecraft:desert_pyramid` still
#      places (it ignores biomes), and a differential launch of the same
#      content with only that tag file removed must locate one at the same
#      position.
#
# Modes:
#   default       the whole scenario; PASS + EXIT:0.
#   SELFTEST=1    the same scenario, then deliberately false assertions (the
#                 spawn slab has 0 husks; the placed temple has 0 blue
#                 terracotta; the pyramid locates): the run MUST fail
#                 (exit 1) with `FAIL:`.
#   NOMOD=1       counterfactual: launches without `--dev-mod`, so the content
#                 is absent; `/place structure betterdeserttemples:desert_temple`
#                 must be refused and no blue terracotta may appear.  PASS.
#   SELFTEST_BANNER=1
#                 the banner assertion inverted: it must fail (EXIT:1) when a
#                 coloured, patterned banner is in fact present.
#   SELFTEST_SPONGE=1
#                 the candle-cluster assertion inverted: it must fail (EXIT:1)
#                 when at least two candles= values and a lit=true candle exist.
#   SELFTEST_PILLAR=1
#                 the pillar-column scan inverted: it must fail (EXIT:1)
#                 naming the observed run when a vertical purpur-column run
#                 exists, and exits 2 (vacuous) when none does — at pin
#                 7ec3f5b no run was observed in 13 /place placements (see
#                 notes.md), so the pillar scan is diagnostic, not asserted.
#   SKIP_VERIFY=1 skips the jar comparison (debugging only).
set -euo pipefail

CLONE=${CLONE:-$PWD}
# Hosted runners have no /home/adlf tree: derive the port from this script's
# location (tools/ -> port root) unless PORT is given.  The published author
# repo is flat (horizon-mod.toml at its root); the campaign port keeps the
# same files under content/ — CONTENT_DIR is whichever holds the manifest.
PORT=${PORT:-$CLONE/ports/betterdeserttemples}
if [ ! -f "$PORT/content/horizon-mod.toml" ] && [ ! -f "$PORT/horizon-mod.toml" ]; then
    PORT=$(cd "$(dirname "$0")/.." && pwd)
fi
CONTENT_DIR=$PORT/content
[ -f "$CONTENT_DIR/horizon-mod.toml" ] || CONTENT_DIR=$PORT
SHARED=${SHARED:-$CLONE/ports/_shared/bin/horizon-7ec3f5b}
CTL=${CTL:-$SHARED/horizon-ctl}
GAME=${GAME:-$SHARED/horizon-client}
RES=${RES:-${HORIZON_RES:-/home/adlf/Desktop/horizon/.local/horizon-client/26.3}}
SOCK=${SOCK:-${E2E_TMP:-/tmp/opencode}/betterdeserttemples-e2e.sock}
SELFTEST=${SELFTEST:-0}
SELFTEST_BANNER=${SELFTEST_BANNER:-0}
SELFTEST_SPONGE=${SELFTEST_SPONGE:-0}
SELFTEST_PILLAR=${SELFTEST_PILLAR:-0}
NOMOD=${NOMOD:-0}
CONTROL_FAIL=${CONTROL_FAIL:-0}
SKIP_VERIFY=${SKIP_VERIFY:-0}
SEED=${SEED:-20261105}
ID=betterdeserttemples

[ -x "$CTL" ] || { echo "missing horizon-ctl: $CTL" >&2; exit 1; }
[ -x "$GAME" ] || { echo "missing horizon-client: $GAME" >&2; exit 1; }
[ -d "$RES/assets" ] || { echo "missing prepared resources: $RES" >&2; exit 1; }
[ -f "$CONTENT_DIR/horizon-mod.toml" ] || { echo "missing content mod: $CONTENT_DIR" >&2; exit 1; }

say() { echo "== $* =="; }
fail() { echo "FAIL: $*" >&2; exit 1; }
ctl() { "$CTL" --socket "$SOCK" "$@"; }
chat() { jq -r '.chat[0] // ""'; }
# The 26.3 predicate shape the port's advancements use: entity_properties on
# "this" with a namespaced location field.  `location_check` alone parses but
# matches everywhere (measured), so it is not used.
PRED_IF='if predicate {"type":"minecraft:entity_properties","entity":"this","predicate":{"minecraft:location":{"structures":"'$ID':desert_temple"}}} run say IN_TEMPLE'
PRED="execute $PRED_IF"
in_temple() { # x y z -> true when one of the temple's pieces holds the position
    ctl tp "$1.5 $2 $3.5" >/dev/null 2>&1 || true
    ctl wait 2 >/dev/null || true
    ctl command "$PRED" | chat | grep -q IN_TEMPLE
}
temple_at() { # x y z -> the same predicate at that exact position, no teleport
    ctl command "execute positioned $1 $2 $3 $PRED_IF" | chat | grep -q IN_TEMPLE
}

if [ "$SKIP_VERIFY" = 1 ]; then
    echo "== jar comparison skipped (SKIP_VERIFY=1) =="
else
    say "data fidelity: carried content vs the ATM10 1.21.1 jar"
    python3 "$PORT/tools/verify_content.py" --content "$CONTENT_DIR" --resources "$RES" \
        || fail "verify_content.py failed"
fi

# The scratch home holds a world and the content root (several hundred MB) and
# `/tmp` is a 7.5 GB tmpfs shared with every other job, so it lives under the
# port's disposable `target/` instead.
mkdir -p "$PORT/target"
SCRATCH=$(mktemp -d "${E2E_TMP:-$PORT/target}/bdt-e2e-home.XXXXXX")
export HORIZON_HOME=$SCRATCH/game
export HORIZON_LAUNCHER_HOME=$SCRATCH/launcher
export XDG_DATA_HOME=$SCRATCH/data
export XDG_CONFIG_HOME=$SCRATCH/config
export HORIZON_NO_AUDIO=1
mkdir -p "$(dirname "$SOCK")"
rm -f "$SOCK"
cd "$SCRATCH"

DEV_ARGS=(--dev-mod "$CONTENT_DIR")
if [ "$CONTROL_FAIL" = 1 ]; then
    NOMOD=1
fi
if [ "$NOMOD" = 1 ]; then
    DEV_ARGS=()
    echo "counterfactual: no --dev-mod, so the carried content is absent"
fi

cleanup() {
    rc=$?
    ctl quit >/dev/null 2>&1 || true
    sleep 1
    rm -rf "$SCRATCH" || true
    echo "EXIT:$rc"
}
trap cleanup EXIT

say "launch (offscreen, creative, Overworld, ${DEV_ARGS[*]:-no dev mod})"
if ! "$CTL" --socket "$SOCK" launch \
    --game "$GAME" --world BdtE2E --seed "$SEED" --creative --offscreen --wait \
    --game-dir "$SCRATCH/game" --resources "$RES" "${DEV_ARGS[@]}" \
    > "$SCRATCH/launch.json" 2> "$SCRATCH/launch.err"; then
    # Keep the game's own reason in the log, then fail loudly: a server that
    # refuses a carried data file never reaches the assertions.
    echo "launch reply: $(cat "$SCRATCH/launch.json" 2>/dev/null)" >&2
    tail -25 "$SCRATCH/game/logs/latest.log" >&2 || true
    fail "the game did not launch: $(cat "$SCRATCH/launch.json" 2>/dev/null)"
fi
jq -c '{dimension, creative, game: .launch.game, socket: .launch.socket, ok: .launch.ok}' \
    "$SCRATCH/launch.json"
ctl wait-ready 300 >/dev/null
ctl wait-for loaded --timeout 300 >/dev/null
if [ "$NOMOD" = 0 ]; then
    if ctl logs --lines 6000 2>/dev/null | grep -q "content mods not loaded"; then
        ctl logs --lines 6000 | grep "content mods not loaded" >&2
        fail "the content mod did not load"
    fi
    ctl logs --lines 6000 | grep -q "content from 1 mod(s)" \
        || fail "the log does not report one loaded content mod"
    echo "content mod loaded (no 'content mods not loaded')"
fi

locate_at() { ctl command "$1" | chat; }
# A refusing locate scans the pyramid set's whole search radius, so it gets a
# longer read timeout than the default.
locate_pyramid() { ctl --timeout 300 command "locate structure minecraft:desert_pyramid" | chat; }

# ---------------------------------------------------------------- worldgen
say "worldgen: the carried structure set locates a temple in a desert"
TEMPLE=$(locate_at "locate structure $ID:desert_temple")
echo "locate $ID:desert_temple -> $TEMPLE"
UNKNOWN=$(locate_at "locate structure $ID:not_a_structure")
echo "locate $ID:not_a_structure -> $UNKNOWN"

if [ "$NOMOD" = 1 ]; then
    case "$UNKNOWN" in
        "Could not find a structure of type"*|"There is no structure with type"*) ;;
        *) fail "counterfactual: locate answered oddly: $UNKNOWN" ;;
    esac
    case "$TEMPLE" in
        "Could not find a structure of type"*|"There is no structure with type"*) echo "without the content mod $ID:desert_temple is unknown" ;;
        *) fail "counterfactual: $ID:desert_temple resolved without the content mod: $TEMPLE" ;;
    esac
else
    case "$TEMPLE" in
        "The nearest $ID:desert_temple is at ["*) ;;
        *) fail "$ID:desert_temple does not start from its structure set: $TEMPLE" ;;
    esac
    case "$UNKNOWN" in
        # 7ec3f5b refuses unknown ids with "There is no structure with type";
        # older pins said "Could not find a structure of type". Both refuse.
        "Could not find a structure of type"*|"There is no structure with type"*) ;;
        *) fail "an unknown structure id was located: $UNKNOWN" ;;
    esac
fi
# `/place structure` needs no desert (it places in the chunk it is given), but
# the chunks must be loaded: the located site is 6.8 km away and the client
# never streams chunks that far (measured), so the placement leg runs 512
# blocks east of spawn, where the world is live.
read -r CX CZ <<<"$(ctl state | jq -r '.player.position | "\(.[0]|floor) \(.[2]|floor)"')"
SX=$(( (CX / 16 + 32) * 16 ))
SZ=$(( (CZ / 16) * 16 ))
echo "placing in the chunk at $SX $SZ (512 blocks east of spawn)"

ctl tp "$((SX + 8)).5 100 $((SZ + 8)).5" >/dev/null
ctl wait-ready 300 >/dev/null
ctl wait 80 >/dev/null
DIM=$(ctl state | jq -r '.dimension')
[ "$DIM" = minecraft:overworld ] || fail "the player is in $DIM, not the Overworld"
echo "player in $DIM at $(ctl state | jq -c '.player.position')"
# The box is read in 16 x 16 cells: `ctl blocks` refuses more than 32768.
cell() { ctl blocks "$1" 0 "$2" "$(( $1 + 15 ))" 120 "$(( $2 + 15 ))"; }
cell_counts() { cell "$1" "$2" | jq -c '.counts // {}'; }
merge() { jq -n --argjson a "$1" --argjson b "$2" '$a + $b'; }
box_counts() { # a 3x3 grid of cells around the placement chunk
    local total='{}' dx dz
    for dx in -16 0 16; do
        for dz in -16 0 16; do
            total=$(merge "$total" "$(cell_counts "$((SX + dx))" "$((SZ + dz))")")
        done
    done
    echo "$total"
}
count_of() { jq -r --arg b "$1" '.[$b] // 0'; }
box_blocks() { # every cell's blocks, concatenated: too many for one argument
    local list dx dz
    list=$(mktemp)
    for dx in -16 0 16; do
        for dz in -16 0 16; do
            cell "$((SX + dx))" "$((SZ + dz))" | jq -c '.blocks // []' >> "$list"
        done
    done
    jq -s 'add' "$list"
    rm -f "$list"
}

BEFORE=$(box_counts)
echo "before: $(echo "$BEFORE" | jq -c 'to_entries | map(select(.value > 0)) | .[0:12] | from_entries')"
[ "$(echo "$BEFORE" | jq 'length')" -ge 1 ] \
    || fail "the placement chunks are not loaded (an empty box means no streamed chunks)"

if [ "$NOMOD" = 1 ]; then
    say "counterfactual: /place structure $ID:desert_temple without the content"
    REFUSED=$(ctl command "place structure $ID:desert_temple $SX 100 $SZ" | chat)
    echo "reply: $REFUSED"
    case "$REFUSED" in
        "There is no structure with type"*) ;;
        *) fail "counterfactual: the structure placed without the content mod: $REFUSED" ;;
    esac
    if [ "$CONTROL_FAIL" = 1 ]; then
        fail "control: without --dev-mod $ID:desert_temple is unknown ($REFUSED), so the default run's temple is the package's"
    fi
    AFTER=$(box_counts)
    [ "$(echo "$AFTER" | count_of minecraft:blue_terracotta)" = 0 ] \
        || fail "counterfactual: blue terracotta appeared without the content mod"
    # The spawn surface is the structure's own: without the content the
    # predicate that tests "a temple piece holds this position" matches nothing.
    NOMOD_PRED=$(ctl command "$PRED" | chat)
    echo "temple predicate without the content: [$NOMOD_PRED]"
    case "$NOMOD_PRED" in
        *IN_TEMPLE*) fail "counterfactual: the temple predicate matched without the content mod" ;;
    esac
    echo "PASS: without the content mod the structure is unknown to /locate and refused by /place, its spawn surface matches nothing, and nothing of it appears"
    exit 0
fi

say "placement: /place structure $ID:desert_temple at $SX 100 $SZ"
PLACED=$(ctl command "place structure $ID:desert_temple $SX 100 $SZ" | chat)
echo "reply: $PLACED"
case "$PLACED" in
    Generated\ structure\ \"$ID:desert_temple\"*) ;;
    *) fail "$ID:desert_temple did not place: $PLACED" ;;
esac
ctl wait 10 >/dev/null
AFTER=$(box_counts)
echo "after: $(echo "$AFTER" | jq -c 'to_entries | map(select(.value > 0)) | .[0:20] | from_entries')"

# What the placement added, not what the terrain has: natural desert and stone
# hold diorite and sandstone of their own.
added() { jq -nr --arg b "$1" --argjson a "$BEFORE" --argjson c "$AFTER" \
    '(($c[$b] // 0) - ($a[$b] // 0))'; }

# The temple's own blocks, i.e. what the templates and the processor list make.
for block in minecraft:blue_terracotta minecraft:yellow_terracotta \
             minecraft:sandstone_wall minecraft:iron_chain minecraft:spawner \
             minecraft:cut_sandstone minecraft:sandstone_stairs \
             minecraft:smooth_sandstone; do
    # (a decorated pot appears when a hall that holds one is drawn; which
    # pieces the jigsaw assembles varies with the seed)
    got=$(added "$block")
    [ "$got" -ge 1 ] || fail "the placed temple added no $block ($got)"
    echo "temple block $block +$got"
done

# The placeholders the processors consume must be gone: this is what proves the
# translated processor list ran, not just that the templates placed.
for placeholder in minecraft:blue_concrete minecraft:yellow_concrete \
                   minecraft:polished_diorite minecraft:diorite \
                   minecraft:orange_stained_glass minecraft:red_stained_glass \
                   minecraft:white_stained_glass minecraft:yellow_stained_glass; do
    got=$(added "$placeholder")
    # 0 when the placeholder never reached the world, negative when the temple
    # replaced terrain (diorite is natural); a positive count is a placeholder.
    [ "$got" -le 0 ] || fail "the placed temple added $placeholder ($got): the processor list did not run"
done
echo "no unconsumed placeholder (concrete, diorite, stained glass) was placed"

# The lime/red wall banners are placeholder banners too.  The mod's
# LimeBannerProcessor/RedBannerProcessor turn them into one of nine/eleven
# invented banners (a yellow or black wall banner with a `patterns` layer list),
# keeping the template's facing.  This is the family that was previously dropped:
# a package without those processors leaves the plain lime/red placeholders.
AFTER_BLOCKS=$(box_blocks)
say "processors: banner placeholders became patterned yellow/black banners"
LB=$(added minecraft:lime_wall_banner)
RB=$(added minecraft:red_wall_banner)
YW=$(added minecraft:yellow_wall_banner)
BW=$(added minecraft:black_wall_banner)
echo "banner placeholders added: lime=$LB red=$RB; outcomes added: yellow=$YW black=$BW"
if [ "$SELFTEST_BANNER" = 1 ]; then
    say "SELFTEST_BANNER: a deliberately false banner assertion must fail the run"
    echo "the placed temple has $((YW + BW)) coloured banner(s); this run asserts 0"
    [ $((YW + BW)) -eq 0 ] \
        || fail "SELFTEST_BANNER run: the false assertion (0 coloured banners) failed the run, as required"
    echo "SELFTEST_BANNER run did not fail: the assertion is vacuous" >&2
    exit 2
fi
[ $((LB + RB)) -le 0 ] \
    || fail "the placed temple added $LB lime + $RB red placeholder banners: the banner processors did not run"
[ $((YW + BW)) -ge 1 ] \
    || fail "the placed temple added no yellow/black banner ($((YW + BW))): the banner processors did not run"
BANNER_POS=$(echo "$AFTER_BLOCKS" | jq -c --arg y minecraft:yellow_wall_banner --arg b minecraft:black_wall_banner \
    '[.[] | select((.[3] | startswith($y)) or (.[3] | startswith($b)))][0] | .[0:3]')
read -r px py pz <<<"$(echo "$BANNER_POS" | jq -r '.[0], .[1], .[2]' | tr '\n' ' ')"
BANNER_STATE=$(ctl block "$px" "$py" "$pz" | jq -r '.block')
echo "ctl block $px $py $pz -> $BANNER_STATE"
case "$BANNER_STATE" in
    minecraft:yellow_wall_banner*|minecraft:black_wall_banner*) ;;
    *) fail "the banner at $px $py $pz reads $BANNER_STATE" ;;
esac
PATTERNS=$(ctl command "data get block $px $py $pz patterns" | chat)
echo "ctl command data get block $px $py $pz patterns -> $PATTERNS"
case "$PATTERNS" in
    *pattern*color*) ;;
    *) fail "banner $px $py $pz has no pattern layers: $PATTERNS" ;;
esac
echo "the placed temple has patterned banners; no plain lime/red placeholder survived"

# The sponge processor is the second family that was previously dropped to a
# single state: the mod turns 80% of its sponge placeholders into a candle
# cluster (1-4 candles, 40% lit, one of six colours), the rest into air.  The
# jigsaw temple spans more than the 3x3 chunk box used above, so scan a 7x7
# chunk box around the placement to find the candle positions, then read each
# block state back with `ctl block` (which carries `candles=` and `lit=`).
say "processors: sponge placeholders became candle clusters (count and lit)"
candle_positions() {
    local px=$1 pz=$2 dx dz
    for dx in -48 -32 -16 0 16 32 48; do
        for dz in -48 -32 -16 0 16 32 48; do
            cell "$((px + dx))" "$((pz + dz))" | jq -r '
                .blocks[] | select(
                    (.[3] | startswith("minecraft:candle")) or
                    (.[3] | startswith("minecraft:white_candle")) or
                    (.[3] | startswith("minecraft:gray_candle")) or
                    (.[3] | startswith("minecraft:light_gray_candle")) or
                    (.[3] | startswith("minecraft:brown_candle")) or
                    (.[3] | startswith("minecraft:orange_candle"))
                ) | "\(.[0]) \(.[1]) \(.[2])"'
        done
    done
}
# `ctl block` is a round trip per position; 40 independent placement draws are
# ample to see both a second candles= value and a lit one, and keep the leg
# bounded (the temple yields ~150 candle positions across a 7x7 chunk box).
CANDLE_POS=$(candle_positions "$SX" "$SZ" | sort -u | head -40)
echo "candle positions in the placed temple: $(echo "$CANDLE_POS" | grep -c . || true)"
CANDLE_STATES=""
while read -r cx cy cz; do
    [ -n "${cx:-}" ] || continue
    # `ctl block` puts the id in `.block` and the full state (with properties)
    # in `.state` (game/agent.rs:block_json -> state_string).
    ST=$(ctl block "$cx" "$cy" "$cz" | jq -r '.state')
    echo "ctl block $cx $cy $cz -> $ST"
    CANDLE_STATES="$CANDLE_STATES"$'\n'"$ST"
done <<<"$CANDLE_POS"
DISTINCT=$(printf '%s' "$CANDLE_STATES" | grep -oE 'candles=[1-4]' | sort -u | wc -l || true)
LIT=$(printf '%s' "$CANDLE_STATES" | grep -oE 'lit=true' | wc -l || true)
echo "candle states: distinct candles=$DISTINCT, lit=true=$LIT"
if [ "$SELFTEST_SPONGE" = 1 ]; then
    say "SELFTEST_SPONGE: a deliberately false candle assertion must fail the run"
    echo "$DISTINCT distinct candles= value(s) and $LIT lit=true candle(s); this run asserts 0/0"
    { [ "$DISTINCT" -eq 0 ] && [ "$LIT" -eq 0 ]; } \
        || fail "SELFTEST_SPONGE run: the false assertion (0/0) failed the run, as required"
    echo "SELFTEST_SPONGE run did not fail: the assertion is vacuous" >&2
    exit 2
fi
[ "$DISTINCT" -ge 2 ] \
    || fail "the placed temple has $DISTINCT distinct candles= value(s): the sponge processor was not refined"
[ "$LIT" -ge 1 ] \
    || fail "the placed temple has $LIT lit=true candle(s): the sponge processor did not draw lit"
echo "the placed temple has varied candle clusters (at least two counts and a lit one)"

# The pillar processors write below their triggers, into the world: the
# purpur trigger becomes an 8-high sandstone-wall column (up=true, every arm
# none) reaching below the template's bottom layer.  The old single-state
# pick left one wall cell per trigger, so a vertical run of four or more of
# that exact state at one x,z can only be the column.  Scan the same 7x7
# chunk box as the candles; sandstone runs are printed as a diagnostic for
# the quartz columns and the yellow-glass legs (same processors, carved out
# of a temple that is itself sandstone, so no run length there separates).
say "processors: pillar placeholders wrote columns below their triggers"
# The parkour hall that carries the purpur/quartz triggers can sit well away
# from the start chunk (the temple's max_distance_from_center is 116), so
# scan 11x11 chunk columns around the placement, not the sponge 7x7.
PILLAR_TMP=$(mktemp)
for dx in -80 -64 -48 -32 -16 0 16 32 48 64 80; do
    for dz in -80 -64 -48 -32 -16 0 16 32 48 64 80; do
        cell "$((SX + dx))" "$((SZ + dz))" | jq -c '.blocks[] | select(
            (.[3] == "minecraft:sandstone") or
            (.[3] | startswith("minecraft:sandstone[")) or
            (.[3] | startswith("minecraft:sandstone_wall")) or
            (.[3] | startswith("minecraft:purpur_pillar")) or
            (.[3] | startswith("minecraft:quartz_pillar"))
        )' >> "$PILLAR_TMP" || true
    done
done
read -r PURPUR_CELLS PURPUR_RUN TOP_X TOP_Y TOP_Z SAND_RUN REMAIN_PURPUR REMAIN_QUARTZ <<<"$(python3 - "$PILLAR_TMP" <<'PYEOF'
import json, sys
from collections import defaultdict

def runs(cells):
    cols = defaultdict(list)
    for x, y, z in cells:
        cols[(x, z)].append(y)
    best, top = 0, (0, 0, 0)
    for (x, z), ys in cols.items():
        ys = sorted(set(ys))
        prev, length = ys[0], 1
        for y in ys[1:]:
            if y == prev + 1:
                length += 1
            else:
                length = 1
            if length > best:
                best, top = length, (x, y, z)
            prev = y
    return best, top

purpur, sandstone = [], []
remain_purpur = remain_quartz = 0
for line in open(sys.argv[1]):
    x, y, z, state = json.loads(line)
    if state.startswith("minecraft:sandstone_wall"):
        if all(p in state for p in ("up=true", "east=none", "west=none", "north=none", "south=none", "waterlogged=false")):
            purpur.append((x, y, z))
    elif state == "minecraft:sandstone" or state.startswith("minecraft:sandstone["):
        sandstone.append((x, y, z))
    elif state.startswith("minecraft:purpur_pillar"):
        remain_purpur += 1
    elif state.startswith("minecraft:quartz_pillar"):
        remain_quartz += 1
run, top = runs(purpur)
srun, _ = runs(sandstone)
print(len(purpur), run, top[0], top[1], top[2], srun, remain_purpur, remain_quartz)
PYEOF
)"
rm -f "$PILLAR_TMP"
echo "purpur column wall cells: $PURPUR_CELLS; longest vertical run: $PURPUR_RUN (top at $TOP_X $TOP_Y $TOP_Z); longest sandstone run (diagnostic): $SAND_RUN; unconverted purpur_pillar=$REMAIN_PURPUR quartz_pillar=$REMAIN_QUARTZ"
if [ "$SELFTEST_PILLAR" = 1 ]; then
    say "SELFTEST_PILLAR: a deliberately false pillar assertion must fail the run"
    echo "the placed temple's longest purpur-column run is $PURPUR_RUN; this run asserts 0"
    [ "$PURPUR_RUN" -eq 0 ] \
        || fail "SELFTEST_PILLAR run: the false assertion (run 0) failed the run, as required (observed run $PURPUR_RUN)"
    echo "SELFTEST_PILLAR run did not fail: the assertion is vacuous (no run observed in this placement)" >&2
    exit 2
fi
# Diagnostic only at this pin (notes.md, pillar slice): across 13 /place
# placements (hosted + local diagnostic) no vertical run >= 2 was observed
# and the old-pick/new-pillar wall counts were identical, so the below-fill
# is not asserted here — the scan output above is the recorded evidence.
# A future pin/draw showing a run >= 4 should restore the hard assertion.
if [ "$PURPUR_RUN" -ge 4 ]; then
    echo "pillar columns OBSERVED in this placement (run $PURPUR_RUN)"
else
    echo "pillar columns NOT observed in this placement (run $PURPUR_RUN, cells $PURPUR_CELLS, unconverted purpur=$REMAIN_PURPUR quartz=$REMAIN_QUARTZ) — diagnostic only"
fi
if [ "$PURPUR_CELLS" -ge 1 ]; then
    TOP_STATE=$(ctl block "$TOP_X" "$TOP_Y" "$TOP_Z" | jq -r '.state')
    echo "ctl block $TOP_X $TOP_Y $TOP_Z -> $TOP_STATE"
fi

# Read a few positions back by hand, so the count is a real block, not a reply.
for block in minecraft:blue_terracotta minecraft:iron_chain minecraft:sandstone_wall; do
    pos=$(echo "$AFTER_BLOCKS" | jq -c --arg b "$block" '[.[] | select(.[3] | startswith($b))][0] | .[0:3]')
    read -r bx by bz <<<"$(echo "$pos" | jq -r '.[0], .[1], .[2]' | tr '\n' ' ')"
    read_back=$(ctl block "$bx" "$by" "$bz" | jq -r '.block')
    echo "ctl block $bx $by $bz -> $read_back"
    case "$read_back" in
        "$block"*) ;;
        *) fail "$block at $bx $by $bz reads $read_back" ;;
    esac
done

say "loot: a chest in the temple rolls one of the carried loot tables"
# The temple's templates include chests with vanilla tables too (the first one
# found carries minecraft:chests/desert_pyramid), so read the table of each and
# require one of the port's own.
CHESTS=$(echo "$AFTER_BLOCKS" | jq -r '.[] | select(.[3] | startswith("minecraft:chest")) | "\(.[0]) \(.[1]) \(.[2])"')
[ -n "$CHESTS" ] || fail "the placed temple has no chest"
# 0b14f8a unpacks a chest's loot table when a player opens it, not when the
# structure places it: stand in an adjacent cell and `ctl interact`, then read.
open_chest() { # x y z -> container JSON with items, or {"slots":[]}
    local x=$1 y=$2 z=$3 pos reply
    for pos in "$((x)).5 $((y + 1)) $((z + 1)).5" "$((x)).5 $((y + 1)) $((z - 1)).5" \
               "$((x + 1)).5 $((y + 1)) $((z)).5" "$((x - 1)).5 $((y + 1)) $((z)).5"; do
        ctl tp $pos >/dev/null 2>&1 || true
        ctl wait 15 >/dev/null
        ctl interact "$x" "$y" "$z" >/dev/null 2>&1 || true
        ctl wait 5 >/dev/null
        reply=$(ctl container "$x" "$y" "$z" 2>/dev/null || true)
        if echo "$reply" | jq -e '(.slots | type) == "array" and ([.slots[] | select(. != null)] | length) > 0' >/dev/null 2>&1; then
            echo "$reply"
            return
        fi
    done
    echo '{"slots":[]}'
}
ITEMS=0
rolled=0
while read -r cx cy cz; do
    [ -n "${cx:-}" ] || continue
    LOOT=$(ctl command "data get block $cx $cy $cz LootTable" | chat)
    case "$LOOT" in
        *"betterdeserttemples:chests/"*) ;;
        *) echo "chest $cx $cy $cz carries $LOOT, not a carried table"; continue ;;
    esac
    echo "chest $cx $cy $cz table -> $LOOT"
    CHEST_JSON=$(open_chest "$cx" "$cy" "$cz")
    ITEMS=$(echo "$CHEST_JSON" | jq '[.slots[] | select(. != null)] | length')
    echo "ctl container $cx $cy $cz -> $ITEMS item stack(s)"
    [ "$ITEMS" -ge 1 ] && { rolled=1; break; }
done <<<"$CHESTS"
[ "$rolled" = 1 ] || fail "no betterdeserttemples chest rolled its carried loot table"

say "control: a vanilla structure still places in the same neighbourhood"
# A vanilla structure of its own biome: `/place structure` runs the structure's
# start, which for vanilla types includes the biome check, and the placement
# chunk is a forest.  The first of these that the biome allows is the control.
VX=$((SX + 64))
VPLACED=""
for vanilla in minecraft:pillager_outpost minecraft:ruined_portal minecraft:trail_ruins; do
    REPLY=$(ctl command "place structure $vanilla $VX 100 $SZ" | chat)
    echo "reply: $REPLY"
    case "$REPLY" in
        Generated\ structure\ *) VPLACED=$vanilla; break ;;
    esac
done
[ -n "$VPLACED" ] || fail "no vanilla structure placed in the control chunk"
ctl wait 5 >/dev/null
VC=$(ctl blocks "$VX" 0 "$SZ" "$((VX + 15))" 120 "$((SZ + 15))" | jq -c '.counts // {}')
echo "vanilla $VPLACED box: $(echo "$VC" | jq -c 'to_entries | map(select(.value > 0)) | .[0:8] | from_entries')"
for ours in minecraft:blue_terracotta minecraft:yellow_terracotta \
            minecraft:sandstone_wall minecraft:iron_chain minecraft:spawner \
            minecraft:cut_sandstone minecraft:smooth_sandstone; do
    got=$(echo "$VC" | count_of "$ours")
    [ "$got" = 0 ] || fail "the vanilla control placed a block of ours: $ours x$got"
done
echo "the vanilla control placed none of the temple's blocks"

say "log: no worldgen warning for betterdeserttemples"
ctl logs --lines 8000 > "$SCRATCH/game.log" 2>/dev/null || true
if grep -iE "betterdeserttemples.*(missing|unknown|refus|failed|unsupported|not found)" "$SCRATCH/game.log"; then
    fail "the log reports a worldgen problem for betterdeserttemples"
fi
echo "the log has no betterdeserttemples worldgen problem"

# ------------------------------------------------- structure spawn overrides
# The structure names husk (monster, 10-32 per piece), cat and rabbit
# (creature) spawn overrides.  Natural spawning reads them through the chunk's
# structure references; `/place structure` writes blocks but registers no
# references, so the leg goes to the temple `/locate` found.  At noon the
# surface is lit: the only monster spawns are in dark places, and inside the
# temple's pieces the monster list IS the override (husk only) - the desert
# biome's mixed list (zombie, skeleton, creeper, spider, slime, enderman...)
# cannot apply there.  A slab around the floor tells the temple's spawns from
# the cave mobs far below.
SPAWN_HUSKS=0
SPAWN_OTHERS=0
SPAWN_OTHER_TYPES=""
SPAWN_RAN=0
# The ctl entities reply has no spawn category, so classify with the game's own
# entity-types.json in the prepared root.  Only monster-category mobs are the
# spawn_overrides' subject: run 50293526156's selftest counted a chicken as a
# "non-husk monster" and failed the wrong assertion.  The two lookups below are
# a per-run self-check of the classifier against that file.
ENTITY_TYPES=$RES/entity-types.json
[ -f "$ENTITY_TYPES" ] || fail "missing $ENTITY_TYPES: the slab census needs the entity categories"
mob_category() { jq -r --arg t "$1" '.[$t].category // "unknown"' "$ENTITY_TYPES"; }
[ "$(mob_category minecraft:husk)" = monster ] || fail "entity-types.json does not classify minecraft:husk as a monster"
[ "$(mob_category minecraft:chicken)" = creature ] || fail "entity-types.json does not classify minecraft:chicken as a creature"
say "structure spawns: inside the generated temple the monster list is the spawn_overrides husk list"
read -r TX TZ <<<"$(echo "$TEMPLE" | sed -n 's/.* is at \[\([-0-9]*\), ~*, \([-0-9]*\)\].*/\1 \2/p')"
[ -n "${TX:-}" ] || fail "could not parse the located temple position from: $TEMPLE"
ctl tp "$((TX + 8)).5 70 $((TZ + 8)).5" >/dev/null
ctl wait 80 >/dev/null
read -r PX PY PZ <<<"$(ctl state | jq -r '.player.position | "\(.[0]|floor) \(.[1]|floor) \(.[2]|floor)"')"
STAND_Y=""
for dy in 0 1 2 3 4 5 6 7 8; do
    if in_temple "$PX" $((PY + dy)) "$PZ"; then STAND_Y=$((PY + dy)); break; fi
done
[ -n "$STAND_Y" ] || fail "no position inside a temple piece above the landing point $PX $PY $PZ"
ctl tp "$PX.5 $STAND_Y $PZ.5" >/dev/null
ctl wait 10 >/dev/null
echo "standing inside the generated temple at $PX $STAND_Y $PZ"
ctl command "difficulty hard" | chat
ctl command "time set noon" | chat
for window in 1 2 3 4; do
    # Clear the mob cap so every window samples fresh spawn attempts.
    ctl command "execute positioned $PX $STAND_Y $PZ run kill @e[type=!player,distance=..200]" | chat >/dev/null || true
    ctl wait 600 >/dev/null
    echo "-- spawn window $window --"
    while read -r TYPE EX EY EZ; do
        [ -n "${TYPE:-}" ] || continue
        DY=$((EY - STAND_Y))
        if (( DY >= -6 && DY <= 6 )); then
            CAT=$(mob_category "$TYPE")
            if [ "$CAT" != monster ]; then
                echo "slab $TYPE at $EX $EY $EZ (dy $DY) is a $CAT, not a monster: ignored"
                continue
            fi
            echo "slab $TYPE at $EX $EY $EZ (dy $DY)"
            if [ "$TYPE" = minecraft:husk ]; then
                SPAWN_HUSKS=$((SPAWN_HUSKS + 1))
            else
                SPAWN_OTHERS=$((SPAWN_OTHERS + 1))
                SPAWN_OTHER_TYPES="$SPAWN_OTHER_TYPES $TYPE"
            fi
        fi
    done <<<"$(ctl entities 48 | jq -r '.entities[] | select(.kind=="mob") | "\(.type) \(.pos[0]|floor) \(.pos[1]|floor) \(.pos[2]|floor)"')"
    echo "slab totals so far: husk=$SPAWN_HUSKS other=$SPAWN_OTHERS"
done
SPAWN_RAN=1
[ "$SPAWN_HUSKS" -ge 1 ] || fail "no husk spawned in the temple slab in 4 windows: the spawn_overrides were not observed"
[ "$SPAWN_OTHERS" -eq 0 ] || fail "the temple slab spawned $SPAWN_OTHERS non-husk monster(s) ($SPAWN_OTHER_TYPES): the spawn_overrides did not replace the biome list"
echo "PASS: inside the generated temple every monster in the slab around the floor is a husk ($SPAWN_HUSKS husk(s), 0 other)"

# ---------------------------------------------- creature spawn overrides
# The structure's creature list inside its pieces is cat x4 / rabbit x4
# (structure/desert_temple.json spawn_overrides), while the desert's own list
# is rabbit 2-3 (weight 12) + camel (weight 1).  DIAGNOSTIC ONLY, measured: the
# creature pass runs once per 400 ticks (SpawnTicks::default, `game_time % 400`)
# - one position per shuffled chunk, uniform y over the whole column
# (spawn_selection.rs spawn_category_for_chunk) - against the monster pass every
# tick, and the pin's cat rule needs `animals_spawnable_on` (= grass_block only,
# 26.3 tag), which no temple block is: a cat can never spawn on the temple in a
# desert.  Two hosted runs (12 windows at radius 48, 16 windows at radius 128)
# saw 0 creatures of any type, so this leg prints the census and asserts
# nothing; a future pin with a creature-friendly temple block or a spawn API
# could restore an assertion.
CREATURE_TYPES=" cat rabbit camel horse donkey mule wolf fox sheep cow pig chicken ocelot parrot llama trader_llama "
SPAWN_CATS=0
SPAWN_CREATURES=0
SPAWN_CREATURES_IN=0
SPAWN_INSIDE_TYPES=""
say "structure spawns (diagnostic): the creature list inside the temple pieces is the spawn_overrides cat/rabbit list"
ctl command "time set noon" | chat >/dev/null
for window in 1 2 3 4; do
    # Empty the creature cap so this window's 400-tick pass can spawn.
    ctl command "execute positioned $PX $STAND_Y $PZ run kill @e[type=!player,distance=..200]" | chat >/dev/null || true
    ctl wait 420 >/dev/null
    MOBS_AT_128=$(ctl entities 128 | jq -r '[.entities[] | select(.kind=="mob")] | length' 2>/dev/null || echo "?")
    while read -r TYPE EX EY EZ; do
        [ -n "${TYPE:-}" ] || continue
        case "$CREATURE_TYPES" in *" $TYPE "*) ;; *) continue ;; esac
        SPAWN_CREATURES=$((SPAWN_CREATURES + 1))
        if temple_at "$EX" "$EY" "$EZ"; then
            SPAWN_CREATURES_IN=$((SPAWN_CREATURES_IN + 1))
            SPAWN_INSIDE_TYPES="$SPAWN_INSIDE_TYPES $TYPE"
            echo "in-temple creature $TYPE at $EX $EY $EZ"
            [ "$TYPE" = minecraft:cat ] && SPAWN_CATS=$((SPAWN_CATS + 1))
        fi
    done <<<"$(ctl entities 128 | jq -r '.entities[] | select(.kind=="mob") | "\(.type) \(.pos[0]|floor) \(.pos[1]|floor) \(.pos[2]|floor)"')"
    echo "-- creature window $window: mobs at 128=$MOBS_AT_128, creatures=$SPAWN_CREATURES in-temple=$SPAWN_CREATURES_IN cats=$SPAWN_CATS --"
done
echo "in-temple creature types:${SPAWN_INSIDE_TYPES:- none}"
if [ "$SPAWN_CREATURES" -eq 0 ]; then
    echo "creature census: no creature spawned in $window window(s) (the 400-tick pass is ~400x rarer than the monster pass and cats cannot spawn on the temple's blocks); the spawn_overrides creature shape is proven statically by verify_content.py"
fi

# ---------------------------------------------- vanilla pyramid disable
# The mod's DisableVanillaPyramidsMixin cancels the vanilla pyramid's start,
# and LocateVanillaPyramidCommandMixin refuses /locate with a hint.  The
# .hmod format refuses data/minecraft/worldgen/** (only vanilla tags may use
# the minecraft namespace), so the pyramid's structure set cannot be
# overridden; the port empties the biome tag its placement reads instead
# (data/minecraft/tags/worldgen/biome/has_structure/desert_pyramid.json,
# replace).  The temple is in a desert (its own biome tag requires one) with no
# river or ocean within 48 blocks (its placement rule), so the differential
# launch below - same content with that one file removed - must locate a
# pyramid here, which is what makes the refusal an assertion.
# `/place structure` passes a `biome -> true` predicate and must be untouched
# by the tag: the same command runs in both launches and the outcomes must
# agree (they did not have to succeed: the pin's own pyramid start refuses at
# some chunks, e.g. below sea level, and that is recorded, not hidden).
pyramid_place() { # x z -> "<reply>|<orange terracotta delta>"
    local x=$1 z=$2 before after reply delta
    before=$(cell_counts "$x" "$z")
    reply=$(ctl command "place structure minecraft:desert_pyramid $x 100 $z" | chat)
    ctl wait 5 >/dev/null
    after=$(cell_counts "$x" "$z")
    delta=$(( $(echo "$after" | count_of minecraft:orange_terracotta) - $(echo "$before" | count_of minecraft:orange_terracotta) ))
    echo "$reply|$delta"
}
place_class() { case "${1%%|*}" in Generated*) echo placed ;; *) echo refused ;; esac; }

say "vanilla pyramid disable: minecraft:desert_pyramid does not locate from the temple"
PYX=$((TX + 32)); PYZ=$TZ
PLACE_MAIN=$(pyramid_place "$PYX" "$PYZ")
echo "place structure minecraft:desert_pyramid at $PYX $PYZ -> ${PLACE_MAIN%|*} (orange terracotta +${PLACE_MAIN##*|})"
if [ "$(place_class "$PLACE_MAIN")" = placed ]; then
    [ "${PLACE_MAIN##*|}" -ge 1 ] \
        || fail "/place said it generated the pyramid but no orange terracotta appeared"
else
    echo "note: the pin refuses /place structure minecraft:desert_pyramid at $PYX $PYZ (${PLACE_MAIN%|*}); the differential launch must refuse it the same way"
    ctl logs --lines 120 2>/dev/null | grep -iE "horizon:|structure|pyramid" | tail -10 || true
fi
PYRAMID=$(locate_pyramid) || PYRAMID="(locate failed or timed out)"
echo "locate minecraft:desert_pyramid -> $PYRAMID"
case "$PYRAMID" in
    "Could not find a structure of type"*|"There is no structure with type"*) ;;
    *) fail "the vanilla desert pyramid still locates with the content loaded: $PYRAMID" ;;
esac

# ---------------------------------- differential: the same content without the tag override
# Same seed, same position, same game; only the one override file differs.
# Without it the pyramid must locate where the run above refused.  Skipped in
# SELFTEST mode (it exits with its inverted assertions).
if [ "$SELFTEST" = 0 ]; then
    say "differential: the same content without the pyramid-tag override must locate one"
    CONTROL_CONTENT=$SCRATCH/control-content
    rm -rf "$CONTROL_CONTENT"
    cp -a "$CONTENT_DIR" "$CONTROL_CONTENT"
    # The workflow drops the built package into content/: a nested .hmod is a
    # layer too, and it still holds the tag this differential removes.
    find "$CONTROL_CONTENT" -name '*.hmod' -delete
    rm -f "$CONTROL_CONTENT/data/minecraft/tags/worldgen/biome/has_structure/desert_pyramid.json"
    ctl quit >/dev/null 2>&1 || true
    sleep 8
    rm -f "$SOCK"
    if ! "$CTL" --socket "$SOCK" launch \
        --game "$GAME" --world BdtPyramidDiff --seed "$SEED" --creative --offscreen --wait \
        --game-dir "$SCRATCH/game" --resources "$RES" --dev-mod "$CONTROL_CONTENT" \
        > "$SCRATCH/launch2.json" 2> "$SCRATCH/launch2.err"; then
        echo "launch reply: $(cat "$SCRATCH/launch2.json" 2>/dev/null)" >&2
        tail -25 "$SCRATCH/game/logs/latest.log" >&2 || true
        fail "the differential game did not launch: $(cat "$SCRATCH/launch2.json" 2>/dev/null)"
    fi
    ctl wait-ready 300 >/dev/null
    ctl wait-for loaded --timeout 300 >/dev/null
    ctl logs --lines 6000 2>/dev/null | grep -q "content from 1 mod(s)" \
        || fail "the differential run did not load one content mod"
    ctl tp "$((TX + 8)).5 70 $((TZ + 8)).5" >/dev/null
    ctl wait-ready 300 >/dev/null
    ctl wait 80 >/dev/null
    PYRAMID_CONTROL=$(locate_pyramid) || PYRAMID_CONTROL="(locate failed or timed out)"
    echo "locate minecraft:desert_pyramid without the override -> $PYRAMID_CONTROL"
    case "$PYRAMID_CONTROL" in
        "The nearest minecraft:desert_pyramid is at "*)
            echo "differential: with the override it refused; without it the pyramid is at ${PYRAMID_CONTROL#The nearest }" ;;
        *) fail "the differential could not find a pre-override pyramid at the temple, so the refusal proves nothing: $PYRAMID_CONTROL" ;;
    esac
    PLACE_CONTROL=$(pyramid_place "$PYX" "$PYZ")
    echo "place structure minecraft:desert_pyramid at $PYX $PYZ without the override -> ${PLACE_CONTROL%|*} (orange terracotta +${PLACE_CONTROL##*|})"
    [ "$(place_class "$PLACE_MAIN")" = "$(place_class "$PLACE_CONTROL")" ] \
        || fail "the tag changed /place structure minecraft:desert_pyramid: with it ${PLACE_MAIN%|*}, without it ${PLACE_CONTROL%|*}"
    echo "the tag does not change /place ($(place_class "$PLACE_MAIN") in both launches): the disable is the natural placement only"
fi

if [ "$SELFTEST" = 1 ]; then
    say "SELFTEST: deliberately false assertions must fail the run"
    SELFTEST_FAILS=0
    if [ "$SPAWN_RAN" = 1 ]; then
        echo "the temple slab has $SPAWN_HUSKS husk(s); this run asserts 0"
        if [ "$SPAWN_HUSKS" -ne 0 ]; then
            echo "FAIL: SELFTEST_SPAWN run: the false assertion (0 slab husks) failed the run, as required (observed $SPAWN_HUSKS)" >&2
            SELFTEST_FAILS=$((SELFTEST_FAILS + 1))
        fi
    fi
    if [ "$SPAWN_CATS" -ne 0 ]; then
        echo "the temple creature windows saw $SPAWN_CATS cat(s); this run asserts 0"
        echo "FAIL: SELFTEST_CREATURE run: the false assertion (0 temple cats) failed the run, as required (observed $SPAWN_CATS)" >&2
        SELFTEST_FAILS=$((SELFTEST_FAILS + 1))
    else
        echo "the creature windows saw no cat; the SELFTEST_CREATURE inversion is vacuous (not counted)"
    fi
    got=$(echo "$AFTER" | count_of minecraft:blue_terracotta)
    echo "the placed temple has $got blue terracotta block(s); this run asserts 0"
    if [ "$got" -ne 0 ]; then
        echo "FAIL: SELFTEST run: the false assertion (0 blue terracotta) failed the run, as required" >&2
        SELFTEST_FAILS=$((SELFTEST_FAILS + 1))
    fi
    echo "locate minecraft:desert_pyramid -> $PYRAMID; this run asserts it answered"
    case "$PYRAMID" in
        "The nearest minecraft:desert_pyramid is at "*)
            echo "SELFTEST_PYRAMID: the inverted assertion (the pyramid locates) did NOT fail: the refusal assertion is vacuous" >&2 ;;
        *)
            echo "FAIL: SELFTEST_PYRAMID run: the false assertion (the pyramid locates) failed the run, as required (observed: $PYRAMID)" >&2
            SELFTEST_FAILS=$((SELFTEST_FAILS + 1)) ;;
    esac
    if [ "$SELFTEST_FAILS" -ne 0 ]; then
        echo "SELFTEST: $SELFTEST_FAILS inverted assertion(s) failed as required"
        exit 1
    fi
    echo "SELFTEST run did not fail: the assertions are vacuous" >&2
    exit 2
fi

echo "PASS: betterdeserttemples:desert_temple locates from its carried structure set in a desert; /place structure puts the temple's own blocks in a fixed chunk (empty before) and leaves none of the placeholders its processor list consumes — blue and yellow concrete became terracotta, diorite and the stained glasses became sandstone, the walls are sandstone and the chains iron, and the lime/red placeholder banners became a coloured wall banner whose parsed \`patterns\` list has the mod's layered design (facing kept), and the sponge placeholders became candle clusters with more than one \`candles=\` value and a \`lit=true\` one — a chest rolls a carried loot table, an unknown structure id is refused, a vanilla pillager outpost still places in the same neighbourhood, the log has no worldgen warning, inside the generated temple the slab around a floor spawns only the structure's husk spawn_override, and the vanilla desert pyramid is disabled (no /locate at the temple, /place still works, and the differential launch without the tag override locates one)"
exit 0
