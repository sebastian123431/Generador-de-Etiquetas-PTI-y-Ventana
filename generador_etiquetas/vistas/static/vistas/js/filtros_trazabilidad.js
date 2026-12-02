function crearFiltrosTrazabilidad({ prefijo, boton, tabla, fetchJSON, activa, permiteAgregar, mostrarError }) {
  const campo = nombre => document.getElementById(prefijo + nombre);
  const origen = [
    [campo('Productor'), 'productor_id', 'productores', 'Todos los productores'],
    [campo('Variedad'), 'variedad_id', 'variedades', 'Todas las variedades'],
    [campo('Lote'), 'lote_id', 'lotes', 'Todos los lotes'],
    [campo('VariedadImprime'), 'variedad_imprime_id', 'variedades_imprime', 'Todas las variedades impresas'],
  ];
  const destino = [
    [campo('Sdp'), 'sdps', 'Selecciona un SdP'],
    [campo('Color'), 'colores', 'Selecciona un color'],
  ];
  const limpiar = campo('Limpiar');
  let solicitud = 0;
  let solicitudTabla = 0;

  const seleccion = () => Object.fromEntries(origen.map(([control, clave]) => [clave, control.value]));

  function cargarOpciones(control, opciones, textoVacio) {
    control.replaceChildren(new Option(textoVacio, ''), ...opciones.map(o => new Option(o.text, o.id)));
    control.disabled = opciones.length === 0;
  }

  function actualizarBoton() {
    if (!activa()) return;
    boton.disabled = !permiteAgregar() || [...origen, ...destino].some(([control]) => !control.value);
  }

  function restablecerDestino() {
    for (const [control, , textoVacio] of destino) cargarOpciones(control, [], textoVacio);
    actualizarBoton();
  }

  function mensajeTabla(texto) {
    tabla.replaceChildren();
    const celda = tabla.insertRow().insertCell();
    celda.colSpan = 2;
    celda.className = 'text-center py-3 text-muted';
    celda.textContent = texto;
  }

  async function cargarTabla() {
    if (!activa()) return;
    const version = ++solicitudTabla;
    const filtros = seleccion();
    mensajeTabla('Cargando enlaces…');
    try {
      const datos = await fetchJSON('/vistas/pti/traza/list/?' + new URLSearchParams(filtros));
      if (version !== solicitudTabla || !activa()) return;
      if (!datos.results.length) {
        mensajeTabla(Object.values(filtros).some(Boolean)
          ? 'No hay enlaces para estos filtros. Prueba con menos campos o pulsa Limpiar filtros.'
          : 'Aún no hay enlaces de trazabilidad en Vicuña.');
        return;
      }
      tabla.replaceChildren(...datos.results.map(enlace => {
        const izquierda = enlace.left_text.replace(/\s*\|\s*/g, ' - ');
        const derecha = enlace.right_text.replace(/\s*\|\s*/g, ' - ');
        const fila = document.createElement('tr');
        fila.insertCell().textContent = `${izquierda} → ${derecha}`;
        const accion = fila.insertCell();
        accion.className = 'text-end';
        const quitar = document.createElement('button');
        quitar.type = 'button';
        quitar.className = 'btn btn-outline-danger btn-sm py-0 px-2';
        quitar.textContent = 'Quitar';
        Object.assign(quitar.dataset, {
          trazaId: enlace.id, linkId: enlace.id, linkType: 'trazabilidad',
          left: encodeURIComponent(izquierda), right: encodeURIComponent(derecha),
        });
        accion.append(quitar);
        return fila;
      }));
    } catch {
      if (version === solicitudTabla && activa()) mensajeTabla('No se pudieron cargar los enlaces. Vuelve a intentarlo.');
    }
  }

  async function actualizar() {
    if (!activa()) return;
    const version = ++solicitud;
    const filtros = seleccion();
    restablecerDestino();
    const cargaTabla = cargarTabla();
    if (!permiteAgregar() || !Object.values(filtros).every(Boolean)) return cargaTabla;

    try {
      const datos = await fetchJSON('/vistas/pti/traza/suggest/?' + new URLSearchParams(filtros));
      if (version === solicitud && activa()) {
        for (const [control, clave, textoVacio] of destino) cargarOpciones(control, datos[clave], textoVacio);
      }
    } catch {
      if (version === solicitud && activa()) mostrarError('No se pudieron cargar las opciones de SdP y Color.');
    }
    return cargaTabla;
  }

  async function cargar() {
    const version = ++solicitud;
    solicitudTabla++;
    limpiar.disabled = true;
    mensajeTabla('Cargando enlaces…');
    for (const [control, , , textoVacio] of origen) cargarOpciones(control, [], textoVacio);
    restablecerDestino();
    try {
      const datos = await fetchJSON('/vistas/pti/traza/options/');
      if (version !== solicitud || !activa()) return;
      for (const [control, , clave, textoVacio] of origen) cargarOpciones(control, datos[clave], textoVacio);
    } catch {
      if (version === solicitud && activa()) mostrarError('No se pudieron cargar los filtros de trazabilidad.');
    }
    if (version !== solicitud || !activa()) return;
    limpiar.disabled = false;
    return actualizar();
  }

  for (const [control] of origen) control.addEventListener('change', actualizar);
  for (const [control] of destino) control.addEventListener('change', actualizarBoton);
  limpiar.addEventListener('click', () => {
    for (const [control] of origen) control.value = '';
    actualizar();
  });

  return { cargar, seleccion, cargarTabla };
}
