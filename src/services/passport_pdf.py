"""Pasport (+ migratsion karta) rasmlarini tekis A4 PDF qiladi. Hammasi lokal ishlaydi.

API:
    make_pdf(passport_path, out_dir, card_path=None, name=None, style="color") -> Path
CLI:
    python passport_pdf.py pasport.jpg [karta.pdf] -o natija [--style color|scan] [--name FAMILIYA_ISM]

Kirish: JPG, PNG, WEBP, BMP, TIFF, PDF (1-bet). Hujjat ichidagi matn o'zgartirilmaydi.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageOps

DPI = 300
PAGE_W, PAGE_H = 3508, 2480          # A4 albom, 300 dpi
PASSPORT_H, CARD_H = 2019, 1502      # namunadagi o'lchamlar
PASSPORT_CX, CARD_CX = 0.259, 0.729  # markazlar (sahifa eniga nisbatan)
MAX_SIDE = 3400


def load_image(path: str | Path) -> np.ndarray:
    """Faylni BGR rasm qilib o'qiydi (EXIF burilishi hisobga olinadi)."""
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        pdf = pdfium.PdfDocument(path)
        try:
            page = pdf[0]
            scale = min(DPI / 72, MAX_SIDE / max(page.get_size()))
            # Butun sahifa render qilinadi: ichki rasmni ajratib olsak, matn qatlami yo'qoladi.
            img = page.render(scale=scale).to_pil()
        finally:
            pdf.close()
    else:
        with Image.open(path) as src:
            img = ImageOps.exif_transpose(src)
            img.load()
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


