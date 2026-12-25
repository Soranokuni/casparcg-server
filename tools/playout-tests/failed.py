"""Files that never show a frame: `stalled <tag> (failed)`, and the next item instead of black.

- They are reported once, as soon as it is certain, also while they wait in the queue.
- They are never reported on air. The next AUTO item, else the fallback, takes their place, with no
  gap when they were known before their turn. What is on air stays until the replacement is ready.
- A slow file is not a broken file: it goes on air when it comes, or gives `stalled (start)`.
- Audio files, with or without a cover picture, still go on air.
"""
import http.server
import os
import shutil
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import FFMPEG, HERE, Amcp, OscWatch, check, expect, first_index, json_reply, timeline  # noqa: E402

PORT = 8097
MEDIA = os.path.join(HERE, "media")
FATE = os.environ.get("FATE", r"D:\AetherSuite\test-media\fate")
LAYER = "1-10"


class Slow(http.server.BaseHTTPRequestHandler):
    """/<ms>/<n>.mov: a good clip, <ms> milliseconds late."""

    def do_GET(self):
        time.sleep(int(self.path.split("/")[1]) / 1000)
        data = open(os.path.join(MEDIA, "slow.mov"), "rb").read()
        try:
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass

    def log_message(self, *args):
        pass


def ffmpeg(*args):
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def make_media():
    clip = os.path.join(MEDIA, "clipa.mov")
    path = lambda name: os.path.join(MEDIA, name)
    if not os.path.exists(path("slow.mov")):
        ffmpeg("-i", clip, "-map", "0:v", "-c", "copy", "-movflags", "+faststart", path("slow.mov"))
    # No index: it does not open.
    with open(path("dead_open.mov"), "wb") as f:
        f.write(open(clip, "rb").read()[:200000])
    # A good header and only zeros where the pictures are; with and without good sound.
    for name, maps in (("dead_silent", ["-map", "0:v"]), ("dead_sound", ["-map", "0"])):
        ffmpeg("-i", clip, *maps, "-c", "copy", path(name + ".mov"))
        probe = subprocess.run([os.path.join(os.path.dirname(FFMPEG), "ffprobe"), "-v", "error", "-select_streams", "v",
                                "-show_entries", "packet=pos,size", "-of", "csv=p=0", path(name + ".mov")],
                               capture_output=True, text=True, check=True)
        data = bytearray(open(path(name + ".mov"), "rb").read())
        for line in probe.stdout.split():
            size, pos = (int(x) for x in line.split(",")[:2])
            data[pos:pos + size] = bytes(size)
        with open(path(name + ".mov"), "wb") as f:
            f.write(data)
    ffmpeg("-i", clip, "-map", "0:a", path("tone.wav"))
    ffmpeg("-i", clip, "-i", path("badge_tl.png"), "-map", "0:a", "-map", "1:v", "-c:v", "mjpeg", "-disposition:v",
           "attached_pic", path("cover.mp3"))
    for name in ("h264_tta_undecodable.mkv", "pmtchange.ts"):
        source = os.path.join(FATE, name)
        if os.path.exists(source):
            shutil.copyfile(source, path(name))
        else:
            print(f"NOTE {source} is missing: not tested")


class Log:
    """The events of the layer from here on."""

    def __init__(self, amcp):
        self.amcp = amcp
        self.last = json_reply(amcp, f"EVENTS {LAYER}")["last"]

    def get(self):
        return json_reply(self.amcp, f"EVENTS {LAYER} {self.last}")["events"]

    def wait(self, kind, tag, timeout=4.0, reason=None):
        deadline = time.time() + timeout
        while time.time() < deadline:
            for e in self.get():
                if e["kind"] == kind and e["tag"] == tag and reason in (None, e["reason"]):
                    return e
            time.sleep(0.02)
        return None

    def of(self, tag):
        return [(e["kind"], e["reason"]) for e in self.get() if e["tag"] == tag]


