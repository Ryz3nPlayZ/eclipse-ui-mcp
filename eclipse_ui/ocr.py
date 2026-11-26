"""Text on screen -> words with pixel boxes, using the OCR engine built into Windows 10/11."""
import asyncio
import difflib
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from PIL import Image
from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter

_pool = ThreadPoolExecutor(max_workers=1)


@dataclass
class Word:
    text: str
    box: tuple  # (left, top, right, bottom) in the pixels of the image given to read()


@dataclass
class Line:
    text: str
    words: list


@dataclass
class Match:
    text: str
    box: tuple
    score: float
    whole_line: bool = False   # the match is the entire line (e.g. a menu item), not a word inside a sentence

    @property
    def center(self):
        l, t, r, b = self.box
        return ((l + r) / 2, (t + b) / 2)


async def _recognize(img: Image.Image):
    rgba = img.convert("RGBA")
    w = DataWriter()
    w.write_bytes(rgba.tobytes("raw", "BGRA"))
    bmp = SoftwareBitmap.create_copy_from_buffer(w.detach_buffer(), BitmapPixelFormat.BGRA8, rgba.width, rgba.height)
    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise RuntimeError("Windows OCR is not available for the installed display languages")
    return await engine.recognize_async(bmp)


def read(img: Image.Image, upscale: int = 2) -> list:
    """OCR an image. Upscaling small UI fonts makes Windows OCR noticeably more accurate."""
    if upscale > 1:
        img = img.resize((img.width * upscale, img.height * upscale), Image.LANCZOS)
    # Runs in its own thread so it also works when called from inside an asyncio server.
    res = _pool.submit(asyncio.run, _recognize(img)).result()
    lines = []
    for ln in res.lines:
        words = []
        for wd in ln.words:
            r = wd.bounding_rect
            words.append(Word(wd.text, (r.x / upscale, r.y / upscale,
                                        (r.x + r.width) / upscale, (r.y + r.height) / upscale)))
        lines.append(Line(ln.text, words))
    return lines


def _norm(s: str) -> str:
    s = s.lower().replace("…", "...")
    s = re.sub(r"[^a-z0-9:\\/_ .\-]", "", s)
    s = re.sub(r"\.{2,}$|\.+(?=\s|$)", "", s)      # "Export..." -> "export"
    return re.sub(r"\s+", " ", s).strip()


def _union(words):
    return (min(w.box[0] for w in words), min(w.box[1] for w in words),
            max(w.box[2] for w in words), max(w.box[3] for w in words))


def _overlap(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])) or 1
    return ix * iy / small


def find(lines: list, query: str, min_score: float = 0.8) -> list:
    """Find a phrase. Exact matches first, then close (misread) ones; ties in reading order."""
    q = _norm(query)
    if not q:
        return []
    qn = len(q.split())
    cands = []
    for line in lines:
        ws = line.words
        for i in range(len(ws)):
            for n in range(max(1, qn - 1), qn + 2):
                seg = ws[i:i + n]
                if len(seg) < n:
                    break
                t = _norm(" ".join(w.text for w in seg))
                if not t:
                    continue
                s = 1.0 if t == q else difflib.SequenceMatcher(None, t, q).ratio()
                if s >= min_score:
                    cands.append(Match(" ".join(w.text for w in seg), _union(seg), s, n == len(ws)))
    cands.sort(key=lambda m: (-round(m.score, 2), not m.whole_line, m.box[1], m.box[0]))
    out = []
    for m in cands:
        if all(_overlap(m.box, o.box) < 0.5 for o in out):
            out.append(m)
    return out
