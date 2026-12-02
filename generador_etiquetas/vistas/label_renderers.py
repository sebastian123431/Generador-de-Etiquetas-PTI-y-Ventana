from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Optional

from PIL import Image, ImageDraw, ImageFont


def _font_path(name: str) -> str:
    # DejaVu está presente en la mayoría de Linux.
    base = "/usr/share/fonts/truetype/dejavu"
    return f"{base}/{name}"


@dataclass(frozen=True)
class Fonts:
    regular: str = _font_path("DejaVuSans.ttf")
    bold: str = _font_path("DejaVuSans-Bold.ttf")
    black: str = _font_path("DejaVuSans-Bold.ttf")


FONTS = Fonts()


def _get_font(size_px: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = FONTS.bold if bold else FONTS.regular
    try:
        return ImageFont.truetype(path, size_px)
    except Exception:
        # Fallback total
        return ImageFont.load_default()


def _text_bbox(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont) -> tuple[int, int, int, int]:
    # left, top, right, bottom
    return draw.textbbox((0, 0), text, font=font)


def draw_text(draw: ImageDraw.ImageDraw, text: str, x: float, y: float, size: int, bold: bool = False, fill=0):
    if not text:
        return
    font = _get_font(size, bold=bold)
    draw.text((x, y), text, font=font, fill=fill)


def draw_text_center(draw: ImageDraw.ImageDraw, text: str, center_x: float, y: float, size: int, bold: bool = False, fill=0):
    if not text:
        return
    font = _get_font(size, bold=bold)
    l, t, r, b = _text_bbox(draw, text, font)
    w = r - l
    draw.text((center_x - w / 2, y), text, font=font, fill=fill)


def draw_text_far_right(draw: ImageDraw.ImageDraw, text: str, right_x: float, y: float, size: int, bold: bool = False, fill=0):
    if not text:
        return
    font = _get_font(size, bold=bold)
    l, t, r, b = _text_bbox(draw, text, font)
    w = r - l
    draw.text((right_x - w, y), text, font=font, fill=fill)


def draw_text_fit_centered(
    draw: ImageDraw.ImageDraw,
    text: str,
    center_x: float,
    y: float,
    max_width: float,
    max_size: int,
    min_size: int,
    bold: bool = True,
    fill=0,
):
    if not text:
        return
    for size in range(max_size, min_size - 1, -1):
        font = _get_font(size, bold=bold)
        l, t, r, b = _text_bbox(draw, text, font)
        w = r - l
        if w <= max_width:
            draw_text_center(draw, text, center_x, y, size, bold=bold, fill=fill)
            return
    draw_text_center(draw, text, center_x, y, min_size, bold=bold, fill=fill)


def _split_recibidor_lines(recibidor: str) -> list[str]:
    s = (recibidor or "").strip()
    if not s:
        return []
    # Copiamos la lógica “simple” del WinForms: preferir '_' si existe, si no espacios.
    if "_" in s:
        parts = [p for p in s.split("_") if p]
    elif "X" in s and len(s.split("X")) <= 3:
        parts = [p for p in s.split("X") if p]
    else:
        parts = [p for p in s.split() if p]

    # Unimos en máximo 3 líneas, intentando no dejar palabras sueltas.
    if len(parts) <= 3:
        return parts
    lines: list[str] = []
    buf: list[str] = []
    for p in parts:
        buf.append(p)
        if len(lines) < 2 and len(" ".join(buf)) >= 18:
            lines.append(" ".join(buf))
            buf = []
    if buf:
        lines.append(" ".join(buf))
    return lines[:3]


def render_pti_label(data: dict) -> Image.Image:
    """Etiqueta PTI basada en el layout del WinForms (640x520 px)."""
    W, H = 640, 520
    img = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)

    # ===== líneas/bloques =====
    # Voice pick box
    d.rectangle([481, 393, 620, 456], fill=(0, 0, 0, 255))

    # pack date box
    d.rectangle([481, 358, 620, 359], fill=(0, 0, 0, 255))
    d.rectangle([481, 388, 620, 389], fill=(0, 0, 0, 255))
    d.rectangle([481, 358, 482, 389], fill=(0, 0, 0, 255))
    d.rectangle([619, 358, 620, 389], fill=(0, 0, 0, 255))

    # división central
    d.rectangle([296, 274, 297, 462], fill=(0, 0, 0, 255))

    # tabla
    d.rectangle([21, 194, 22, 275], fill=(0, 0, 0, 255))
    d.rectangle([106, 194, 107, 275], fill=(0, 0, 0, 255))
    d.rectangle([461, 194, 462, 275], fill=(0, 0, 0, 255))
    d.rectangle([619, 194, 620, 275], fill=(0, 0, 0, 255))
    d.rectangle([21, 194, 619, 195], fill=(0, 0, 0, 255))
    d.rectangle([21, 221, 619, 222], fill=(0, 0, 0, 255))
    d.rectangle([21, 248, 619, 249], fill=(0, 0, 0, 255))
    d.rectangle([21, 274, 619, 275], fill=(0, 0, 0, 255))

    # línea superior footer
    d.rectangle([21, 461, 619, 462], fill=(0, 0, 0, 255))

    # ===== placeholders barcodes =====
    d.rectangle([78, 8, 78 + 484, 8 + 55], outline=(0, 0, 0, 255), width=2)
    draw_text_center(d, "(GS1 CODE128)", 320, 26, 14, bold=True)

    # ===== textos =====
    gtin = (data.get("gtin") or "").strip()
    lot = (data.get("lot") or "").strip()
    fecha_yymmdd = (data.get("fecha_yymmdd") or "").strip()

    gs1_human = ""
    if gtin and fecha_yymmdd and lot:
        gs1_human = f"(01){gtin}(13){fecha_yymmdd}(10){lot}"
    draw_text_center(d, gs1_human, 320, 72, 18, bold=True)

    especie = (data.get("especie") or "").strip()
    variedad_imprime = (data.get("variedad_imprime") or "").strip().replace("_", " ")
    peso = (data.get("peso") or "").strip()
    draw_text_fit_centered(d, especie, 320, 90, 600, 34, 24, bold=True)
    draw_text_fit_centered(d, variedad_imprime, 320, 126, 560, 32, 22, bold=True)
    draw_text_fit_centered(d, f"Net weight when packed: {peso}", 320, 164, 560, 24, 17, bold=False)

    # tabla labels
    draw_text(d, "Grower", 25, 199, 20, bold=False)
    draw_text(d, "Packing", 25, 226, 20, bold=False)
    draw_text(d, "SdP", 25, 253, 20, bold=False)

    location = (data.get("location") or "").strip()
    draw_text_center(d, location, 282, 199, 20, bold=True)
    draw_text_center(d, location, 282, 226, 20, bold=True)
    draw_text_center(d, location, 282, 253, 20, bold=True)

    csg = (data.get("csg") or "").strip()
    csp = (data.get("csp") or "").strip()
    sdp = (data.get("sdp") or "").strip()
    draw_text_center(d, f"CSG:{csg}", 539, 196, 22, bold=True)
    draw_text_center(d, f"CSP:{csp}", 539, 223, 22, bold=True)
    draw_text_center(d, f"SdP: {sdp}", 539, 250, 22, bold=True)

    calibre = (data.get("calibre") or "").strip()
    tipo_embalaje = (data.get("tipo_embalaje") or "").strip()
    fecha_agricola = (data.get("fecha_agricola") or "").strip()
    lote = (data.get("lote") or "").strip()
    linea = (data.get("linea") or "").strip()

    draw_text(d, "Produce of Chile", 20, 282, 30, bold=True)
    draw_text(d, f"Size:{calibre} / {tipo_embalaje}", 20, 318, 26, bold=True)

    draw_text_far_right(d, f"{fecha_agricola} / {lote}{linea}", 618, 278, 28, bold=True)
    draw_text_far_right(d, (data.get("cat") or "Cat 1 / US #1"), 610, 314, 20, bold=True)

    pack_date = (data.get("pack_date") or "").strip()
    draw_text_center(d, "Pack Date", 550, 335, 16, bold=True)
    draw_text_center(d, pack_date, 550, 360, 18, bold=True)

    ggn = (data.get("ggn") or "").strip()
    gln = (data.get("gln") or "").strip()
    draw_text(d, ggn, 20, 352, 22, bold=False)
    draw_text(d, gln, 20, 380, 22, bold=False)

    draw_text(d, "TREATED WITH SULFUR", 20, 404, 13, bold=True)
    draw_text(d, "DIOXIDE FOR FUNGICIDE USE", 20, 421, 13, bold=True)
    draw_text(d, "www.atacamagrapes.cl", 20, 435, 20, bold=False)

    if not data.get("omitir_codigo_bolsa") and (data.get("tipo_embalaje") or "").strip().upper() != "GRANEL":
        plu = (data.get("plu") or "").strip()
        plu_center_x = 382
        plu_bar_y = 375
        plu_bar_w, plu_bar_h = 120, 52
        titulo_plu = data.get("titulo_plu", f"PLU #{plu}")
        if titulo_plu:
            draw_text_center(d, titulo_plu, plu_center_x, plu_bar_y - 24, 22, bold=True)
        d.rectangle(
            [plu_center_x - plu_bar_w // 2, plu_bar_y, plu_center_x + plu_bar_w // 2, plu_bar_y + plu_bar_h],
            outline=(0, 0, 0, 255),
            width=2,
        )
        bag_code = (data.get("cod_bolsa") or "").strip()
        if bag_code:
            draw_text_center(d, bag_code, plu_center_x, plu_bar_y + plu_bar_h + 6, 19, bold=False)

    # Voice pick code
    vp = (data.get("voice_pick") or "0000").strip().zfill(4)
    vp1, vp2 = vp[:2], vp[2:]
    draw_text_center(d, vp1, 523, 402, 34, bold=True, fill=(255, 255, 255, 255))
    draw_text_center(d, vp2, 578, 394, 58, bold=True, fill=(255, 255, 255, 255))

    # footer
    draw_text_center(d, "EXPORTED BY FRUTICOLA Y EXPORTADORA ATACAMA LIMITADA", 320, 468, 17, bold=True)
    draw_text_center(
        d,
        "Santiago  -  Chile  -  Phone:(56-2)25696000  -  Email:atc@atacamagrapes.cl",
        320,
        488,
        13,
        bold=True,
    )

    return img


def render_ventana_uva_label(data: dict) -> Image.Image:
    """Etiqueta ventana uvas (1600x800 px) basada en frm_generadorVentana.cs."""
    W, H = 1600, 800
    img = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)

    # tabla (líneas) - versión rápida
    hx, hwidth = 391, 927 - 391 + 1
    d.rectangle([hx, 201, hx + hwidth, 202], fill=(0, 0, 0, 255))
    d.rectangle([hx, 251, hx + hwidth, 252], fill=(0, 0, 0, 255))
    d.rectangle([hx, 301, hx + hwidth, 302], fill=(0, 0, 0, 255))

    has_sdp = bool((data.get("sdp") or "").strip())
    if has_sdp:
        d.rectangle([hx, 351, hx + hwidth, 352], fill=(0, 0, 0, 255))
        d.rectangle([391, 304, 392, 352], fill=(0, 0, 0, 255))
        d.rectangle([736, 304, 737, 352], fill=(0, 0, 0, 255))
        d.rectangle([926, 304, 927, 352], fill=(0, 0, 0, 255))

    d.rectangle([391, 201, 392, 302], fill=(0, 0, 0, 255))
    d.rectangle([736, 201, 737, 302], fill=(0, 0, 0, 255))
    d.rectangle([926, 201, 927, 302], fill=(0, 0, 0, 255))

    # calibre grande
    calibre = (data.get("calibre") or "").strip()
    calibre_size = 120 if len(calibre) <= 3 else 80
    draw_text_center(d, calibre, 190, 110, calibre_size, bold=True)

    pallets = (data.get("cantidad_cajas") or "").strip()
    draw_text_center(d, pallets, 190, 450, 160, bold=False)

    # variedad imprime en caja
    variety = (data.get("variedad_imprime") or "").strip().replace("_", " ")
    # Ajuste aproximado dentro del rect
    rect = (1080, 40, 1080 + 400, 40 + 260)
    # probamos tamaños
    for size in [120, 100, 80, 72, 64, 56, 48, 40, 32, 28, 24, 20, 16, 14, 12]:
        font = _get_font(size, bold=True)
        # medimos con wrap simple por ancho
        # PIL no tiene wrap automático; lo simulamos por palabras
        words = variety.split()
        lines: list[str] = []
        cur: list[str] = []
        max_w = rect[2] - rect[0] - 10
        for w in words:
            test = (" ".join(cur + [w])).strip()
            if not test:
                continue
            l, t, r, b = _text_bbox(d, test, font)
            if (r - l) <= max_w:
                cur.append(w)
            else:
                if cur:
                    lines.append(" ".join(cur))
                cur = [w]
        if cur:
            lines.append(" ".join(cur))
        line_h = _text_bbox(d, "Ay", font)[3]
        total_h = line_h * len(lines)
        if total_h <= (rect[3] - rect[1] - 10):
            # dibujar centrado
            y0 = rect[1] + ((rect[3] - rect[1]) - total_h) / 2
            for i, line in enumerate(lines):
                draw_text_center(d, line, (rect[0] + rect[2]) / 2, y0 + i * line_h, size, bold=True)
            break

    # headers tabla
    draw_text_center(d, "Province and Township", 570, 215, 22, bold=False)
    draw_text_center(d, "Code", 830, 215, 22, bold=False)

    # recibidor (hasta 3 líneas)
    recibidor = (data.get("recibidor") or "").strip()
    rec_lines = _split_recibidor_lines(recibidor)
    y_map = [520, 550, 650]
    for i, line in enumerate(rec_lines[:3]):
        draw_text_fit_centered(d, line.replace("_", " "), 670, y_map[i], 400, 68, 20, bold=True)

    # CSG/CSP/location
    productor_csg = (data.get("csg") or "").strip()
    packing_csp = (data.get("csp") or "").strip()
    loc_packing = (data.get("location_packing") or "").strip()
    loc_productor = (data.get("location_productor") or loc_packing).strip()

    draw_text_center(d, f"CSG {productor_csg}", 832, 260, 22, bold=True)
    draw_text_center(d, f"CSP {packing_csp}", 832, 210, 22, bold=True)
    draw_text_center(d, loc_packing, 563, 215, 17, bold=True)
    draw_text_center(d, loc_productor, 563, 265, 17, bold=True)

    sdp = (data.get("sdp") or "").strip()
    if has_sdp:
        draw_text_center(d, loc_productor, 563, 315, 17, bold=True)
        draw_text_center(d, f"SdP {sdp}", 832, 310, 22, bold=True)

    fecha = (data.get("fecha_agricola") or "").strip()
    lote = (data.get("lote") or "").strip()
    linea = (data.get("linea") or "").strip()
    tipo_embalaje = (data.get("tipo_embalaje") or "").strip()
    draw_text(d, f"DATE: {fecha}", 380, 95, 34, bold=True)
    draw_text(d, f"LOTE: {lote}{linea}", 380, 145, 34, bold=True)
    draw_text(d, "INNER PACK:", 380, 45, 34, bold=True)
    draw_text(d, tipo_embalaje, 685, 36, 44, bold=True)

    return img


