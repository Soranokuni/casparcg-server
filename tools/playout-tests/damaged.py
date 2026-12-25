"""Files with damaged data in the middle: only the damaged pictures are lost, and the clip keeps its time.

Every clip has 200 pictures and a click every 10 of them. Some packets are filled with zeros. After them the picture
must be the right one for its tick again, the clicks must be in their places, and the next item must start on time.
"""
import array
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import make_media as media  # noqa: E402
from harness import FFMPEG, HERE, Amcp, OscWatch, check, expect, first_index, json_reply, timeline  # noqa: E402

FRAMES = 200
CODECS = {  # video and audio options
    "prores.mov": "-c:v prores_ks -profile:v 3 -c:a pcm_s16le",
    "h264.mp4": "-c:v libx264 -crf 8 -g 25 -bf 2 -c:a aac -b:a 192k",
    "hevc.mp4": "-c:v libx265 -crf 8 -x265-params log-level=none:keyint=25:min-keyint=25 -c:a aac -b:a 192k",
    "mpeg2.mov": "-c:v mpeg2video -q:v 1 -g 12 -bf 2 -c:a pcm_s16le",
    "xdcam.mxf": "-c:v mpeg2video -pix_fmt yuv422p -q:v 1 -g 12 -bf 2 -c:a pcm_s16le",
}
CASES = [  # file, stream, damaged packets, the picture is right again from here on
    ("prores.mov", "v", (), 0),
    ("prores.mov", "v", (60,), 61),
    ("prores.mov", "v", range(60, 68), 68),
    ("prores.mov", "v", (0,), 1),
    ("prores.mov", "v", (30, 90, 150), 151),
    ("prores.mov", "v", range(60, 110), 110),  # 50 in a row: the most that is skipped
    ("prores.mov", "v", range(60, 111), 200),  # 51: the last good picture stays to the end, with the sound
    ("h264.mp4", "v", (), 0),
    ("h264.mp4", "v", (60,), 75),
    ("h264.mp4", "v", range(60, 68), 75),
    ("hevc.mp4", "v", (), 0),
    ("hevc.mp4", "v", (60,), 75),
    ("mpeg2.mov", "v", (60,), 72),
    ("xdcam.mxf", "v", (), 0),
    ("xdcam.mxf", "v", (60,), 72),
    ("xdcam.mxf", "v", range(60, 68), 72),
    ("xdcam.mxf", "v", (0,), 12),
    ("xdcam.mxf", "a", range(40, 48), 0),
    ("h264.mp4", "a", (40,), 0),
    ("h264.mp4", "a", range(40, 48), 0),
]


def make(name, stream, packets):
    folder = os.path.join(HERE, "media")
    good = os.path.join(folder, "long_" + name)
    if not os.path.exists(good):
        _, u, v = media.CLIPS["clipa"]
        source = (f"nullsrc=s=320x180:r=50:d={FRAMES / 50},format=yuv420p,"
                  f"geq=lum='{media.BITS}':cb='{media.chroma(u)}':cr='{media.chroma(v)}'")
        click = f"aevalsrc='if(lt(mod(t,0.2),0.02),0.5*sin(2*PI*1000*t),0)':s=48000:d={FRAMES / 50}"
        subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", source, "-f", "lavfi",
                        "-i", click, "-pix_fmt", "yuv422p10le" if "prores" in name else "yuv420p", *CODECS[name].split(),
                        "-ac", "2", good], check=True)
    probe = subprocess.run([os.path.join(os.path.dirname(FFMPEG), "ffprobe"), "-v", "error", "-select_streams", stream,
                            "-show_entries", "packet=pos,size", "-of", "csv=p=0", good],
                           capture_output=True, text=True, check=True).stdout.split()
    data = bytearray(open(good, "rb").read())
    for k in packets:
        size, pos = (int(x) for x in probe[k].split(",")[:2])
        data[pos:pos + size] = bytes(size)
    with open(os.path.join(folder, "damaged_" + name), "wb") as f:
        f.write(data)
    return "damaged_" + os.path.splitext(name)[0]


