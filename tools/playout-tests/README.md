# PlayOut fork — live tests

Live checks for the fork features (TAG, QUEUE, ONAIR, FALLBACK/STALL, EVENTS) and the SEEK/AUTO fix.
See `PLAYOUT-FORK.md` §9 in the repository root for what each script covers.

```powershell
powershell -File tools\playout-tests\run_all.ps1 [-ExeDir build\shell\Release] [-PlayOutDir D:\AetherSuite\PlayOut] [-Label <name>] [-Scripts <a.py,b.py>]
```

`run_all.ps1` writes `casparcg.config` from the template, makes the test media once, copies PlayOut's
advisory template, starts the server hidden on AMCP port 5260 / OSC port 6260, runs `harness.py`,
`first_frame.py` (every take and cut frame by frame), `extra.py`, `regress.py`, `fillers.py` (absolute fallback, F2,
`FALLBACK LIST`), `failed.py` (files without a picture, slow files), `fault.py` (error failover, with a producer that
throws on purpose), `depth.py` (a queue of 12), `cg_escape.py` (template data and the advisory picture), `cg_load.py` (commands while a page loads),
`cg_stuck.py` (the thread of CEF stands still), `damaged.py` (damaged data in a file), `leak.py` (what cleared clips, logged errors and HTML pages leave behind) and
`audio_streams.py`, and stops the server. Then `restart.py` starts servers of its own (a start beside a server that still
runs, `EXIT`). `-Label` keeps the results in `captures\<name>`; compare
two builds with `python -I cg_escape.py --compare <a> <b>`. Each script writes a `.log` next to it.

Other tools:

- `dump.py rec1.mkv [width height] [first last]` prints the decoded timeline of a recording.
- `cg_cut.py [cuts]` measures how many pictures after the cut an `ONAIR ... CG` command shows (server running).
- `cg_blank.py [seconds] [--screen]` looks for missing pictures of moving HTML pages (server running).
  Open `gpu_load.html` in Chrome, in two windows, as the load.
- `selfcheck.py` checks the decoder against the source clips.
- `stdin_cpu.ps1` measures idle CPU with stdin at end-of-file against a console stdin.
- `stdin_exit.py <folder> [<folder> ...]` starts each server as PlayOut does (no window, piped stdin)
  and checks idle CPU, a graceful `EXIT` (sent as UTF-16LE) and idle CPU after the pipe closes.

Needs Python 3 (with numpy and Pillow) and ffmpeg (`FFMPEG`, `PATH`, or `C:\ffmpeg\bin\ffmpeg.exe`).
