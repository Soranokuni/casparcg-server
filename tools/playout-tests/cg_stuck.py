"""The thread of CEF stands still: only the HTML graphics may suffer.

The test suspends that thread in the running server.
  1. For 3 seconds: a CG ADD waits, and the page comes.
  2. For longer: CG ADD answers 501 after 5 seconds and from then on at once, the commands behind it run, an
     on-air CG ADD is reported, CLEAR of a page does not stop the picture, and other channels notice nothing.
  3. It goes on: pages open again, and the ones given up do not.
  4. The on-air CG ADD of a cut is the first to find CEF standing: the recording must have every picture.
  5. CEF goes on just as a page is given up: the page opens and the command says so, or neither.
  6. Commands to an open page do not wait, and run in order when CEF goes on.
"""
import ctypes
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from cg_load import wait  # noqa: E402
from leak import ping_server, running  # noqa: E402
from harness import HERE, Amcp, check, json_reply, timeline  # noqa: E402

PAGE = 'ADD 1 playout/advisory 1 "{}"'


def cef_thread():
    """The thread of the server that owns the message window of OLE is the one CEF runs on."""
    pid = int(subprocess.run(["powershell", "-NoProfile", "-c",
                              "(Get-NetTCPConnection -LocalPort 5260 -State Listen).OwningProcess"],
                             capture_output=True, text=True, check=True).stdout.split()[0])
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowExW.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    kernel.OpenThread.restype = wintypes.HANDLE
    kernel.SuspendThread.argtypes = kernel.ResumeThread.argtypes = [wintypes.HANDLE]
    window, owner = None, wintypes.DWORD()
    while True:
        window = user.FindWindowExW(wintypes.HWND(-3), window, "CicMarshalWndClass", None)
        assert window, "no CEF window in the server"
        thread = user.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == pid:
            handle = kernel.OpenThread(2, False, thread)
            return lambda: kernel.SuspendThread(handle), lambda: kernel.ResumeThread(handle)


def ask(question, limit):
    """What question(connection) returns, on a connection of its own. None: no answer in time."""
    reply = []

    def run():
        try:
            reply.append(question(Amcp()))
        except TimeoutError:
            pass

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(limit)
    return reply[0] if reply else None


def timed(command, limit=9):
    """(code, seconds). Code 0: no answer in time."""
    start = time.time()
    reply = ask(lambda amcp: amcp.cmd(command), limit)
    return (reply[0] if reply else 0), round(time.time() - start, 2)


def clock():
    """(tick of channel 1, time). None when the channel does not answer."""
    reply = ask(lambda amcp: json_reply(amcp, "EVENTS 1-10")["frame"], 2)
    return (reply, time.time()) if reply else None


def state():
    reply = ask(lambda amcp: amcp.cmd("HTML INFO"), 3)
    return "".join(reply[1]) if reply else "no answer"


def later(command, results, name):
    worker = threading.Thread(target=lambda: results.__setitem__(name, timed(command)), daemon=True)
    worker.start()
    return worker


def main():
    amcp = Amcp()
    amcp.cmd("PLAY 1-10 clipa LOOP TAG base")
    check("a page opens", amcp.cmd(f"CG 1-30 {PAGE}")[0] == 202)
    time.sleep(2)
    check("HTML INFO: ready", '"ready"' in state(), state())
    stop, go = cef_thread()

    stop()
    try:
        results = {}
        worker = later(f"CG 1-31 {PAGE}", results, "slow")
        time.sleep(3)
    finally:
        go()
    worker.join(9)
    check("CEF stands still for 3 seconds: the page is not given up", results["slow"][0] == 202, str(results["slow"]))
    time.sleep(1)

    stop()
    try:
        last = json_reply(amcp, "EVENTS 1-10")["last"]
        worker = later(f"CG 1-32 {PAGE}", results, "page")
        time.sleep(0.3)
        take = later("PLAY 1-10 clipb LOOP TAG take", results, "take")
        other = timed("PLAY 2-10 clipb LOOP TAG other")
        check("another channel answers at once", other[0] == 202 and other[1] < 1, str(other))
        worker.join(9)
        take.join(9)
        check("a page that cannot open: 501 after 5 seconds", results["page"][0] == 501 and 4 < results["page"][1] < 7,
              str(results["page"]))
        check("the take behind it goes on air", results["take"][0] == 202, str(results["take"]))
        again = timed(f"CG 1-32 {PAGE}")
        check("the next page is refused at once", again[0] == 501 and again[1] < 1, str(again))
        check("HTML INFO: notanswering", '"notanswering"' in state(), state())
        clear = timed("CLEAR 1-30")
        check("CLEAR of a page answers at once", clear[0] == 202 and clear[1] < 1, str(clear))
        before = clock()
        time.sleep(1)
        after = clock()
        speed = (after[0] - before[0]) / (after[1] - before[1]) if before and after else 0
        check("and the channel goes on at 50 pictures a second", 45 < speed < 55, f"{speed:.0f}")
        if not speed:
            return
        amcp.cmd('ONAIR 1-10 take CG 1-33 ' + PAGE)
        time.sleep(1)
        take = timed("PLAY 1-10 clipa LOOP TAG last")
        check("and so does the next take", take[0] == 202 and take[1] < 1, str(take))
        events = [(e["kind"], e["tag"], e["reason"]) for e in json_reply(Amcp(), f"EVENTS 1-10 {last}")["events"]]
        check("an on-air CG ADD is reported", ("actionfailed", "take", "CG ADD 501") in events, str(events))
    finally:
        go()
    time.sleep(1)
    check("CEF goes on: HTML INFO says ready", '"ready"' in state(), state())
    page = timed(f"CG 1-34 {PAGE}")
    check("and a page opens again", page[0] == 202 and page[1] < 2, str(page))
    time.sleep(2)
    for channel in ("1", "2"):
        Amcp().cmd(f"CLEAR {channel}")


