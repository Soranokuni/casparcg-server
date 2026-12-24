"""CG ADD / CG UPDATE data: does an HTML template receive exactly the JSON that PlayOut sent?

PlayOut escapes the data itself (src-tauri/src/amcp.rs, escape_cg_data). This script sends the same
bytes. If the server changes its own escaping, the rating bug (advisory) breaks without any error
reply, so run this after every change to html_cg_proxy.cpp or to the AMCP tokenizer.

  1. template/playout/probe.html logs the string update() received. It must equal the JSON.
  2. The real advisory.html is rendered on channel 3 (1080i50) and saved as PNG, for a comparison
     between two builds:   python -I cg_escape.py <label>            -> captures/<label>/*.png
                           python -I cg_escape.py --compare <a> <b>
"""
import glob
import json
import os
import shutil
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import HERE, Amcp, check, expect  # noqa: E402

CAPTURES = os.path.join(HERE, "captures")

TEXTS = {
    "greek": "Κατάλληλο για άτομα άνω των 16 ετών. Περιέχει σκηνές βίας",
    "quotes": "Ακατάλληλο κάτω των 12 — \"Βία\" & <Γλώσσα> 'μονά' «ελληνικά»",
    "backslash": "back\\slash C:\\νέο\\test \\\" τέλος\\",
    "newlines": "γραμμή 1\nγραμμή 2\r\nμε\ttab",
    "unicode": "\u2028\u2029 </script> {json} [x] ${y} `z` %1% €",
}
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">\n'
       '  <rect width="100" height="100" rx="20" fill="#0a7d5a"/>\n'
       '  <path d="M20 50 L45 75 L80 25" stroke="#ffffff" stroke-width="10" fill="none"/>\n</svg>')


def to_json(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def escape_cg_data(text):
    """The same two steps as PlayOut's escape_cg_data."""
    text = text.replace("\\", "\\\\")
    return text.replace("\\", "\\\\").replace('"', '\\"')


def advisory(**extra):
    """The payload of PlayOut's buildAdvisoryCgData for a 16 with two warnings."""
    data = {"on_air": True, "playout_mode": "on_air", "is_on_air": True, "rating": "16",
            "rating_text": "Κατάλληλο άνω των 16", "warning_text": "", "text": "Κατάλληλο άνω των 16",
            "custom_text": "Κατάλληλο άνω των 16", "explanation": True, "show_explanation": True,
            "show_station_logo": True, "warnings": ["violence", "language"], "durationSec": 30, "hold_time": 30,
            "warning_hold_time": 30, "tp": False, "content_type": "movie", "is_live": False, "show_tag": "movie"}
    data.update(extra)
    return data


def received():
    """The strings the probe logged, in order."""
    newest = max(glob.glob(os.path.join(HERE, "log", "caspar_*.log")), key=os.path.getmtime)
    with open(newest, encoding="utf-8", errors="replace") as f:
        return [urllib.parse.unquote(line.split("PROBE ", 1)[1].split()[0]) for line in f if "PROBE " in line]


def probe(amcp):
    folder = os.path.join(HERE, "template", "playout")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "probe.html"), "w", encoding="utf-8") as f:
        f.write("<!DOCTYPE html><meta charset=utf-8><script>window.play=window.stop=function(){};"
                "window.update=function(d){console.log('PROBE '+encodeURIComponent(d));};</script>")
    expect(amcp, "PLAY 1-10 clipa LOOP TAG esc", 202, "PLAY esc")
    time.sleep(0.6)
    for name, text in TEXTS.items():
        data = to_json(advisory(warning_text=text, customLogoSvg=SVG))
        token = escape_cg_data(data)
        for via, command in (("ADD", f'CG 1-32 ADD 1 "playout/probe" 1 "{token}"'),
                             ("UPDATE", f'CG 1-32 UPDATE 1 "{token}"'),
                             ("ONAIR", f'ONAIR 1-10 esc CG 1-32 ADD 1 "playout/probe" 1 "{token}"')):
            base = len(received())
            code, _ = amcp.cmd(command)
            deadline = time.time() + 6  # a broken string literal never reaches update()
            while len(received()) == base and time.time() < deadline:
                time.sleep(0.05)
            got = received()[base:]
            ok = code == 202 and got == [data]
            check(f"update() receives the JSON unchanged: {name} via {via}", ok,
                  "" if ok else f"code {code}, received {[g[-60:] for g in got]}")
    amcp.cmd("CLEAR 1")


def capture(amcp, label):
    out = os.path.join(CAPTURES, label)
    os.makedirs(out, exist_ok=True)
    for old in glob.glob(os.path.join(out, "*.png")):
        os.remove(old)
    text = "Κατάλληλο \"άνω\" των 16 \\ δοκιμή «εισαγωγικά»\nγραμμή"
    cases = [("add_plain", "ADD", advisory()),
             ("add_quotes_svg", "ADD", advisory(custom_text=text, customLogoSvg=SVG)),
             ("update_quotes_svg", "UPDATE", advisory(custom_text=text, customLogoSvg=SVG, rating="12"))]
    amcp.cmd("PLAY 3-1 #FF204060")
    for name, verb, data in cases:
        token = escape_cg_data(to_json(data))
        if verb == "ADD":
            amcp.cmd("CLEAR 3-32")
            expect(amcp, f'CG 3-32 ADD 1 "playout/advisory" 1 "{token}"', 202, f"advisory {name}")
        else:
            expect(amcp, f'CG 3-32 UPDATE 1 "{token}"', 202, f"advisory {name}")
        time.sleep(6.0)  # past the entry animation, inside the 30 s hold
        path = os.path.join(HERE, "media", f"esc_{name}.png")
        # The channel has no other consumer, so the first picture is the frame left from the last capture.
        for _ in range(2):
            if os.path.exists(path):
                os.remove(path)
            amcp.cmd(f"ADD 3 IMAGE esc_{name}")
            deadline = time.time() + 8
            while not os.path.exists(path) and time.time() < deadline:
                time.sleep(0.1)
            time.sleep(0.7)
        check(f"captured {name}", os.path.exists(path))
        if os.path.exists(path):
            shutil.move(path, os.path.join(out, f"{name}.png"))
    amcp.cmd("CLEAR 3")


def compare(a, b):
    import numpy
    from PIL import Image
    for path in sorted(glob.glob(os.path.join(CAPTURES, a, "*.png"))):
        name = os.path.basename(path)
        x, y = (numpy.asarray(Image.open(p).convert("RGB")).astype(int) for p in (path, os.path.join(CAPTURES, b, name)))
        diff = numpy.abs(x - y).max(axis=2)
        changed = int((diff > 24).sum())
        drawn = int((numpy.abs(x - x[600, 960]).max(axis=2) > 24).sum())
        check(f"{name}: {a} shows graphics", drawn > 2000, f"{drawn} pixels are not background")
        check(f"{name}: same picture in {a} and {b}", changed < 200, f"{changed} pixels differ, max {diff.max()}")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--compare":
        compare(sys.argv[2], sys.argv[3])
    else:
        amcp = Amcp()
        probe(amcp)
        if len(sys.argv) > 1:
            capture(amcp, sys.argv[1])
    failed = [r for r in harness.RESULTS if not r[1]]
    print(f"\n{len(harness.RESULTS) - len(failed)}/{len(harness.RESULTS)} checks passed")


if __name__ == "__main__":
    main()
