# Developing

Everything the README leaves out. The **how and why** — addresses, offsets,
what was verified and how, and the loose ends — is in
[`ootmm-autotracker-poc.md`](ootmm-autotracker-poc.md). Read that before
changing anything.

## Running from source

The public regressions run on every push and pull request through
`.github/workflows/tests.yml`, using Windows and Linux with Python 3.11 and
3.14 and Node 24. Run them locally with:

```
python -B -m unittest discover -s tests -v
node tests/frontend.cjs
node tests/forge-data.cjs
```

These use synthetic inputs and private temporary state; ROMs and RAM dumps
never enter CI. The Windows job also exercises real private MMF channels.
The corpus and real emulator/OBS checks remain separate local validation.

For a real-session check, use a disposable save/profile and verify an item
pickup, an OoT/MM transition, stopping/restarting Lua, and a note saved across
a tracker restart. In OBS, check a Browser Source with `?chroma=none`, panel
layout and reconnection. A successful fake-Lua or HTTP check does not replace
this visual and live-memory validation.

Cached checks include `provenance.CHECKS_REVISION`. Bump it whenever generator
logic changes the meaning of its output without changing the ROM/data bytes.
That invalidates prior tables on the next normal tracker startup.

Modern multiworld identification recognises `Multi_WorldID` and its adjacent
packet-sending code in both payloads, then requires a unique match and equal
world bytes. Old config, spoiler comparison and the explicitly labelled
majority estimate remain fallbacks for other code layouts. Symbols and ROM
filenames are validation oracles, never runtime inputs to that recognition.

1. Copy `Scripts\tracker.lua` into Project64-EM's `Scripts\` folder — it has to
   be in there for the emulator to list it — or run `python ootmm.py
   install-lua`, which finds the folder on its own. With the ROM loaded:
   **File > Lua Scripts…**, and run `tracker.lua`.
2. Then:

```
python ootmm.py overlay
```

Order does not matter — `tracker.lua` retries the connection until the daemon
is up, and reconnects if you restart it. The page is served from the start, so
you can set up an OBS source before the emulator is even running.