def dead_takes(amcp):
    names = ["dead_open", "dead_silent", "dead_sound"]
    names += [n for n in ("h264_tta_undecodable", "pmtchange") if os.path.exists(FATE)]
    expect(amcp, f"FALLBACK {LAYER} slate LOOP TAG slate STALL 0", 202, "a fallback, stall detection off")
    for n, name in enumerate(names):
        log = Log(amcp)
        frame = json_reply(amcp, f"QUEUE {LAYER} INFO")["frame"]
        expect(amcp, f"PLAY {LAYER} {name} TAG x{n}", 202, f"PLAY {name}")
        failed = log.wait("stalled", f"x{n}", 2, "failed")
        check(f"{name}: reported as failed", failed is not None, f"{failed['frame'] - frame} ticks" if failed else "")
        fallback = log.wait("onair", "slate", 1)
        check(f"{name}: the fallback goes on air", fallback is not None and fallback["reason"] == "error", str(fallback))
        time.sleep(0.2)
        check(f"{name}: one event, never on air", log.of(f"x{n}") == [("stalled", "failed")], str(log.of(f"x{n}")))
        amcp.cmd(f"CLEAR {LAYER}")

    log = Log(amcp)
    expect(amcp, f"PLAY {LAYER} clipa SEEK 5000 TAG far", 202, "PLAY with SEEK after the end")
    check("SEEK after the end: reported as failed", log.wait("stalled", "far", 2, "failed") is not None)
    amcp.cmd(f"CLEAR {LAYER}")

    log = Log(amcp)
    amcp.cmd(f"PLAY {LAYER} dead_open TAG y1")
    amcp.cmd(f"QUEUE {LAYER} clipb LENGTH 20 AUTO TAG y2")
    check("a dead take with an AUTO item behind it: that item goes on air", log.wait("onair", "y2", 2) is not None)
    amcp.cmd(f"CLEAR {LAYER}")

    # Nothing to fall back to: what is on air stays, and the engine does not repeat itself.
    expect(amcp, f"FALLBACK {LAYER} CLEAR", 202, "no fallback")
    log = Log(amcp)
    amcp.cmd(f"PLAY {LAYER} slate LOOP TAG base")
    log.wait("onair", "base", 2)
    expect(amcp, f"PLAY {LAYER} dead_silent TAG z", 202, "PLAY a dead clip, nothing to fall back to")
    check("reported as failed", log.wait("stalled", "z", 2, "failed") is not None)
    time.sleep(0.4)
    check("the clip on air stays, one event", log.of("z") == [("stalled", "failed")] and log.of("base") ==
          [("onair", "take")], str(log.of("z") + log.of("base")))
    amcp.cmd(f"QUEUE {LAYER} clipb LENGTH 20 AUTO TAG z2")
    check("an AUTO item queued later still goes on air", log.wait("onair", "z2", 2) is not None)
    amcp.cmd(f"CLEAR {LAYER}")

    log = Log(amcp)
    expect(amcp, f"FALLBACK {LAYER} dead_silent TAG bad", 202, "a dead fallback clip")
    amcp.cmd(f"PLAY {LAYER} clipa LENGTH 20 TAG w")
    check("a dead fallback is reported, not aired", log.wait("stalled", "bad", 3, "failed") is not None)
    time.sleep(0.3)
    check("a dead fallback: one event", log.of("bad") == [("stalled", "failed")], str(log.of("bad")))
    amcp.cmd(f"FALLBACK {LAYER} CLEAR")
    amcp.cmd(f"CLEAR {LAYER}")


def dead_take_and_fallback(amcp):
    """The good clip on air keeps running: it must not freeze behind two dead ones."""
    rec = os.path.join(HERE, "rec_failed2.mkv").replace("\\", "/")
    expect(amcp, f'ADD 1-700 FILE "{rec}" -codec:v ffv1 -codec:a pcm_s16le', 202, "record channel 1")
    time.sleep(0.6)
    amcp.cmd(f"FALLBACK {LAYER} dead_silent TAG bad")
    amcp.cmd(f"PLAY {LAYER} clipa TAG good")
    log = Log(amcp)
    time.sleep(0.5)
    amcp.cmd(f"PLAY {LAYER} dead_silent TAG z3")
    check("a dead take, a dead fallback: reported", log.wait("stalled", "z3", 2, "failed") is not None)
    time.sleep(1.0)
    amcp.cmd(f"CLEAR {LAYER}")
    amcp.cmd(f"FALLBACK {LAYER} CLEAR")
    amcp.cmd("REMOVE 1-700")
    time.sleep(0.5)
    rows = timeline(rec, 50)
    k = first_index(rows, "a", 0) or 0
    seen = [r["n"] for r in rows[k:] if r["clip"] == "a"]
    check("the clip on air keeps running", len(set(seen)) == len(seen) > 60, f"{len(set(seen))} of {len(seen)} frames differ")


