"""Audio stream layouts: which source tone reaches which output channel, and how loud.

Plays one file per layout, records channel 1 and prints the dominant tone of every output channel.
Run it on two builds and compare the tables:  python -I audio_streams.py [result.json]

  stereo      video, 1 stereo track        what PlayoutTranscode writes (one video, then one audio)
  mono        video, 1 mono track
  mono8       video, 8 mono tracks         a broadcast MXF/MOV played without transcoding
  quad        video, 1 four-channel track without a channel layout
  audiofirst  2 mono tracks, then video
  flagged     video, a commentary-flagged track, 2 mono tracks: the case of upstream a2a8e228
              (see PLAYOUT-FORK.md section 12). Known to go wrong here; printed, not checked.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import FFMPEG, HERE, Amcp, check, expect  # noqa: E402

RATE = 48000
SECONDS = 5
# name: (channels per track, video first)
LAYOUTS = {"stereo": ([2], True), "mono": ([1], True), "mono8": ([1] * 8, True), "quad": ([4], True),
           "audiofirst": ([1, 1], False), "flagged": ([1, 1, 1], True)}


def tone(k):
    return 400 + 200 * k


def make(name, tracks, video_first):
    path = os.path.join(HERE, "media", f"aud_{name}." + ("mkv" if name == "flagged" else "mov"))
    if os.path.exists(path):
        return
    args = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"color=gray:s=320x180:r=50:d={SECONDS}"]
    k = 0
    for channels in tracks:
        expr = "|".join(f"0.25*sin(2*PI*{tone(k + c)}*t)" for c in range(channels))
        args += ["-f", "lavfi", "-i", f"aevalsrc={expr}:s={RATE}:d={SECONDS}"]
        k += channels
    maps = [["-map", "0:v"]]
    audio = [["-map", f"{n + 1}:a"] for n in range(len(tracks))]
    for m in (maps + audio if video_first else audio + maps):
        args += m
    if name == "flagged":
        args += ["-disposition:a:0", "comment", "-disposition:a:1", "0", "-disposition:a:2", "0"]
    subprocess.run(args + ["-c:v", "mpeg2video", "-q:v", "2", "-c:a", "pcm_s16le", path], check=True)


def dominant(path):
    import numpy
    ffprobe = os.path.join(os.path.dirname(FFMPEG), os.path.basename(FFMPEG).lower().replace("ffmpeg", "ffprobe"))
    channels = int(subprocess.run([ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels",
                                   "-of", "csv=p=0", path], capture_output=True, text=True, check=True).stdout)
    pcm = subprocess.run([FFMPEG, "-v", "error", "-i", path, "-map", "0:a:0", "-c:a", "pcm_f32le", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    data = numpy.frombuffer(pcm, dtype="<f4").reshape(-1, channels)
    data = data[len(data) // 2 - RATE // 2:len(data) // 2 + RATE // 2]
    table = []
    for c in range(channels):
        level = float(numpy.sqrt((data[:, c] ** 2).mean()))
        if level < 1e-4:
            table.append(None)
        else:
            spectrum = numpy.abs(numpy.fft.rfft(data[:, c]))
            table.append([int(round(int(spectrum.argmax()) * RATE / len(data), -1)), round(level, 3)])
    while table and table[-1] is None:
        table.pop()
    return table


def main():
    amcp = Amcp()
    result = {}
    for name, (tracks, video_first) in LAYOUTS.items():
        make(name, tracks, video_first)
        rec = os.path.join(HERE, f"rec_aud_{name}.mkv").replace("\\", "/")
        if os.path.exists(rec):
            os.remove(rec)
        code, _ = amcp.cmd(f"PLAY 1-10 aud_{name}")
        check(f"{name}: plays", code == 202, str(code))
        time.sleep(0.6)
        expect(amcp, f'ADD 1-90 FILE "{rec}" -codec:v mpeg2video -codec:a pcm_s16le', 202, f"{name}: record")
        time.sleep(2.5)
        amcp.cmd("REMOVE 1-90")
        time.sleep(0.7)
        amcp.cmd("CLEAR 1")
        result[name] = dominant(rec)
        print(f"     {name:<11}", result[name])
    for name in ("stereo", "mono8", "audiofirst"):
        want = [tone(k) for k in range(sum(LAYOUTS[name][0]))]
        got = [c and c[0] for c in result[name]]
        check(f"{name}: every source channel is on its own output channel", got == want, str(got))
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1)
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
