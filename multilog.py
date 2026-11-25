"""The OoTMM multiplayer client's log, read off the disk: who sent what to whom.

Since v33 a multiworld runs through OoTMM's own client (OoTMM/multiplayer on
GitHub, MIT, Go). The server streams every entry of the session's log -- its
WAL -- to every player, unfiltered, and the client keeps a copy on disk:

    <config dir>/OoTMM/client/sessions/<sid[0:2]>/<sid[2:]>/wal.bin

where <config dir> is Go's os.UserConfigDir (%APPDATA% on Windows) and `sid`
the session id in hex. So that one file is the whole session, both worlds:
every item each player picked up, which world it went to and which world it
came from. That is the only place an item a partner SENT you is written down
-- the game's own save keeps a queue of traps still to fire, not a count of
the ones that arrived (gSharedCustomSave.traps[], decremented when one goes
off) -- and the tracker reads it, never writes it.

Format (shared/wal in that repo): a run of [u32 LE length][entry], entry =
type u8 (1 item, 2 event), playerId[16], playerName[8], from u8; an item
then has to u8, game u8, gi u16 LE, flags u16 LE, key u32 LE, nonce u32 LE.
The client only appends, and syncs after each entry, so the one thing a
reader can catch is a last entry half written: it is left for the next read.

Which session is this ROM's: the patcher writes the session id into BOTH
payloads (sSessionId, multi.c), so a session whose 16 bytes sit exactly once
in each payload is this seed's. No layout is assumed, no patch file is
needed, and a single-player seed simply matches nothing -- in single player
the client never writes the log at all.
"""
import collections
import os
import re
import struct

WAL_ITEM = 1
WAL_EVENT = 2
ENTRY_HEAD = 26          # type, playerId[16], playerName[8], from
ITEM_TAIL = struct.Struct("<BBHHII")   # to, game, gi, flags, key, nonce

# The names OoTMM gives its traps (kItemNames, gi.yml's TRAP family). A Rupoor
# is one of them: the same queue, type 6. The spoiler adds what a trap
# pretends to be, "Ice Trap (cloaked as Cojiro)", and a game tag may follow.
TRAP_RE = re.compile(
    r"^(?P<kind>(Ice|Fire|Shock|Drain|Anti-Magic|Knockback) Trap|Rupoor)"
    r"( \(cloaked as .*\))?( \((OoT|MM)\))?$")


def trap_kind(name):
    """'Ice Trap' for any spelling of an ice trap, None for anything else."""
    m = TRAP_RE.match(name or "")
    return m.group("kind") if m else None


def sessions_dir():
    """Where the client keeps its sessions, or None when it cannot be told.

    OOTMM_CLIENT_DATA points at the client's data directory for a client
    started with `--data` (the folder that holds `sessions`).
    """
    forced = os.environ.get("OOTMM_CLIENT_DATA")
    if forced:
        return os.path.join(forced, "sessions")
    if os.name == "nt":
        base = os.environ.get("APPDATA")
    elif os.uname().sysname == "Darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "OoTMM", "client", "sessions") if base else None


def list_sessions(root):
    """{session id hex: wal.bin path} for every session folder under `root`."""
    out = {}
    try:
        tops = os.listdir(root)
    except OSError:
        return out
    for top in tops:
        try:
            subs = os.listdir(os.path.join(root, top))
        except OSError:
            continue
        for sub in subs:
            sid = (top + sub).lower()
            if len(sid) == 32 and all(ch in "0123456789abcdef" for ch in sid):
                out[sid] = os.path.join(root, top, sub, "wal.bin")
    return out


def session_of(payloads, sids):
    """The one session id whose bytes sit exactly once in every payload.

    None when none does, and None too when more than one does: two answers
    are no answer, and a wrong session would put another seed's numbers on
    the page with a straight face.
    """
    hits = [sid for sid in sids
            if payloads and all(p.count(bytes.fromhex(sid)) == 1 for p in payloads)]
    return hits[0] if len(hits) == 1 else None


def parse(data):
    """(entries, bytes consumed). A half-written last entry is not consumed."""
    entries = []
    pos = 0
    while pos + 4 <= len(data):
        (n,) = struct.unpack_from("<I", data, pos)
        if pos + 4 + n > len(data):
            break
        e = data[pos + 4:pos + 4 + n]
        pos += 4 + n
        if len(e) < ENTRY_HEAD:
            continue
        entry = {
            "type": e[0],
            "name": e[17:25].split(b"\0")[0].decode("ascii", "replace").strip(),
            "from": e[25],
        }
        if e[0] == WAL_ITEM:
            if len(e) < ENTRY_HEAD + ITEM_TAIL.size:
                continue
            to, game, gi, flags, key, _nonce = ITEM_TAIL.unpack_from(e, ENTRY_HEAD)
            entry.update(to=to, game=game, gi=gi, flags=flags, key=key)
        entries.append(entry)
    return entries, pos