def dead_in_queue(amcp):
    rec = os.path.join(HERE, "rec_failed.mkv").replace("\\", "/")
    expect(amcp, f'ADD 1-700 FILE "{rec}" -codec:v ffv1 -codec:a pcm_s16le', 202, "record channel 1")
    time.sleep(0.8)
    log = Log(amcp)
    amcp.cmd(f"PLAY {LAYER} clipa LENGTH 60 TAG a")
    expect(amcp, f"QUEUE {LAYER} dead_sound AUTO TAG x", 202, "QUEUE a dead clip")
    amcp.cmd(f"ONAIR {LAYER} x PLAY 1-31 badge_tl")
    expect(amcp, f"QUEUE {LAYER} dead_open AUTO TAG x2", 202, "QUEUE a second dead clip")
    amcp.cmd(f"QUEUE {LAYER} clipb LENGTH 20 AUTO TAG b")
    amcp.cmd(f"ONAIR {LAYER} b PLAY 1-34 badge_br")
    check("both are reported while they wait", log.wait("stalled", "x", 1, "failed") is not None
          and log.wait("stalled", "x2", 1, "failed") is not None and log.wait("onair", "b", 0.01) is None)
    info = json_reply(amcp, f"QUEUE {LAYER} INFO")
    check("they stay in the queue", [w["tag"] for w in info["waiting"]] == ["x", "x2", "b"], str(info["waiting"]))
    b = log.wait("onair", "b", 4)
    a = log.wait("onair", "a", 1)
    check("the good clip follows on the frame after the last one", b and b["frame"] - a["frame"] == 60,
          f"{b['frame'] - a['frame'] if b else None} frames")
    time.sleep(0.6)
    amcp.cmd(f"CLEAR {LAYER}")
    amcp.cmd("CLEAR 1-34")
    amcp.cmd("CLEAR 1-31")
    amcp.cmd("REMOVE 1-700")
    check("one event each, never on air", log.of("x") == [("stalled", "failed")] == log.of("x2"),
          str(log.of("x") + log.of("x2")))
    time.sleep(0.5)
    rows = timeline(rec, 50)
    k = first_index(rows, "a", 0)
    seen = [(r["clip"], r["n"]) for r in rows[k:k + 80]] if k is not None else []
    check("picture: a 0-59, then b 0-19, nothing between", seen == [("a", n) for n in range(60)] +
          [("b", n) for n in range(20)], str(seen[56:64]))
    check("picture: the on-air action of b on its first frame, that of the dead clip never", bool(seen) and
          rows[k + 60]["br"] and not rows[k + 59]["br"] and not any(r["tl"] for r in rows))


def slow_files(amcp):
    url = f"http://127.0.0.1:{PORT}"
    expect(amcp, f"FALLBACK {LAYER} slate LOOP TAG slate STALL 100", 202, "a fallback, STALL 100 (2 s)")
    log = Log(amcp)
    amcp.cmd(f"PLAY {LAYER} clipa TAG a")
    expect(amcp, f'QUEUE {LAYER} "{url}/1200/a.mov" LENGTH 20 AUTO TAG q', 202, "QUEUE a file that comes 1.2 s late")
    check("the slow file goes on air at its turn", log.wait("onair", "q", 5) is not None)
    log.wait("onair", "slate", 2)
    expect(amcp, f'PLAY {LAYER} "{url}/1200/b.mov" LENGTH 20 TAG s', 202, "PLAY a file that comes 1.2 s late")
    check("it goes on air", log.wait("onair", "s", 5) is not None)
    check("a slow file is not reported", not [e for e in log.get() if e["kind"] == "stalled"])
    log.wait("onair", "slate", 2)
    log = Log(amcp)
    expect(amcp, f'PLAY {LAYER} "{url}/4000/c.mov" TAG t', 202, "PLAY a file that comes later than STALL")
    check("it fails over as before, reason start", log.wait("stalled", "t", 4) is not None
          and log.of("t") == [("stalled", "start")], str(log.of("t")))
    amcp.cmd(f"CLEAR {LAYER}")
    amcp.cmd(f"FALLBACK {LAYER} CLEAR")
    amcp.cmd(f"FALLBACK {LAYER} STALL 0")


def sound_only(amcp):
    for n, name in enumerate(("tone", "cover")):
        log = Log(amcp)
        expect(amcp, f"PLAY {LAYER} {name} TAG m{n}", 202, f"PLAY {name}, sound without pictures")
        check(f"{name}: on air and ends", log.wait("ended", f"m{n}", 4) is not None and
              log.of(f"m{n}")[0] == ("onair", "take"), str(log.of(f"m{n}")))
        amcp.cmd(f"CLEAR {LAYER}")