def clicks(path):
    """Where the clicks begin in the recording, in samples."""
    raw = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", path, "-vn", "-map", "0:a:0", "-af",
                          "pan=mono|c0=c0", "-ar", "48000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    out, quiet = [], 4800
    for i, x in enumerate(array.array("h", raw[:len(raw) // 2 * 2])):
        if abs(x) > 4000:
            if quiet > 2400:
                out.append(i)
            quiet = 0
        else:
            quiet += 1
    return out


def play(amcp, osc, number, name, stream, packets, right):
    title = f"{name}, {'sound' if stream == 'a' else 'picture'} " + (
        "undamaged" if not packets else "packets " + (",".join(map(str, packets)) if len(packets) < 9 else f"{packets[0]}-{packets[-1]}"))
    clip = make(name, stream, packets)
    rec = os.path.join(HERE, "rec_damaged.mkv").replace("\\", "/")
    if os.path.exists(rec):
        os.remove(rec)
    last = json_reply(amcp, "EVENTS 1-10")["last"]
    expect(amcp, f'ADD 1-700 FILE "{rec}" -codec:v ffv1 -codec:a pcm_s16le', 202, title)
    time.sleep(0.6)
    amcp.cmd(f"PLAY 1-10 {clip} TAG d{number}")
    amcp.cmd(f"QUEUE 1-10 clipb LENGTH 20 AUTO TAG n{number}")
    osc.wait_event(1, 10, "ended", f"n{number}", 7)
    amcp.cmd("CLEAR 1-10")
    amcp.cmd("REMOVE 1-700")
    time.sleep(0.6)

    at = {(e["kind"], e["tag"]): e["frame"] for e in json_reply(amcp, f"EVENTS 1-10 {last}")["events"]}
    length = at.get(("onair", f"n{number}"), 0) - at.get(("onair", f"d{number}"), 0)
    check("  it lasts its 200 pictures", length == FRAMES, str(length))
    rows = timeline(rec, 50)
    start = (first_index(rows, "b", 0) or 0) - FRAMES
    shown = [r["n"] if r["clip"] == "a" else None for r in rows[max(start, 0):max(start, 0) + FRAMES]]
    wrong = [k for k, n in enumerate(shown) if n != k % 128]
    first = min(packets, default=0) if stream == "v" else 0
    # Pictures that were waiting for the damaged one can be lost before it: two B frames.
    check("  the right picture on every tick outside the damage",
          start >= 0 and len(shown) == FRAMES and all(first - 3 <= k < right for k in wrong),
          f"{len(wrong)} wrong: {wrong[:12]}")
    found = [round((c - start * 960) / 48) for c in clicks(rec)]
    tail = [c for c in found if 3000 <= c < 3990]
    check("  the clicks of the last second are in their places",
          len(tail) == 5 and all(min(c % 200, 200 - c % 200) <= 3 for c in tail), f"ms: {tail}")


def nothing_to_decode(amcp):
    """Every picture damaged: reported as failed, not skipped for ever."""
    clip = make("prores.mov", "v", range(FRAMES))
    last = json_reply(amcp, "EVENTS 1-10")["last"]
    amcp.cmd(f"PLAY 1-10 {clip} TAG dead")
    time.sleep(2)
    events = [(e["kind"], e["reason"]) for e in json_reply(amcp, f"EVENTS 1-10 {last}")["events"] if e["tag"] == "dead"]
    check("every packet damaged: stalled (failed), once", events == [("stalled", "failed")], str(events))
    amcp.cmd("CLEAR 1-10")


def main():
    osc = OscWatch()
    osc.start()
    amcp = Amcp()
    for number, case in enumerate(CASES):
        play(amcp, osc, number, *case)
    nothing_to_decode(amcp)
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
