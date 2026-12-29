"""Find a small saved picture (an "anchor", e.g. an empty search box or an icon) inside a screenshot."""
import hashlib

import numpy as np
from PIL import Image


def _gray(img):
    return np.asarray(img.convert("L"), dtype=np.float64)


def find_image(screen: Image.Image, anchor: Image.Image):
    """Normalized cross-correlation. Returns (score in [-1, 1], (left, top, right, bottom))."""
    I, T = _gray(screen), _gray(anchor)
    H, W = I.shape
    h, w = T.shape
    if h > H or w > W:
        return -1.0, (0, 0, 0, 0)
    T0 = T - T.mean()
    norm_t = float(np.sqrt((T0 ** 2).sum()))
    if norm_t < 1e-3:
        raise ValueError("this anchor is a single flat color; crop it so it includes an edge, border or text")
    shape = (H + h, W + w)
    corr = np.fft.irfft2(np.fft.rfft2(I, shape) * np.conj(np.fft.rfft2(T0, shape)), shape)[: H - h + 1, : W - w + 1]

    def box_sum(a):
        s = np.zeros((a.shape[0] + 1, a.shape[1] + 1))
        s[1:, 1:] = a.cumsum(0).cumsum(1)
        return s[h:, w:] - s[:-h, w:] - s[h:, :-w] + s[:-h, :-w]

    var = np.maximum(box_sum(I * I) - box_sum(I) ** 2 / (h * w), 1e-6)
    ncc = corr / (np.sqrt(var) * norm_t)
    y, x = np.unravel_index(int(np.argmax(ncc)), ncc.shape)
    return float(ncc[y, x]), (int(x), int(y), int(x) + w, int(y) + h)


def screen_id(img) -> str:
    """Short fingerprint of what a window looks like. Coarse, so a blinking caret rarely changes it."""
    small = img.convert("L").resize((160, 100), Image.BOX).point(lambda v: v >> 4)
    return hashlib.sha1(small.tobytes()).hexdigest()[:8]
