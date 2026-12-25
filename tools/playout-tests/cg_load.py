"""Commands that reach an HTML template while its page loads: every one must run, once, in order.

  1. A burst of CALLs from before the page has loaded until after it: none lost, none swapped.
  2. A page with an iframe that is ready long before the page itself: the commands wait for the page.
  3. The same page, but a picture of it never arrives: the commands run all the same.
"""
import glob
import http.server
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import HERE, Amcp, check, expect  # noqa: E402

PAGE = "<!DOCTYPE html><meta charset=utf-8><script>function got(t){console.log('GOT '+t)}</script>"


class Pages(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        if self.path.startswith("/never"):
            time.sleep(12)
        if self.path.startswith("/hang"):
            self.wfile.write(PAGE.encode() + b"<iframe src=/inner></iframe><img src=/never>")
            return
        if self.path.startswith("/late"):
            # The iframe comes first, the script of the page 0.8 s later.
            self.wfile.write(b"<!DOCTYPE html><meta charset=utf-8><iframe src=/inner></iframe>" + b" " * 4096)
            self.wfile.flush()
            time.sleep(0.8)
        self.wfile.write(b"inner" if self.path.startswith("/inner") else PAGE.encode())

    def log_message(self, *args):
        pass


def got(prefix):
    newest = max(glob.glob(os.path.join(HERE, "log", "caspar_*.log")), key=os.path.getmtime)
    with open(newest, encoding="utf-8", errors="replace") as f:
        return [line.split("GOT ", 1)[1].split()[0] for line in f if "GOT " + prefix in line]


def wait(prefix, count, timeout):
    deadline = time.time() + timeout
    while len(got(prefix)) < count and time.time() < deadline:
        time.sleep(0.1)
    time.sleep(0.2)
    return got(prefix)


def burst(amcp, url, run, pages=60, calls=60):
    lost, swapped = [], 0
    for p in range(pages):
        name = f"{run}-{p}-"
        amcp.cmd(f'PLAY 1-10 [HTML] "{url}/now"')
        for n in range(calls):
            code, lines = amcp.cmd(f'CALL 1-10 "got(\'{name}{n}\')"')
            assert code in (201, 202), lines
            time.sleep(0.004)
        want = [f"{name}{n}" for n in range(calls)]
        have = wait(name, calls, 10)  # a busy PC can take seconds to open a page
        lost += [w.split("-", 1)[1] for w in want if w not in have]
        swapped += have != [w for w in want if w in have]  # twice counts too
    check(f"{pages} pages, {calls} commands each while they load: none lost", not lost, f"lost {len(lost)}: {lost[:5]}")
    check("and none twice or out of order", swapped == 0, f"in {swapped} pages")


def iframe(amcp, url, run, pages=3):
    # The first page after a start opens slowly and hides the fault: take three.
    for p in range(pages):
        expect(amcp, f'PLAY 1-10 [HTML] "{url}/late"', 202, f"PLAY page {p + 1} with a quick iframe")
        name = f"{run}-frame{p}-"
        for n in range(12):  # 1.2 s: before and after the script of the page arrives
            amcp.cmd(f'CALL 1-10 "got(\'{name}{n}\')"')
            time.sleep(0.1)
        have = wait(name, 12, 5)
        check("every command waits for the page, not for the iframe", have == [f"{name}{n}" for n in range(12)],
              f"arrived: {[h.rsplit('-', 1)[1] for h in have]}")


def hang(amcp, url, run):
    amcp.cmd(f'PLAY 1-10 [HTML] "{url}/hang"')
    for n in range(5):
        amcp.cmd(f'CALL 1-10 "got(\'{run}-hang-{n}\')"')
    have = wait(f"{run}-hang-", 5, 9)
    check("a page that never finishes gets its commands", have == [f"{run}-hang-{n}" for n in range(5)], f"{have}")


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    amcp = Amcp()
    run = f"r{int(time.time())}"
    try:
        iframe(amcp, url, run)
        hang(amcp, url, run)
        burst(amcp, url, run)
    finally:
        amcp.cmd("CLEAR 1-10")
        server.shutdown()
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
