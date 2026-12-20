"""Optional local Tesseract OCR. Never converts unverified text into alarms."""
import os, shutil, subprocess, tempfile, re
from pathlib import Path
from PIL import Image, ImageOps, ImageFilter

Image.MAX_IMAGE_PIXELS = 20_000_000

def find_tesseract():
    return (os.getenv("TESSERACT_CMD") or shutil.which("tesseract") or
            next((str(p) for p in [Path("C:/Program Files/Tesseract-OCR/tesseract.exe"),
                                  Path("C:/Program Files (x86)/Tesseract-OCR/tesseract.exe")] if p.is_file()), None))

def scan_prescription(stream):
    command = find_tesseract()
    if not command:
        raise ValueError("Tesseract OCR is not installed. See README or enter medicine manually.")
    with Image.open(stream) as original:
        if original.format not in ("JPEG","PNG","WEBP","BMP","TIFF"):
            raise ValueError("Upload a JPEG, PNG, WEBP, BMP or TIFF image.")
        if original.width * original.height > 20_000_000:
            raise ValueError("Image is too large.")
        image = ImageOps.autocontrast(ImageOps.exif_transpose(original).convert("L"))
        image.thumbnail((2500,2500))
        image = image.filter(ImageFilter.SHARPEN)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scan.png"
            image.save(path)
            result = subprocess.run([command,str(path),"stdout","--psm","6"], capture_output=True,
                                    text=True,encoding="utf-8",errors="replace",timeout=25,check=True)
    text = result.stdout.strip()[:5000]
    # Show editable candidate chunks only. Do not auto-infer frequency or instructions.
    match = re.search(r"([A-Za-z][A-Za-z\- ]{1,60})\s+(\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml))\b",text,re.I)
    return text, (match.group(1).strip() if match else ""), (match.group(2) if match else "")
