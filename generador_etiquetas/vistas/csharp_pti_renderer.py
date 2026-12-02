"""Ejecuta el motor de dibujo de etiquetas C# sin abrir ventanas."""
import json
import logging
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from django.conf import settings

logger = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0


def get_pti_renderer_executable() -> Optional[str]:
    """
    Resuelve y verifica la existencia del ejecutable oficial de renderizado C#.
    
    Reglas de resolución:
    1. Si settings.PTI_RENDERER_EXE está configurado explícitamente:
       - Si existe en disco, retorna la ruta normalizada.
       - Si NO existe, retorna None (no hace fall-through a binarios por defecto),
         permitiendo activar el fallback a Pillow de manera intencional en tests y producción.
    2. Si settings.PTI_RENDERER_EXE NO está configurado:
       - Prioridad 1: Motor C# autocontenido local en Django (BASE_DIR / 'csharp_engine').
       - Prioridad 2: Ruta externa de desarrollo (BASE_DIR.parent / 'generador de etiquetas').
       - Prioridad 3: Subcarpeta alternativa local (BASE_DIR / 'motor_pti').
    """
    configured_exe = getattr(settings, 'PTI_RENDERER_EXE', None)
    if configured_exe:
        configured_path = Path(configured_exe)
        if configured_path.is_file():
            return str(configured_path.resolve())
        return None

    base_dir = Path(settings.BASE_DIR)

    # 1. Motor autocontenido local en Django (csharp_engine)
    local_candidates = [
        base_dir / 'csharp_engine' / 'bin' / 'Debug' / 'Generador de Etiquetas PTI y Ventana.exe',
        base_dir / 'csharp_engine' / 'Generador de Etiquetas PTI y Ventana.exe',
        base_dir / 'csharp_engine' / 'bin' / 'Release' / 'Generador de Etiquetas PTI y Ventana.exe',
    ]
    for candidate in local_candidates:
        if candidate.is_file():
            return str(candidate.resolve())

    # 2. Ruta externa de desarrollo
    external_candidates = [
        base_dir.parent / 'generador de etiquetas' / 'bin' / 'Debug' / 'Generador de Etiquetas PTI y Ventana.exe',
        base_dir.parent / 'generador de etiquetas' / 'bin' / 'Release' / 'Generador de Etiquetas PTI y Ventana.exe',
    ]
    for candidate in external_candidates:
        if candidate.is_file():
            return str(candidate.resolve())

    # 3. Fallback alternativo local motor_pti
    legacy_candidate = base_dir / 'motor_pti' / 'bin' / 'MotorPti.exe'
    if legacy_candidate.is_file():
        return str(legacy_candidate.resolve())

    return None


