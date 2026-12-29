"""Checks of the iPhone Duo probe. Stdlib only.

  duo_check.py picture <png> <pose>   exit 1 when the picture has the wrong size for the pose or is black; pose is
                                      closed | open-landscape | open-portrait
  duo_check.py tree <hierarchy.json> <pose> [closed.json]   exit 2 when no app window can be read; exit 1 when the app is not in front,
                                      an open window equals the closed one, open-landscape is not wider than high, or the UI did not turn for open-portrait
  duo_check.py strips <folder>        reads <screen>-<pose>.hierarchy.json and lists what stands in the strip iOS keeps for itself
  duo_check.py --selftest

Sizes: the closed display is 1398x2034, the open one 2853x2007 or 2007x2853. Which of the two a rotated open display saves is not known
yet, so both pass for both open poses; the layout itself is read from the window size in the hierarchy.
The strips (points) are third-party simulator figures (individuation.dev, 2026-11-17): closed and open-landscape 84 at the right,
open-portrait 82 at the top. They are an assumption of this report, not a measurement of the run.
"""
import json
import os
import re
import struct
import sys
import tempfile
import zlib

CLOSED = (1398, 2034)
OPEN = ((2853, 2007), (2007, 2853))
SIZES = {"closed": (CLOSED,), "open-landscape": OPEN, "open-portrait": OPEN}
STRIPS = {"closed": ("right", 84), "open-landscape": ("right", 84), "open-portrait": ("top", 82)}
APP_NAME = "Live it UP"
CLOSED_WINDOW = (466, 678)  # points, used only when the closed dump of the same screen cannot be read
DARK = 16          # a pixel is near-black when its red, green and blue are all below this
LIT_SHARE = 0.01   # a picture is black when no more than this share of its pixels is brighter


