"""Real fonts for the PDF export. Inter and Montserrat (SIL Open Font License; see backend/assets/fonts/OFL-*.txt) are shipped as
static TTF files and registered with reportlab on first use. A family whose file is missing is simply not registered, and the
export falls back to Helvetica. Word files only name the font (nothing is embedded)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
# family (lower case) -> {(bold): file}; italic falls back to the upright face (no italic files are shipped)
FILES = {"inter": {False: "Inter-Regular.ttf", True: "Inter-Bold.ttf"},
         "montserrat": {False: "Montserrat-Regular.ttf", True: "Montserrat-Bold.ttf"}}
_registered: dict[tuple[str, bool], Optional[str]] = {}


def pdf_font_name(family: str, bold: bool) -> Optional[str]:
    """Registered reportlab name for this family + weight, or None when the font is not available (caller uses Helvetica)."""
    fam = (family or "").strip().lower()
    if fam not in FILES:
        return None
    key = (fam, bold)
    if key in _registered:
        return _registered[key]
    name: Optional[str] = None
    path = FONT_DIR / FILES[fam][bold]
    if path.is_file():
        try:
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
            name = f"{fam.title()}-{'Bold' if bold else 'Regular'}"
            pdfmetrics.registerFont(TTFont(name, str(path)))             # parsed here, so a broken file fails here and not mid-export
        except Exception:      # noqa: BLE001 - a broken font file must never break an export
            name = None
    _registered[key] = name
    return name


def reset_cache() -> None:
    _registered.clear()