def _is_white_scan(img: np.ndarray) -> bool:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    m = max(4, min(g.shape) // 100)
    border = np.concatenate([g[:m].ravel(), g[-m:].ravel(), g[:, :m].ravel(), g[:, -m:].ravel()])
    return float((border > 225).mean()) > 0.85


def _trim_white(img: np.ndarray, level: int = 232) -> np.ndarray:
    """Oq fondagi skan: hujjat atrofidagi bo'sh joyni kesadi."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    mask = (g < level).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    # "CamScanner" yozuvi turadigan pastki o'ng burchak
    mask[int(h * 0.95):, (0 if level <= 200 else int(w * 0.70)):] = 0
    n, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(mask, np.ones((25, 25), np.uint8)))
    boxes = [stats[i] for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] > w * h * 0.002]
    if not boxes:
        return img
    x0 = max(0, min(b[0] for b in boxes) + 6)
    y0 = max(0, min(b[1] for b in boxes) + 6)
    x1 = min(w, max(b[0] + b[2] for b in boxes) - 6)
    y1 = min(h, max(b[1] + b[3] for b in boxes) - 6)
    return img[y0:y1, x0:x1]


def _order(pts: np.ndarray) -> np.ndarray:
    """Burchaklar tartibi: yuqori-chap, yuqori-o'ng, pastki-o'ng, pastki-chap."""
    c = pts.mean(axis=0)
    pts = pts[np.argsort(np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0]))]
    return np.roll(pts, -int(np.argmin(pts.sum(axis=1))), axis=0).astype(np.float32)


def find_corners(img: np.ndarray) -> np.ndarray | None:
    """Stol ustida olingan suratdan hujjatning 4 burchagini topadi."""
    k = 1000 / max(img.shape[:2])
    small = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    sat = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[..., 1], (5, 5), 0)
    masks = []
    for channel in (gray, sat):
        _, th = cv2.threshold(channel, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        masks += [th, 255 - th]
    masks.append(cv2.dilate(cv2.Canny(gray, 40, 120), np.ones((5, 5), np.uint8)))

    total = small.shape[0] * small.shape[1]
    best, best_score = None, 0.0
    for mask in masks:
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in sorted(contours, key=cv2.contourArea, reverse=True)[:3]:
            hull = cv2.convexHull(c)
            area = cv2.contourArea(hull)
            if not 0.2 * total < area < 0.97 * total:
                continue
            peri = cv2.arcLength(hull, True)
            for eps in (0.015, 0.02, 0.03, 0.05):
                quad = cv2.approxPolyDP(hull, eps * peri, True)
                if len(quad) == 4:
                    # to'rtburchak konturni qanchalik aniq qoplashi + kattaligi
                    fit = min(area, cv2.contourArea(quad)) / max(area, cv2.contourArea(quad))
                    solidity = cv2.contourArea(c) / area
                    score = fit * solidity * (area / total) ** 0.5
                    if score > best_score:
                        best, best_score = quad.reshape(4, 2) / k, score
                    break
    return None if best is None else _order(best.astype(np.float32))


def warp(img: np.ndarray, corners: np.ndarray) -> np.ndarray:
    tl, tr, br, bl = corners
    w = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    h = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    dst = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    matrix = cv2.getPerspectiveTransform(corners, dst)
    return cv2.warpPerspective(img, matrix, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def flatten(img: np.ndarray, corners: np.ndarray | None = None, level: int = 232) -> np.ndarray:
    """Qo'lda berilgan burchaklar > oq skanni kesish > avtomatik burchak topish."""
    if corners is not None:
        return warp(img, _order(np.asarray(corners, dtype=np.float32)))
    if _is_white_scan(img):
        return _trim_white(img, level)
    found = find_corners(img)
    if found is None:
        raise ValueError("Hujjat chegarasi topilmadi. Tekis fonda qayta suratga oling yoki burchaklarni qo'lda belgilang.")
    return warp(img, found)


def enhance(img: np.ndarray, style: str) -> np.ndarray:
    """color: asl ko'rinish; scan: yorug'likni tekislab, biroz tiniqlashtiradi."""
    if style == "color":
        return img
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    light = lab[..., 0]
    small = cv2.resize(light, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    bg = cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
    bg = cv2.resize(cv2.GaussianBlur(bg, (0, 0), 15), (light.shape[1], light.shape[0]))
    lab[..., 0] = cv2.divide(light, bg, scale=245)
    out = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    return cv2.addWeighted(out, 1.4, cv2.GaussianBlur(out, (0, 0), 2), -0.4, 0)


def _fit(img: np.ndarray, height: int, max_width: int) -> np.ndarray:
    k = min(height / img.shape[0], max_width / img.shape[1])
    mode = cv2.INTER_AREA if k < 1 else cv2.INTER_LANCZOS4
    return cv2.resize(img, None, fx=k, fy=k, interpolation=mode)


def _paste(page: np.ndarray, img: np.ndarray, cx: float, border: bool) -> None:
    h, w = img.shape[:2]
    x, y = int(PAGE_W * cx) - w // 2, (PAGE_H - h) // 2
    if border:  # namunadagidek mayin soya va ingichka chiziq
        shadow = np.zeros((PAGE_H, PAGE_W), np.float32)
        shadow[y + 4:y + h + 4, x + 4:x + w + 4] = 1
        shadow = cv2.GaussianBlur(shadow, (0, 0), 7)
        page[:] = (page * (1 - 0.16 * shadow[..., None])).astype(np.uint8)
    page[y:y + h, x:x + w] = img
    if border:
        cv2.rectangle(page, (x, y), (x + w - 1, y + h - 1), (218, 218, 218), 2)


def compose(passport: np.ndarray, card: np.ndarray | None) -> np.ndarray:
    page = np.full((PAGE_H, PAGE_W, 3), 255, np.uint8)
    if card is None:
        _paste(page, _fit(passport, PASSPORT_H, int(PAGE_W * 0.6)), 0.5, False)
        return page
    _paste(page, _fit(passport, PASSPORT_H, int(PAGE_W * 0.45)), PASSPORT_CX, False)
    card = cv2.copyMakeBorder(card, 30, 30, 40, 40, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    _paste(page, _fit(card, CARD_H, int(PAGE_W * 0.42)), CARD_CX, True)
    return page


def _free_path(folder: Path, stem: str) -> Path:
    """Mavjud faylni hech qachon ustidan yozmaydi."""
    path, n = folder / f"{stem}.pdf", 2
    while path.exists():
        path, n = folder / f"{stem}_{n}.pdf", n + 1
    return path


def make_pdf(passport_path, out_dir, card_path=None, name: str | None = None,
             style: str = "color", passport_corners=None, card_corners=None) -> Path:
    passport = enhance(flatten(load_image(passport_path), passport_corners), style)
    card = None
    if card_path:
        card = enhance(flatten(load_image(card_path), card_corners, level=200), style)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = "".join(c for c in (name or Path(passport_path).stem) if c.isalnum() or c in " ._-").strip() or "pasport"
    target = _free_path(out_dir, stem)
    page = compose(passport, card)
    Image.fromarray(cv2.cvtColor(page, cv2.COLOR_BGR2RGB)).save(target, "PDF", resolution=DPI, quality=93)
    return target


def main() -> None:
    ap = argparse.ArgumentParser(description="Pasport -> tekis A4 PDF")
    ap.add_argument("passport")
    ap.add_argument("card", nargs="?")
    ap.add_argument("-o", "--out", default="natija")
    ap.add_argument("--name")
    ap.add_argument("--style", choices=("color", "scan"), default="color")
    a = ap.parse_args()
    print(make_pdf(a.passport, a.out, a.card, a.name, a.style))


if __name__ == "__main__":
    main()