def rows_of(path):
    """-> (width, height, iterator of (row bytes, bytes per pixel, sample step, colour samples)). Raises ValueError when it cannot look."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("not a PNG: %s" % path)
    width, height, depth, colour, _comp, _filt, interlace = struct.unpack(">IIBBBBB", data[16:29])
    if depth not in (8, 16) or colour not in (0, 2, 6) or interlace:
        raise ValueError("PNG kind not handled (depth %d, colour type %d, interlace %d): %s" % (depth, colour, interlace, path))
    samples = {0: 1, 2: 3, 6: 4}[colour]
    step = depth // 8
    bpp = samples * step

    def chunks():
        pos = 8
        while pos + 8 <= len(data):
            size = struct.unpack(">I", data[pos:pos + 4])[0]
            if data[pos + 4:pos + 8] == b"IDAT":
                yield data[pos + 8:pos + 8 + size]
            pos += 12 + size

    def rows():
        stride = width * bpp
        unz = zlib.decompressobj()
        buf = bytearray()
        prev = bytearray(stride)
        done = 0
        for chunk in chunks():
            buf += unz.decompress(chunk)
            while len(buf) >= stride + 1 and done < height:
                kind = buf[0]
                row = bytearray(buf[1:stride + 1])
                del buf[:stride + 1]
                if kind == 1:
                    for i in range(bpp, stride):
                        row[i] = (row[i] + row[i - bpp]) & 255
                elif kind == 2:
                    for i in range(stride):
                        row[i] = (row[i] + prev[i]) & 255
                elif kind == 3:
                    for i in range(stride):
                        left = row[i - bpp] if i >= bpp else 0
                        row[i] = (row[i] + ((left + prev[i]) >> 1)) & 255
                elif kind == 4:
                    for i in range(stride):
                        a = row[i - bpp] if i >= bpp else 0
                        b = prev[i]
                        c = prev[i - bpp] if i >= bpp else 0
                        p = a + b - c
                        pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                        row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
                elif kind != 0:
                    raise ValueError("bad PNG filter %d: %s" % (kind, path))
                prev = row
                done += 1
                yield row, bpp, step, min(samples, 3)
        if done != height:
            raise ValueError("PNG ends after %d of %d rows: %s" % (done, height, path))

    return width, height, rows()


def is_black(path):
    width, height, rows = rows_of(path)
    allowed = int(width * height * LIT_SHARE)
    lit = 0
    for row, bpp, step, colours in rows:
        for i in range(0, len(row), bpp):
            if any(row[i + c * step] >= DARK for c in range(colours)):
                lit += 1
        if lit > allowed:
            return False  # enough light: stop reading, a bright screen ends after a few rows
    return True


def picture(path, pose):
    if pose not in SIZES:
        return "unknown pose %r" % pose
    try:
        width, height, _rows = rows_of(path)
        if (width, height) not in SIZES[pose]:
            return "%dx%d is not a size of the pose %s" % (width, height, pose)
        if is_black(path):
            return "the picture is black"
    except (OSError, ValueError, zlib.error) as e:
        return "cannot look: %s" % e
    return ""


def bounds(node):
    m = re.match(r"^\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]$", (node.get("attributes") or {}).get("bounds", ""))
    return tuple(int(x) for x in m.groups()) if m else None


def walk(node):
    yield node
    for child in node.get("children") or []:
        yield from walk(child)


def label(node):
    a = node.get("attributes") or {}
    parts = [a.get(k, "") for k in ("accessibilityText", "title", "text", "value", "resource-id")]
    seen = []
    for p in parts:
        if p and p not in seen:
            seen.append(p)
    return " | ".join(seen)[:90]


def app_node(tree):
    """The foreground app of a Maestro iOS dump: the root is 0x0 there, and its first sized child is the app (or SpringBoard)."""
    for node in [tree] + list(tree.get("children") or []):
        b = bounds(node)
        if b and b[2] > b[0] and b[3] > b[1]:
            return node
    return None


def read_tree(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        return json.loads(text[text.index("{"):])
    except (OSError, ValueError):
        return None


def tree_problem(path, pose, closed_path=""):
    """-> (exit code, reason). 2 = nothing to judge, 1 = the screen is not an answer, 0 = fine."""
    tree = read_tree(path)
    node = app_node(tree) if tree else None
    if node is None:
        return 2, "no readable hierarchy"
    name = (node.get("attributes") or {}).get("accessibilityText", "")
    if name != APP_NAME:
        return 1, "the app in front is %r, not %r (a system screen, or the app is gone)" % (name, APP_NAME)
    w, h = bounds(node)[2:]
    if pose.startswith("open"):
        other = read_tree(closed_path) if closed_path else None
        other = app_node(other) if other else None
        closed = bounds(other)[2:] if other else CLOSED_WINDOW
        if (w, h) == closed:
            return 1, "the open window equals the closed one, %dx%d" % (w, h)
    if pose == "open-landscape" and w <= h:
        return 1, "the window is not landscape: %dx%d on the open landscape display" % (w, h)
    if pose == "open-portrait" and w > h:
        return 1, "UI did not turn: the window is %dx%d, wider than high" % (w, h)
    return 0, ""


def under_strip(tree, pose):
    """-> ((window width, height), [(share under the strip, label, bounds)]). The window is the app node."""
    node = app_node(tree)
    if node is None:
        return None, []
    window = bounds(node)[2:]
    side, size = STRIPS[pose]
    w, h = window
    found = []
    for node in walk(tree):
        b = bounds(node)
        text = label(node)
        if not b or not text:
            continue
        x1, y1, x2, y2 = b
        if x2 <= x1 or y2 <= y1 or x1 >= w or y1 >= h or x2 <= 0 or y2 <= 0:
            continue
        if (x2 - x1) * (y2 - y1) > 0.4 * w * h:
            continue  # a container, not a control
        if side == "right":
            share = (x2 - max(x1, w - size)) / (x2 - x1)
        else:
            share = (min(y2, size) - y1) / (y2 - y1)
        if share > 0:
            found.append((min(share, 1.0), text, b))
    return window, found


def strips(folder):
    names = sorted(n for n in os.listdir(folder) if n.endswith(".hierarchy.json"))
    read = 0
    for name in names:
        stem = name[:-len(".hierarchy.json")]
        pose = next((p for p in STRIPS if stem.endswith("-" + p)), None)
        if pose is None:
            continue
        tree = read_tree(os.path.join(folder, name))
        if tree is None:
            print("== %s: the hierarchy could not be read" % stem)
            continue
        window, found = under_strip(tree, pose)
        if window is None:
            print("== %s: no window found in the hierarchy" % stem)
            continue
        read += 1
        side, size = STRIPS[pose]
        print("== %s: window %dx%d pt, strip %s %d pt (assumed), %d element(s) in it" % (stem, window[0], window[1], side, size, len(found)))
        for share, what, b in found:
            print("   %3d%%  [%d,%d][%d,%d]  %s" % (round(share * 100), b[0], b[1], b[2], b[3], what.encode("ascii", "backslashreplace").decode()))
    print("strips: %d hierarchy files read of %d" % (read, len(names)))
    return 0 if read else 1


def made_png(path, width, height, value, lit_rows=0, kind=0):
    """A grey RGB picture of one value, its first lit_rows rows white; every row written with the PNG filter `kind` (0 or 2)."""
    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body) & 0xFFFFFFFF)
    prev = bytes(width * 3)
    raw = bytearray()
    for y in range(height):
        row = bytes([255 if y < lit_rows else value]) * (width * 3)
        raw.append(kind)
        raw += bytes((a - b) & 255 for a, b in zip(row, prev)) if kind == 2 else row
        prev = row
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(raw), 1)) + chunk(b"IEND", b""))


def selftest():
    bad = 0

    def expect(cond, what):
        nonlocal bad
        print(("ok   " if cond else "FAIL ") + what)
        bad += 0 if cond else 1

    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "a.png")
        made_png(p, 1398, 2034, 0)
        expect(picture(p, "closed") == "the picture is black", "an all-black picture of the right size is refused")
        made_png(p, 1398, 2034, 0, lit_rows=10)
        expect(picture(p, "closed") == "the picture is black", "black with a small bright band (0.5 %) is refused")
        made_png(p, 1398, 2034, 0, lit_rows=40, kind=2)
        expect(picture(p, "closed") == "", "2 % bright passes, also with a filtered row")
        made_png(p, 1398, 2034, 240)
        expect(picture(p, "closed") == "", "a light picture passes")
        expect("not a size" in picture(p, "open-landscape"), "a closed-size picture is refused for an open pose")
        made_png(p, 2852, 2006, 240)
        expect("not a size" in picture(p, "open-landscape"), "2852x2006 (one pixel short) is refused")
        made_png(p, 2853, 2007, 240)
        expect(picture(p, "open-landscape") == "" and picture(p, "open-portrait") == "", "2853x2007 passes both open poses")
        with open(p, "wb") as f:
            f.write(b"nothing")
        expect("cannot look" in picture(p, "closed"), "a file that is no PNG is a failure, not a pass")

    def n(b, text="", children=()):
        return {"attributes": {"bounds": b, "accessibilityText": text}, "children": list(children)}

    tree = n("[0,0][466,678]", "", [n("[410,8][454,52]", "Open Settings"), n("[360,8][404,52]", "Open My shows"), n("[16,8][60,52]", "Logo"),
                                    n("[0,100][466,600]", "a container"), n("[500,8][540,52]", "off screen")])
    window, found = under_strip(tree, "closed")
    shares = {what: round(s, 2) for s, what, _b in found}
    expect(window == (466, 678) and shares == {"Open Settings": 1.0, "Open My shows": 0.5}, "closed: Settings wholly, My shows half, no more")
    window, found = under_strip(n("[0,0][669,951]", "", [n("[10,20][100,60]", "top"), n("[10,200][100,260]", "low")]), "open-portrait")
    expect([w for _s, w, _b in found] == ["top"], "open portrait: only what stands in the top 82 pt")
    expect(under_strip({"attributes": {}, "children": []}, "closed") == (None, []), "no window: said, not guessed")

    with tempfile.TemporaryDirectory() as tmp:
        def dump(name, app, box):
            p = os.path.join(tmp, name)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(n("[0,0][0,0]", "", [n(box, app), n("[0,0][0,0]")]), f)
            return p
        closed = dump("c", APP_NAME, "[0,0][466,678]")
        wide = dump("w", APP_NAME, "[0,0][951,669]")
        expect(tree_problem(closed, "closed") == (0, "") and tree_problem(wide, "open-landscape", closed) == (0, ""), "the app closed and wide: fine")
        expect(tree_problem(dump("s", " ", "[0,0][951,669]"), "open-landscape", closed)[0] == 1, "SpringBoard at the open size is refused")
        expect("equals the closed" in tree_problem(closed, "open-landscape", closed)[1], "an open window equal to the closed one is named")
        expect("equals the closed" in tree_problem(closed, "open-portrait", os.path.join(tmp, "no"))[1], "also without the closed dump")
        tall = dump("t", APP_NAME, "[0,0][669,951]")
        expect("not landscape" in tree_problem(tall, "open-landscape", closed)[1], "open landscape not wider than high is named")
        expect("UI did not turn" in tree_problem(wide, "open-portrait", closed)[1], "portrait wider than high: UI did not turn")
        expect(tree_problem(os.path.join(tmp, "no"), "closed")[0] == 2, "a missing dump is exit 2")
    print("selftest: %d failures" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--selftest"]:
        sys.exit(selftest())
    if len(args) == 3 and args[0] == "picture":
        why = picture(args[1], args[2])
        if why:
            print("REFUSED %s: %s" % (os.path.basename(args[1]), why))
        sys.exit(1 if why else 0)
    if len(args) in (3, 4) and args[0] == "tree":
        code, why = tree_problem(*args[1:])
        if why:
            print(why)
        sys.exit(code)
    if len(args) == 2 and args[0] == "strips":
        sys.exit(strips(args[1]))
    sys.exit("usage: duo_check.py picture <png> <pose> | tree <json> <pose> [closed.json] | strips <folder> | --selftest")
