"""Registro dos relatórios e geração do PDF (SQL + layout RPX)."""
import datetime as dt
import io
from pathlib import Path

from PIL import Image
from pypdf import PdfWriter, PdfReader

import db
from rpx_engine import render_pdf, header_overrides

BASE = Path(__file__).parent
REPORTS = {
    "153": "Medições a Receber · 153",
    "155": "Medições a Receber · 155",
    "275": "Medições a Receber · 275",
    "276": "Medições a Receber · 276",
}


# Relatórios da ANAX usam o logo da ANAX no lugar do logo da LCM gravado no RPX.
LOGO_POR_RELATORIO = {"275": "logo_anax.png", "276": "logo_anax.png"}


def _logos(rid: str) -> dict:
    nome = LOGO_POR_RELATORIO.get(rid)
    if not nome:
        return {}
    return {"IMAGELOGOTIPO": Image.open(BASE / "assets" / nome).convert("RGB")}


def generate(rid: str, dataini: dt.date, items: list[dict], user: str) -> tuple[bytes, int]:
    rows = db.run_report(rid, dataini, items)
    if not rows:
        return b"", 0
    pdf = render_pdf(str(BASE / "rpx" / f"{rid}.rpx"), rows,
                     overrides=header_overrides(user), title=f"Relatório {rid}",
                     logos=_logos(rid))
    return pdf, len(rows)


def merge(pdfs: list[bytes]) -> bytes:
    w = PdfWriter()
    for p in pdfs:
        for pg in PdfReader(io.BytesIO(p)).pages:
            w.add_page(pg)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()