def not_failed(amcp):
    """What plays without a new picture, or not yet, is no failure."""
    path = os.path.join(MEDIA, "tail.mov")
    if not os.path.exists(path):  # 1 s of pictures, 2 s of sound
        clip = os.path.join(MEDIA, "clipa.mov")
        ffmpeg("-t", "1", "-i", clip, "-t", "5", "-i", clip, "-map", "0:v", "-map", "1:a", "-c", "copy", path)
        info = subprocess.run([os.path.join(os.path.dirname(FFMPEG), "ffprobe"), "-v", "error", "-show_entries",
                               "stream=codec_type,duration", "-of", "csv=p=0", path], capture_output=True, text=True)
        print("NOTE tail.mov:", info.stdout.split())
    ffmpeg("-f", "lavfi", "-i", "sine=440:r=48000:d=2", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=50:d=1", "-map", "1:v",
           "-map", "0:a", "-c:v", "libx264", "-g", "250", "-c:a", "mp2", os.path.join(MEDIA, "tailts.ts"))
    cases = [("a .ts trim behind the only key frame", "tailts SEEK 45 LENGTH 20"),
             ("a .ts trim where only sound is left", "tailts SEEK 70 LENGTH 20"),
             ("a trim that begins where only sound is left", "tail SEEK 70 LENGTH 20"),
             ("a trim over the end of the pictures", "tail SEEK 40 LENGTH 50"),
             ("SEEK to the last picture", "short3 SEEK 2"),
             ("LENGTH 1", "clipa LENGTH 1"), ("LENGTH 2", "clipa LENGTH 2"), ("LENGTH 3", "clipa LENGTH 3")]
    for n, (name, clip) in enumerate(cases):
        for layer in ("1-10", "3-10"):
            last = json_reply(amcp, f"EVENTS {layer}")["last"]
            amcp.cmd(f"PLAY {layer} {clip} TAG g{n}")
            deadline = time.time() + 3
            events = []
            while time.time() < deadline and not {"onair", "ended"} <= set(events):
                events = [e["kind"] for e in json_reply(amcp, f"EVENTS {layer} {last}")["events"] if e["tag"] == f"g{n}"]
                time.sleep(0.02)
            check(f"{name}, {layer}: on air and ends", sorted(events) == ["ended", "onair"], str(events))
            amcp.cmd(f"CLEAR {layer}")
    log = Log(amcp)
    amcp.cmd(f"PLAY {LAYER} badge_tl TAG still")
    check("a picture file goes on air", log.wait("onair", "still", 2) is not None)
    # An input without a signal waits, on air and in the queue.
    code, _ = amcp.cmd(f'QUEUE {LAYER} "udp://127.0.0.1:18099" AUTO TAG live')
    time.sleep(1.5)
    check("an input without a signal is not reported in the queue", code == 202 and log.of("live") == [], str(log.of("live")))
    amcp.cmd(f"PLAY {LAYER}")
    time.sleep(1.5)
    check("nor when it is taken", not [e for e in log.of("live") if e[1] == "failed"], str(log.of("live")))
    amcp.cmd(f"CLEAR {LAYER}")


def dead_last(amcp):
    """A dead item with nothing behind it: the fallback, else what happens at the end of any queue."""
    for fallback in (True, False):
        amcp.cmd(f"FALLBACK {LAYER} slate LOOP TAG slate" if fallback else f"FALLBACK {LAYER} CLEAR")
        log = Log(amcp)
        amcp.cmd(f"PLAY {LAYER} clipa LENGTH 40 TAG la")
        amcp.cmd(f"QUEUE {LAYER} dead_sound AUTO TAG l1")
        amcp.cmd(f"ONAIR {LAYER} l1 PLAY 1-31 badge_tl")
        amcp.cmd(f"QUEUE {LAYER} dead_open AUTO TAG l2")
        amcp.cmd(f"ONAIR {LAYER} l2 PLAY 1-34 badge_br")
        ended = log.wait("ended", "la", 3)
        slate = log.wait("onair", "slate", 1)
        name = "with a fallback" if fallback else "without a fallback"
        check(f"two dead ones at the end, {name}", ended is not None and (slate is not None) == fallback,
              str([(e["kind"], e["tag"], e["reason"]) for e in log.get()]))
        badges = [json_reply(amcp, f"QUEUE {x} INFO")["foreground"] for x in ("1-31", "1-34")]
        check(f"their on-air actions never run, {name}", all(b is None or b["producer"] == "empty" for b in badges), str(badges))
        amcp.cmd(f"CLEAR {LAYER}")
    amcp.cmd(f"FALLBACK {LAYER} CLEAR")


def main():
    make_media()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    OscWatch().start()
    amcp = Amcp()

    dead_takes(amcp)
    dead_take_and_fallback(amcp)
    dead_in_queue(amcp)
    slow_files(amcp)
    sound_only(amcp)
    not_failed(amcp)
    dead_last(amcp)

    server.shutdown()
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