Only Python's standard library is needed. Build the `.exe` with
`python -m PyInstaller ootmm.spec`; `python release.py` does that and then
signs, verifies and zips it — see [Releasing](#releasing).

## Subcommands

| | |
|---|---|
| `overlay` | the watchable tracker (the default from the `.exe`) |
| `items` | both games' inventory in a loop, reporting changes |
| `checks` | completed checks, resolved to names |
| `watch ADDR:SIZE,…` | poll individual addresses |
| `dump ADDR:LEN` | dump a region (accepts `oot`, `mm`) |
| `find file PATTERN` | search a dump for a signature |
| `diff a b` | compare dumps |
| `proxy` | log which addresses the MultiClient uses |
| `install-lua` | copy `tracker.lua` into the emulator's folder |

`items` locates the save contexts by signature, calibrates noise for six
seconds (do not touch anything) and from there reports every change. It
survives switching between OoT and MM: when you cross over, it relocates the
bases by itself.

## Where the item data comes from

**No spoiler is needed**: what item sits in each location is read from the ROM
itself (`placement.py`, the `COMBO_VROM_CHECKS` table), which is where the game
gets it from. That is enough for the junk filter and for showing pending checks
with their item. The whole technique is written up in
[Placement Without the Spoiler](placement-without-the-spoiler.md).

The **names** come from the ROM too, from `kItemNames[]` in the payload. That
way they do not depend on `data/gi.yml` being from the same OoTMM version as
the seed: that file is indexed by position, so with an older seed the names
came out shifted and nothing said a word. It is kept only for the symbolic id
(`OOT_BOMBS_5`), and only while its names still agree with the ROM's.

The **Load spoiler…** button in the director view stays as a fallback, for ROMs
whose table cannot be read. It checks version, name agreement and coverage
before accepting the file, and whatever you load takes precedence over what was
read from the ROM.

## Files

| | |
|---|---|
| `ootmm.py` | the tool |
| `paths.py` | what ships with the program and what it generates (matters inside the `.exe`) |
| `ootmm.spec` | PyInstaller recipe |
| `version.py` | the version, in one place |
| `Scripts/tracker.lua` | the memory server that runs inside Project64-EM, over its Lua socket |
| `Scripts/tracker-bizhawk.lua` | the same for BizHawk, over shared memory (`comm.mmf*`): no socket, no relaunch |
| `mmflink.py` | the tracker's side of that shared memory, with the same `read`/`read_block` as the socket link |
| `multilog.py` | the OoTMM multiplayer client's session log (`wal.bin`, read only): which session is this ROM's (its id sits once in each payload), the traps that crossed worlds, and the partners' checks and arrivals, named by the spot's override key (`ovkey` in `checks.json`); `OOTMM_CLIENT_DATA` points at a client started with `--data` |
| `proclink.py` | the same `read`/`read_block` out of Project64's own process (RDRAM found by the boot globals at 0x300, word swap undone), no script; part of the default wait (`DIRECT_IN_AUTO` in `ootmm.py`), `--direct` waits on it alone |
| `inventory.py` | both games' inventory map and the id table |
| `mkchecks.py` | generates `checks.json` from `data/` and the ROM |
| `placement.py` | what item is in each location and what it is called, read from the ROM |
| `xflags.py` | v33 actor/sibling dictionary, decoded from the ROM into shared bit IDs |
| `payload.py` | where OoTMM's own globals live (`gSharedCustomSave`, the other game's save buffer, the layout inside), read from the payload's MIPS code |
| `souls.py` | the soul shuffle's catalogue and bitmaps, read from the ROM |
| `entrances.py` | the seed's shuffled entrances, read from the ROM (`COMBO_VROM_ENTRANCES`) and labelled with `data/entrances.yml` |
| `dataupdate.py` | downloads OoTMM's `data/` at a tag and adopts it only if it explains your ROM better — `ootmm.py data` |
| `mkicons.py` | extracts the icons from the ROM |
| `discover.py` | finds the ROM and spoiler (out of the `.zip` the emulator opened, if that is what it opened), regenerates whatever is stale |
| `overlay.py` / `overlay.html` | the tracker you actually look at |
| `rom.py` | reading the ROM: Yaz0, dmadata, extra DMA |
| `fakelua.py` | a fake `tracker.lua` that serves a dump: testing without an emulator |
| `fake_mmf.py` | the same for the BizHawk path: serves a dump over the shared memory |
| `capture.py` | records a live session: prints what the ROM predicts, runs the overlay, keeps `/state.json` and the console, dumps RAM at the end |
| `release.py` | builds, signs, verifies and zips the `.exe`; refuses to zip an unsigned build unless told to — see [Releasing](#releasing) |
| `data/` | data from the OoTMM repository (pool, scenes, npc) — see [`THIRD-PARTY.md`](THIRD-PARTY.md) |
| `forge/` | seeds of any OoTMM version built from source, and the guard that checks the tracker against them — see [`forge/README.md`](forge/README.md) |

## Testing without an emulator

The small public regression suite needs no ROM, emulator or network:

```
python -B -m unittest discover -s tests -v
node tests/frontend.cjs
```

It covers table-cache invalidation, the updater's worker command, notes and
failed writes, entrance history, MMF ownership on Windows, handshake recovery,
unified placement tables and the forge exit status. Generated tables carry
`rom_sha256` and `data_sha256`; tables from older builds are regenerated once.
The updater measures candidates in a separate process with
`--generate-checks --rom ...`, including when running from the executable.

Notes are keyed by the ROM's SHA-256, with a full-path fallback when the ROM
cannot be read. Older filename-only notes are preserved and offered for explicit
import in the director view: their original format cannot distinguish two seeds
with the same filename. A failed save leaves the text available for retry.

`fakelua.py` stands in for `tracker.lua`: it connects to the daemon's port and
serves a RAM dump over the same protocol. That runs the whole overlay end to
end, which is the only way to test the `.exe` — the `--dump` shortcut exists
only on `items` and `checks`, and it skips the link, which is exactly the part
packaging can break.

```
python ootmm.py overlay --no-window --port 13261
python fakelua.py ram-en-mm.bin 13261
```

`fake_mmf.py` does the same for the BizHawk path, over the shared memory the
tracker creates. Set `OOTMM_MMF_NAME` on both sides to run it next to a live
EmuHawk without the two sharing a mapping:

```
python ootmm.py overlay --no-window --bizhawk
python fake_mmf.py ram-en-mm.bin
```

The dumps themselves are not in the repository (they are save data). There are
two RAM layouts worth keeping one of each for:

```
playing OoT:  OoT save 0x8011A5D0 · MM 0x8044BE18
playing MM:   MM save  0x801EF678 · OoT 0x8076C4F0
```

The bases moving when you cross between games is the most dangerous gotcha in
the project: with fixed offsets the tracker works in OoT and reads garbage in
MM without raising a single error. That is why they are located by signature,
and why it is worth testing against both layouts.

### Guards worth repeating

Whenever the `.exe` is rebuilt:

- Run the code and the `.exe` side by side against the same dump with
  `fakelua.py` and compare `/state.json`. It should be identical apart from
  `uptime`.
- **Delete `%LOCALAPPDATA%\OoTMM-Tracker\checks.json` first.** Otherwise the
  `.exe` reuses the old file instead of exercising its own `mkchecks`, and the
  comparison proves nothing.
- Check the panels still serve, including the Spanish 301 slugs.
- **Kill any running `ootmm-tracker.exe` before rebuilding**, or PyInstaller
  fails with `PermissionError` on `dist\`. The one-file build spawns a child
  process, so killing the one you started is not enough — kill the tree.
- If `Scripts/tracker.lua` was touched, check the hard link survived
  (`fsutil hardlink list`): an editor that rewrites the file breaks it, and the
  emulator then keeps an old copy without saying so.
- **Kill the tree after the guard too, by PID and not by name**
  (`taskkill /PID <the pid you launched> /T /F`): killing the process you
  started leaves the one-file child serving on the same ports, and the next
  comparison may be talking to the orphan; `/T` takes the child with it.
  **`/IM ootmm-tracker.exe` is the last resort, and it is not free**: it kills
  *every* copy on the machine, the one you have open for your own run
  included, and a guard that ends by killing something it did not start can
  destroy work — the same way an audit round rebuilt a `checks.json` that was
  not its own (1 sep 2026). If you have no PID, look before you fire:
  `tasklist /FI "IMAGENAME eq ootmm-tracker.exe"`, and know what each one is.
  And read
  the `[auto] ROM:` line the console prints: once, on the very first launch of
  a fresh build, the tables came out as another seed's despite `--rom`; not
  reproduced since, but that line is what would show it.

### Other OoTMM versions

Everything the tracker reads from the ROM moves with OoTMM's build, and the
seeds at hand are only the ones somebody played. `forge/` builds any tag —or
any commit of master— from source in OoTMM's own CI container, generates seeds
with the settings a test needs (a preset, a multiworld, a real spoiler's
settings), and keeps the linker's symbol table of each payload next to them.
The guard then checks `payload.locate()`, `kItemNames`, `mkchecks` and the
placement against that truth and against the spoiler:

```
python forge/forge.py roms <oot.z64> <mm.z64>                          once
python forge/forge.py make v29.0 v30.0 v31.0 v32.3 master --players 2 --guard
```

Do this before a release, and whenever `payload.py`, `placement.py` or
`mkchecks.py` change. Details, options and what it does not cover are in
[`forge/README.md`](forge/README.md). It needs Docker; nothing it produces is
committed.

### The names, which do not come from the ROM

Everything above follows the seed's build because it is read out of the ROM.
The check **names** cannot be: they are OoTMM's own labels, they live in its
repository, and the copy in `data/` is v32.0's. Measured on 1 sep 2026,
v32.3 renamed eighteen Great Bay Coast locations and moved two of the names
onto different pots — `Great Bay Coast Pot Ledge 1` exists in both and means
a different pot in each, which is worse than a name going missing.

```
python ootmm.py data status                     which names are in force
python ootmm.py data update --rom <your .z64>   fetch the latest tag and measure it
python ootmm.py data update --tag v32.3 --dry-run --rom <...>
python ootmm.py data revert                     back to the copy that ships
```

`update` downloads that tag's `data/`, builds a `checks.json` with it in a
sandbox and adopts it **only if it explains your ROM better** — more of the
ROM's own `kItemNames` reproduced word for word, more keys named, nothing
regressed. Offering v32.3's names to a v32.0 seed is refused, and that is the
point: newer is not the same as right. It is the only command that touches the
network, it never writes over `data/`, and reverting is deleting a file.

Two environment variables come with it, and the guards live on them:
`OOTMM_TRACKER_HOME` moves everything the tracker *generates* (so a guard
cannot overwrite a real run's `checks.json`, which happened), and
`OOTMM_TRACKER_DATA` forces which `data/` the names come from. Neither ever
falls back quietly: if it cannot be honoured, the run stops.

### v33 indexed checks

`data-v33/` pins the labels from v33.0 (`961751062b35296ff27789214bd924206c9c8466`).
`paths.select_rom_data()` recognises the new dictionary in the ROM and selects
these labels for generation and cache validation. `data/` remains the legacy
v32.0 dictionary. Explicit `OOTMM_TRACKER_DATA` and adopted downloads take
precedence. Neither selection writes an `active.json` or needs the network.

All actor aliases are retained in `xflag_matches`: a check can appear in
several rooms or scenes in the remaining panel while still counting once.

v33 uses one xflag bitmap for both games. `xflags.py` reads its actor matches
and sibling drops from `COMBO_VROM_XFLAGS`; XML order never assigns a bit.
`payload.indexed_layout()` recognises the bitmap getter in both payloads and
requires matching offsets and referenced NPC/shop/half-day array shapes.
Cow flags follow the shared bitmap; stray-fairy flags now use collectible
bits below 0x20 and switch1 bits above it. The Clock/Shovel item handler and
its parameters supply the inventory flags. Tables record `xflag_format`, the
shared bitmap length and those inventory descriptors.

The v33 regression suite uses synthetic dictionaries and saves. The local
forge matrix also compares real generated ROMs against symbols and spoilers:
Default, Allsanity (including MQ and entrance shuffle), multiworld players 1
and 2, and all-MQ with gossip fairies, shovels, clock, Adult Mask and initial
stick/nut capacities enabled. Live emulator/OBS validation remains separate.

## Releasing

```
python release.py
```

builds the `.exe` with the spec above and then, in this order: signs it, has
`signtool verify` check the signature (chain, timestamp, who signed), reads the
PE header itself to confirm a certificate table is there, runs the signed exe
once with `--help` (a one-file build finds its archive by scanning back from
the end of the file, which is exactly where the signature goes), zips it with
`LICENSE`, `THIRD-PARTY.md` and a `Scripts/` folder holding both emulator
scripts (`tracker.lua` and `tracker-bizhawk.lua`: each console opens a file,
and the exe keeps that folder current on startup), reopens the zip to check
that the exe inside
is the signed one, and writes the SHA-256 of both next to it. Any of those
failing stops the release; in particular **no certificate means no zip**, not
an unsigned zip that looks finished. `--unsigned` is the explicit way to
package without signing, and it names the file `*-unsigned.zip` so it cannot be
mistaken for a release later.

The certificate is Certum's *Open Source Code Signing* in the cloud
(SimplySign). It is only visible in `Cert:\CurrentUser\My` while SimplySign
Desktop is running and logged in, with the subject `Open Source Developer
<name>` — which is what the UAC prompt shows. `python release.py --check` says
which signtool and which certificate would be used, and whether the exe in
`dist/` is signed, without touching anything. `--no-build` signs and packages
the exe already in `dist/`; `--subject`, `--thumbprint` and `--tsa` override
the defaults (Certum's timestamp server first, DigiCert's as fallback). The
timestamp is not optional: it is what keeps the signature valid after the
certificate expires, and Certum's lasts a year.

Signing does not replace the guards above — the `/state.json` comparison, the
panels and the hard link are still by hand, and `release.py` says so at the
end. Then `gh release create v<version> dist/ootmm-tracker-<version>-win64.zip`.

What the user sees changes only in part: the UAC prompt names the publisher
instead of *unknown*, but SmartScreen builds trust from download counts, so a
fresh release can still warn until it has some. If it keeps warning after a
while, submit the signed file at Microsoft's
[Security Intelligence](https://www.microsoft.com/wdsi/filesubmission) page.

## What gets distributed

**Code, never art and never save data.** Everyone generates their own from
their own copy of the game, which keeps the package free of Nintendo material.
These are produced on each machine and are in `.gitignore`:

| File | What it is | Where it comes from |
|---|---|---|
| `icons.png` / `icons.json` | the item icons | `mkicons.py`, extracted from **your** ROM |
| `checks.json` | the seed's locations (v32/v33) | `mkchecks.py`, from **your** ROM |
| `discover-cache.json` | paths and hashes | your emulator |
| `icons/*` | images you drop in yourself | you |

> The icons come out of each user's own ROM, **both games'**. OoT's live in
> `icon_item_static`; MM's in a CmpDma archive with every icon compressed
> separately, and that is where the 24 masks come from. Anyone who wants to
> replace one with a different image can drop it in `icons/` (see
> [`icons/README.md`](icons/README.md)); that never ships in the package.

`adapter-tracker.lua`, used by `proxy` mode, is **not** distributed: it is a
verbatim copy of the MultiClient's `adapter.lua` with the port changed, which
makes it someone else's code. Anyone who wants that mode can make it from their
own.
