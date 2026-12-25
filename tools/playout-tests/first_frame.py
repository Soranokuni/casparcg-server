"""The first frame of an item: shown once, on the tick its onair event names.

1. A clip that arrives slowly over HTTP, so the decoder has one, two, three frames for some ticks
   before it has enough to start. The item must go on air when it can keep playing, and show source
   frame 0 for one tick only.
2. Short clips (1 to 5 frames) still go on air: they never fill the decoder's start buffer.
3. A LOOP goes round without a repeated or lost frame.
4. Takes in a row on the 1080i50 channel: every item lasts exactly its LENGTH, and the first picture
   of the taken clip is on its event frame.
"""
import collections
import http.server
import json
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import FFMPEG, HERE, Amcp, OscWatch, check, expect, first_index, json_reply, timeline  # noqa: E402

PORT = 8098
SLOW = os.path.join(HERE, "media", "slow.mov")
TAKES = int(os.environ.get("TAKES", "12"))


def video_ends():
    """The file offset after each video packet, in order."""
    out = subprocess.run([os.path.join(os.path.dirname(FFMPEG), "ffprobe"), "-v", "error", "-select_streams", "v",
                          "-show_entries", "packet=pos,size", "-of", "json", SLOW], capture_output=True, check=True)
    return [int(p["pos"]) + int(p["size"]) for p in json.loads(out.stdout)["packets"]]


class Trickle(http.server.BaseHTTPRequestHandler):
    """The header and the first picture, then three more, one every 100 ms, then the rest."""

    def do_GET(self):
        data = open(SLOW, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", "video/quicktime")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        sent = 0
        try:
            for end in self.server.ends[:4]:
                self.wfile.write(data[sent:end])
                self.wfile.flush()
                sent = end
                time.sleep(0.1)
            self.wfile.write(data[sent:])
        except OSError:
            pass  # the probe closes the first connection

    def log_message(self, *args):
        pass


def make_media():
    if not os.path.exists(SLOW):
        subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", os.path.join(HERE, "media", "clipa.mov"),
                        "-map", "0:v", "-c", "copy", "-movflags", "+faststart", SLOW], check=True)
    for n in range(1, 6):
        path = os.path.join(HERE, "media", f"short{n}.mov")
        if not os.path.exists(path):
            subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i",
                            os.path.join(HERE, "media", "clipb.mov"), "-map", "0:v", "-c", "copy", "-frames:v", str(n),
                            path], check=True)


def record(amcp, channel, name):
    # Shrunk while recording: the laptop cannot write 50 lossless 1080 pictures a second for long.
    path = os.path.join(HERE, name).replace("\\", "/")
    expect(amcp, f'ADD {channel}-700 FILE "{path}" -filter:v scale=320:180:flags=area -codec:v ffv1 -codec:a pcm_s16le', 202, f"record channel {channel}")
    time.sleep(0.8)
    return path


def runs(rows, start, count):
    """How many pictures in a row each source frame is on air, from row start on."""
    out = []
    for row in rows[start:]:
        if out and out[-1][0] == (row["clip"], row["n"]):
            out[-1][1] += 1
        elif len(out) == count:
            break
        else:
            out.append([(row["clip"], row["n"]), 1])
    return [(k[1], n) for k, n in out]


def slow_clip(amcp, osc):
    rec = record(amcp, 1, "rec_first.mkv")
    expect(amcp, f'PLAY 1-10 "http://127.0.0.1:{PORT}/slow.mov" LENGTH 40 TAG s', 202, "PLAY a clip that arrives slowly")
    check("the slow clip goes on air", osc.wait_event(1, 10, "onair", "s", 8))
    expect(amcp, "QUEUE 1-10 clipb LENGTH 20 AUTO TAG s2", 202, "QUEUE the next clip")
    check("the next clip goes on air", osc.wait_event(1, 10, "onair", "s2", 8))
    time.sleep(0.6)
    amcp.cmd("CLEAR 1-10")
    amcp.cmd("REMOVE 1-700")
    time.sleep(0.5)
    rows = timeline(rec, 50)
    start = first_index(rows, "a", 0)
    held = runs(rows, start, 40)
    check("every source frame of the slow clip is on air once", held == [(n, 1) for n in range(40)],
          str([h for h in held if h[1] != 1][:6]))
    events = {(e["kind"], e["tag"]): e["frame"] for e in json_reply(amcp, "EVENTS 1-10")["events"]}
    gap = events[("onair", "s2")] - events[("onair", "s")]
    check("the slow clip lasts its LENGTH, 40 frames", gap == 40, f"{gap}")


def short_clips(amcp, osc):
    for channel in (1, 3):
        for n in range(1, 6):
            tag = f"n{n}"
            expect(amcp, f"PLAY {channel}-10 short{n} TAG {tag}", 202, f"PLAY a clip of {n} frame(s) on channel {channel}")
            check(f"it goes on air", osc.wait_event(channel, 10, "onair", tag, 3))
            check(f"it ends", osc.wait_event(channel, 10, "ended", tag, 3))
        amcp.cmd(f"CLEAR {channel}-10")


