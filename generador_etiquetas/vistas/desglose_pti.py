from .csharp_pti_renderer import build_csharp_pti_payload


def desglose_pti(data):
    """Explica los mismos valores que recibe el motor de la imagen de práctica."""
    etiqueta = build_csharp_pti_payload(data)
    granel = etiqueta['embalaje'].upper() == 'GRANEL'
    bolsa = etiqueta['codigo_bolsa']
    origen = data.get('origen_bolsa')
    if granel:
        bolsa = 'No se muestra'
        origen_bolsa = 'El formato GRANEL omite la barra inferior.'
    elif origen == 'faltante':
        bolsa = 'Pendiente'
        origen_bolsa = 'Registra un código de bolsa para esta selección.'
    elif origen == 'variedad':
        origen_bolsa = 'Código configurado para este GTIN, el embalaje y la Variedad Imprime.'
    elif origen == 'embalaje':
        origen_bolsa = 'Código configurado para todas las variedades de este GTIN que usan el embalaje.'
    elif data['cod_bolsa_registrado'].strip('0'):
        origen_bolsa = 'Sale del campo Código de bolsa habitual del GTIN elegido.'
    elif bolsa.strip('0'):
        origen_bolsa = 'Se obtuvo del GTIN o del PLU porque el registro no tenía código de bolsa.'
    else:
        origen_bolsa = 'El formato muestra ceros cuando no tiene un código de bolsa disponible.'

    plu = etiqueta['titulo_plu'] if not granel else ''
    if plu:
        origen_plu = 'Sale del campo PLU.' if data['plu_registrado'] else 'Se obtuvo de los últimos dígitos del código de bolsa.'
    else:
        origen_plu = 'GRANEL omite este bloque.' if granel else 'Es Peso Fijo oculta el texto PLU.'

    zonas = (
        ('gs1', 'Barra superior de la etiqueta', (
            ('(01) GTIN', etiqueta['gtin'], 'Identifica la presentación. Elige el GTIN que indica la pauta para la variedad y el tipo de peso.'),
            ('(13) Fecha de embalaje', etiqueta['fecha_yymmdd'], 'El programa convierte la fecha agrícola a año, mes y día (AAMMDD) según la temporada activa.'),
            ('(10) Código de lote', etiqueta['lot'], 'El programa junta el CSG del productor, el código interno de la variedad impresa y el lote.'),
            ('Código de productor', etiqueta['csg'], f"Sale de la ficha del productor elegido, {data['productor']}."),
            ('Código interno de variedad', data['var_interno'], 'Es el número que aparece antes del nombre en Variedad Imprime.'),
            ('Lote', etiqueta['lote'], 'Elige el lote de la tarja con sus ceros iniciales.'),
            ('Texto bajo la barra', etiqueta['gs1_legible'], 'Muestra juntos el GTIN, la fecha de embalaje y el código de lote.'),
        )),
        ('producto', 'Variedad y peso', (
            ('Especie y color', etiqueta['especie'], 'La descripción de la fruta sale del campo Color de esta selección.'),
            ('Variedad Imprime', etiqueta['variedad'], f"Es el nombre que se imprime para la variedad {data['variedad_cosechada']}."),
            ('Peso de embalaje', etiqueta['peso'], 'Es el peso neto de la fruta al embalar. Elígelo según la pauta.'),
        )),
        ('trazabilidad', 'Códigos de origen', (
            ('Región, provincia y comuna', etiqueta['ubicacion'], data['origen_ubicacion']),
            ('CSG · Productor', etiqueta['csg'], data['productor']),
            ('CSP · Packing', etiqueta['csp'], f"Sale de {data['packing']}. El sector que ves en la lista es {data['codigo_sector'] or '—'}."),
            ('SdP', etiqueta['sdp'], 'Es el código del sitio de producción. Si aparecen dos, elige el que corresponda a la fruta de la línea.'),
        )),
        ('formato', 'Formato y lote', (
            ('Calibre', etiqueta['calibre'], 'Es el tamaño de la fruta. Elige el Calibre (SAG) que indica la pauta.'),
            ('Tipo de embalaje', etiqueta['embalaje'], 'Es el código del envase o de la forma de embalar que indica la pauta.'),
            ('Fecha agrícola / Lote y línea', etiqueta['fecha_lote'], f"Une la fecha digitada, el lote {etiqueta['lote']} y la línea {etiqueta['linea']}."),
            ('Categoría', 'Cat 1 / US #1', f"Este formato muestra esa categoría. En el formulario, CAT (SAG) está en «{data['cat']}»."),
        )),
        ('identificacion', 'GGN, GLN y origen', (
            ('GGN', etiqueta['ggn'].removeprefix('GGN: '), data['origen_ggn']),
            ('GLN', etiqueta['gln'].removeprefix('GLN: '), data['origen_gln']),
            ('Origen', 'Produce of Chile', 'Texto del formato que indica el país.'),
            ('Tratamiento', 'Treated with sulfur dioxide for fungicide use', 'Texto del formato sobre el tratamiento.'),
        )),
        ('bolsa', 'PLU y bolsa', (
            ('PLU', plu or 'No se muestra', origen_plu),
            ('Código de bolsa', bolsa, origen_bolsa),
        )),
        ('fecha-voz', 'Fecha y Voice Pick', (
            ('Pack Date', etiqueta['fecha_pti'], 'Es la fecha de embalaje con el mes en inglés. Así se muestra la «Fecha Walmart» de la etiqueta de ejemplo.'),
            ('Voice Pick Code', etiqueta['voice'], 'Se calcula a partir del GTIN y el código de lote (10). La etiqueta muestra los dos últimos dígitos en grande.'),
        )),
        ('exportador', 'Exportador', (
            ('Empresa', 'Frutícola y Exportadora Atacama Limitada', 'Nombre que trae el formato.'),
            ('Contacto', 'Santiago, Chile · (56-2)25696000 · atc@atacamagrapes.cl', 'Datos de contacto que aparecen al pie.'),
        )),
    )
    return [
        {
            'zona': zona,
            'titulo': titulo,
            'campos': [
                {'nombre': nombre, 'valor': str(valor) if valor not in (None, '') else '—', 'origen': origen}
                for nombre, valor, origen in campos
            ],
        }
        for zona, titulo, campos in zonas
    ]
