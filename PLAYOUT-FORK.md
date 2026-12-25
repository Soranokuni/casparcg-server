# CasparCG Server — PlayOut fork

This fork of CasparCG Server 2.5.1 gives the playout engine the parts that PlayOut had to infer from
outside: which item is on air, a queue of next items, actions that run on the exact frame an item
goes on air, an emergency fallback, and a reliable event log. Without these, PlayOut has to guess
the engine state from OSC file paths and positions. Everything else stays stock 2.5.1.

- Repository: <https://github.com/Soranokuni/casparcg-server>, a GitHub fork of CasparCG/server,
  branch `playout/2.5.1`. Nothing goes to the official repository: in the local clone, remote
  `origin` (CasparCG/server) is fetch-only (push URL `no-push`), and remote `fork` is this repository.
- Base: `v2.5.1-stable` (`ec38d944`), branch `playout/2.5.1`.
- `43a7ffee` — build with Boost 1.83 (needed to run on the Windows-on-ARM development laptop).
- This change set: TAG, QUEUE, ONAIR, FALLBACK/STALL, EVENTS, a fix for an upstream bug (§7) and a
  console input fix (§6).
- `520596b2` — merge of `origin/v2.5.x`: upstream's fixes after v2.5.1.
- Branch `playout/fallback-list` (2026-10-16): absolute fallback paths, no fallback flash on a take into
  an empty layer, and `FALLBACK LIST` (fillers that play when the queue runs dry).
- Tag `baseline-2026-12` = `9e143206`: the return point before Aether Suite 4.0.0. It never moves.
- `6dee72e0` (2026-12-24) — merge of `origin/v2.5.x` again. What came in and what stayed out: §12.
- Branch `playout/2.5.1-f1` (2026-12-25, package F1): the first cut is exact, a file without a picture is
  reported and skipped, far queue items open later, and a way to test the error failover (§11).
- Branch `playout/2.5.1-html` (2026-12-25): commands sent while a template loads are neither lost nor swapped (§6).
- Target: x64 broadcast PCs. Development and build: Windows 11 on ARM64 (see §2).

Contents

