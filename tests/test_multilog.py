import os
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_regressions as baseline
import multilog

SID = "d288e6ac8638750d30981c0895480e33"
OTHER = "869268380b145634aeb8ec82a881303d"
NAMES = {1: "5 Bombs", 476: "Ice Trap", 477: "Fire Trap", 482: "Rupoor"}


def item(frm, to, gi, name=b"A", key=0x01020304):
    head = bytes([multilog.WAL_ITEM]) + bytes(16) + name.ljust(8, b"\0") + bytes([frm])
    body = head + multilog.ITEM_TAIL.pack(to, 0, gi, 0, key, 0)
    return struct.pack("<I", len(body)) + body


def event(frm, name=b"A"):
    body = bytes([multilog.WAL_EVENT]) + bytes(16) + name.ljust(8, b"\0") + bytes([frm]) + bytes(4)
    return struct.pack("<I", len(body)) + body


def payload(*sids):
    return b"\0" * 64 + b"".join(bytes.fromhex(s) + b"\0" * 8 for s in sids) + b"\0" * 64


class WalFormatTests(unittest.TestCase):
    def test_entries_parse_and_a_half_written_last_one_waits(self):
        data = item(1, 2, 476) + event(1) + item(2, 1, 1, b"KOKO")
        entries, used = multilog.parse(data + item(2, 1, 476)[:-5])
        self.assertEqual(used, len(data))
        self.assertEqual([e["type"] for e in entries], [1, 2, 1])
        self.assertEqual((entries[0]["from"], entries[0]["to"], entries[0]["gi"]), (1, 2, 476))
        self.assertEqual(entries[2]["name"], "KOKO")

    def test_trap_names_cover_every_kind_and_spelling(self):
        for name, kind in [("Ice Trap", "Ice Trap"), ("Rupoor", "Rupoor"),
                           ("Ice Trap (cloaked as Cojiro)", "Ice Trap"),
                           ("Anti-Magic Trap (MM)", "Anti-Magic Trap")]:
            self.assertEqual(multilog.trap_kind(name), kind)
        for name in ["Ice Arrows", "Silver Rupee (Shadow Temple - Scythe)", None, ""]:
            self.assertIsNone(multilog.trap_kind(name))

    def test_traps_split_by_direction_from_this_worlds_side(self):
        data = (item(1, 2, 476, b"A") * 3 + item(2, 1, 476, b"KOKO") * 2 + item(2, 1, 482, b"KOKO")
                + item(2, 2, 476, b"KOKO") + item(1, 1, 477, b"A") + item(1, 2, 1, b"A") + event(2, b"KOKO"))
        entries, _ = multilog.parse(data)
        got = multilog.traps(entries, 2, NAMES)
        self.assertEqual(got["mine"], {"Ice Trap": 1})
        self.assertEqual(got["sent"], [{"world": 1, "name": "A", "kind": "Ice Trap", "n": 2},
                                       {"world": 1, "name": "A", "kind": "Rupoor", "n": 1}])
        self.assertEqual(got["received"], [{"world": 1, "name": "A", "kind": "Ice Trap", "n": 3}])
        self.assertEqual(got["players"], {"1": "A", "2": "KOKO"})
        other = multilog.traps(entries, 1, NAMES)
        self.assertEqual(other["sent"], [{"world": 2, "name": "KOKO", "kind": "Ice Trap", "n": 3}])
        self.assertEqual(other["received"], [{"world": 2, "name": "KOKO", "kind": "Ice Trap", "n": 2},
                                             {"world": 2, "name": "KOKO", "kind": "Rupoor", "n": 1}])
        self.assertEqual(other["mine"], {"Fire Trap": 1})