def first_is_onair(stop, go):
    amcp = Amcp()
    rec = os.path.join(HERE, "rec_stuck.mkv").replace("\\", "/")
    if os.path.exists(rec):
        os.remove(rec)
    amcp.cmd("PLAY 1-10 slate LOOP TAG s0")
    time.sleep(0.5)
    amcp.cmd(f'ADD 1-700 FILE "{rec}" -codec:v ffv1 -codec:a pcm_s16le')
    time.sleep(0.5)
    last = json_reply(amcp, "EVENTS 1-10")["last"]
    amcp.cmd("LOADBG 1-10 clipa TAG s1")
    for clip, tag in (("clipb", "s2"), ("clipa", "s3"), ("clipb", "s4"), ("clipa", "s5")):
        amcp.cmd(f"QUEUE 1-10 {clip} AUTO TAG {tag}")
    amcp.cmd("ONAIR 1-10 s2 CG 1-33 " + PAGE)
    amcp.cmd("PLAY 1-10")
    time.sleep(1)
    stop()
    try:
        time.sleep(8)  # the cut comes after one second of these, the 501 five later
    finally:
        go()
    time.sleep(2.5)
    amcp.cmd("REMOVE 1-700")
    time.sleep(0.6)
    events = [(e["kind"], e["tag"], e["reason"]) for e in json_reply(amcp, f"EVENTS 1-10 {last}")["events"]]
    check("the CG ADD of a cut finds CEF standing: reported", ("actionfailed", "s2", "CG ADD 501") in events, str(events))
    rows = [(r["clip"], r["n"]) for r in timeline(rec, 50) if r["clip"] in ("a", "b")]
    want = [(clip, n) for clip in "ababa" for n in range(100)]
    wrong = [k for k, (have, right) in enumerate(zip(rows, want)) if have != right]
    check("every picture of the five clips is there, once", rows[:500] == want,
          f"{len(rows)} pictures, first wrong {wrong[:5]}")


def at_the_limit(stop, go):
    server = ping_server()
    amcp = Amcp()
    done = []
    for n, seconds in enumerate((4.9, 4.97, 4.99, 5.0, 5.01, 5.03, 5.1, 6)):
        results = {}
        stop()
        begin = time.perf_counter()
        try:
            worker = later(f'CG 1-36 ADD 1 test/ping 1 "{{n{n}}}"', results, "page")
            while time.perf_counter() - begin < seconds:
                time.sleep(0.001)
        finally:
            go()
        worker.join(9)
        time.sleep(1.5)
        done.append((seconds, results["page"][0], sorted(running(1))))
        amcp.cmd("CLEAR 1-36")
        time.sleep(0.5)
    check("CEF goes on around the limit: 202 and the page runs, or 501 and it does not",
          all((code, pages) in ((202, [f"n{n}"]), (501, [])) for n, (_, code, pages) in enumerate(done)), str(done))
    check("both happened", {code for _, code, _ in done} == {202, 501})
    server.shutdown()


def open_page(stop, go):
    folder = os.path.join(HERE, "template", "test")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "got.html"), "w", encoding="utf-8") as file:
        file.write("<!DOCTYPE html><meta charset=utf-8><script>function got(t){console.log('GOT '+t)}"
                   "function update(d){got(d.slice(1,-1))}function next(){got(run+'next')}function stop(){got(run+'stop')}"
                   "var run='';function begin(r){run=r;got(r+'begin')}</script>")
    run = f"s{int(time.time())}-"
    amcp = Amcp()
    amcp.cmd('CG 1-35 ADD 1 test/got 0 "{}"')
    amcp.cmd(f'CG 1-35 INVOKE 1 "begin(\'{run}\')"')
    check("a page gets commands", wait(run, 1, 10) == [run + "begin"])
    stop()
    try:
        replies = [timed(c) for c in (f'CG 1-35 UPDATE 1 "{{{run}update}}"', f'CG 1-35 INVOKE 1 "got(\'{run}invoke\')"',
                                      "CG 1-35 NEXT 1", f'CALL 1-35 "got(\'{run}call\')"', "CG 1-35 STOP 1")]
        check("CEF stands still: UPDATE, INVOKE, NEXT, CALL and STOP answer at once",
              all(code in (201, 202) and seconds < 1 for code, seconds in replies), str(replies))
    finally:
        go()
    have = [name[len(run):] for name in wait(run, 6, 10)]
    check("and run in order when it goes on", have == ["begin", "update", "invoke", "next", "call", "stop"], str(have))
    amcp.cmd("CLEAR 1")


def summary():
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
    first_is_onair(*cef_thread())
    at_the_limit(*cef_thread())
    open_page(*cef_thread())
    summary()