def build_csharp_pti_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normaliza y formatea el diccionario de datos de Django para el motor C#.
    Asegura los 18 campos requeridos y valores predeterminados seguros.
    """
    gtin = str(data.get('gtin') or '').strip()
    fecha_yymmdd = str(data.get('fecha_yymmdd') or '').strip()
    pack_date = str(data.get('pack_date') or data.get('fecha_pti') or '').strip()
    fecha_agricola = str(data.get('fecha_agricola') or '').strip()
    lote = str(data.get('lote') or '').strip()
    linea = str(data.get('linea') or '').strip()
    lot = str(data.get('lot') or '').strip()

    csg = str(data.get('csg') or '').strip()
    csp_val = data.get('csp')
    try:
        csp = int(csp_val) if csp_val not in (None, '') else None
    except (ValueError, TypeError):
        csp = None

    sdp = str(data.get('sdp') or '').strip()
    calibre = str(data.get('calibre') or '').strip()
    embalaje = str(data.get('tipo_embalaje') or data.get('embalaje') or 'CLAMSHELL').strip()
    peso = str(data.get('peso') or '').strip()
    especie = str(data.get('especie') or '').strip()
    variedad = str(data.get('variedad_imprime') or data.get('variedad') or '').strip()
    ubicacion = str(data.get('location') or data.get('ubicacion') or '').strip()
    ggn = str(data.get('ggn') or '').strip()
    gln = str(data.get('gln') or '').strip()

    # Códigos de barra y PLU
    cod_bolsa = str(data.get('cod_bolsa') or data.get('codigo_bolsa') or '').strip()
    if not cod_bolsa:
        cod_bolsa = '0000000000000'

    raw_plu = str(data.get('titulo_plu', data.get('plu')) or '').strip()
    if raw_plu:
        titulo_plu = raw_plu if raw_plu.upper().startswith('PLU') else f"PLU #{raw_plu}"
    else:
        titulo_plu = ''

    # GS1 y fecha legible
    gs1 = str(data.get('gs1') or '').strip()
    if not gs1 and gtin:
        gs1 = f"01{gtin}13{fecha_yymmdd}10{lot}"

    gs1_legible = str(data.get('gs1_legible') or '').strip()
    if not gs1_legible and gtin:
        gs1_legible = f"(01){gtin}(13){fecha_yymmdd}(10){lot}"

    fecha_lote = str(data.get('fecha_lote') or '').strip()
    if not fecha_lote and fecha_agricola:
        fecha_lote = f"{fecha_agricola} / {lote}{linea}".strip()

    voice = str(data.get('voice_pick') or data.get('voice') or '').strip()
    if len(voice) < 4:
        voice = voice.ljust(4, '0')

    return {
        'gs1': gs1,
        'gs1_legible': gs1_legible,
        'es_gs1': data.get('es_gs1', not gtin.endswith('K')),
        'especie': especie,
        'variedad': variedad,
        'peso': peso,
        'ubicacion': ubicacion,
        'csg': csg,
        'csp': csp,
        'sdp': sdp,
        'calibre': calibre,
        'embalaje': embalaje,
        'ggn': ggn,
        'gln': gln,
        'fecha_lote': fecha_lote,
        'fecha_pti': pack_date,
        'codigo_bolsa': cod_bolsa,
        **({'omitir_codigo_bolsa': True} if data.get('omitir_codigo_bolsa') else {}),
        'titulo_plu': titulo_plu,
        'voice': voice,
        # Metadatos auxiliares
        'gtin': gtin,
        'fecha_agricola': fecha_agricola,
        'fecha_yymmdd': fecha_yymmdd,
        'lot': lot,
        'lote': lote,
        'linea': linea,
    }


def render_pti_csharp(data: Dict[str, Any]) -> Optional[bytes]:
    """
    Renderiza la etiqueta PTI utilizando el motor C# desatendido.
    
    Retorna los bytes PNG en caso de éxito.
    Retorna None en cualquier caso de error (timeout, ejecutable ausente, excepción),
    permitiendo a la vista invocar limpiamente el fallback a Pillow sin interrumpir la operación.
    """
    exe_path = get_pti_renderer_executable()
    if not exe_path:
        logger.warning("Renderizador C# PTI no disponible o ruta inválida. Usando fallback.")
        return None

    try:
        payload = build_csharp_pti_payload(data)
    except Exception as error:
        logger.warning("No se pudo preparar el pedido de etiqueta PTI: %s", error)
        return None
    return _renderizar_png(exe_path, '--render-pti', payload)


def render_ventana_csharp(data: Dict[str, Any], *, citrico: bool = False) -> Optional[bytes]:
    exe_path = Path(settings.VENTANA_RENDERER_EXE)
    if not exe_path.is_file():
        logger.warning("Renderizador C# de Ventana no disponible: %s", exe_path)
        return None

    comando = '--render-ventana-citrico' if citrico else '--render-ventana-uva'
    return _renderizar_png(str(exe_path.resolve()), comando, data)


def _renderizar_png(exe_path: str, comando: str, payload: Dict[str, Any]) -> Optional[bytes]:
    timeout_seconds = getattr(settings, 'PTI_RENDERER_TIMEOUT', 5.0)

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_json_path = os.path.join(tmp_dir, "datos.json")
            output_png_path = os.path.join(tmp_dir, "etiqueta.png")

            with open(input_json_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)

            cmd = [
                exe_path,
                comando,
                input_json_path,
                output_png_path
            ]

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                creationflags=CREATE_NO_WINDOW
            )

            if result.returncode != 0:
                logger.warning(
                    "El motor C# (%s) terminó con código %s. Stderr: %s. Stdout: %s",
                    comando,
                    result.returncode,
                    result.stderr.strip() if result.stderr else "",
                    result.stdout.strip() if result.stdout else ""
                )
                return None

            if not os.path.isfile(output_png_path) or os.path.getsize(output_png_path) == 0:
                logger.warning("El motor C# finalizó con éxito pero no generó la imagen PNG en '%s'.", output_png_path)
                return None

            with open(output_png_path, "rb") as f:
                png_bytes = f.read()

            # Verificar cabecera PNG oficial
            if png_bytes.startswith(b'\x89PNG'):
                return png_bytes

            logger.warning("El archivo generado por C# no contiene una cabecera PNG válida.")
            return None

    except subprocess.TimeoutExpired:
        logger.warning("Timeout al ejecutar el renderizador C# (%s, > %s s).", comando, timeout_seconds)
        return None
    except Exception as ex:
        logger.warning("Excepción al ejecutar el motor C# (%s): %s", comando, ex)
        return None
