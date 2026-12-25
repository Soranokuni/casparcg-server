"""A long queue: only the next items hold an open decoder (<playout><queue-open>, default 3).

QUEUE INFO `open` per item, handles and memory of the server, a 404 at any depth, every item still
starts on the frame after the one before, and a file that vanished meanwhile is skipped.
"""
import os
import shutil
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import http.server
import harness  # noqa: E402
import failed as failed_files  # noqa: E402
from harness import HERE, Amcp, OscWatch, check, expect, json_reply  # noqa: E402

ITEMS = 12
MEDIA = os.path.join(HERE, "media")


def usage():
    script = ("$p = Get-Process -Id (Get-NetTCPConnection -LocalPort 5260 -State Listen).OwningProcess;"
              "'{0} {1} {2}' -f $p.PrivateMemorySize64, $p.HandleCount, $p.Threads.Count")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True).stdout.split()
    return int(out[0]) / 1e6, int(out[1]), int(out[2])


def keyed_and_fault(amcp, osc):
    """Every kind of file item opens at its turn: also a clip with a key file, and the test producer."""
    for name in ("keyed.mov", "keyed_A.mov"):
        shutil.copyfile(os.path.join(MEDIA, "clipa.mov"), os.path.join(MEDIA, name))
    amcp.cmd("PLAY 1-10 slate LOOP TAG k0")  # endless: what waits behind is not near its turn
    for n, clip in enumerate(["clipb", "clipc", "clipb", "clipc", "keyed", '"[FAULT]" THROW 10 clipb', "clipa"], 1):
        amcp.cmd(f"QUEUE 1-10 {clip} LENGTH 25 AUTO TAG k{n}")
    waiting = json_reply(amcp, "QUEUE 1-10 INFO")["waiting"]
    check("a clip with a key file waits closed", [w["open"] for w in waiting if w["tag"] == "k5"] == [False], str(waiting))
    amcp.cmd("PLAY 1-10")
    check("it goes on air at its turn, and so does the one after", osc.wait_event(1, 10, "onair", "k7", 8))
    events = json_reply(amcp, "EVENTS 1-10")["events"]
    onair = {e["tag"]: e["frame"] for e in events if e["kind"] == "onair"}
    check("no gap before it and after it", (onair.get("k5", 0) - onair.get("k4", 0), onair.get("k6", 0) -
                                            onair.get("k5", 0)) == (25, 25), str(onair))
    amcp.cmd("CLEAR 1-10")


def early_call(amcp):
    """CALL on an item that was taken before its file was open: a reply, and the seek is done."""
    amcp.cmd("PLAY 1-10 slate LOOP TAG c0")
    for n in range(1, 9):
        amcp.cmd(f"QUEUE 1-10 clipb TAG c{n}")
    for n in range(1, 9):
        expect(amcp, "PLAY 1-10", 202, f"PLAY number {n} in a row")
    code, _ = amcp.cmd("CALL 1-10 SEEK 40")
    check("CALL on a clip that is not open yet is answered", code == 202, str(code))
    deadline = time.time() + 3
    frame = 0
    while time.time() < deadline:
        info = json_reply(amcp, "QUEUE 1-10 INFO")["foreground"]
        if info["tag"] == "c8" and not info["starting"]:
            frame = info["frame"]
            break
        time.sleep(0.01)
    check("and the seek is done", frame >= 40, str(frame))
    amcp.cmd("CLEAR 1-10")


def bad_call(amcp):
    """A wrong CALL on an item that is not open yet must not hold up the channel."""
    slowest = 0.0
    amcp.cmd("PLAY 1-10 slate LOOP TAG c0")
    for n in range(1, 9):
        amcp.cmd(f"QUEUE 1-10 clipb TAG c{n}")
    other = Amcp()
    done = threading.Event()

    def poll():
        nonlocal slowest
        while not done.is_set():
            start = time.perf_counter()
            other.cmd("QUEUE 1-20 INFO")  # answered on the stage thread
            slowest = max(slowest, time.perf_counter() - start)

    thread = threading.Thread(target=poll)
    thread.start()
    time.sleep(0.2)
    Amcp().sock.sendall(("BEGIN\r\n" + "PLAY 1-10\r\n" * 8 + "CALL 1-10 FOO\r\nCOMMIT\r\n").encode())
    time.sleep(1.5)
    done.set()
    thread.join()
    check("a wrong CALL on a clip that is not open yet does not stop the channel", slowest < 0.1, f"{slowest * 1000:.0f} ms")
    Amcp().cmd("CLEAR 1-10")