def render_ventana_citricos_label(data: dict) -> Image.Image:
    """Etiqueta ventana cítricos (1600x800 px) basada en frm_generadorVentana_Citricos.cs."""
    W, H = 1600, 800
    img = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)

    # tabla (líneas)
    d.rectangle([391, 211, 927, 212], fill=(0, 0, 0, 255))
    d.rectangle([391, 251, 927, 252], fill=(0, 0, 0, 255))
    d.rectangle([391, 301, 927, 302], fill=(0, 0, 0, 255))
    d.rectangle([391, 351, 927, 352], fill=(0, 0, 0, 255))
    d.rectangle([391, 211, 392, 352], fill=(0, 0, 0, 255))
    d.rectangle([736, 211, 737, 352], fill=(0, 0, 0, 255))
    d.rectangle([926, 211, 927, 352], fill=(0, 0, 0, 255))

    calibre = (data.get("calibre") or "").strip()
    calibre_size = 120 if len(calibre) <= 3 else 80
    draw_text_center(d, calibre, 190, 110, calibre_size, bold=True)

    pallets = (data.get("cantidad_cajas") or "").strip()
    draw_text_center(d, pallets, 190, 450, 160, bold=False)

    # numero_interno (si existe)
    numero_interno = (data.get("numero_interno") or "").strip()
    if numero_interno:
        draw_text_center(d, numero_interno, 1400, 120, 160, bold=True)

    draw_text_center(d, "Province and Township", 570, 215, 22, bold=False)
    draw_text_center(d, "Code", 830, 215, 22, bold=False)

    recibidor = (data.get("recibidor") or "").strip()
    rec_lines = _split_recibidor_lines(recibidor)
    y_map = [520, 550, 650]
    for i, line in enumerate(rec_lines[:3]):
        draw_text_fit_centered(d, line.replace("_", " "), 670, y_map[i], 400, 68, 20, bold=True)

    csg = (data.get("csg") or "").strip()
    if csg:
        draw_text_center(d, f"CSG {csg}", 832, 260, 22, bold=True)
    csp = (data.get("csp") or "").strip()
    draw_text_center(d, f"CSP {csp}", 832, 310, 22, bold=True)

    loc = (data.get("location") or "").strip()
    draw_text_center(d, loc, 563, 265, 17, bold=True)
    draw_text_center(d, loc, 563, 315, 17, bold=True)

    fecha = (data.get("fecha_agricola") or "").strip()
    lote = (data.get("lote") or "").strip()
    tipo_embalaje = (data.get("tipo_embalaje") or "").strip()
    draw_text(d, f"DATE: {fecha}", 380, 95, 34, bold=True)
    draw_text(d, f"LOTE: {lote}", 380, 145, 34, bold=True)
    draw_text(d, f"INNER PACK: {tipo_embalaje}", 380, 45, 34, bold=True)

    return img
