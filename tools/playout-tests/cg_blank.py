"""Does the picture of an HTML page ever go missing between the page and the channel?

Eight pages move all the time on channel 3 (1080i50). The channel is recorded and every page is looked for
in every frame: once a page has appeared it must never be gone again.

    python -I cg_blank.py [seconds] [--screen | --screen-gpu] [--out file.json]

Run it under a GPU load as well: that is when the fault was seen. --screen adds a screen consumer,
--screen-gpu one that draws the channel's own texture and uploads nothing.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import FFMPEG, HERE, Amcp, check  # noqa: E402

W, H = 320, 180
PAGE = """<!DOCTYPE html><meta charset=utf-8><style>html,body{margin:0;overflow:hidden}
#b{position:absolute;left:0;top:200px;width:1700px;height:680px;background:#20c040}</style><div id=b></div><script>
window.play=window.stop=window.update=function(){};
let n=0;(function f(){document.getElementById('b').style.left=n++%200+'px';requestAnimationFrame(f)})();</script>"""


def record(amcp, seconds, screen):
    folder = os.path.join(HERE, "template", "test")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "moving.html"), "w", encoding="utf-8") as f:
        f.write(PAGE)
    path = os.path.join(HERE, "rec_blank.mkv").replace("\\", "/")
    if os.path.exists(path):
        os.remove(path)
    if screen:
        assert amcp.cmd(screen)[0] == 202
    amcp.cmd("PLAY 3-10 #505050")
    code, lines = amcp.cmd(f'ADD 3-300 FILE "{path}" -codec:v mpeg2video -q:v 3 -filter:v scale={W}:{H} -codec:a pcm_s16le')
    assert code == 202, lines
    try:
        for k in range(8):
            amcp.cmd(f"MIXER 3-{32 + k} FILL {k % 4 * .25} {k // 4 * .5} 0.25 0.5")
            assert amcp.cmd(f'PLAY 3-{32 + k} [HTML] "test/moving"')[0] == 202
        time.sleep(seconds)
    finally:
        amcp.cmd("REMOVE 3-300")
        time.sleep(1.5)
        amcp.cmd("CLEAR 3")
        amcp.cmd("MIXER 3 CLEAR")
        if screen:
            amcp.cmd("REMOVE 3-200")
    return path


def main():
    seconds = next((float(a) for a in sys.argv[1:] if a.replace(".", "").isdigit()), 20)
    screen = "ADD 3-200 SCREEN" if "--screen" in sys.argv else "ADD 3-200 SCREEN GPU" if "--screen-gpu" in sys.argv else ""
    path = record(Amcp(), seconds, screen)
    raw = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", path, "-an", "-vf", "format=yuv444p",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    size = W * H * 3
    frames = len(raw) // size
    # The box always covers the middle of its page. Green has Cb far below 128, the background has 128.
    spots = [W * H + int((k // 4 * .5 + .25) * H) * W + int((k % 4 * .25 + .125) * W) for k in range(8)]
    first, gone = [None] * 8, []
    for n in range(frames):
        for k, spot in enumerate(spots):
            there = raw[n * size + spot] < 112
            if there and first[k] is None:
                first[k] = n
            if not there and first[k] is not None:
                gone.append((n, 32 + k))
    seen = sum(frames - f for f in first if f is not None)
    check("every page appeared", None not in first, f"first frames {first} of {frames}")
    check("and was never gone again", not gone, f"{len(gone)} of {seen} pictures, frame and layer: {gone[:12]}")
    if "--out" in sys.argv:
        with open(sys.argv[sys.argv.index("--out") + 1], "w", encoding="utf-8") as f:
            json.dump({"frames": frames, "first": first, "gone": gone}, f)
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