class PartnerTests(unittest.TestCase):
    WHERE = {("oot", 1): ("Mido's House", "KOKIRI_FOREST"), ("mm", 2): ("Clock Tower", "CLOCK_TOWN")}

    def where(self, game, key):
        return self.WHERE.get((game, key))

    def test_the_spots_game_is_the_keys_top_bit(self):
        self.assertEqual(multilog.spot({"key": 0x82440010}), ("mm", 0x02440010))
        self.assertEqual(multilog.spot({"key": 0x01000001}), ("oot", 0x01000001))

    def test_a_partner_counts_each_spot_once_and_keeps_the_ones_it_cannot_name(self):
        data = (item(2, 2, 1, b"KOKO", key=1) * 2 + item(2, 1, 476, b"KOKO", key=0x80000002)
                + item(2, 3, 477, b"KOKO", key=9) + item(1, 2, 476, b"A", key=1) + event(3, b"Z"))
        entries, _ = multilog.parse(data)
        [p] = multilog.partners(entries, 1, NAMES, self.where)
        self.assertEqual((p["world"], p["name"], p["done"], p["unknown"]), (2, "KOKO", 2, 1))
        self.assertEqual(p["regions"], [{"game": "mm", "scene": "CLOCK_TOWN", "done": 1},
                                        {"game": "oot", "scene": "KOKIRI_FOREST", "done": 1}])
        # newest first; `to` is None for what stayed in their world
        self.assertEqual([(f["check"], f["item"], f["to"]) for f in p["recent"]],
                         [(None, "Fire Trap", 3), ("Clock Tower", "Ice Trap", 1),
                          ("Mido's House", "5 Bombs", None), ("Mido's House", "5 Bombs", None)])
        self.assertEqual(len(multilog.partners(entries, 1, NAMES, self.where, recent=2)[0]["recent"]), 2)
        self.assertEqual([e["gi"] for e in multilog.arrivals(entries, 1)], [476])
        # from world 2's side the partner is world 1, who only sent one thing
        [q] = multilog.partners(entries, 2, NAMES, self.where)
        self.assertEqual((q["world"], q["done"], q["recent"][0]["to"]), (1, 1, 2))


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="tracker-multilog-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "sessions"

    def session(self, sid, data=b""):
        folder = self.root / sid[:2] / sid[2:]
        folder.mkdir(parents=True)
        (folder / "wal.bin").write_bytes(data)
        return folder / "wal.bin"

    def test_a_session_is_this_roms_only_when_both_payloads_carry_it_once(self):
        both = [payload(SID), payload(SID)]
        self.assertEqual(multilog.session_of(both, [OTHER, SID]), SID)
        self.assertIsNone(multilog.session_of([payload(SID), payload()], [SID]))
        self.assertIsNone(multilog.session_of([payload(SID, SID), payload(SID)], [SID]))
        self.assertIsNone(multilog.session_of([payload(SID, OTHER)] * 2, [SID, OTHER]))
        self.assertIsNone(multilog.session_of([], [SID]))

    def test_the_log_is_followed_as_it_grows_and_a_new_session_folder_is_found(self):
        log = multilog.MultiLog([payload(SID)] * 2, NAMES, 1, str(self.root))
        self.session(OTHER, item(1, 2, 476) * 9)
        self.assertIsNone(log.refresh())          # not this ROM's session
        wal = self.session(SID, item(1, 2, 476, b"Meh"))
        first = log.refresh()
        self.assertEqual(first["session"], SID)
        self.assertEqual(first["sent"], [{"world": 2, "name": None, "kind": "Ice Trap", "n": 1}])
        with open(wal, "ab") as fh:
            fh.write(item(2, 1, 476, b"KOKO") + item(2, 1, 476, b"KOKO")[:10])
        later = log.refresh()
        self.assertEqual(later["entries"], 2)
        self.assertEqual(later["received"], [{"world": 2, "name": "KOKO", "kind": "Ice Trap", "n": 1}])
        # world 2 has a name now that it has written something of its own
        self.assertEqual(later["sent"][0]["name"], "KOKO")

    def test_no_client_folder_means_no_session_and_no_error(self):
        log = multilog.MultiLog([payload(SID)] * 2, NAMES, 1, str(self.root / "missing"))
        self.assertIsNone(log.refresh())
        self.assertEqual(multilog.list_sessions(str(self.root / "missing")), {})

    def test_client_data_folder_can_be_pointed_at(self):
        with patch.dict(os.environ, OOTMM_CLIENT_DATA=str(self.root.parent)):
            self.assertEqual(multilog.sessions_dir(), str(self.root))