def onair_frames(amcp, last):
    return {e["tag"]: e["frame"] for e in json_reply(amcp, f"EVENTS 1-10 {last}")["events"] if e["kind"] == "onair"}


def slow_disk(amcp, osc):
    """Never worse than <queue-open> 0: clips of one second in a row, from a disk that answers late."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", failed_files.PORT), failed_files.Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{failed_files.PORT}"
    for ms in (0, 300, 900, 2500, 4500):
        last = json_reply(amcp, "EVENTS 1-10")["last"]
        amcp.cmd("PLAY 1-10 slate LOOP TAG s0")
        for n in range(1, 11):
            # No SEEK: this server cannot seek, and then a clip may never start (on the build before F1 too).
            clip = "slow" if ms == 0 else f'"{url}/{ms}/{n}.mov"'
            amcp.cmd(f"QUEUE 1-10 {clip} LENGTH 50 AUTO TAG s{ms}_{n}")
        time.sleep(ms / 1000 + 1.0)  # the time in which queue-open 0 has everything open
        amcp.cmd("PLAY 1-10")
        check(f"ten clips of 1 s, files {ms} ms late: all go on air", osc.wait_event(1, 10, "ended", f"s{ms}_10", 16))
        on = onair_frames(amcp, last)
        gaps = [on.get(f"s{ms}_{n + 1}", 0) - on.get(f"s{ms}_{n}", 0) for n in range(1, 10)]
        check("without a gap", gaps == [50] * 9, str(gaps))
        amcp.cmd("CLEAR 1-10")

    # The queue changes while files are opening.
    last = json_reply(amcp, "EVENTS 1-10")["last"]
    amcp.cmd("PLAY 1-10 slate LOOP TAG r0")
    for n in range(1, 6):
        amcp.cmd(f'QUEUE 1-10 "{url}/1200/r{n}.mov" LENGTH 25 AUTO TAG r{n}')
    time.sleep(0.3)
    expect(amcp, "QUEUE 1-10 CLEAR AFTER r1", 201, "QUEUE CLEAR AFTER while files are opening")
    expect(amcp, "PLAY 1-10", 202, "PLAY without a clip while it is opening")
    amcp.cmd("QUEUE 1-10 clipb LENGTH 25 AUTO TAG r9")
    check("the opening clip goes on air, then the new one", osc.wait_event(1, 10, "ended", "r9", 6))
    time.sleep(1.5)
    on = onair_frames(amcp, last)
    check("the removed ones never do, and there is no gap", set(on) == {"r0", "r1", "r9"} and on["r9"] - on["r1"] == 25, str(on))
    amcp.cmd("CLEAR 1-10")
    server.shutdown()


def opened_in_time(amcp):
    """An item opens 30 s before its turn. LENGTH is in fields: 50 a second on both channels."""
    for layer in ("1-10", "3-10"):
        amcp.cmd(f"PLAY {layer} clipa LENGTH 500 TAG o0")  # 10 s
        for n in range(1, 5):  # 8 s each: number 4 is 34 s away
            amcp.cmd(f"QUEUE {layer} clipb LENGTH 400 AUTO TAG o{n}")
    is_open = lambda layer: [w["open"] for w in json_reply(amcp, f"QUEUE {layer} INFO")["waiting"]]
    time.sleep(1.5)
    for layer in ("1-10", "3-10"):
        check(f"{layer}: an item 32 s from its turn is closed", is_open(layer) == [True] * 3 + [False], str(is_open(layer)))
    time.sleep(4.5)
    for layer in ("1-10", "3-10"):
        check(f"{layer}: 28 s from its turn it is open", is_open(layer) == [True] * 4, str(is_open(layer)))
        amcp.cmd(f"CLEAR {layer}")


def replaced_file(amcp, osc):
    """A file that is replaced while it waits closed plays with its new content."""
    path = os.path.join(MEDIA, "gone.mov")
    shutil.copyfile(os.path.join(MEDIA, "clipa.mov"), path)
    amcp.cmd("PLAY 1-10 slate LOOP TAG p0")
    for n in range(1, 6):
        amcp.cmd(f"QUEUE 1-10 {'gone' if n == 5 else 'clipb LENGTH 25'} AUTO TAG p{n}")
    shutil.copyfile(os.path.join(MEDIA, "short3.mov"), path)
    amcp.cmd("PLAY 1-10")
    check("a file that was replaced goes on air", osc.wait_event(1, 10, "ended", "p5", 6))
    events = {(e["kind"], e["tag"]): e["frame"] for e in json_reply(amcp, "EVENTS 1-10")["events"]}
    check("with no gap, and with its new content", events.get(("onair", "p5"), 0) - events[("onair", "p4")] == 25 and
          events[("ended", "p5")] - events[("onair", "p5")] < 10, str(events[("ended", "p5")] - events[("onair", "p5")]))
    amcp.cmd("CLEAR 1-10")
    time.sleep(1.0)
    os.remove(path)


def main():
    osc = OscWatch()
    osc.start()
    amcp = Amcp()

    amcp.cmd("PLAY 1-10 slate LOOP TAG base")
    osc.wait_event(1, 10, "onair", "base", 3)
    time.sleep(0.5)
    before = usage()
    shutil.copyfile(os.path.join(MEDIA, "clipd.mov"), os.path.join(MEDIA, "gone.mov"))
    names = ["clipa", "clipb", "clipc"]
    for n in range(ITEMS):
        clip = "gone" if n == 8 else names[n % 3]
        code, _ = amcp.cmd(f"QUEUE 1-10 {clip} SEEK {n} LENGTH 25 AUTO TAG d{n}")
        if code != 202:
            check(f"QUEUE item {n}", False, str(code))
        if n == 2:
            time.sleep(1.0)
            three = usage()
    expect(amcp, "QUEUE 1-10 no_such_clip AUTO TAG zz", 404, "a missing file is refused at any depth")
    time.sleep(1.5)
    after = usage()
    waiting = json_reply(amcp, "QUEUE 1-10 INFO")["waiting"]
    check("QUEUE INFO: 12 items, the first 3 are open", [w["open"] for w in waiting] == [True] * 3 + [False] * 9,
          str([w["open"] for w in waiting]))
    check("the names are as before", all(w["producer"] == "transition" and w["auto"] for w in waiting))
    print(f"     3 items: +{three[0] - before[0]:.0f} MB, +{three[1] - before[1]} handles, +{three[2] - before[2]} threads")
    print(f"    12 items: +{after[0] - before[0]:.0f} MB, +{after[1] - before[1]} handles, +{after[2] - before[2]} threads")
    check("nine more items hold no decoder threads", after[2] - three[2] <= 9, f"{after[2] - three[2]} more threads")
    check("nor handles", after[1] - three[1] <= 100, f"{after[1] - three[1]} more handles")

    # The queue is edited: whatever moves up is opened.
    expect(amcp, "QUEUE 1-10 REMOVE d1", 202, "QUEUE REMOVE d1")
    time.sleep(0.8)
    waiting = json_reply(amcp, "QUEUE 1-10 INFO")["waiting"]
    check("the item that moved up is opened", [w["open"] for w in waiting] == [True] * 3 + [False] * 8,
          str([w["open"] for w in waiting]))
    os.remove(os.path.join(MEDIA, "gone.mov"))

    amcp.cmd("PLAY 1-10")
    last = f"d{ITEMS - 1}"
    check("the whole queue plays", osc.wait_event(1, 10, "ended", last, 12))
    events = json_reply(amcp, "EVENTS 1-10")["events"]
    onair = {e["tag"]: e["frame"] for e in events if e["kind"] == "onair"}
    order = [f"d{n}" for n in range(ITEMS) if n not in (1, 8)]
    gaps = [onair.get(b, 0) - onair.get(a, 0) for a, b in zip(order, order[1:])]
    check("every item starts on the frame after the last one of the item before", gaps == [25] * len(gaps), str(gaps))
    check("the file that vanished is reported and skipped", "d8" not in onair and
          [e["reason"] for e in events if e["tag"] == "d8"] == ["failed"], str([e for e in events if e["tag"] == "d8"]))
    amcp.cmd("CLEAR 1-10")

    keyed_and_fault(amcp, osc)
    early_call(amcp)
    bad_call(amcp)
    opened_in_time(amcp)
    replaced_file(amcp, osc)
    slow_disk(amcp, osc)

    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