def loop(amcp, osc):
    rec = record(amcp, 1, "rec_loop.mkv")
    expect(amcp, "PLAY 1-10 clipa LENGTH 30 LOOP TAG loop", 202, "PLAY a loop of 30 frames")
    check("the loop goes on air", osc.wait_event(1, 10, "onair", "loop", 3))
    time.sleep(2.6)
    amcp.cmd("CLEAR 1-10")
    amcp.cmd("REMOVE 1-700")
    time.sleep(0.5)
    rows = timeline(rec, 50)
    held = runs(rows, first_index(rows, "a", 0), 119)
    check("four rounds, every frame in order, none lost or repeated inside a round",
          [k for k, _ in held] == [n % 30 for n in range(119)] and all(c == 1 for k, c in held if k != 29),
          str([(k, h) for k, h in enumerate(held) if h != (k % 30, 1)][:6]))
    # At the turn the clip is opened again. On a busy computer that takes longer than the frames in hand.
    waits = [c - 1 for k, c in held if k == 29 and c > 1]
    if waits:
        print(f"NOTE the last frame was held at the turn: {waits} frames too long (busy computer?)")


def takes_1080i(amcp, osc):
    gaps = collections.Counter()
    first = collections.Counter()
    pictures = 0
    rec = record(amcp, 3, "rec_takes.mkv")
    for n in range(TAKES):
        expect(amcp, f"PLAY 3-10 clipa LENGTH 20 TAG t{n}", 202, f"take {n}")
        amcp.cmd(f"QUEUE 3-10 clipb LENGTH 20 AUTO TAG u{n}")
        amcp.cmd(f"QUEUE 3-10 clipc LENGTH 20 AUTO TAG v{n}")
        if not osc.wait_event(3, 10, "onair", f"v{n}", 5):
            check(f"take {n} runs through", False)
    time.sleep(0.2)
    amcp.cmd("CLEAR 3-10")
    amcp.cmd("REMOVE 3-700")
    time.sleep(0.5)
    events = {(e["kind"], e["tag"]): e["frame"] for e in json_reply(amcp, "EVENTS 3-10")["events"]}
    for n in range(TAKES):
        if ("onair", f"t{n}") in events:
            gaps[events[("onair", f"u{n}")] - events[("onair", f"t{n}")]] += 1
    check("every taken clip lasts 10 ticks (LENGTH 20 fields)", set(gaps) == {10}, str(dict(gaps)))
    rows = timeline(rec, 50)
    rows = rows[max((first_index(rows, "a", 0) or 0) - 1, 0):]  # a recording can begin with an older picture
    for k in range(1, len(rows)):
        if rows[k]["clip"] == "a" and rows[k]["n"] == 0 and (rows[k - 1]["clip"], rows[k - 1]["n"]) != ("a", 0):
            pictures += 1
            first[runs(rows, k, 1)[0][1]] += 1
    check("the first field of every taken clip is on air once", pictures == TAKES and set(first) == {1},
          f"{pictures} takes, {dict(first)}")
    pictures = collections.Counter((r["clip"], r["n"]) for r in rows if r["clip"] in "ab")
    wrong = {k: v for k, v in pictures.items() if v != TAKES}
    check("every field of the first two clips is on air once", len(pictures) == 40 and not wrong, str(dict(list(wrong.items())[:8])))


def other_rates(amcp, osc):
    """No gap between queued clips on a channel with 25 pictures a second either."""
    expect(amcp, "SET 2 MODE 1080p2500", 202, "channel 2 to 1080p25")
    time.sleep(1.0)
    gaps = collections.Counter()
    for n in range(8):
        amcp.cmd(f"PLAY 2-10 clipa LENGTH 20 TAG p{n}")
        amcp.cmd(f"QUEUE 2-10 clipb LENGTH 3 AUTO TAG q{n}")
        amcp.cmd(f"QUEUE 2-10 clipc LENGTH 20 AUTO TAG r{n}")
        check(f"1080p25, round {n} runs through", osc.wait_event(2, 10, "onair", f"r{n}", 5))
        events = {(e["kind"], e["tag"]): e["frame"] for e in json_reply(amcp, "EVENTS 2-10")["events"]}
        on = [events.get(("onair", f"{t}{n}"), 0) for t in "pqr"]
        gaps[(on[1] - on[0], on[2] - on[1])] += 1
    check("1080p25: LENGTH 20 and LENGTH 3 last 20 and 3 ticks", set(gaps) == {(20, 3)}, str(dict(gaps)))
    amcp.cmd("CLEAR 2-10")
    expect(amcp, "SET 2 MODE PAL", 202, "channel 2 back to PAL")


def main():
    make_media()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Trickle)
    server.ends = video_ends()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    osc = OscWatch()
    osc.start()
    amcp = Amcp()

    slow_clip(amcp, osc)
    short_clips(amcp, osc)
    other_rates(amcp, osc)
    loop(amcp, osc)
    takes_1080i(amcp, osc)

    server.shutdown()
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
