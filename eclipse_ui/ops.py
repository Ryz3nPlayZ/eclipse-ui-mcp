"""The action layer: look at a window, find things by text or picture, click, type. With guard rails.

Coordinates exposed to callers (the LLM) are always in the pixels of the screenshot this module
returns (it may be downscaled). Internally everything is converted to real screen pixels.
"""
import io
import json
import re
import time
from pathlib import Path

import pyautogui
from PIL import Image, ImageGrab

from . import match, ocr, winutil

pyautogui.FAILSAFE = True   # move the mouse hard into a screen corner to abort
pyautogui.PAUSE = 0.05

KEYS = {"return": "enter", "escape": "esc", "super": "win", "control": "ctrl", "page_down": "pagedown",
        "page_up": "pageup", "del": "delete"}


class UIError(Exception):
    """The requested thing could not be done (not found, window not focused, ...)."""


class NeedsHuman(Exception):
    """The next step needs a person (authorization, sign-in, deleting, ...). Nothing was clicked."""


class Ops:
    def __init__(self, config: dict, base_dir: Path):
        winutil.set_dpi_aware()
        self.cfg = config
        self.base = Path(base_dir)
        self.anchors = self.base / config.get("anchors_dir", "anchors")
        self.anchors.mkdir(exist_ok=True)
        log_dir = self.base / config.get("log_dir", "logs")
        log_dir.mkdir(exist_ok=True)
        self.log_path = log_dir / f"actions-{time.strftime('%Y%m%d')}.jsonl"
        self.window_name = config.get("default_window", next(iter(config["windows"])))
        self.hwnd = None
        self.origin = (0, 0)     # screen position of the window's client area
        self.scale = 1.0         # screenshot pixels per screen pixel
        self._full = None        # last full-resolution capture
        self._lines = None       # OCR of the last capture (screen-pixel boxes relative to the window)

    # ---------------------------------------------------------------- logging
    def log(self, **rec):
        rec["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        rec["window"] = self.window_name
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")

    # ---------------------------------------------------------------- window
    def use_window(self, name: str | None):
        if name:
            if name not in self.cfg["windows"]:
                raise UIError(f"unknown window '{name}'. Configured: {list(self.cfg['windows'])}")
            if name != self.window_name:
                self.window_name, self.hwnd = name, None

    def focus(self):
        regex = self.cfg["windows"][self.window_name]
        if self.hwnd is None or not winutil.exists(self.hwnd):
            try:
                self.hwnd = winutil.find_window(regex).hwnd
            except LookupError as e:
                raise UIError(str(e))
        if not winutil.bring_to_front(self.hwnd):
            raise UIError(f"the '{self.window_name}' window is not in front and could not be brought forward. "
                          "If it runs in Citrix, click on the Citrix window once so it has focus.")

    def capture(self) -> Image.Image:
        self.focus()
        time.sleep(0.15)
        l, t, r, b = winutil.client_rect(self.hwnd)
        if r - l < 50 or b - t < 50:
            raise UIError(f"the window is minimized or too small ({r - l}x{b - t})")
        self.origin = (l, t)
        self._full = ImageGrab.grab(bbox=(l, t, r, b), all_screens=True).convert("RGB")
        edge = self.cfg.get("max_screenshot_edge", 1568)
        self.scale = min(1.0, edge / max(self._full.size))
        self._lines = None
        return self._full

    def screenshot_png(self) -> bytes:
        full = self.capture()
        img = full if self.scale == 1.0 else full.resize(
            (round(full.width * self.scale), round(full.height * self.scale)), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()

    # ---------------------------------------------------------------- reading
    def lines(self, fresh=True):
        if fresh or self._lines is None or self._full is None:
            self.capture()
            self._lines = ocr.read(self._full, upscale=self.cfg.get("ocr_upscale", 2))
        return self._lines

    def _to_shot(self, box):
        return [round(v * self.scale) for v in box]

    def read_screen(self) -> list:
        """All text on screen, one entry per line, with boxes in screenshot pixels."""
        return [{"text": ln.text, "box": self._to_shot(ocr._union(ln.words))} for ln in self.lines() if ln.words]

    def find_text(self, text, min_score=0.8, fresh=True) -> list:
        ms = ocr.find(self.lines(fresh), text, min_score)
        return [{"text": m.text, "box": self._to_shot(m.box), "score": round(m.score, 2)} for m in ms]

    def visible(self, text, fresh=True) -> bool:
        return bool(ocr.find(self.lines(fresh), text, 0.85))

    def _nearby_text(self, text, k=8):
        """For error messages: what IS on screen that looks a bit like what was asked for."""
        ms = ocr.find(self.lines(fresh=False), text, 0.5)[:k]
        return [m.text for m in ms] or [ln.text for ln in self.lines(fresh=False)][:k]

    # ---------------------------------------------------------------- guard rails
    def _guard_target(self, target_text: str):
        low = target_text.lower()
        for w in self.cfg.get("needs_human_words", []):
            if w.lower() in low and target_text not in self.cfg.get("allowed_clicks", []):
                self.log(action="refused", target=target_text, reason=f"needs a human ('{w}')")
                raise NeedsHuman(f"'{target_text}' needs a person to click it (matched '{w}'). Nothing was clicked.")

    def _guard_screen(self):
        for t in self.cfg.get("stop_if_visible", []):
            if self.visible(t, fresh=False):
                raise NeedsHuman(f"'{t}' is on screen; a person needs to handle it. Nothing was done.")

    def _check_screen(self):
        """Fresh look at the window; stop if something on it needs a person. Run before every action."""
        self.lines()
        self._guard_screen()

    # ---------------------------------------------------------------- acting
    def _acted(self, **result) -> dict:
        """Add a fingerprint of the window as it is now. Without it, pressing Down again gives the same
        reply even though the highlight moved, and an agent's repeat guard reads that as a stuck loop."""
        try:
            l, t, r, b = winutil.client_rect(self.hwnd)
            result["screen"] = match.screen_id(ImageGrab.grab(bbox=(l, t, r, b), all_screens=True))
        except Exception:
            pass    # the action already happened (the window may have closed); never report it as failed
        return result

    def _click_window_px(self, x, y, button="left", clicks=1):
        """x, y in full-resolution window pixels."""
        w, h = self._full.size
        if not (0 <= x < w and 0 <= y < h):
            raise UIError(f"point ({x:.0f},{y:.0f}) is outside the window")
        sx, sy = round(self.origin[0] + x), round(self.origin[1] + y)
        if self.cfg.get("dry_run"):
            return
        self.focus()
        pyautogui.moveTo(sx, sy, duration=0.15)
        pyautogui.click(button=button, clicks=clicks, interval=0.1)
        time.sleep(self.cfg.get("settle_seconds", 0.5))

    def click_text(self, text, button="left", clicks=1, nth=1, dx=0, dy=0, min_score=0.8):
        self._check_screen()
        ms = ocr.find(self._lines, text, min_score)
        if len(ms) < nth:
            raise UIError(f"'{text}' not found on screen (looked for match #{nth}). "
                          f"Closest text visible: {self._nearby_text(text)}")
        m = ms[nth - 1]
        self._guard_target(m.text)
        cx, cy = m.center
        x, y = cx + dx / self.scale, cy + dy / self.scale
        self._click_window_px(x, y, button, clicks)
        self.log(action="click_text", query=text, found=m.text, score=round(m.score, 2), button=button,
                 clicks=clicks, nth=nth, dx=dx, dy=dy)
        return self._acted(clicked=m.text, at=[round(x * self.scale), round(y * self.scale)], score=round(m.score, 2))

    def click_at(self, x, y, button="left", clicks=1):
        self._check_screen()
        self._click_window_px(x / self.scale, y / self.scale, button, clicks)
        self.log(action="click_at", x=x, y=y, button=button, clicks=clicks)
        return self._acted(clicked_at=[x, y])

    def click_image(self, name, button="left", clicks=1, dx=0, dy=0, threshold=0.9):
        path = self.anchors / f"{name}.png"
        if not path.exists():
            raise UIError(f"no saved anchor '{name}'. Saved anchors: {self.list_anchors()}")
        self._check_screen()
        full = self._full
        score, box = match.find_image(full, Image.open(path).convert("RGB"))
        if score < threshold:
            raise UIError(f"anchor '{name}' not found on screen (best match {score:.2f} < {threshold})")
        x, y = (box[0] + box[2]) / 2 + dx / self.scale, (box[1] + box[3]) / 2 + dy / self.scale
        self._click_window_px(x, y, button, clicks)
        self.log(action="click_image", name=name, score=round(score, 2), button=button, clicks=clicks)
        return self._acted(clicked=name, score=round(score, 2))

    def save_anchor(self, name, left, top, right, bottom):
        if not re.fullmatch(r"[A-Za-z0-9_\-]{1,40}", name):
            raise UIError("anchor names may use letters, digits, - and _ only")
        full = self.capture()
        box = tuple(round(v / self.scale) for v in (left, top, right, bottom))
        full.crop(box).save(self.anchors / f"{name}.png")
        self.log(action="save_anchor", name=name, box=box)
        return {"saved": name, "size": [box[2] - box[0], box[3] - box[1]]}

    def list_anchors(self):
        return sorted(p.stem for p in self.anchors.glob("*.png"))

    def type_text(self, text, clear_first=False):
        if len(text) > 500:
            raise UIError("text longer than 500 characters")
        if not text.isascii():
            raise UIError("only plain ASCII text can be typed")
        self._check_screen()
        for w in ("password", "passcode", "sign in", "log on", "login"):
            if self.visible(w, fresh=False):
                self.log(action="refused", reason=f"'{w}' on screen")
                raise NeedsHuman(f"'{w}' is on screen; this tool never types into sign-in forms.")
        if not self.cfg.get("dry_run"):
            self.focus()
            if clear_first:
                pyautogui.hotkey("ctrl", "a")
                pyautogui.press("backspace")
            pyautogui.write(text, interval=0.03)
            time.sleep(self.cfg.get("settle_seconds", 0.5))
        self.log(action="type", text=text, clear_first=clear_first)
        return self._acted(typed=len(text))

    def press_key(self, keys, repeat=1):
        combo = keys.lower().replace(" ", "")
        if combo in [k.lower() for k in self.cfg.get("blocked_keys", [])]:
            raise UIError(f"'{keys}' is blocked")
        parts = [KEYS.get(p, p) for p in combo.split("+")]
        self._check_screen()
        if not self.cfg.get("dry_run"):
            self.focus()
            for _ in range(max(1, min(int(repeat), 50))):
                pyautogui.hotkey(*parts)
            time.sleep(self.cfg.get("settle_seconds", 0.5))
        self.log(action="key", keys=keys, repeat=repeat)
        return self._acted(pressed=keys)

    def hover_text(self, text, nth=1):
        """Move the mouse onto text without clicking, to open a submenu."""
        self._check_screen()
        ms = ocr.find(self._lines, text, 0.8)
        if len(ms) < nth:
            raise UIError(f"'{text}' not found on screen. Closest text visible: {self._nearby_text(text)}")
        x, y = ms[nth - 1].center
        if not self.cfg.get("dry_run"):
            self.focus()
            pyautogui.moveTo(round(self.origin[0] + x), round(self.origin[1] + y), duration=0.15)
            time.sleep(self.cfg.get("settle_seconds", 0.5))
        self.log(action="hover", query=text, found=ms[nth - 1].text)
        return self._acted(hovering=ms[nth - 1].text)

    def scroll(self, x, y, direction="down", notches=3):
        """Turn the mouse wheel over a point (screenshot pixels), e.g. over a long plan list."""
        if direction not in ("up", "down"):
            raise UIError("direction must be 'up' or 'down'")
        self._check_screen()
        wx, wy = x / self.scale, y / self.scale
        w, h = self._full.size
        if not (0 <= wx < w and 0 <= wy < h):
            raise UIError(f"point ({x},{y}) is outside the window")
        notches = max(1, min(int(notches), 30))
        if not self.cfg.get("dry_run"):
            self.focus()
            pyautogui.moveTo(round(self.origin[0] + wx), round(self.origin[1] + wy), duration=0.15)
            # on Windows pyautogui passes this straight through as wheel delta; one notch is 120
            pyautogui.scroll(120 * notches * (1 if direction == "up" else -1))
            time.sleep(self.cfg.get("settle_seconds", 0.5))
        self.log(action="scroll", x=x, y=y, direction=direction, notches=notches)
        return self._acted(scrolled=direction, notches=notches)

    def wait_for_text(self, text, timeout=30, gone=False):
        end = time.time() + timeout
        while True:
            here = self.visible(text)
            if here != gone:
                return {"text": text, "visible": here}
            if time.time() > end:
                raise UIError(f"timed out after {timeout}s waiting for '{text}' to "
                              f"{'disappear' if gone else 'appear'}")
            time.sleep(1.0)
