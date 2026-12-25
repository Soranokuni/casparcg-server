"""What stays behind in the server: handles, threads and memory after many clips that are cleared while they open,
and after many errors in the log. `leak.py [cycles]`: 200, or more for a longer look.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import failed as failed_files  # noqa: E402
import harness  # noqa: E402
from depth import usage  # noqa: E402
from harness import HERE, Amcp, check  # noqa: E402

LAYER = "1-10"


def broken(amcp):
    amcp.cmd(f"LOADBG {LAYER} dead_open")  # does not open: one error in the log
    time.sleep(0.6)


def cycle(amcp, n):
    amcp.cmd(f"QUEUE {LAYER} clipa AUTO TAG l{n}")
    time.sleep((0, 0.01, 0.03, 0.06, 0.12)[n % 5])
    amcp.cmd(f"QUEUE {LAYER} CLEAR")


def measure(name, count, warm, limit, act):
    for n in range(warm):  # what the first ones load stays, and the memory pools fill
        act(n)
    time.sleep(4)
    first = last = usage()
    for n in range(count):
        act(n)
        if n % 100 == 99:
            time.sleep(3)
            last = usage()
            print(f"     {n + 1}: {last[0]:.0f} MB, {last[1]} handles, {last[2]} threads", flush=True)
    time.sleep(4)
    last = usage()
    text = f"{first[0]:.0f} -> {last[0]:.0f} MB, {first[1]} -> {last[1]} handles, {first[2]} -> {last[2]} threads"
    check(f"{name}: no handles stay behind", last[1] - first[1] <= 50, text)
    check(f"{name}: no threads stay behind", last[2] - first[2] <= 10)
    check(f"{name}: no memory stays behind", last[0] - first[0] <= limit)


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    if not os.path.exists(os.path.join(HERE, "media", "dead_open.mov")):
        failed_files.make_media()
    amcp = Amcp()
    amcp.cmd(f"PLAY {LAYER} slate LOOP TAG base")
    measure(f"{count} clips cleared while they open", count, 300, 120, lambda n: cycle(amcp, n))
    measure(f"{count // 10} files that do not open", count // 10, 10, 60, lambda n: broken(amcp))
    amcp.cmd(f"CLEAR {LAYER}")
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
