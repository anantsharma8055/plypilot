"""Generates the five demo inputs in demo/cases/.

Run: uv run python demo/make_cases.py
Each binary input gets a .txt sidecar with what a person reads/hears in it;
offline mode uses that sidecar, SIE mode reads the file itself.
Replace these with real (anonymised) customer messages before the final demo.
"""
from __future__ import annotations

import json
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).parent / "cases"
OUT.mkdir(exist_ok=True)

CHIT = """Ramesh mistri - Sharma ji kitchen
18mm BWP Kalptru
shutter 720x450 - 6 nos
side 720x560 - 4 nos
bottom 860x560 - 2 nos
shelf 860x540 - 2 nos
drawer front 860x180 - 3 nos
6mm BWP Kalptru
back 860x720 - 2 nos
patti white, soft close kabza"""

VOICE = "वर्मा जी बोल रहा हूँ. भैया, कलपतरु मरीन, बारह एमएम के, पांच शीट. और सॉफ्ट क्लोज कब्जा, बीस पीस भेज दो"

PO_LINES = [
    ("18mm Commercial MR Shaktiman 8x4", 20, "sheets"),
    ("12mm BWR Kalpataru 8x4", 8, "sheets"),
    ("18mm BWP Shaktiman 8x4", 10, "sheets"),
    ("Edge band white 22mm", 100, "m"),
    ("Telescopic channel 18 inch", 10, "pair"),
]

WHATSAPP_AMBIGUOUS = "Bhai 18mm commercial ke 10 sheet bhej dena kal tak"
WHATSAPP_HOLD = "सलीम भाई: 18mm शक्तिमान कमर्शियल 15 शीट और 6mm सागर कमर्शियल 10 शीट चाहिए"


def make_chit(path: Path) -> None:
    W, H = 1100, 1250
    img = Image.new("RGB", (W, H), (250, 246, 232))
    d = ImageDraw.Draw(img)
    for y in range(140, H, 72):
        d.line([(40, y), (W - 40, y)], fill=(170, 195, 225), width=2)
    d.line([(110, 0), (110, H)], fill=(225, 150, 150), width=2)
    font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf", 46)
    rnd = random.Random(7)
    y = 82
    for line in CHIT.splitlines():
        d.text((135 + rnd.randint(-6, 10), y + rnd.randint(-5, 5)), line, font=font, fill=(25, 35, 110))
        y += 72 if line else 30
    img = img.rotate(-1.6, expand=False, fillcolor=(250, 246, 232))
    img.save(path, quality=88)


def make_voice(path: Path) -> None:
    aiff = path.with_suffix(".aiff")
    subprocess.run(["say", "-v", "Lekha", "-r", "150", "-o", str(aiff), VOICE], check=True)
    subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", str(aiff), str(path)], check=True)
    aiff.unlink()


def make_po(path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, h - 60, "SHREE INTERIORS - PURCHASE ORDER")
    c.setFont("Helvetica", 10)
    c.drawString(50, h - 80, "PO No: SI/2026/1187    Date: 05-12-2026    Site: Bandra 3BHK fit-out")
    c.drawString(50, h - 95, "Customer: Shree Interiors")
    y = h - 135
    c.setFont("Helvetica-Bold", 10)
    for x, t in [(50, "S.No"), (90, "Description"), (380, "Qty"), (430, "Unit")]:
        c.drawString(x, y, t)
    c.setFont("Helvetica", 10)
    for i, (desc, qty, unit) in enumerate(PO_LINES, 1):
        y -= 20
        c.drawString(50, y, str(i))
        c.drawString(90, y, desc)
        c.drawString(380, y, str(qty))
        c.drawString(430, y, unit)
    c.drawString(50, y - 40, "Delivery: by 10-12-2026. Payment as per credit terms.")
    c.save()


def main() -> None:
    make_chit(OUT / "1_cutlist_chit.jpg")
    (OUT / "1_cutlist_chit.jpg.txt").write_text(CHIT)
    make_voice(OUT / "2_voice_note_hindi.m4a")
    (OUT / "2_voice_note_hindi.m4a.txt").write_text(VOICE)
    make_po(OUT / "3_purchase_order.pdf")
    (OUT / "4_whatsapp_ambiguous.txt").write_text(WHATSAPP_AMBIGUOUS)
    (OUT / "5_whatsapp_credit_hold.txt").write_text(WHATSAPP_HOLD)
    manifest = [
        {"file": "1_cutlist_chit.jpg", "customer_id": "C001", "format": "photo", "language": "hi-Latn",
         "shows": "handwritten cut list -> sheet layout -> BOM -> quote; messy brand 'Kalptru'", "expect": "ready_for_approval"},
        {"file": "2_voice_note_hindi.m4a", "customer_id": "C005", "format": "voice", "language": "hi",
         "shows": "Hindi voice note; misspoken brand matched", "expect": "ready_for_approval"},
        {"file": "3_purchase_order.pdf", "customer_id": "C002", "format": "pdf", "language": "en",
         "shows": "PDF PO; one line short on stock -> partial with substitute", "expect": "partial"},
        {"file": "4_whatsapp_ambiguous.txt", "customer_id": "C005", "format": "text", "language": "hi-Latn",
         "shows": "'18mm commercial' fits 3 brands -> asks instead of guessing", "expect": "needs_clarification"},
        {"file": "5_whatsapp_credit_hold.txt", "customer_id": "C003", "format": "text", "language": "hi",
         "shows": "bill 47 days overdue -> held by credit rule, Hindi reply", "expect": "hold"},
    ]
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print("wrote", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
