"""The error failover: a producer that throws on purpose ([FAULT] THROW <n> <clip>).

Needs <playout><fault-injection>true</fault-injection></playout>, which only the config of this kit
sets. Every run is recorded: the replacement shows on the very frame the failed producer owed, with
no black in between. Its events are stamped one frame later (the failure happens during the draw).
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import HERE, Amcp, OscWatch, check, expect, first_index, json_reply, timeline  # noqa: E402


def run(amcp, channel, name, setup, commands, last, recording=True):
    """Runs the commands, waits for `onair <last>`, returns (events, pictures from a's first one on)."""
    layer = f"{channel}-10"
    path = os.path.join(HERE, f"rec_fault_{channel}_{name}.mkv").replace("\\", "/")
    for c in setup:
        amcp.cmd(c.replace("@", layer))
    if recording:
        amcp.cmd(f'ADD {channel}-700 FILE "{path}" -filter:v scale=320:180:flags=area -codec:v ffv1 -codec:a pcm_s16le')
        time.sleep(0.6)
    since = json_reply(amcp, f"EVENTS {layer}")["last"]
    for c in commands:
        expect(amcp, c.replace("@", layer), 202, f"{channel} {name}: {c[:60]}")
    get = lambda: [(e["kind"], e["tag"], e["reason"], e["frame"]) for e in
                   json_reply(amcp, f"EVENTS {layer} {since}")["events"]]
    deadline = time.time() + 5
    while time.time() < deadline and not any(e[:2] == last for e in get()):
        time.sleep(0.02)
    time.sleep(0.3)
    events = get()
    info = json_reply(amcp, f"QUEUE {layer} INFO")
    amcp.cmd(f"CLEAR {channel}")
    amcp.cmd(f"FALLBACK {layer} CLEAR")
    amcp.cmd(f"REMOVE {channel}-700")
    time.sleep(0.4)
    rows = timeline(path, 50) if recording else []
    k = first_index(rows, "a", 0) or 0
    return events, [(r["clip"], r["n"]) for r in rows[k:]], info, rows[k:]


def pictures(clip, first, last):
    return [(clip, n) for n in range(first, last)]


def main():
    osc = OscWatch()
    osc.start()
    amcp = Amcp()

    # Channel 1: 50p, one picture per tick. Channel 3: 1080i50, two; 21 fails on a second field.
    for channel, at, ticks in ((1, 25, 25), (3, 20, 10), (3, 21, 10)):
        where = f"{channel}, throws at {at}"
        events, seen, _, rows = run(amcp, channel, f"next{at}", [], [
            f'PLAY @ "[FAULT]" THROW {at} clipa TAG a', "QUEUE @ clipb LENGTH 60 AUTO TAG b",
            f"ONAIR @ b PLAY {channel}-31 badge_tl"], ("onair", "b"))
        check(f"{where}: the next AUTO item takes over, events", [e[:3] for e in events] ==
              [("onair", "a", "take"), ("offair", "a", "error"), ("onair", "b", "error")], str(events))
        if len(events) == 3:
            check(f"{where}: stamped on the tick after the failure", events[2][3] - events[0][3] == ticks + 1,
                  f"{events[2][3] - events[0][3]} ticks")
        # A second field that fails: the last good picture fills it, then b starts on a first field.
        gap = seen[at:at + 1] == [("a", at - 1)] if at % 2 and channel == 3 else False
        start = at + (1 if gap else 0)
        check(f"{where}: picture: every frame of a, then b from its first, no black",
              seen[:at] == pictures("a", 0, at) and seen[start:start + 10] == pictures("b", 0, 10),
              str(seen[at - 3:at + 6]))
        check(f"{where}: the on-air action of b runs", any(r["tl"] for r in rows[start:start + 6]))

    events, seen, _, _ = run(amcp, 1, "slate", ["FALLBACK @ slate LOOP TAG slate"], [
        'PLAY @ "[FAULT]" THROW 10 clipa TAG a'], ("onair", "slate"))
    check("no item waits: the fallback takes over", [e[:3] for e in events] ==
          [("onair", "a", "take"), ("offair", "a", "error"), ("onair", "slate", "error")] and
          seen[:10] == pictures("a", 0, 10) and all(s[0] == "slate" for s in seen[10:20]), str(seen[8:13]))

    fillers = os.path.join(HERE, "media").replace("\\", "/") + "/faultfill"
    os.makedirs(fillers, exist_ok=True)
    for clip in ("clipb.mov", "clipd.mov"):
        with open(os.path.join(HERE, "media", clip), "rb") as src, open(os.path.join(fillers, clip), "wb") as dst:
            dst.write(src.read())
    events, seen, _, _ = run(amcp, 1, "list", [f'FALLBACK @ LIST "{fillers}" TAG fill'], [
        'PLAY @ "[FAULT]" THROW 30 clipa TAG a'], ("onair", "fill:1"))
    check("fillers: the first one takes over", [e[:3] for e in events] ==
          [("onair", "a", "take"), ("offair", "a", "error"), ("onair", "fill:1", "error")] and
          seen[:35] == pictures("a", 0, 30) + pictures("b", 0, 5), str(seen[28:34]))

    events, seen, info, _ = run(amcp, 1, "alone", [], ['PLAY @ "[FAULT]" THROW 10 clipa TAG a'], ("offair", "a"))
    check("nothing to take over: the layer empties, as in stock", [e[:3] for e in events] ==
          [("onair", "a", "take"), ("offair", "a", "error")] and info["foreground"]["producer"] == "empty" and
          seen[10:12] == [("black", None)] * 2, str(events) + str(seen[8:12]))

    events, seen, _, rows = run(amcp, 1, "first", ["FALLBACK @ slate LOOP TAG slate"], [
        'PLAY @ "[FAULT]" THROW 0 clipa TAG a'], ("onair", "slate"))
    check("a throw instead of the first frame: the fallback, and the clip never shows",
          events and events[-1][:3] == ("onair", "slate", "error") and not any(s[0] == "a" for s in seen), str(events))

    # Two failures in a row, then a good one.
    events, seen, _, _ = run(amcp, 1, "twice", [], [
        'PLAY @ "[FAULT]" THROW 20 clipa TAG a', 'QUEUE @ "[FAULT]" THROW 5 clipb AUTO TAG b',
        "QUEUE @ clipc LENGTH 60 AUTO TAG c"], ("onair", "c"))
    check("two failures in a row", seen[:35] == pictures("a", 0, 20) + pictures("b", 0, 5) + pictures("c", 0, 10),
          str(seen[18:28]))

    amcp.cmd("PLAY 1-10 clipa TAG alive")
    check("the server still plays afterwards", osc.wait_event(1, 10, "onair", "alive", 3))
    amcp.cmd("CLEAR 1")

    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
