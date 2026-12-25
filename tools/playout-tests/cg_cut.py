"""How many frames after the cut an `ONAIR ... CG` command shows, with the template already loaded.

A measurement, not a check: prints the distribution per channel and command, from the recording.
    python -I cg_cut.py [cuts per run, default 24]
"""
import collections
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import HERE, Amcp, json_reply, timeline  # noqa: E402

CUTS = int(sys.argv[1]) if len(sys.argv) > 1 else 24
TEMPLATE = """<!doctype html><html><body style="margin:0;background:transparent"><script>
var box = document.createElement("div");
box.style.cssText = "position:absolute;left:0;top:0;width:12.5vw;height:22.3vh;background:#fff;display:none";
document.body.appendChild(box);
function show(on) { box.style.display = on ? "block" : "none"; }
function play() {}
function stop() { show(false); }
function update(data) { show(JSON.parse(data).on); }
</script></body></html>"""


def quote(text):
    return text.replace("\\", "\\\\").replace('"', '\\"')


def command(kind, layer, on):
    if kind == "UPDATE":
        return f'CG {layer} UPDATE 1 "{quote(json.dumps({"on": on}))}"'
    if kind == "INVOKE":
        return f'CG {layer} INVOKE 1 "show({str(on).lower()})"'
    return f"PLAY {layer} badge_tl" if on else f"CLEAR {layer}"  # MEDIA: the frame-exact reference


def run(amcp, channel, kind):
    name = f"rec_cg_{channel}_{kind}.mkv"
    path = os.path.join(HERE, name).replace("\\", "/")
    graphics = f"{channel}-32"
    if kind != "MEDIA":
        amcp.cmd(f'CG {graphics} ADD 1 "cutprobe" 1')
        time.sleep(1.0)
    amcp.cmd(f'ADD {channel}-700 FILE "{path}" -filter:v scale=320:180:flags=area -codec:v ffv1 -codec:a pcm_s16le')
    time.sleep(0.6)
    amcp.cmd(f"PLAY {channel}-10 clipd LENGTH 60 TAG start")
    for n in range(CUTS):  # 24 fields a clip: the graphics settle before the next cut
        tag = f"k{n}"
        amcp.cmd(f"QUEUE {channel}-10 {'clipa' if n % 2 == 0 else 'clipb'} LENGTH 24 AUTO TAG {tag}")
        amcp.cmd(f"ONAIR {channel}-10 {tag} " + command(kind, graphics, n % 2 == 0))
        while len(json_reply(amcp, f"QUEUE {channel}-10 INFO")["waiting"]) > 3:
            time.sleep(0.05)
    while json_reply(amcp, f"QUEUE {channel}-10 INFO")["foreground"]["tag"] != f"k{CUTS - 1}":
        time.sleep(0.05)
    time.sleep(0.6)
    amcp.cmd(f"REMOVE {channel}-700")
    amcp.cmd(f"CLEAR {channel}")
    time.sleep(0.5)

    rows = timeline(path, 50)
    late = collections.Counter()
    for k in range(1, len(rows)):
        if rows[k]["clip"] in ("a", "b") and rows[k]["clip"] != rows[k - 1]["clip"]:
            want = rows[k]["clip"] == "a"
            if rows[k - 1]["tl"] == want:
                late["early"] += 1
                continue
            d = next((d for d in range(24) if k + d < len(rows) and rows[k + d]["tl"] == want), None)
            late[d] += 1
    return dict(sorted(late.items(), key=lambda x: str(x[0]).zfill(3)))


def main():
    with open(os.path.join(HERE, "template", "cutprobe.html"), "w", encoding="utf-8") as f:
        f.write(TEMPLATE)
    amcp = Amcp()
    print("pictures after the cut (1 picture = 1/50 s; on 1080i50 two pictures are one frame): cuts")
    for channel, label in ((1, "50p"), (3, "1080i50")):
        for kind in ("MEDIA", "UPDATE", "INVOKE"):
            print(f"{label:8} {kind:7} {run(amcp, channel, kind)}", flush=True)


if __name__ == "__main__":
    main()