class TrackerTrapTests(unittest.TestCase):
    setUp = baseline.RegressionTests.setUp

    def row(self, name, item, player=None):
        r = dict(game="oot", name=name, scene="KOKIRI_FOREST", scene_id=0x55, addr=None, item=item)
        if player:
            r["player"] = player
        return r

    def test_done_checks_count_the_traps_they_held_for_whom(self):
        import overlay
        rows = [self.row("A", "Ice Trap"), self.row("B", "Ice Trap", 2), self.row("C", "Ice Trap", 2),
                self.row("D", "Ice Trap (cloaked as Cojiro)"), self.row("E", "Hookshot"),
                self.row("F", "Rupoor", 3)]
        t = overlay.Tracker(None, dict(checks=rows, rom="seed.z64", world=1))
        done = {("oot", n) for n in "ABDEF"}
        got = t.traps_from_rom(done)
        self.assertEqual(got["in_seed"], 5)
        self.assertEqual(got["mine"], {"Ice Trap": 2})
        self.assertEqual(got["sent"], [{"world": 2, "kind": "Ice Trap", "n": 1},
                                       {"world": 3, "kind": "Rupoor", "n": 1}])

    def test_partners_and_what_they_sent_come_from_the_log(self):
        import overlay
        rows = [dict(self.row("A", "Ice Trap", 2), ovkey=0x01000001),
                dict(self.row("B", "Hookshot"), ovkey=0x01000002, scene="DEKU_TREE"),
                dict(self.row("C", "Bow"), game="mm", ovkey=0x02000003, scene="CLOCK_TOWN")]
        t = overlay.Tracker(None, dict(checks=rows, rom="seed.z64", world=1))
        t.regions = [("oot", "KOKIRI_FOREST", 10, 3)]

        class Log:
            names = NAMES
            entries = []

            def refresh(self):
                return {"world": 1, "session": SID, "entries": len(self.entries)}
        t.multilog = log = Log()
        first = item(2, 2, 1, b"KOKO", key=0x01000001) + item(2, 1, 476, b"KOKO", key=0x01000002)
        log.entries, _ = multilog.parse(first)
        t.check_multilog()
        # what was in the log before is the baseline, not news
        self.assertEqual(t.state["feed"], [])
        [p] = t.state["partners"]
        self.assertEqual((p["name"], p["done"]), ("KOKO", 2))
        self.assertEqual([(r["scene"], r["done"], r["total"]) for r in p["regions"]],
                         [("KOKIRI_FOREST", 1, 10), ("DEKU_TREE", 1, None)])
        log.entries, _ = multilog.parse(first + item(2, 1, 1, b"KOKO", key=0x82000003)
                                        + item(2, 1, 477, b"KOKO", key=0x0F0F0F0F)
                                        + item(2, 2, 482, b"KOKO", key=0x01000002))
        t._multilog_at = 0
        t.check_multilog()
        feed = t.state["feed"]
        self.assertEqual([(f["item"], f["check"], f["game"], f["from_name"]) for f in feed],
                         [("Fire Trap", None, "oot", "KOKO"), ("5 Bombs", "C", "mm", "KOKO")])
        self.assertEqual(t.state["partners"][0]["done"], 3)
        # their check is never in this world's `done`: it must not be retracted
        self.assertTrue(overlay.feed_holds(feed[0], set(), time.time()))
        self.assertFalse(overlay.feed_holds(dict(feed[0], **{"from": None}), set(), time.time()))

    def test_a_single_player_seed_never_reads_the_rom_for_a_log(self):
        import overlay
        t = overlay.Tracker(None, dict(checks=[self.row("A", "Ice Trap")], rom="seed.z64"))
        with patch.object(multilog, "list_sessions") as listing:
            t.check_multilog()
        listing.assert_not_called()
        self.assertIsNone(t.state["traps"]["log"])


if __name__ == "__main__":
    unittest.main()