1. [What changed, in short](#1-what-changed-in-short)
2. [Build, run and deploy](#2-build-run-and-deploy)
3. [Concepts](#3-concepts)
4. [AMCP reference](#4-amcp-reference)
5. [OSC reference](#5-osc-reference)
6. [Behaviour changes against stock 2.5.1](#6-behaviour-changes-against-stock-251)
7. [Upstream bug fixed: SEEK + AUTO skipped the clip](#7-upstream-bug-fixed-seek--auto-skipped-the-clip)
8. [How PlayOut uses the fork](#8-how-playout-uses-the-fork)
9. [Tests](#9-tests)
10. [Limits and open points](#10-limits-and-open-points)
11. [Source map and commits](#11-source-map-and-commits)
12. [Upstream fixes: taken and not taken](#12-upstream-fixes-taken-and-not-taken)
13. [Test list for the broadcast PC](#13-test-list-for-the-broadcast-pc)

---

## 1. What changed, in short

| Feature | What it gives PlayOut | Commands |
|---|---|---|
| **Item tags** | Every item carries PlayOut's row id. The engine reports which tag is on air. | `TAG <id>` on `PLAY`, `LOAD`, `LOADBG`, `QUEUE` |
| **Event log** | `onair`, `offair`, `ended`, `stalled`, `actionfailed` per item, stamped with the channel frame number and the wall clock. | `EVENTS`, OSC `…/event/*` |
| **Wait queue** | The engine holds the next N items. It plays them back to back itself, so the channel keeps running when PlayOut is slow, busy or dead. | `QUEUE`, `QUEUE CLEAR`, `QUEUE REMOVE`, `QUEUE INFO` |
| **On-air actions** | Commands attached to an item run when the item goes on air. Stage commands (rating, TP, clears, mixer) show on the item's first frame. | `ONAIR <tag> <command>` |
| **Fallback and stall failover** | When the queue runs dry, a decoder stalls or a producer fails, the layer switches to the next item, to a warm emergency clip or to a folder of fillers, instead of freezing or going black. | `FALLBACK`, `FALLBACK LIST`, `FALLBACK CLEAR`, `FALLBACK STALL` |
| **Optimistic concurrency** | Queue edits carry `EXPECT <tag on air>`. The engine refuses a stale edit with `409`, so a rundown edit can never race the cut. | `EXPECT <tag>` |
| **Graphics state** | Whether the server can show HTML pages now. | `HTML INFO` |
| **Bug fix** | `PLAY … SEEK n` followed by `LOADBG … AUTO` no longer skips the clip (§7). | — |

Untagged use is unchanged: no new OSC addresses, no events, same replies (§6).

---

## 2. Build, run and deploy

### Build on the Windows-on-ARM laptop (x64 target)

The build machine is ARM64. The broadcast PCs are x64. Build x64 with the ARM64-hosted MSVC tools.
A first build takes about 5 minutes with the download of the dependencies (about 280 MB, cached in
`build\external`), a later one about 1 minute.

```powershell
$env:CMAKE_POLICY_VERSION_MINIMUM = '3.5'   # CMake 4.x and the old ExternalProjects
cmake -S src -B build -G "Visual Studio 18 2026" -A x64 -T host=ARM64 "-DCMAKE_POLICY_VERSION_MINIMUM=3.5"
cmake --build build --config Release --parallel 12
```

- Quote every `-D...=x.y` argument. PowerShell splits an unquoted argument at the dot.
- Since December 2026 the laptop has Visual Studio 2026 (MSVC 14.51) only. Builds before that used
  Visual Studio 2022: for that one the generator is `"Visual Studio 17 2022"`.
- On an x64 build machine, remove `-T host=ARM64`.
- The build output is the whole folder `build\shell\Release` (257 files). It runs, but it is **not the
  complete package**. The official release zip has 46 more files that no build makes: the media scanner
  (`casparcg-scanner-*.exe`), the `cg20.fth.*` templates, `casparcg_auto_restart.bat` and the docs.
  Copy the build over an existing folder; do not replace the folder with it.
- `casparcg.exe` needs a Visual C++ x64 runtime at least as new as the compiler (now 14.51). An older
  `msvcp140.dll` can crash it. The deployed folders carry the runtime next to the executable: the 10 DLLs
  of `VC\Redist\MSVC\14.51.*\x64\Microsoft.VC145.CRT`. The PC then needs no installation.

### Run on the laptop

- The x64 server runs under Prism emulation. OpenGL comes from Microsoft's "OpenCL, OpenGL and Vulkan
  Compatibility Pack". Do not copy Mesa DLLs next to the executable.
- Stock 2.5.0/2.5.1 builds use Boost 1.74 and crash on the first drawn frame on this laptop. This
  fork uses Boost 1.83 (`43a7ffee`), as upstream master does.
- There is no DeckLink card on the laptop. DeckLink input and output must be tested on the broadcast PC.

### Deploy to a broadcast PC

1. Copy the complete folder (`D:\AetherSuite\CasparCG` on the laptop) to the PC, next to the current server.
   Do not overwrite the current one: it is the way back.
   Check the copy: open PowerShell in the new folder. Expected: `312 files, 0 bad` (`casparcg.config` is not in the list).

   ```powershell
   $n=0; $bad=0; Get-Content 'SHA256SUMS.txt' | ForEach-Object { $h,$f = $_ -split '  ',2; $n++; if ((Get-FileHash -LiteralPath $f -ErrorAction SilentlyContinue).Hash -ne $h) { $bad++; "BAD: $f" } }; "$n files, $bad bad"
   ```

   With Git Bash: `sha256sum -c SHA256SUMS.txt --quiet` (no output means correct).
2. Copy the PC's `casparcg.config` into it. The fork reads the same configuration file.
3. The Visual C++ runtime is in the folder (see above). Nothing to install.
4. CPU: AVX2 is recommended for 2.5 and required from 2.6.
5. Point PlayOut's "CasparCG executable" setting at the new `casparcg.exe`.

---

## 3. Concepts

### 3.1 Items and tags

An *item* is one producer on one layer: a clip, an image, a live input, a template. A *tag* is the
item's identity, given by the client. PlayOut uses the rundown row id (`RundownItem.id`, a uuid).

- Characters: `A-Z a-z 0-9 . _ : -`, 1 to 128 characters. Other tags get `403`.
- Tags should be unique among the items on one layer. When a row repeats inside the queue window,
  add an occurrence suffix, for example `<rowId>:2`. On duplicates, commands act on the item
  nearest to air.
- Untagged items work as in stock CasparCG. They make no events.

### 3.2 When is an item "on air"?

On the tick that shows its first frame. The event `frame` is the channel frame counter of that tick
(ticks since the server started; one tick of an interlaced channel is two fields).

- **Queued AUTO item:** the frame after the last frame of the item before it. The producer was
  created earlier, so it is ready. This is exact.
- **Take (`PLAY` of a new clip):** the decoder needs some frames to start (about 4 frames under
  emulation on the laptop). Stock CasparCG keeps the old item on screen until the new one is ready.
  The fork reports `offair` (old) and `onair` (new) on the tick that shows the new item's first frame.
- **Item replaced before it showed a frame:** it never went on air. It gets no events, and its
  on-air actions do not run.
- **Transitions (`MIX 25` and others):** `onair` and `offair` are reported when the transition
  starts. The outgoing item gets no `ended` event.

`ended` is reported on the tick after the item's last frame. For an AUTO hand-over this is the same
tick as the next item's `onair`, in the order `ended`, `offair`, `onair`.

### 3.3 The wait queue

Each layer has a background slot (stock) and, behind it, a queue (fork). The background is the head
of the queue:

```
on air          background (next)     queue
[ A ]  <------  [ B  AUTO ]  <------  [ C AUTO ] [ D AUTO ]
```

When B goes on air, C moves into the background at once. The engine plays A, B, C, D back to back
with no help from the client. Each item keeps its own `AUTO` flag, `SEEK`, `LENGTH` and transition.

- `QUEUE` appends. On an empty background it fills the background. On an empty layer with `AUTO`
  it plays at once, as `LOADBG … AUTO` does.
- `LOADBG` replaces only the background. The queue behind it stays.
- `PLAY` and `LOAD` with a clip are takes: they drop the background and the queue (§6).
- `PLAY 1-10` without a clip promotes the background. The queue then moves up.
- The next three waiting items (the background and two more) hold an open decoder, so they are ready
  at the cut. A video file queued behind them is only looked up (a missing file gives `404` at any
  depth). It is opened when it moves up into the first three, on a worker thread, so a slow disk never
  blocks a tick. No command is refused for depth. The number is `<playout><queue-open>` (§4.7).
  Two cases open more: an item whose turn is less than 30 seconds away (many short clips in a row, one after
  the other), and every item at once for 10 minutes after a waiting one needed more than a second to get ready
  (a slow disk; an input without a signal counts too). The 10 minutes belong to the layer and end with `CLEAR`.
  A single file that needs longer than its lead to open still comes late: use `0` when the media lies on disks
  that sleep.
- Stills, live inputs, templates and the mask of a `STING` are always opened at once. Inside
  `BEGIN … COMMIT` all files are: the engine does not know the depth yet.
- `CALL` on an item that was taken before its file was open answers `202 CALL OK` without a value, and runs
  when the file is open.
- What it saves (laptop, 1080i50 channel, 8 waiting items): with an MPEG-2 MXF 957 MB more memory
  instead of 2397, 1296 handles instead of 3454 and 125 threads instead of 336; with an H.264 mp4 674 MB
  instead of 1764, 1507 handles instead of 3995 and 129 threads instead of 342. Each open item costs about
  220–310 MB, 430–500 handles and 40 threads.
- An item that will never show a frame (§3.5) stays in the queue and is skipped at its turn.

### 3.4 On-air actions

`ONAIR 1-10 <tag> <command>` attaches an AMCP command to the item `<tag>` on layer 10. The command
runs when the item goes on air. There are two kinds:

| Kind | Commands | When the effect shows |
|---|---|---|
| **Stage** | `LOADBG`, `LOAD`, `PLAY`, `PAUSE`, `RESUME`, `STOP`, `CLEAR <ch>-<layer>`, `CALL`, `CALLBG`, `MIXER <property> <values>`, `MIXER CLEAR` | On the item's first frame. The command is checked and its producers are created when the `ONAIR` arrives. The recorded stage operations run inside the tick in which the item goes on air, before any layer is drawn. |
| **Deferred** | `CG ADD`, `CG PLAY`, `CG STOP`, `CG NEXT`, `CG REMOVE`, `CG CLEAR`, `CG UPDATE`, `CG INVOKE`; and `PLAY`/`LOAD`/`LOADBG` of a live input (`DECKLINK`, `BLUEFISH`, `[NDI]`, `ndi://`) | Starts right after that tick, on a separate thread. CG commands work on the channel directly, so they cannot be recorded. A live input is opened only then, never when the `ONAIR` arrives (it could be minutes early, while another producer still holds the input). Expect one or more frames, plus the template load or device open time. |

**How late a deferred `CG` command shows** (`cg_cut.py`, laptop, template already loaded, 24 cuts each):

| Channel | Stage command (`PLAY` of a still) | `CG UPDATE`, `CG INVOKE` |
|---|---|---|
| 1080p50 | on the first frame, 24 of 24 | 1 frame after the cut, 46 of 48 |
| 1080i50 | on the first field, 24 of 24 | 1 frame (2 fields) after the cut, 46 of 48 |

The other four are the first command after the template was loaded, one per run: 2 to 3 frames late at 1080i50, 3
to 4 at 1080p50. The delay is constant, so nothing was changed in the engine. A graphic that must hit the cut
exactly has to be a still or a clip.

Not allowed (reply `403`): other commands, `SWAP`, `CLEAR` of a whole channel, `MIXER COMMIT`,
`MIXER MASTERVOLUME`, MIXER queries (no values), `DEFER`, and any command for another channel.

Several `ONAIR` lines for one tag run in the order received: stage commands first, then deferred
commands. A failed deferred command logs a warning and adds an `actionfailed` event.

If the item is already on air, the command runs at once (reply `202 ONAIR RAN`). If the item is a
take that has not shown its first frame yet, the command waits for that frame (`202 ONAIR OK`).

### 3.5 Fallback and failover

`FALLBACK 1-10 <clip> LOOP` creates a producer once and keeps it warm. `FALLBACK 1-10 LIST <folder>`
plays the video files of a folder instead, one after the other (fillers, below). The fallback goes on
air in these cases:

| Case | What happens | Event |
|---|---|---|
| The on-air item ended and no AUTO item waits | The fallback goes on air on the next frame (no freeze). | `onair <fallback> (ended)` |
| The decoder stalls: frames came, then none for `STALL` ticks | The AUTO background if there is one, else the fallback. | `stalled (stall)`, then `offair`/`onair (stall)` |
| A take is not ready after `STALL` ticks | The AUTO background, else the fallback. | `stalled (start)` |
| The producer throws an exception | The AUTO background, else the fallback, else stock behaviour (the layer empties). | `offair`/`onair (error)` |
| The file has no frame to show: it does not open, or it ends without one picture | The item is skipped: the next AUTO item, else the fallback, else the item on air stays (its last frame holds). | `stalled (failed)` once, as soon as it is certain; then `onair <next> (error)` |

- While the fallback is on air, an AUTO item (`QUEUE … AUTO`, `LOADBG … AUTO`) replaces it on the
  next frame. `PLAY` also replaces it.
- `STOP` and `CLEAR` never start the fallback: they are explicit operator actions.
- An **empty** foreground never counts as ended. `LOADBG` or `QUEUE` (without `AUTO`) into an empty
  layer leaves it empty until the take: the fallback does not flash up for the frames before `PLAY`.
  (Before 2026-10-16 the empty layer counted as "ended" and the fallback aired for 1–2 frames on every
  first take after a stop or a start, logged as `empty replaced by fallback`.)
- The configuration belongs to the layer index. It survives `CLEAR`. A video-mode change removes it.
- Use `LOOP` for a clip fallback. A fallback that ends freezes on its last frame.
- `<clip>` is found as for `PLAY`: relative to the media folder, or an **absolute path**
  (`D:/fallback/slate`, with or without the extension; UNC paths work too). The ffmpeg and image
  producers of 2.5.1 already try the name as an absolute path first, then under the media folder. In
  AMCP write `/` (or `\\`): a single `\` inside quotes is an escape character. Keep the fallback on a
  local disk, so a share outage cannot take it out with the media.
- **`failed` is not a time limit.** It is reported when the decoder itself says that nothing will come:
  usually within a tenth of a second, and also while the item still waits in the queue. It works with
  `STALL 0` too. A slow file (a network disk) is never `failed`: it is only not ready, and `STALL`
  decides how long a take may wait. A skipped item gets no `onair` and its on-air actions do not run.
- A `FALLBACK <clip>` without a picture is reported the same way, as soon as it is set, and is never used. On
  a layer that does not exist yet the report comes with the first command that makes the layer, and again after `CLEAR`.
- `failed` needs proof: the file does not open, or ends with nothing at all, or none of its pictures can
  be decoded. Sound only, a trim that begins where only the sound is left (black with sound, as before F1),
  one to three frames, a still picture and an input without a signal are not failures. A `SEEK` past the
  end of everything is. A damaged `.ts` with good sound and no key frame at all airs as black, as before F1.
- `STALL` is counted in ticks (25 per second on a 1080i50 channel). `0` turns stall detection off.
  The stall check works without a fallback clip too: then a stall skips to the AUTO background.

#### Fillers (`FALLBACK LIST`)

`FALLBACK 1-10 LIST <folder>` makes the fallback a list of files: the video files of `<folder>`
(not its sub-folders, sorted by name, case-insensitive; files starting with `.` are skipped).

- `<folder>` is absolute (`D:/fillers`) or relative to the media folder.
- In order by default. `SHUFFLE` picks at random; `NOREPEAT <n>` keeps a file from coming back within
  `n` picks (default 3, at most the number of files − 1). Without `SHUFFLE` the order already has no
  repeats.
- The engine keeps the **next** filler open while one plays. It is opened on a worker thread and
  offered only once its first frame is decoded, so the cut from one filler to the next is gapless
  (the next filler shows on the frame after the last frame of the one before), and a slow open never
  blocks a tick. The first filler is opened when `FALLBACK LIST` arrives, so it is ready before the
  queue runs dry.
- A file that fails to open, or does not deliver a first frame within 1 s, is skipped: event
  `actionfailed` (tag = the fallback tag, reason `FALLBACK LIST 404` when no producer accepts it,
  `FALLBACK LIST 500` when it opens but fails or decodes nothing; `file` = the file name), and the next
  file is tried at once. This happens while the filler before it plays, so the skip has no gap when
  that filler is longer than about 1 s. ffmpeg accepts an unreadable `.mov` and fails inside its own
  thread; the list sees that failure at once (before F1 it waited out the 1 s). When every file fails, the layer reports
  `stalled` once and airs the slate (below), reason `fallback slate`; without a slate it holds its
  last frame, reason `fallback`. The folder is tried again every 5 s, and the next filler that opens
  replaces the slate.
- Each filler goes on air as its own item, tagged `<tag>:<n>`, where `<n>` counts the fillers aired
  since the list was set (`fallback:1`, `fallback:2`, …). Its events carry the file name in the field
  `file`. The first filler comes on air with the reason of the failover (`ended`, `stall`, `error`);
  between two fillers the events are `ended fallback:<n>`, `offair fallback:<n> (auto)`,
  `onair fallback:<n+1> (auto)`, all on one tick.
- An AUTO item (`QUEUE … AUTO`, `LOADBG … AUTO`) or `PLAY` replaces the running filler on the next
  frame, as with a single clip. When that item ends with nothing behind it, the fillers come back.
- A stalled filler is replaced by the next filler.
- The slate: a `FALLBACK <clip>` sent before `LIST` stays set, as the second line behind the fillers.
  A `FALLBACK <clip>` sent after `LIST` replaces the list. The filler on air plays to its end; then the
  new fallback follows. `FALLBACK CLEAR` removes the list and the slate; the filler on air plays to its
  end and its last frame holds.
- The files are listed when the command arrives. Run `FALLBACK LIST` again after changing the folder.

### 3.6 Events

Each layer index has an event log: the last 128 events, kept across `CLEAR`. Every event also goes
to the CasparCG log at info level, for example:

```
[event] 1-10 #12 onair 0b6c…e1 (auto) frame 48211
```

| Kind | Meaning | Reasons |
|---|---|---|
| `onair` | The item shows its first frame on this tick. | `auto`, `take`, `ended`, `stall`, `error` (how it came on air) |
| `offair` | The item stops being on air on this tick. | `auto`, `take`, `stop`, `clear`, `ended`, `stall`, `error` |
| `ended` | The item showed its last frame on the tick before. | `ended` |
| `stalled` | The item delivered no frame for `STALL` ticks, or did not start; or it has no frame to show (it can still be waiting); or no filler could be opened. | `stall`, `start`, `failed`, `fallback` |
| `actionfailed` | A deferred on-air command failed, or a filler could not be opened. | the command and its code, for example `CG ADD 404`, `FALLBACK LIST 404` |

`seq` counts per layer index and starts at 1 after each server start. `instance` (in `EVENTS` and
`QUEUE INFO`) is the server start time in ms. A new `instance` means the server restarted and the
queue is gone.

---

## 4. AMCP reference

Reply codes are stock AMCP, plus `409 … CONFLICT` for a failed `EXPECT`.

### 4.1 TAG on PLAY, LOAD, LOADBG

```
PLAY   1-10 <clip> [parameters] TAG <tag>
LOAD   1-10 <clip> [parameters] TAG <tag>
LOADBG 1-10 <clip> [parameters] [AUTO] TAG <tag>
```

`TAG <tag>` can be anywhere after the clip name. It is removed before the producer sees the
parameters.

### 4.2 QUEUE

```
QUEUE 1-10 <clip> [parameters] [transition] [AUTO] [TAG <tag>] [EXPECT <tag>]
```

Appends an item. Replies: `202 QUEUE OK`, `409 QUEUE CONFLICT`, `404 QUEUE FAILED` (file not
found), `403 QUEUE FAILED` (bad parameter).

```
QUEUE 1-10 CLEAR [AFTER <tag>] [EXPECT <tag>]
```

Without `AFTER`: removes the background and the queue. With `AFTER <tag>`: keeps the waiting items
up to and including `<tag>` and removes the rest (`AFTER <on-air tag>` removes all). Reply
`201 QUEUE CLEAR OK` and the number removed on the next line, `404` when `<tag>` is not on the
layer, or `409`.

```
QUEUE 1-10 REMOVE <tag> [EXPECT <tag>]
```

Removes one waiting item. When it was the background, the next queued item moves up. Replies
`202`, `404`, `409`.

```
QUEUE 1-10 INFO
```

Reply `201 QUEUE INFO OK` and one line of JSON:

```json
{"channel":1,"layer":10,"instance":1792065829887,"frame":553,"event_seq":14,
 "foreground":{"tag":"a","producer":"ffmpeg","frame":5,"frames":50,"paused":false,"starting":false},
 "waiting":[{"tag":"b","producer":"transition","auto":true,"open":true},{"tag":"c","producer":"transition","auto":true,"open":true}],
 "fallback":{"set":true,"tag":"slate","active":false,"stall":50,"mode":"clip","files":1,"current":null,"slate":null}}
```

- `foreground` is `null` when the layer does not exist. `frames` is `-1` for an endless producer.
  `frame` and `frames` count fields on an interlaced channel, as `SEEK` and `LENGTH` do.
- `starting` is `true` for a take that has not shown its first frame yet.
- `waiting` lists the background first, then the queue. `open` is `false` for a file that is opened
  later (§3.3).
- `fallback.mode` is `"list"` after `FALLBACK LIST`, else `"clip"`. `files` is the number of files in
  the list (1 for a clip, 0 when no fallback is set). `current` is the file on air while the fallback
  is active: the filler's file name, or the `<clip>` as given (also the slate); `null` otherwise.
  `slate` is the `<clip>` kept behind a list, else `null`. With fillers,
  `foreground.tag` is `<tag>:<n>`.

**EXPECT.** `EXPECT <tag>` runs the command only when `<tag>` is the layer's foreground (the
logical one: a starting take counts). `EXPECT -` means "no tagged item on air". The check runs on
the stage thread, between two ticks, so it cannot race a cut.

### 4.3 ONAIR

```
ONAIR 1-10 <tag> <command line>
```

Examples:

```
ONAIR 1-10 0b6c…e1 CLEAR 1-31
ONAIR 1-10 0b6c…e1 PLAY 1-31 "ratings/k12"
ONAIR 1-10 0b6c…e1 MIXER 1-31 FILL 0.86 0.04 0.1 0.1
ONAIR 1-10 0b6c…e1 CG 1-32 ADD 1 "playout/advisory" 1 "{\"text\":\"…\"}"
```

Replies:

| Reply | Meaning |
|---|---|
| `202 ONAIR OK` | Attached. It runs when the item goes on air. |
| `202 ONAIR RAN` | The item was already on air. It ran now. |
| `404 ONAIR FAILED` | The tag is not on the layer, or the command's file was not found. |
| `403 ONAIR FAILED` | The command is not allowed (§3.4), uses another channel, or failed its own check. |

### 4.4 FALLBACK

```
FALLBACK 1-10 <clip> [parameters, for example LOOP] [TAG <tag>] [STALL <ticks>]
FALLBACK 1-10 LIST <folder> [SHUFFLE] [NOREPEAT <n>] [TAG <tag>] [STALL <ticks>]
FALLBACK 1-10 CLEAR          (removes the clip or the list; the STALL limit stays)
FALLBACK 1-10 STALL <ticks>  (0 = off)
```

`<clip>` and `<folder>` may be absolute paths (§3.5). The default tag of the fallback is `fallback`.

| Command | Replies |
|---|---|
| `FALLBACK <clip>` | `202 FALLBACK OK`, `404 FALLBACK FAILED` (file not found), `403` (bad parameter) |
| `FALLBACK LIST` | `202 FALLBACK LIST OK`, `404 FALLBACK LIST FAILED` (no such folder, or no video file in it), `403` (bad `STALL`/`NOREPEAT`/`TAG`) |

Examples:

```
FALLBACK 1-10 "D:/playout/fallback/slate" LOOP TAG fallback STALL 50
FALLBACK 1-10 LIST "D:/playout/fillers" SHUFFLE TAG fallback STALL 50
```

### 4.5 EVENTS

```
EVENTS 1-10 [<seq>]
```

Reply `201 EVENTS OK` and one line of JSON with the events after `<seq>` (all kept events without
it), oldest first:

```json
{"channel":1,"layer":10,"instance":1792065829887,"frame":620,"last":9,"oldest":1,
 "events":[{"seq":8,"frame":421,"time":1792066165620,"kind":"ended","tag":"c","reason":"ended"},
           {"seq":9,"frame":430,"time":1792066165980,"kind":"offair","tag":"c","reason":"clear"}]}
```

When `<seq>` is lower than `oldest - 1`, events were lost from the log (more than 128 since).

Events of a filler (and `actionfailed` of a filler that could not be opened) have one more field,
`"file"`, the file name without the folder:

```json
{"seq":31,"frame":1930,"time":1792147563096,"kind":"onair","tag":"fallback:2","reason":"auto","file":"f2.mov"}
```

### 4.6 HTML INFO

```
HTML INFO
```

Reply `201 HTML INFO OK` and one line of JSON: can this server show HTML pages now?

```json
{"state":"ready"}
```

- `ready`: yes.
- `failed`: CEF did not start. No HTML until the server starts again: `CG ADD` of a template answers `404`.
- `notanswering`: CEF gave no answer for 0.5 s. It can recover.

The command does not belong to a channel, so it answers while a channel waits. A client must ignore fields that it does
not know, and show a state that it does not know as unknown, not as a fault. A server without this command answers
`400 ERROR`.

### 4.7 Settings in `casparcg.config`

Both are optional. Without them the server behaves as described here.

```xml
<playout>
  <queue-open>3</queue-open>
  <fault-injection>false</fault-injection>
</playout>
```

- `queue-open`: how many waiting items per layer hold an open decoder at least. `0` = all of them, as
  before F1. More are open when it is needed (§3.3).
- `fault-injection`: **tests only, never on air.** `true` adds a producer that fails on purpose:
  `PLAY 1-10 "[FAULT]" THROW <n> <clip>` plays `<clip>` and throws instead of its frame `<n>` (from 0;
  fields on an interlaced channel). It works with `QUEUE` and `LOADBG` too. The server logs a warning at
  the start. When it is off, `[FAULT]` is an unknown file: `404`.

---

## 5. OSC reference

New addresses. They appear only on layers that use the features.

| Address | Arguments | When |
|---|---|---|
| `/channel/N/stage/frame` | int64 | Every tick: the channel frame counter. |
| `/channel/N/stage/layer/L/foreground/tag` | string | The foreground is tagged. |
| `/channel/N/stage/layer/L/background/tag`, `…/background/auto` | string, bool | The background is tagged. |
| `/channel/N/stage/layer/L/queue/tags` | string… | Items wait behind the background. |
| `/channel/N/stage/layer/L/fallback/tag`, `…/fallback/active` | string, bool | A fallback is set. |
| `/channel/N/stage/layer/L/event/seq` | int64 | The layer has events: the last `seq`. |
| `/channel/N/stage/layer/L/event/<kind>` | int64 seq, int64 frame, int64 time_ms, string tag, string reason[, string file] | The latest event of each kind. The sixth argument is there only on filler events (§3.5). |

The OSC sender sends the latest state only: when it is slower than the channel, it drops states.
For that reason the latest event of each kind is sent again on every tick ("latched"). A lost or
dropped packet delays an event; it never loses it. A client should:

1. Keep the last `seq` it processed for each layer.
2. When `event/seq` is higher: process the latched events in `seq` order.
3. When `seq` values are missing (more than one event of a kind between two packets), read
   `EVENTS 1-10 <last seq>` over AMCP.

---

## 6. Behaviour changes against stock 2.5.1

- **`PLAY`/`LOAD` with a clip drop the waiting items** (background and queue). Stock `PLAY <clip>`
  also leaves no background behind, so untagged clients see no difference.
- **AUTO, end and failover checks run once per tick, before any layer is drawn** (stock: inside the
  draw of the first field). The timing is the same: the checks used the same values in both places.
- **`CLEAR` keeps the event log and the fallback configuration** of the layer index.
- **A take shows its first frame once.** While a new foreground is not ready (it was not ready when
  the tick began), the layer shows the last frame of the item still on air. Stock CasparCG asks the
  transition for its `last_frame()`, which polls the decoder again mid-tick and could show the new
  item's first frame one tick early; the next tick then showed it again, so the item ran one frame
  long. This upstream race was rare while an empty layer flashed the fallback (the slate gave the
  transition a frame to show); the F2 fix (§3.5) made it common on takes into an empty layer
  (live tests: 1 in 15 runs on the old build, 5 in 15 with F2 alone, 0 in 8 with both).
- **A take holds its first picture for one tick, not two.** Stock starts to give frames when one is
  decoded, but needs four in the buffer for the next one. A take could therefore show frame 0 on two
  ticks (or more, on a slow file) and the first item ran one tick long: 51 ticks instead of 50 to the
  first queue cut. Now both wait for the same four frames, or for the whole clip when it is shorter.
  `LOOP` and `CALL … SEEK` during playback are unchanged.
- **A file without a picture is no longer on air as black.** Stock sent an empty frame when a file
  ended before its first picture; the clip counted as ready. A file with sound only still plays.
- **Commands to an HTML template keep their order, and none is lost during the first load of the page.** Stock
  could run them out of order, or before the page had its functions: the end of an iframe counted as the end
  of the page. A page with an iframe now gets them when the page itself has loaded, or 5 s after the iframe if
  it has not finished by then; a page whose script takes longer than that can still lose commands, as in stock
  (`cg_load.py`). As in stock, nothing is held back after `RELOAD`.
- **A CEF that stands still costs only the HTML graphics.** Stock waited for it without a limit: a `CG ADD` or
  `PLAY [HTML]` never answered and every later command of the channel waited behind it, `PLAY` and `QUEUE` too, for
  all clients; a `CLEAR` of a page stopped the picture of the channel. Now a page that CEF does not even begin to open
  within 5 s is given up: `CG ADD` answers `501` (an on-air one gives `actionfailed`), `PLAY [HTML]` answers `404` like
  every clip that cannot be opened, with an error in the log, and
  the next ones are refused after 0.1 s until CEF answers again. So one take can be up to 5 s late, once for each time
  that CEF stands still: when it was sent behind that `CG ADD` on the same channel. An on-air `CG ADD` waits outside the
  channel: the cut loses no picture, other on-air `CG` commands wait with it. A page that is slow to load is not
  affected: loading is not waited for. `CLEAR` never waits, and commands to an open page never did: they run in order
  when CEF goes on (`cg_stuck.py`). `EXIT` still waits for CEF, as in stock.
- **A server that starts while the one before it still ends has graphics.** Both use the folder `cef-cache` and CEF
  does not start with one that is in use: `Failed to initialize CEF`, and no HTML until the next start. Now the server
  waits up to 2 s for the folder and then takes the first free one of `cef-cache-2`, `-3` and `-4`; a normal start does
  not wait (`restart.py`). The log says which one. With none free it runs without HTML and does not try: the try makes
  the server that has the folder open a Chrome window, and that server then did not end on `EXIT`. What a page keeps in its local storage stays in the folder it was
  written to. Two servers that start in the same moment can still both see the folder free. Windows only.
- **A damaged packet costs its own pictures, not the rest of the clip.** Stock ended the decoder at the first error
  that ffmpeg returned for a packet: the picture (or the sound) stopped until the end of the clip, while ffmpeg
  itself goes on with the next packet. Now the packet is skipped, with one warning in the log for each run of them.
  The last good picture holds until the next one can be decoded: one picture in an intra codec, up to the next key
  frame in H.264 and HEVC. The clip keeps its length and its sound stays in place (`damaged.py`). After 50 errors in
  a row the decoder gives up, as before: such a file cannot be decoded.
- **A logged error leaves no handles behind.** The text of a stack trace came from Boost, which attaches a debugger
  to the process for each one and never lets go: one Windows handle per thread of the server for every logged error,
  about 150 for a file that does not open, and a quarter of a second of work. Now it comes from `dbghelp`. The lines
  look the same, with the offset in the module added (`leak.py`).
- **New log lines** at info level: `[event] …`, and warnings for stalls and failovers.
- **ffmpeg `frame_number()`** never wraps before the first frame (§7).
- **Console input on Windows.** When stdin is not a console (a closed pipe, a file, no handle) and a
  read fails, the console thread stops and logs `Console input closed.` Stock retried at once
  without pause and used a whole CPU core (measured 0.99 CPU-s/s at idle). A real console still
  retries, so Ctrl+C does not end its input (upstream 8a98feaf). Linux stopped at end-of-file
  already (#1406).
- **`EXIT`/`Q` without a console** no longer runs `pause` after the shutdown. `pause` would open a
  console window and wait for a key.
- No change to untagged OSC output, mixer, consumers, CG, transitions or the config file.

---

## 7. Upstream bug fixed: SEEK + AUTO skipped the clip

`ffmpeg_producer::frame_number()` returns `time() - start()`. Before the first frame of a clip
played with `SEEK n`, `time()` is 0 and `start()` is `n`. The difference is negative and wrapped to
about 4 billion as `uint32_t`. The layer's AUTO check computes
`frames_left = nb_frames - frame_number - delta`, so a background loaded with `AUTO` in that window
went on air at once, and the clip that was just taken was skipped.

This explains the "premature AUTO" that PlayOutVue PR #5 worked around: it arms `LOADBG … AUTO` only
after the taken clip has rendered its first frame. The fork clamps the value to 0. The tests in §9
send `PLAY … SEEK 50 TAG p` and `LOADBG … AUTO TAG q` in one TCP write: q now goes on air exactly
`LENGTH` frames after p, on a progressive and on a 1080i50 channel.

PR #18 fixed a **different** race, and this fix does not cover it: `refreshQueue` sent
`LOADBG C AUTO` while B waited, unaired, in the background, so B was overwritten and skipped. One
background slot plus a client that rewrites it cannot be made safe. `QUEUE` with `EXPECT` fixes that
one (§8.2): the engine owns the order of the next items, and a stale edit gets `409`.

The fix is its own commit (§11).

---

## 8. How PlayOut uses the fork

### 8.1 What moves from PlayOut into the engine

| PlayOut today | With the fork |
|---|---|
| `caspar.rs` infers the end of a clip from OSC `file/time` and `file/path`, gated by `auto_advance_not_before_ms`, and emits `caspar://advance`. | The engine advances by itself. PlayOut reads `event/onair` with the row id. |
| `preloadNextItemAt` waits for the on-air clip's first frame before `LOADBG … AUTO` (`preloadOnAirGate`). | Not needed: the queue plus the fix in §7. |
| `refreshQueue` re-issues `LOADBG` on rundown edits and can overwrite an unaired background. | `QUEUE CLEAR AFTER … EXPECT …` and `QUEUE … EXPECT …`. A stale edit gets `409`. |
| `applyComplianceForPlayback` sends `CLEAR`/`PLAY`/`CG ADD` after the advance event round-trips through the WebView, so graphics land after the cut. | `ONAIR` lines per item, sent with the `QUEUE`. Rating and TP show on the item's first frame. |
| `is_premature_switch_observation` and basename comparisons (sub-clips share their parent's file). | Not needed: tags identify the row, not the file. |
| A dry queue freezes on the last frame or goes black. | `FALLBACK … LOOP STALL …` |
| Recovery re-adopts the engine state from `INFO` and OSC. | `QUEUE INFO` and `EVENTS <seq>`. `instance` shows an engine restart. |

### 8.2 Recipes

**Connect or start.**

```
QUEUE 1-10 INFO                      -> 400 ERROR: stock server, keep the old code path
FALLBACK 1-10 "playout/emergency" LOOP TAG fallback STALL 50
QUEUE 1-10 INFO                      -> resync: what is on air, what waits
EVENTS 1-10 <last seq>               -> as-run of the time PlayOut was away (same instance only)
```

`playout/emergency` is an example: an emergency clip (or slate image) that PlayOut deploys to the
media folder. `STALL 50` is 2 seconds on a 25-tick channel.

**Take row X (operator, frame-exact).** Load first, attach the actions, then take:

```
QUEUE 1-10 CLEAR
LOADBG 1-10 "<path X>" SEEK <in> LENGTH <len> TAG <X>
ONAIR 1-10 <X> CLEAR 1-31
ONAIR 1-10 <X> CLEAR 1-32
ONAIR 1-10 <X> CLEAR 1-34
ONAIR 1-10 <X> PLAY 1-31 "<rating image>"
ONAIR 1-10 <X> MIXER 1-31 FILL <x> <y> <sx> <sy>
ONAIR 1-10 <X> PLAY 1-34 "<TP image>"
ONAIR 1-10 <X> CG 1-32 ADD 1 "playout/advisory" 1 "<json>"
PLAY 1-10
QUEUE 1-10 "<path X+1>" SEEK .. LENGTH .. AUTO TAG <X+1> EXPECT <X>
ONAIR 1-10 <X+1> …                  (its graphics)
QUEUE 1-10 "<path X+2>" SEEK .. LENGTH .. AUTO TAG <X+2> EXPECT <X>
ONAIR 1-10 <X+2> …
```

`PLAY 1-10 "<path X>" TAG <X>` followed by the `ONAIR` lines also works. The actions then wait for
X's first frame if they arrive during the decoder start, which is usual but not certain.

**Natural advance.** PlayOut sends nothing to make it happen. On `onair <tag>`:

1. Set `currentKey` to the row with that id.
2. Refill the queue to its depth: `QUEUE … AUTO TAG <next> EXPECT <tag>` plus its `ONAIR` lines.

**Rundown edit while on air.**

1. `QUEUE 1-10 INFO`. Compare `waiting` with the new order of the next rows.
2. Keep the longest common start. `QUEUE 1-10 CLEAR AFTER <last kept> EXPECT <on-air tag>` (or
   `QUEUE 1-10 CLEAR EXPECT <on-air tag>` when nothing is kept).
3. Queue the rest with `EXPECT <on-air tag>`.
4. On `409`: the cut happened during the edit. Read `QUEUE INFO` again and repeat.

`QUEUE` only appends. To change an item in the middle (for example a new trim), clear after the
item before it and queue the tail again.

**Live rows (layer 20 above layer 10). Not tested on hardware yet.** Keep the timing in the layer-10
queue. PlayOut opens the input itself on layer 20's background when the live row becomes the next
row, and an on-air action shows it on the row's first frame:

```
QUEUE 1-10 "playout/transparent" LENGTH <fields> AUTO TAG <live row>     (a transparent PNG)
LOADBG 1-20 DECKLINK 1 FORMAT 1080i5000          (PlayOut, when the live row becomes next)
ONAIR 1-10 <live row> PLAY 1-20                  (promotes layer 20's background: frame-exact)
ONAIR 1-10 <next row> CLEAR 1-20                 (on the row after it)
```

- `playout/transparent` is a fully transparent PNG that PlayOut would deploy. Image and DeckLink
  producers accept `LENGTH`. Check the exact length on the broadcast PC: the image producer counts
  received fields, so a progressive channel can end one frame early.
- Two live rows in a row on the same input: do not load layer 20 again, and do not clear it between
  them. A second producer cannot open an input that the first one still holds.
- `ONAIR … PLAY 1-20 DECKLINK 1` also works, but it is deferred (§3.4): the input opens after the cut,
  so the picture comes some frames late.
- To test on the broadcast PC (§13): a live row between two clips, two live rows in a row, a live row with
  no input signal (the take may stay `starting`; with `STALL` it fails over).

**Stop.** `CLEAR 1-10` (event `offair … (clear)`), then clear the graphics layers. The fallback stays
configured but does not start.

**PlayOut crash and relaunch.** The engine keeps playing the queue. On relaunch, `QUEUE INFO` tells
which row is on air (`foreground.tag`) and what waits. `EVENTS <last seq>` gives what aired
meanwhile. The relaunch planner can adopt the state directly, with no OSC inference.

**Engine crash.** `instance` changes, the queue and the log are gone. PlayOut's existing relaunch and
resume flow (PR #21) plays the row again. With tags it re-adopts by id.

### 8.3 PlayOut code that would change

> Written before the integration. PlayOut has it now: the `QUEUE`/`ONAIR`/`FALLBACK`/`EVENTS` builders and
> parsers in `src-tauri/src/amcp.rs`, the fork mode in `src/services/caspar.ts`, and the stdin pipe with
> `EXIT` (§8.4) in `caspar_process.rs`. The code is the reference; the list below is history.

These files are PlayOut's protected core. Each change needs the owner's approval.

- `src-tauri/src/amcp.rs`: add `QUEUE`, `ONAIR`, `FALLBACK`, `EVENTS` to the command allowlist; add
  `TAG`/`EXPECT` to the `LOADBG`/`PLAY` builders; add `QUEUE`/`ONAIR` builders.
- `src-tauri/src/caspar.rs`: parse `…/event/*`, `…/foreground/tag` and `/stage/frame`; emit
  `caspar://onair {uuid, frame, time}` from events; remove the OSC advance inference and the
  premature-switch detector on fork servers.
- `src/services/caspar.ts`: the take, natural-advance and preload paths become the recipes above;
  `applyComplianceForPlayback` becomes an `ONAIR` builder; remove the first-frame gates on fork
  servers.
- Settings: fallback clip, `STALL` ticks, queue depth.
- Keep the stock code path for a stock server (`QUEUE 1-10 INFO` answers `400`).

### 8.4 Starting and stopping the engine (patch ready, not applied)

This change is written and tested, but PlayOutVue stays untouched until the integration. It is
kept as `tools/playout-integration/caspar_process-stdin-exit.patch` (base: PlayOutVue `6fa3e38`).
With it, `src-tauri/src/caspar_process.rs` (not protected core):

- starts `casparcg.exe` with a stdin pipe and keeps it open while the engine runs. With stdin at
  end-of-file, stock 2.5.1 spins one CPU core (§6); with the pipe open both servers idle at about
  0.02 CPU-s/s;
- stops it gracefully: it writes `EXIT` to stdin as **UTF-16LE** (the engine sets stdin to
  `_O_U16TEXT` on Windows, so plain ASCII arrives as other characters), closes the pipe, waits up to
  5 s, and only then terminates the process. Measured: the fork exits in 0.4 s, stock in 0.6 s, both
  with code 0 and `Successfully shutdown` in the log. `restart` still terminates at once.

If PlayOut closes while the engine keeps running (keep-alive), the pipe closes: the fork then stops
its console thread; stock spins again.

### 8.5 Relation to the emergency player

The fallback covers failures inside a running engine: a dry queue, a stalled decoder, a failed
producer. It does not cover a dead engine, a dead GPU or a dead PC. The planned separate DeckLink
emergency player (and a main/backup chain with an SDI changeover) is still needed for those.

---

## 9. Tests

The live test kit is in `tools/playout-tests`. It needs Python 3 and ffmpeg (`FFMPEG` environment
variable, `PATH`, or `C:\ffmpeg\bin\ffmpeg.exe`).

```powershell
powershell -File tools\playout-tests\run_all.ps1          # builds media, starts the server, runs all
```

How it checks: every test clip shows its source frame index as seven black/white blocks and its
identity as a chroma block. The server records its own output with the FILE consumer. The scripts
decode the recording and check each output frame against the event log: which clip, which source
frame, which graphics.

| Script | Checks | What it covers |
|---|---|---|
| `harness.py` | 112 | Progressive 50p channel: TAG, QUEUE with SEEK/LENGTH, every queued item starts on its event frame and plays each source frame once, on-air actions on the first frame of b and c, `ONAIR RAN`, the take recipe, EXPECT `409`, REMOVE, unknown tag `404`, refused commands `403`, fallback after the last item, fallback yields to AUTO, the §7 fix (q − p = 40 frames), CLEAR events, EVENTS since, OSC latch. Interlaced PAL channel: queue with LENGTH/SEEK in fields, field-exact. **1080i5000 channel** (the broadcast format): queue, on-air actions on the item's first field, fallback on the field after the last one, the §7 fix. |
| `extra.py` | 31 | `BEGIN`/`COMMIT` with QUEUE and ONAIR, PLAY drops the queue, `CLEAR AFTER`, decoder stall over HTTP: 1.2 s of stream, 25 ticks without frames, then `stalled`, `offair (stall)`, `onair slate (stall)`. `ONAIR … PLAY 1-20 DECKLINK 1` is accepted without opening a device and runs after the cut (it fails there: the laptop has no card). |
| `fillers.py` | 96 | Absolute fallback path outside the media folder (with and without extension, missing → 404, QUEUE INFO `current`). F2: `LOADBG` + `PLAY` into an empty layer with a fallback set gives no fallback event and no `empty replaced by fallback` log line; `QUEUE` without AUTO and `STOP` start no fallback; a real item that ends still falls back on the same tick. `FALLBACK LIST`: empty or missing folder → 404, rotation in name order with counted tags and `file`, `ended`/`offair (auto)`/`onair (auto)` on one tick 20 frames apart, recording checked frame by frame (each filler shows its 20 frames once, gapless after the item before), AUTO and PLAY replace a filler, fillers return after the AUTO item, a broken file skipped without a gap and reported as `actionfailed`, all files broken → `stalled (fallback)`, `SHUFFLE NOREPEAT 2`, LIST and clip replace each other, QUEUE INFO `mode`/`files`/`current`, OSC sixth argument. |
| `regress.py` | 22 | Untagged use shows no new OSC addresses; every new OSC address; `INFO` carries tags; a real `CG ADD` of PlayOut's `playout/advisory.html` as a deferred on-air action. |
| `first_frame.py` | 68 | Takes of a normal, a slow, a short and a one-frame clip on 50p and 1080i50: every frame once, the first one too, and exactly `LENGTH` ticks to the next queued item, on 1080p25 too. `LOOP`. |
| `failed.py` | 79 | Files that do not open or have no picture, a `SEEK` after the end, `h264_tta_undecodable.mkv` and `pmtchange.ts` of the FATE set: `stalled (failed)` once, the fallback or the next item instead of black, also in the queue without a gap. Slow files over HTTP are not `failed`; `stalled (start)`. Not failures: audio files, a trim with only sound left, 1 to 3 frames, a still, an input without a signal. Two dead items at the end of the queue, with and without a fallback. |
| `fault.py` | 34 | The error failover, frame by frame: to the next AUTO item, the fallback, a filler, nothing; on the first and the second field; two failures in a row. |
| `depth.py` | 44 | 12 items: the first three open, handles and threads of the rest, exact cuts through the whole queue, a file deleted while it waits. A clip with a key file and a failing producer far back in the queue. Eight takes in a row, then `CALL … SEEK` and a wrong `CALL`. Ten clips of 1 s in a row, from a server that answers 0 to 4.5 s late, without a gap; an item opens 30 s before its turn, on 50p and 1080i50. The queue is cut and taken while files open. A file replaced while it waits. |
| `cg_escape.py` | 22 | `CG ADD`, `CG UPDATE` and `ONAIR … CG ADD` with PlayOut's own escaping: a probe template must receive the JSON byte for byte (Greek, quotes, `\`, line breaks, U+2028, an SVG). Then the real `advisory.html` is drawn on a 1080i50 channel and saved as PNG. `cg_escape.py --compare <a> <b>` compares the pictures of two builds. |
| `cg_load.py` | 9 | `CALL`s sent while a page loads: a page with a quick iframe and a slow script, and 60 pages with 60 commands each. All arrive, in order. A page with a picture that never arrives gets them too. |
| `cg_stuck.py` | 21 | The thread of CEF is suspended, for 3 s and for longer: the page of the first comes, the page of the second is refused, takes, `CLEAR`, other channels and the picture go on, and pages open again afterwards. An on-air `CG ADD` that is the first to find it so costs no picture. When CEF goes on just at the limit, the page runs and the reply says so, or neither. `CG UPDATE`, `INVOKE`, `NEXT`, `STOP` and `CALL` do not wait and run in order later. |
| `restart.py` | 13 | Run at the end of `run_all.ps1`, with servers of its own, all from the same folder: one starts 1 s before the one before it ends, one beside a server that goes on, and one with no free CEF cache, which runs without graphics; `HTML INFO` says so. `EXIT` with an open page, right after `CLEAR` of one, and without CEF: exit code 0 within 4 s. |
| `cg_blank.py` | 2 | Not part of `run_all.ps1`. Eight moving pages for some seconds: is a picture ever missing (§10)? |
| `damaged.py` | 109 | Clips of 200 pictures in ProRes, H.264, HEVC and MPEG-2 with some packets zeroed, picture or sound: only the damaged pictures are lost, the clicks in the sound are in their places, the next item starts on time. |
| `leak.py` | 12 | Handles, threads and memory of the server after 200 clips cleared while they open and 20 files that do not open. The same after 200 HTML pages, each in place of the one before or cleared: no old page goes on running, and CEF still answers after pages that are cleared at once. `leak.py 2000` for a longer look. |
| `audio_streams.py` | 15 | One tone per source channel: stereo, mono, 8 mono tracks, 4 channels without a layout, and audio tracks before the video. Prints which tone reaches which output channel. |
| `stdin_cpu.ps1` | — | Idle CPU with stdin at end-of-file against a console stdin. |
| `stdin_exit.py` | — | Starts the server as PlayOut does (no window, piped stdin): idle CPU with the pipe open, graceful `EXIT`, idle CPU after the pipe closes. Run it on the fork and on stock. |

Result on the laptop (x64 under emulation), 2026-10-15: **165 of 165 checks pass**.
2026-10-16, branch `playout/fallback-list`: the 165 plus `fillers.py` (82): **247 of 247**.

2026-12-24, on `9e143206` (baseline) and on `6dee72e0` (with the merge), both built with Visual Studio 2026:
**298 of 298 on both**. The advisory pictures and the audio table are the same on both. `fillers.py` checks single
frames and is sensitive to load: while other builds ran on the laptop it lost 1 or 2 checks on each build, and passed
96 of 96 when run again. Once, on the same busy laptop, a freshly started server accepted no AMCP connection for 37 s;
10 of 10 later starts (5 per build) answered in 1.0 s. Not explained; watch for it.

2026-12-25, package F1, on `80c13299`: **523 of 523** in one run. With the real Aether (`rig.ps1 -Durations` on real
video, 31 rows, 1080i50), the `baseline-2026-12` build and the one of 2026-12-25: every row lasts exactly its trim, no
frame lost in 180 s; a file ruined after it was queued is reported and skipped with no gap, also with 6 rows in the
engine queue. The 298 older checks
give the same result, advisory pictures and audio table on `6dee72e0`. What changed, before and after:

| Measured | `6dee72e0` | F1 |
|---|---|---|
| Takes of real files at 1080i50 where the next cut came one tick late | 15 of 36 | 0 of 36 |
| The same with a real 1080p50 clip (`crowd_run`), quiet and with every core and the disk busy (64 takes each) | 43 and 44 late, 3 of them by two ticks | 0 and 0 |
| Ticks from `PLAY` to on air, both builds in turn, quiet PC (32 takes each): 1080p25 H.264; 1080i50 MXF; a second mp4 | 4.6; 2.05; 3.65 | 4.9; 2.3; 3.85 (the median is the same) |
| `failed.py` as first written: checks passed | 26 of 53 | 53 of 53 |
| Memory of 8 waiting items (MXF; mp4) | 2397; 1764 MB | 957; 674 MB |

2026-12-25, branch `playout/2.5.1-html`, on `2ae21da5`: **532 of 532** (the 523 and `cg_load.py`).
The same day, `playout/2.5.1` at `c32ed024` (with `playout/2.5.1-air`), a clean build: **647 of 647** in one run (the 532,
`damaged.py` and `leak.py`). With the real Aether: 30 rows of real files, whole, trimmed and as sub-clips, 190 of 190
checks, no frame lost in 180 s. The build before the F1 package
passed 40 of the first 52 checks of `damaged.py`. 500 clips cleared while they open: 2078 handles before, 2066 after; before, about 55 stayed
for each clip. Memory grows by 200 to 300 MB in the first 500 and then stays: 3000 cycles.
With every core busy, 20 such clips a second pile up on any build, because closing one takes longer than that. When it
stops, this build is back to 118 threads in 7 s; the old one needed 100 s and kept 94,000 handles.

The same day, branch `playout/2.5.1-start`: **687 of 687** in one run (the 647, `cg_stuck.py`, `restart.py` and the HTML pages
of `leak.py`). The build before passes 5 of the 13 checks of `restart.py`, and stops answering in `cg_stuck.py`.

A recording can begin with an old picture: a channel without a consumer keeps its last one (stock behaviour).

`harness.py` counts from the `onair` event of the first take. When that event comes one tick late (§10), all that follows
in the recording is off by one and several checks fail together. On a busy PC: 2 of 16 runs on 2026-12-25.

`stdin_exit.py` on the laptop:

| Server | Pipe open | `EXIT` (UTF-16LE), pipe closed | Pipe closed without `EXIT` |
|---|---|---|---|
| fork | 0.02 CPU-s/s | exits in 0.4 s, code 0 | 0.01 CPU-s/s, keeps running |
| stock 2.5.1 | 0.03 CPU-s/s | exits in 0.6 s, code 0 | 1.01 CPU-s/s, keeps running |

Notes:
- Custom interlaced video modes cannot be used for tests: the server's cadence check wants samples
  per frame, while built-in interlaced modes use samples per field, so audio runs at twice the rate.
  The interlaced test uses the built-in `PAL` mode.
- On an interlaced channel the FILE consumer records one full picture per field (50 per second).

---

## 10. Limits and open points

- **Not tested on DeckLink hardware.** The laptop has no card. Test on the broadcast PC: DeckLink
  output, the live recipe, and `is_ready()` of the DeckLink producer when there is no input signal
  (a take of a live input may stay `starting` until a signal comes).
- **The events of an error failover are stamped one frame late.** The failover happens during the draw,
  and events are stamped before it. The picture has no gap (`fault.py`).
- **`LOOP` opens the file again at each turn.** On a loaded PC the last picture can hold for some ticks
  there (seen on the old build and on F1, never on an idle PC).
- **Pictures of HTML pages can go missing on the laptop, with a `<screen>` consumer and a loaded graphics card.**
  `cg_blank.py 90` with eight moving pages, two WebGL pages in Chrome as the load, a fresh server each time: with a
  plain screen consumer 16 of 27 runs lost pictures, 12 to 677 of about 35,800. **Without a screen consumer, that is
  with DeckLink as the only output, none in 11 runs** (no DeckLink card was there to try). With
  `<screen><gpu-texture>true</gpu-texture></screen>` in the config, or the same by command, none in 10 runs. A page
  that does not move can stay away until it paints again.
  With PlayOut open and the same load, neither kind of screen lost a picture in 5 runs each.
  Where it happens: a plain screen consumer uploads each picture to the card in an OpenGL context of its own and draws
  it there. Builds that left out only the upload, or only the drawing, lost none (5 runs each); with both, 7 of 15 lost
  some, also with another way to upload and with a flush after it. In the one case traced, the page had painted and its
  picture was handed to the card, but the texture read back empty. Keeping the two contexts from working at the same
  time does not help, and a small OpenGL program that does the same work did not show it, so whether the driver is at
  fault is not proven. The laptop draws through Mesa on D3D12 and no other driver was tested: §13, step 14. Nothing was
  changed in the engine for this.
- **The `onair` event of a take can come one tick after its picture**, and its on-air actions with it. The layer looks
  whether the clip is ready before the tick and the clip can become ready in between. Seen in 1 of about 200 takes of a
  file that was not open yet; the pictures and the length are right. Never at a cut from the queue. As before the fork's
  F1 changes.
- **After a whole lost sound packet (40 ms, MXF with PCM) the sound comes up to 10 ms early**, and is brought back
  slowly: 2 ms in every 200. As on the build before.
- **CG on-air commands are not frame-exact**: one frame after the cut with the template loaded (§3.4).
- **`SWAP`** moves layers without events. A swapped layer keeps its fallback setting, the index does not.
- **Tags must be unique per layer** for exact results (§3.1).
- **Fillers hold one extra open decoder** (the next filler). A filler file that is replaced on disk
  while the list is set is opened by name at its turn; a file added to the folder needs a new
  `FALLBACK LIST`.
- **Long soak test not done.** The whole kit runs for about five minutes.
- **Upstream fixes after v2.5.1 are merged** (`origin/v2.5.x`, merge `520596b2`: CEF crashes, the
  channel monitor snapshot race, DeckLink v210 colours and others). They touch none of the fork's
  files. Merge `origin/v2.5.x` again when upstream adds fixes, and re-run the tests (last: §12).

---

## 11. Source map and commits

| File | Change |
|---|---|
| `src/core/producer/layer_item.h` | New: `item_info`, `item_actions`, `fallback_config`, `layer_event`, `layer_snapshot`. |
| `src/core/producer/filler_list.h`, `filler_list.cpp` | New: the filler list of `FALLBACK LIST` (order, shuffle, NOREPEAT, the warm next producer on a worker thread, failures). |
| `src/core/producer/layer.h`, `layer.cpp` | Tags, the queue, `prepare()` (AUTO, end, stall, fallback, visible switch), events, attach of actions. |
| `src/core/producer/stage.h`, `stage.cpp` | The tick runs `prepare_layers()` before drawing and applies on-air actions there; per-index event log and fallback configuration; `stage_sync_ops`, `invoke_sync()`, `stage_capture`. |
| `src/protocol/amcp/AMCPCommandsImpl.cpp` | `TAG` on `PLAY`/`LOAD`/`LOADBG`; `QUEUE*`, `ONAIR`, `FALLBACK*` (with `FALLBACK LIST`), `EVENTS`; JSON replies. |
| `src/protocol/amcp/amcp_command_context.h` | The executor for deferred on-air commands. |
| `src/protocol/amcp/AMCPCommand.h` | `layer_index()` accessor. |
| `src/modules/ffmpeg/producer/ffmpeg_producer.cpp` | The §7 fix. |
| `src/shell/main.cpp`, `platform_specific.h`, `windows_specific.cpp`, `linux_specific.cpp` | Console input: stop without a console, no `pause` after `EXIT` without a console (§6). |
| `src/core/producer/late_producer.h`, `late_producer.cpp` | New: a queued file that is opened when its turn comes near, on a worker thread. |
| `src/core/producer/fault/` | New: `[FAULT] THROW`, registered in `src/shell/server.cpp` only with `<fault-injection>` (§4.7). |
| `src/core/producer/frame_producer.h` and the wrappers (registry proxy, transition, sting, separated) | `has_failed()`, `open()`, `is_open()`. |
| `src/modules/ffmpeg/producer/av_producer.cpp` | Starts with four pictures ready, not one (§6); `has_failed()`; goes on after a damaged packet (§6). |
| `src/modules/html/producer/html_producer.cpp` | One queue for the commands of a template (§6). |
| `src/common/stack_trace.h`, `os/windows/stack_trace.cpp`, `os/linux/stack_trace.cpp` | New: the text of a stack trace without Boost's debugger (§6). |
| `src/core/CMakeLists.txt` | Lists the new files. |
| `tools/playout-tests/` | The live test kit. |

This is a private fork: nothing goes to the official CasparCG repository. The change set is one
commit per feature on branch `playout/2.5.1`, in this order; each commit builds on its own, and the
full test kit runs on the last one:

1. `fix(ffmpeg)`: the §7 clamp.
2. `fix(shell)`: console input without a console (§6).
3. `feat(core)`: item tags and the per-layer event log.
4. `feat(core)`: the wait queue with EXPECT.
5. `feat(core)`: on-air actions.
6. `feat(core)`: fallback and stall failover.
7. `docs`: this document and `tools/playout-tests`.

Package F1 (branch `playout/2.5.1-f1`), each with a test that fails on the build before it:

1. `fix(ffmpeg)`: a taken clip showed its first frame one tick too long (`first_frame.py`).
2. `feat(core)`: a file without a picture is reported and skipped (`failed.py`).
3. `feat(core)`: a producer that fails on purpose, to test the error failover (`fault.py`). Its first run
   found an empty field when a producer failed on the second field of a frame; fixed in the same commit.
4. `feat(core)`: only the next queued items hold an open decoder (`depth.py`).
5. `fix(core)`, three commits: what the reviews of 2 and 4 found.
6. `fix(ffmpeg)`: a trim with only sound left is not `failed`; `fix(core)`: items open in time for short clips
   and slow disks; `fix(core)`: no thread for a waiting item is a failure of that item only (tested once with a
   build that throws there).

Branch `playout/2.5.1-html`: two `fix(html)` commits, commands sent while a template loads (`cg_load.py`).

Branch `playout/2.5.1-air`: `fix(common)`, a logged error leaves no handles behind (`leak.py`); `fix(ffmpeg)`, a clip
goes on after a damaged packet (`damaged.py`).

Branch `playout/2.5.1-start`: `fix(html)`, a CEF that stands still (`cg_stuck.py`) and a start while the server before
it still ends (`restart.py`); `HTML INFO`.

CasparCG is GPL-3. If the fork is given to anyone outside the organisation, its source must be
offered too. PlayOut talks to it over the network and is not affected.

---

## 12. Upstream fixes: taken and not taken

Reviewed 2026-12-24, on top of `9e143206`. The fork stays on 2.5.1: merges only, no rebase, no move to `master`.

| Commit | What it does | Decision |
|---|---|---|
| `77393a32` (`v2.5.x`) | FFmpeg 9 removed `all_channel_counts` from the audio sink. | **Merged.** It was the only commit missing from `v2.5.x`. It is not only about FFmpeg 9: the new code stops setting the option from FFmpeg 8 on, and this fork uses FFmpeg 8.1.2. So our audio path changed; `audio_streams.py` gives the same table on both builds. |
| `685c2317` (`master`) | `CG UPDATE` for HTML templates escapes `\`, line breaks and tabs in the server. | **Not taken: it breaks the rating bug with today's PlayOut.** See below. |
| `a566b544` (`master`) | `APPLY` on a DeckLink consumer without VANC crashed the server. | **Not needed.** VANC and `APPLY` came after 2.5.1. This base has neither, so there is no crash to fix, and the patch has nothing to apply to. |
| `a2a8e228` (`master`) | Matches streams to filter inputs correctly. | **Not taken.** Our base has the bug: a file with a skipped track (for example a commentary-flagged one) before two or more audio tracks plays **without sound** (`audio_streams.py`, `flagged`, on both builds). Our files do not have this layout: PlayoutTranscode always writes one video track, then one audio track, and stereo, mono, 8 mono tracks, 4 channels and audio before video are all correct. The patch rewrites 91 lines of the producer that plays every clip, so the risk is larger than the gain. Look at it again if untranscoded files go on air (F1). |

**Why `685c2317` stays out.** The html producer puts the data into `update("…")` and escapes only `"`. PlayOut
knows this and doubles every `\` itself (`escape_cg_data` in `src-tauri/src/amcp.rs`). With `685c2317` the server
doubles them again. The template then receives `\\"` where the JSON has `\"`, `JSON.parse` fails, and `advisory.html`
silently continues with an empty object: no error reply, wrong or old graphics on air. It happens for every payload
with a quote inside a text; a custom logo SVG always has them. A `\` or a line break alone still parses, but the text
shows a literal `\\` or `\n`. Plain Greek text without these is not affected. Tested live with a trial build:
0 of 15 test payloads (each with an SVG) arrive intact, against 15 of 15 without it.

To take it later, both sides must change together: PlayOut sends the data with the plain AMCP escaping
(`escape_amcp_data`) to a server that escapes, and with `escape_cg_data` to one that does not. It needs a way to tell
them apart (the version string, or a new reply field). PlayOut must stay compatible with the baseline build, or a
rollback of the engine alone breaks the graphics.

---

## 13. Test list for the broadcast PC

The laptop has no DeckLink card. Nothing here is verified yet. Run it off air, with the old folder kept.

Copy `h264_tta_undecodable.mkv` and `pmtchange.ts` (`D:\AetherSuite\test-media\fate` on the laptop) to the PC's media folder first.

1. **Start.** The new folder with the PC's own `casparcg.config`. The log shows the version in the package's name (`2.5.1 <commit>`), the DeckLink card, and no `[error]`. It must **not** show `Fault injection is on`.
2. **DeckLink output.** 1080i50: picture, field order (a crawl and a fast pan), colours (bars on a scope), embedded audio on the right channels, lip sync. One hour with no `late`/`dropped` frames in the log.
3. **External keyer.** With `<keyer>external</keyer>`: fill and key on both outputs, the logo and the rating with soft edges, no black box, and nothing left on the key after `CLEAR`.
4. **DeckLink input.** `PLAY 1-20 DECKLINK 1`: picture, sound, delay. Then a live row between two clips, two live rows in a row, and a live row without a signal (§8.2, §10).
   Without a signal, note: does the row before it stay on the output, what does `QUEUE 1-20 INFO` say (`starting`), and does `STALL` bring the next item or the fallback?
5. **`APPLY` without VANC.** Send `APPLY 1-<consumer index> OP47 00` to the running DeckLink consumer. Expected: `400 ERROR` (this base has no such command) and the output continues.
6. **Rating and warnings.** One row with 16, explanation and two warnings, with the station's own logo: the same picture and timing as with the old folder.
7. **Queue and fallback on air format.** Three rows back to back, an edit during playback, an empty queue: the fallback starts without black.
8. **CPU and GPU load** against the old folder, same playlist.
9. **Takes and lengths on the card** (F1). Ten takes of real files, one after the other: no flash, no repeated first frame. Then `PLAY 1-10 <a> LENGTH 500 TAG a` and `QUEUE 1-10 <b> AUTO TAG b`: in `EVENTS 1-10` the two `onair` frames are exactly 250 apart (1080i50: 500 fields).
10. **A file without a picture** (F1). Between two good rows, `h264_tta_undecodable.mkv`, then `pmtchange.ts`: `stalled … (failed)` while they wait, the cut goes from the first good row to the second without black, on the SDI output too.
11. **A slow share** (F1). Rows from the network disk under load (a large copy running): no `stalled (failed)` for a good file.
12. **A deep queue** (F1). 8 rows of the station's own files: memory of `casparcg.exe` against the old folder, `QUEUE 1-10 INFO` shows `open` true for the first three, every cut clean. Then rows of 2 to 3 seconds in a row: each is open before its turn.
13. **Graphics at the cut** (F1). A row with a rating bug after a row without: count the frames between the cut and the bug on a recording of the output (§3.4 has the laptop's numbers).
14. **Missing graphics under load** (§10). Server running with the kit's `casparcg.config`, Chrome open on
    `gpu_load.html` in two windows: `python -I cg_blank.py 90 --screen`, five times, then the same without `--screen`. Expected `2/2 checks
    passed` each time. If pictures are missing only with `--screen`, set `<gpu-texture>true</gpu-texture>` in the
    `<screen>` of the PC's config and run `--screen-gpu`.
15. **Way back.** Point Aether to the old folder and start. Measure the time (goal: under 10 minutes).
