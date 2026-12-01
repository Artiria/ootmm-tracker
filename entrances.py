#!/usr/bin/env python3
"""
entrances.py - which entrance leads where, read from the ROM.

Entrance shuffle is the one thing every OoTMM tracker either leaves out or asks
the spoiler for. It does not have to: the generator writes the shuffled
entrances into the ROM the same way it writes the item placement, because the
game needs them to know where a door goes.

    typedef struct { u32 key; u32 value; } Entrance;   -- entrance.c
    ... terminated by key == 0xFFFFFFFF. Only the entrances that CHANGE are
    written (randomizer/entrances.ts), so a seed without entrance shuffle
    carries just the OoT<->MM link, one row each way.

It comes in two layouts:

  * up to v33.0, one table per game: 0xF0800000 for OoT's entrances,
    0xF0900000 for MM's. Keys are the game's own; MASK_FOREIGN_ENTRANCE
    (0x80000000) on `value` means "the other game's entrance".
  * after v33.0 (OoTMM master, 12 Nov 2026, "New single table system for
    entrance overrides"), ONE table at 0xF0800000 for both, uncompressed and
    sorted by key. Bit 31 now means "an MM entrance", on either side, and
    0xF0900000 is gone.

One rule reads the 0xF0800000 table in both: bit 31 of a side means MM. In
v33.0's OoT table that is what it already said -- its keys never carry the
bit, and a foreign value seen from OoT is an MM one. Only v33.0's MM table
needs the old reading, and it is looked for only when the first table holds
no MM key: in the single table the MM->OoT link is always there.

`key` and `value` are entrance ids in each game's own numbering (OoT: the
entrance table index; MM: scene << 9 | spawn << 4, plus OoTMM's own ids past
0x10000). What they are called, and where each one is, comes from OoTMM's
`data/defs/entrances.yml` (602 entries: id, type, the area on each side, the
reverse entrance), which is a label dictionary exactly like the pool CSVs.

The live side is `gSaveContext.entrance` (OoT `entranceIndex` at +0x00, MM
`entrance` at MmSave+0x00): Play_TransitionDone in OoTMM resolves the override
and loads the scene with the DESTINATION id, so when the save's entrance
changes to a value that is a `value` in the table, the player just came
through the matching `key`. That is what the overlay watches. Ambiguity is
real and is reported as such: if the destination could also be reached by its
vanilla entrance (one that is not itself shuffled), the pairing is "probable",
and the scene the player was in before the transition is used to settle it
when it can (`maps` in the yml names that scene).

    python entrances.py ROM.z64          # print the seed's shuffled entrances
"""

import pathlib
import re
import struct
import sys

import paths
import rom as romlib

DATA = pathlib.Path(paths.data_dir())

VROM = 0xF0800000          # COMBO_VROM_ENTRANCES: OoT's table, or the single one
VROM_MM_V33 = 0xF0900000   # MM's own table, up to v33.0
MM = 0x80000000            # bit 31 of a side in the 0xF0800000 table: an MM entrance
FOREIGN = 0x80000000       # MASK_FOREIGN_ENTRANCE: in MM's v33.0 table, an OoT value
END = 0xFFFFFFFF

_ROW = re.compile(r"^([A-Z0-9_]+):\s*\{(.*)\}\s*$", re.M)


def load_defs(path=None):
    """{(game, id): {"name", "type", "areas": [from, to], "maps": [from, to],
    "reverse"}} out of entrances.yml. Parsed by hand: it is one flow-mapping per
    line and nothing else, and it keeps the tracker free of a YAML dependency."""
    # entrances.yml is one of OoTMM's label dictionaries, like the pools and
    # gi.yml, so it follows the data/ in force -- an adopted download brings
    # its own. It used to be read from the bundled folder alone, which made
    # the override true for check names and false for entrance names, in the
    # same run. (Round 1 of the audit, 1 sep 2026.)
    p = pathlib.Path(path) if path else pathlib.Path(paths.data_file("entrances.yml", DATA))
    out = {}
    for m in _ROW.finditer(p.read_text(encoding="utf-8")):
        name, body = m.group(1), m.group(2)
        g = re.search(r"\bgame:\s*(\w+)", body)
        i = re.search(r"\bid:\s*(0x[0-9a-fA-F]+|\d+)", body)
        if not g or not i:
            continue
        t = re.search(r"\btype:\s*([\w-]+)", body)
        areas = re.search(r"\bareas:\s*\[(.*?)\]", body)
        maps = re.search(r"\bmaps:\s*\[(.*?)\]", body)
        rev = re.search(r"\breverse:\s*([A-Z0-9_]+)", body)
        out[(g.group(1), int(i.group(1), 0))] = {
            "name": name,
            "type": t.group(1) if t else "?",
            "areas": _split(areas.group(1)) if areas else ["", ""],
            "maps": _split(maps.group(1)) if maps else ["", ""],
            "reverse": rev.group(1) if rev else None,
        }
    return out


