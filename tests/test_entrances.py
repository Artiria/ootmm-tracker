"""Entrance overrides in both of OoTMM's layouts, with no ROM.

The rows are real. The two link rows are the ones measured in a v33.0 ROM
(UOzI632k: OOT_SHOP_MASKS -> MM 0xd800, MM 0xc010 -> OoT 0x1d1), and the
shuffled ones use ids that both games share in entrances.yml (0x0 is
OOT_DEKU_TREE and MM_MAYORS_OFFICE, 0x400 OOT_CASTLE_COURTYARD and
MM_POTION_SHOP), which is where reading an MM entrance as an OoT one gives a
wrong name instead of an unknown one.

The single table is laid out the way OoTMM master writes it
(randomizer/entrances.ts after 348af3f9, 12 Nov 2026): one file at 0xF0800000,
bit 31 on a side marks an MM entrance, rows sorted by key, no 0xF0900000.
"""
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

import entrances
import paths

MAIN, MM_V33 = 0xF0800000, 0xF0900000
BIT = 0x80000000


def table(rows):
    return b"".join(struct.pack(">II", k, v) for k, v in rows + [(0xFFFFFFFF, 0xFFFFFFFF)])


# v33.0: OoT's table and MM's, `value` bit 31 = the other game.
V33 = {
    MAIN: table([(0x000, BIT | 0x000),        # OOT_DEKU_TREE -> MM_MAYORS_OFFICE
                 (0x530, BIT | 0xD800)]),     # OOT_SHOP_MASKS -> MM (link)
    MM_V33: table([(0x400, 0x600),            # MM_POTION_SHOP -> MM_STABLES
                   (0xC010, BIT | 0x1D1)]),   # MM clock tower -> OoT (link)
}

# After v33.0: one table, bit 31 = MM on either side, sorted by key.
SINGLE = {
    MAIN: table(sorted([(0x000, BIT | 0x000),
                        (0x530, BIT | 0xD800),
                        (BIT | 0x400, BIT | 0x600),
                        (BIT | 0xC010, 0x1D1)])),
}

EXPECTED = {
    ("oot", 0x000, 0x000, "mm"),
    ("oot", 0x530, 0xD800, "mm"),
    ("mm", 0x400, 0x600, "mm"),
    ("mm", 0xC010, 0x1D1, "oot"),
}


def rom_with(tables):
    def read_extra_vrom(rom, vrom, length=None):
        if vrom not in tables:
            raise KeyError(f"{vrom:#x} is not in this ROM's extra DMA")
        return tables[vrom]
    return patch.object(entrances.romlib, "read_extra_vrom", read_extra_vrom)


def defs():
    return entrances.load_defs(paths.data_file("entrances.yml", Path(paths.res("data-v33"))))


class EntranceLayoutTests(unittest.TestCase):
    def test_v33_two_tables(self):
        with rom_with(V33):
            self.assertEqual(set(entrances.read_overrides(b"")), EXPECTED)

    def test_single_table_reads_the_same(self):
        with rom_with(SINGLE):
            self.assertEqual(set(entrances.read_overrides(b"")), EXPECTED)

    def test_single_table_names_the_mm_sources(self):
        with rom_with(SINGLE):
            rows = entrances.resolve(b"", defs())
        named = {(r["game"], r["src_name"], r["dst_game"], r["dst_name"], r["link"]) for r in rows}
        self.assertEqual(named, {
            ("oot", "OOT_DEKU_TREE", "mm", "MM_MAYORS_OFFICE", False),
            ("oot", "OOT_SHOP_MASKS", "mm", "MM_CLOCK_TOWN_FROM_CLOCK_TOWER", True),
            ("mm", "MM_POTION_SHOP", "mm", "MM_STABLES", False),
            ("mm", "MM_CLOCK_TOWER_FROM_CLOCK_TOWN", "oot", "OOT_MARKET_FROM_MASK_SHOP", True),
        })

    def test_single_table_without_shuffle_lists_no_entrance(self):
        # Every seed carries the link both ways; neither is a shuffled entrance.
        links = {MAIN: table([(0x530, BIT | 0xD800), (BIT | 0xC010, 0x1D1)])}
        with rom_with(links):
            rows = entrances.resolve(b"", defs())
        self.assertEqual(len(rows), 2)
        self.assertEqual([r for r in rows if not r["link"]], [])

    def test_single_table_ignores_whatever_sits_at_the_old_mm_address(self):
        stray = dict(SINGLE)
        stray[MM_V33] = table([(0x1234, 0x5678)])
        with rom_with(stray):
            self.assertEqual(set(entrances.read_overrides(b"")), EXPECTED)

    def test_no_table_no_rows(self):
        with rom_with({}):
            self.assertEqual(entrances.read_overrides(b""), [])


if __name__ == "__main__":
    unittest.main()
