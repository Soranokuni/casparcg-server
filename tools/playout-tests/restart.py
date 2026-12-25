"""A server starts while the one before it still ends: it must have graphics.

All run from the same folder, so with the same CEF cache. CEF does not start with a cache that is in use, and the
new server then had no HTML graphics until its next start. It also checks what HTML INFO says.

Usage: python -I restart.py <folder with casparcg.exe>
Run run_all.ps1 once first: it writes casparcg.config next to this script.
"""
import os
import re
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import HERE, check  # noqa: E402

CREATE_NO_WINDOW = 0x08000000


def start(folder, number):
    """A server with ports and a log folder of its own. (process, AMCP port, log folder)"""
    with open(os.path.join(HERE, "casparcg.config"), encoding="utf-8-sig") as file:
        config = file.read()
    log = os.path.join(HERE, "captures", f"restart{number}").replace("\\", "/") + "/"
    os.makedirs(log, exist_ok=True)
    for name in os.listdir(log):
        open(os.path.join(log, name), "w").close()
    port = 5260 + number
    config = re.sub(r"(<log-path[^>]*>)[^<]*", lambda m: m.group(1) + log, config)
    config = config.replace("<port>5260<", f"<port>{port}<")
    config = config.replace("6261", str(6265 + number)).replace("6260<", f"{6275 + number}<")
    path = os.path.join(HERE, "captures", f"restart{number}.config")
    with open(path, "w", encoding="utf8") as file:
        file.write(config)
    exe = os.path.join(folder, "casparcg.exe")
    process = subprocess.Popen([exe, path], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
    return process, port, log


def ask(port, command, limit=30, line=0):
    """One line of the reply, the first one by default. Waits for a server that is still starting."""
    end = time.time() + limit
    while True:
        try:
            sock = socket.create_connection(("127.0.0.1", port), 2)
            break
        except OSError:
            if time.time() > end:
                return "no server"
            time.sleep(0.1)
    with sock:
        sock.settimeout(12)
        sock.sendall((command + "\r\n").encode())
        return sock.recv(4096).decode().split("\r\n")[line]


def log_text(folder):
    text = ""
    for name in os.listdir(folder):
        with open(os.path.join(folder, name), encoding="utf8", errors="replace") as file:
            text += file.read()
    return text


def kill(process):
    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
    process.wait()


def leave(process):
    """EXIT as PlayOut sends it. (exit code, seconds)"""
    begin = time.time()
    process.stdin.write("EXIT\n".encode("utf-16-le"))
    process.stdin.close()
    try:
        code = process.wait(15)
    except subprocess.TimeoutExpired:
        code = "still runs"
    return code, round(time.time() - begin, 1)


def main(folder):
    page = 'CG 1-30 ADD 1 playout/advisory 1 "{}"'
    servers = []

    def run(number):
        server = start(folder, number)
        servers.append(server[0])
        return server

    try:
        first = run(1)
        reply = ask(first[1], page)
        check("the first server has graphics", reply.startswith("202"), reply)
        check("and does not wait for its cache", "Another server uses" not in log_text(first[2]))

        second = run(2)
        time.sleep(1)
        kill(first[0])
        reply = ask(second[1], page)
        check("one that starts 1 s before the first ends waits, and has graphics", reply.startswith("202"), reply)
        log = log_text(second[2])
        check("in the same cache", "s for the CEF cache" in log and "cef-cache-2" not in log)

        third = run(3)
        begin = time.time()
        reply = ask(third[1], page)
        seconds = time.time() - begin
        check("one beside a server that goes on has graphics too", reply.startswith("202"), reply)
        check("in a cache of its own, after 2 s", "cef-cache-2" in log_text(third[2]) and 2 < seconds < 6,
              f"{seconds:.1f} s")
        check("HTML INFO: ready", ask(third[1], "HTML INFO", line=1) == '{"state":"ready"}')

        replies = [ask(run(number)[1], page) for number in (4, 5)]
        check("and two more", all(r.startswith("202") for r in replies), str(replies))
        last = run(6)
        reply = ask(last[1], page)
        check("the one after them has none", reply.startswith("404"), reply)
        check("HTML INFO: failed", ask(last[1], "HTML INFO", line=1) == '{"state":"failed"}')
        reply = ask(last[1], "PLAY 1-10 clipa")
        check("and clips play", reply.startswith("202"), reply)
        ended = [leave(process) for process in servers[1:]]
        check("EXIT with an open page, and without CEF: a clean end", all(e[0] == 0 and e[1] < 4 for e in ended),
              str(ended))

        ended = []
        for n in range(5):
            server = run(1)
            ask(server[1], page)
            time.sleep(n * 0.3)
            ask(server[1], "CLEAR 1-30")
            ended.append(leave(server[0]))
        check("EXIT right after CLEAR of a page: a clean end", all(e[0] == 0 and e[1] < 4 for e in ended), str(ended))
    finally:
        for process in servers:
            if process.poll() is None:
                kill(process)
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]))