def _split(s):
    """The two items of a flow sequence, quotes off."""
    parts = re.findall(r"""'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)"|([^,\s][^,]*)""", s)
    vals = [(a or b or c).strip() for a, b, c in parts]
    return (vals + ["", ""])[:2]


def _pairs(blob):
    """The (key, value) rows of one table, up to its terminator."""
    out = []
    for i in range(len(blob) // 8):
        k, v = struct.unpack_from(">II", blob, i * 8)
        if k == END:
            break
        out.append((k, v))
    return out


def _table(rom_bytes, vrom):
    try:
        return romlib.read_extra_vrom(rom_bytes, vrom)
    except (KeyError, ValueError, IndexError, struct.error):
        return None


def parse_tables(main, mm_v33=None):
    """[(game, key, value, value_game)] out of the raw tables (see the module
    docstring): `main` is the one at 0xF0800000, `mm_v33` the one at
    0xF0900000, None where the ROM has none."""
    out = []
    for k, v in _pairs(main or b""):
        out.append(("mm" if k & MM else "oot", k & ~MM, v & ~MM, "mm" if v & MM else "oot"))
    if mm_v33 and not any(g == "mm" for g, _, _, _ in out):
        for k, v in _pairs(mm_v33):
            out.append(("mm", k, v & ~FOREIGN, "oot" if v & FOREIGN else "mm"))
    return out


def read_overrides(rom_bytes):
    """[(game, key, value, value_game)] from the ROM, in table order."""
    return parse_tables(_table(rom_bytes, VROM), _table(rom_bytes, VROM_MM_V33))


def resolve(rom_bytes, defs=None):
    """The seed's shuffled entrances, labelled. Each row:

        game        the game the entrance is taken in
        src, dst    ids; dst_game the game arrived in
        src_name, dst_name        symbols from entrances.yml (or "?0x..")
        type                      the source entrance's type
        from_area, to_area        where you take it / where you land
        from_map, to_map          scene-ish names of the same, for the live side
        link        True for the fixed OoT<->MM crossing every seed carries
    """
    defs = defs or load_defs()
    rows = []
    for game, k, v, vg in read_overrides(rom_bytes):
        s = defs.get((game, k))
        d = defs.get((vg, v))
        rows.append({
            "game": game, "src": k, "dst": v, "dst_game": vg,
            "src_name": s["name"] if s else f"?{k:#x}",
            "dst_name": d["name"] if d else f"?{v:#x}",
            "type": s["type"] if s else "?",
            "from_area": s["areas"][0] if s else "",
            "to_area": d["areas"][1] if d else "",
            "from_map": s["maps"][0] if s else "",
            "to_map": d["maps"][1] if d else "",
            # the two `none` entries are the Clock Tower <-> Mask Shop link
            "link": bool(s and s["type"] == "none"),
        })
    return rows


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        sys.exit(__doc__)
    rb = pathlib.Path(argv[0]).read_bytes()
    rows = resolve(rb)
    real = [r for r in rows if not r["link"]]
    print(f"{len(rows)} overrides in the ROM, {len(real)} shuffled entrances")
    unknown = sum(1 for r in rows if r["src_name"].startswith("?") or r["dst_name"].startswith("?"))
    if unknown:
        print(f"  {unknown} with an id entrances.yml does not know")
    for r in real:
        print(f"  [{r['game']}] {r['from_area']}  ->  {r['to_area']}"
              f"   ({r['src_name']} -> {r['dst_name']}, {r['type']})")


if __name__ == "__main__":
    main()