def traps(entries, world, names):
    """The traps in a session's log, from `world`'s point of view.

    `names` maps a gi to the ROM's own name for it (kItemNames, 1-based).
    Mine is what this world found for itself; sent and received cross worlds,
    one row per (other world, kind), with the name that world plays under.
    """
    players = {}
    mine = collections.Counter()
    sent = collections.Counter()
    received = collections.Counter()
    for e in entries:
        if e["name"]:
            players.setdefault(e["from"], e["name"])
        if e["type"] != WAL_ITEM:
            continue
        kind = trap_kind(names.get(e["gi"]))
        if not kind:
            continue
        if e["from"] == world and e["to"] == world:
            mine[kind] += 1
        elif e["from"] == world:
            sent[(e["to"], kind)] += 1
        elif e["to"] == world:
            received[(e["from"], kind)] += 1

    def rows(counter):
        return [{"world": w, "name": players.get(w), "kind": k, "n": n}
                for (w, k), n in sorted(counter.items())]

    return {
        "world": world,
        "players": {str(w): n for w, n in sorted(players.items())},
        "mine": dict(mine),
        "sent": rows(sent),
        "received": rows(received),
    }


MM_SPOT = 0x80000000


def spot(e):
    """(game, override key) of the check an item entry came out of.

    The game builds `key` the way its own override table keys a spot
    (Checks_MakeOverrideKey: type, scene, room, id) and sets the top bit for
    Majora's Mask; checks.json keeps the same key per row as `ovkey`.
    """
    return ("mm" if e["key"] & MM_SPOT else "oot"), e["key"] & (MM_SPOT - 1)


def arrivals(entries, world):
    """The items other worlds sent this one, in the order they arrived."""
    return [e for e in entries
            if e["type"] == WAL_ITEM and e["to"] == world and e["from"] != world]


def partners(entries, world, names, where, recent=10):
    """What every other world has picked up, as far as the log tells.

    Every check that hands out an item writes an entry, a player's own items
    included (comboAddItem -> Multi_SendItem), so the spots one world sent
    from are the checks it has done; a shop bought twice is one spot.
    `where(game, key)` gives (check name, scene) from this seed's tables --
    every world of a seed has the same spots, only what is in them differs --
    or None, and a spot it cannot name is counted in `unknown`, not dropped.
    The item is the one the game resolved when it went out (a progressive
    sword arrives as the sword it became).
    """
    players = {}
    spots = collections.defaultdict(set)
    last = collections.defaultdict(lambda: collections.deque(maxlen=recent))
    for e in entries:
        if e["name"]:
            players.setdefault(e["from"], e["name"])
        if e["type"] != WAL_ITEM or e["from"] == world:
            continue
        spots[e["from"]].add(spot(e))
        last[e["from"]].append(e)
    out = []
    for w in sorted(spots):
        regions = collections.Counter()
        unknown = 0
        for game, key in spots[w]:
            hit = where(game, key)
            if hit:
                regions[(game, hit[1])] += 1
            else:
                unknown += 1
        found = []
        for e in reversed(last[w]):
            hit = where(*spot(e))
            found.append({"game": spot(e)[0], "check": hit[0] if hit else None,
                          "item": names.get(e["gi"]),
                          # None when it stayed in their own world
                          "to": None if e["to"] == w else e["to"]})
        out.append({
            "world": w,
            "name": players.get(w),
            "done": len(spots[w]) - unknown,
            "unknown": unknown,
            "regions": [{"game": g, "scene": s, "done": n} for (g, s), n in sorted(regions.items())],
            "recent": found,
        })
    return out


class MultiLog:
    """Follows the log of the session this ROM belongs to.

    Built once per ROM from its two payloads and its item names; refresh()
    then costs a directory listing and, only when wal.bin grew, reading it.
    """

    def __init__(self, payloads, names, world, root=None):
        self.payloads = payloads
        self.names = names
        self.world = world
        self.root = root or sessions_dir()
        self.sid = None
        self.path = None
        self._tried = set()
        self._stamp = None
        # every entry read so far, in log order; the tracker takes what it
        # has not seen yet from the end (Tracker.log_news)
        self.entries = []
        self._summary = None

    @classmethod
    def from_rom(cls, rom_bytes, world=None, root=None):
        """None when the ROM has no payloads or no item names to go on."""
        import payload
        import placement
        import rom as romlib
        payloads = []
        for game in ("oot", "mm"):
            try:
                payloads.append(romlib.read_extra_vrom(rom_bytes, payload.PAYLOAD[game]["vrom"]))
            except (KeyError, ValueError, IndexError, struct.error):
                return None
        table = (placement.find_item_names(rom_bytes, "oot")
                 or placement.find_item_names(rom_bytes, "mm"))
        if not table:
            return None
        if world is None:
            world = payload.world_id(rom_bytes)
        names = {i + 1: n for i, n in enumerate(table)}
        return cls(payloads, names, world, root)

    def find(self):
        """Look for this ROM's session among folders not tried yet."""
        if self.sid or not self.root:
            return self.sid
        fresh = {sid: p for sid, p in list_sessions(self.root).items() if sid not in self._tried}
        self._tried.update(fresh)
        sid = session_of(self.payloads, fresh)
        if sid:
            self.sid, self.path = sid, fresh[sid]
        return self.sid

    def refresh(self):
        """The summary for the page, or None while there is no session."""
        if not self.find() or self.world is None:
            return None
        try:
            st = os.stat(self.path)
        except OSError:
            return self._summary
        stamp = (st.st_size, st.st_mtime_ns)
        if stamp != self._stamp:
            try:
                with open(self.path, "rb") as fh:
                    data = fh.read()
            except OSError:
                return self._summary
            self.entries, _ = parse(data)
            self._stamp = stamp
            self._summary = dict(traps(self.entries, self.world, self.names),
                                 session=self.sid, entries=len(self.entries))
        return self._summary
