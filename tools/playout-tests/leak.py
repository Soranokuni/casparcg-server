"""What stays behind in the server: handles, threads and memory after many clips that are cleared while they open,
after many errors in the log, and after many HTML pages, each in place of the one before. `leak.py [cycles]`: 200, or more for a longer look.
"""
import http.server
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import failed as failed_files  # noqa: E402
import harness  # noqa: E402
from depth import usage  # noqa: E402
from harness import HERE, Amcp, check  # noqa: E402

LAYER = "1-10"
PAGES = "1-30"


def broken(amcp):
    amcp.cmd(f"LOADBG {LAYER} dead_open")  # does not open: one error in the log
    time.sleep(0.6)


def cycle(amcp, n):
    amcp.cmd(f"QUEUE {LAYER} clipa AUTO TAG l{n}")
    time.sleep((0, 0.01, 0.03, 0.06, 0.12)[n % 5])
    amcp.cmd(f"QUEUE {LAYER} CLEAR")


def page(amcp, n):
    amcp.cmd(f'CG {PAGES} ADD 1 test/ping 1 "{{p{n}}}"')
    if n % 4 == 3:
        amcp.cmd(f"CLEAR {PAGES}")
    time.sleep((0, 0.02, 0.1, 0.3, 0.5)[n % 5])


class Pings(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        self.seen.append(self.path[1:])
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


def ping_server():
    """Writes the template test/ping: as long as it runs, it asks for its name ten times a second."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pings)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    folder = os.path.join(HERE, "template", "test")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "ping.html"), "w", encoding="utf-8") as file:
        file.write("<!DOCTYPE html><meta charset=utf-8><script>function play(){}function update(name){setInterval(()=>"
                   "{new Image().src='http://127.0.0.1:%d/'+name.slice(1,-1)+'?'+Math.random()},100)}</script>" % server.server_port)
    return server


def running(seconds=2):
    """The names of the pages that run now."""
    Pings.seen.clear()
    time.sleep(seconds)
    return {name.split("?")[0] for name in Pings.seen}


def pages(amcp, count):
    server = ping_server()
    for n in range(20):
        amcp.cmd(f'CG {PAGES} ADD 1 test/ping 1 "{{early}}"')
        amcp.cmd(f"CLEAR {PAGES}")
    code, lines = amcp.cmd("HTML INFO")
    check("20 pages cleared at once: CEF answers", '"ready"' in "".join(lines), str(lines))
    measure(f"{count} pages in one layer", count, 60, 150, lambda n: page(amcp, n))
    amcp.cmd(f'CG {PAGES} ADD 1 test/ping 1 "{{last}}"')
    time.sleep(4)
    alive = running()
    check("only the last page still runs", alive == {"last"}, str(sorted(alive)))
    amcp.cmd(f"CLEAR {PAGES}")
    time.sleep(3)
    alive = running()
    check("and none after CLEAR", not alive, str(sorted(alive)))
    server.shutdown()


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
    pages(amcp, count)
    amcp.cmd(f"CLEAR {LAYER}")
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
