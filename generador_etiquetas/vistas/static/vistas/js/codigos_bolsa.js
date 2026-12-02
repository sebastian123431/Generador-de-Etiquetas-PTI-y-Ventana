function crearEditorCodigosBolsa({ panel, filtro, fetchJSON, csrfToken }) {
  const q = selector => panel.querySelector(selector);
  const tabla = q('#bolsaTabla tbody');
  const agregar = q('#bolsaAgregar');
  const estado = q('#bolsaEstado');
  const formulario = q('#bolsaFormulario');
  const campos = formulario.elements;
  const guardar = q('#bolsaGuardar');
  const resumen = q('#bolsaResumen');
  const opcionesEstado = q('#bolsaOpcionesEstado');
  let sesion;
  let solicitudGuardado;

  const rutaGtin = id => panel.dataset.editor.replace('/0/', `/${id}/`);
  const modalidad = gtin => gtin.peso_fijo ? 'Peso fijo' : 'Peso variable';
  const encabezadoGtin = gtin => `${gtin.gtin} · ${modalidad(gtin)}${gtin.activo ? '' : ' · Inactivo'}`;

  function mostrarTabla(actual) {
    const filas = [];
    for (const [id, gtin] of actual.gtins) {
      if (filtro.value && filtro.value !== id) continue;
      for (const regla of actual.reglas.get(id) ?? []) {
        const fila = document.createElement('tr');
        for (const valor of [encabezadoGtin(gtin), regla.embalaje, regla.variedad || 'Todas las variedades',
          regla.codigo, regla.activo ? 'Activo' : 'Inactivo']) {
          fila.insertCell().textContent = valor;
        }
        const boton = document.createElement('button');
        boton.type = 'button';
        boton.className = 'btn btn-sm btn-outline-secondary';
        boton.textContent = 'Editar';
        boton.addEventListener('click', () => abrirFormulario(actual, regla));
        fila.insertCell().append(boton);
        filas.push(fila);
      }
    }
    if (!filas.length) {
      const fila = document.createElement('tr');
      const celda = fila.insertCell();
      celda.colSpan = 6;
      celda.className = 'text-center text-muted';
      celda.textContent = filtro.value ? 'No hay excepciones para este GTIN.' : 'No hay excepciones guardadas.';
      filas.push(fila);
    }
    tabla.replaceChildren(...filas);
    agregar.disabled = Boolean(solicitudGuardado) || ![...actual.gtins.values()].some(gtin => gtin.activo);
  }

  function cerrarFormulario(actual) {
    actual.edicion = null;
    formulario.hidden = true;
  }

  function mostrarEstadoOpciones(mensaje = '') {
    opcionesEstado.textContent = mensaje;
    opcionesEstado.hidden = !mensaje;
  }

  async function cargarOpciones(actual, edicion) {
    const id = campos.gtin.value;
    const seleccion = { id, lista: false };
    edicion.seleccion = seleccion;
    const vigente = () => sesion === actual && actual.edicion === edicion && edicion.seleccion === seleccion;
    campos.tipo_embalaje.replaceChildren(new Option('Elige un embalaje', ''));
    campos.enlace_variedad.replaceChildren(new Option('Todas las variedades', ''));
    campos.tipo_embalaje.disabled = campos.enlace_variedad.disabled = guardar.disabled = true;
    resumen.textContent = '';
    mostrarEstadoOpciones(id ? 'Cargando opciones del GTIN…' : 'Elige el GTIN de la excepción.');
    if (!id) return;

    try {
      const datos = await fetchJSON(rutaGtin(id));
      if (!vigente()) return;
      const gtin = actual.gtins.get(id);
      resumen.textContent = `${encabezadoGtin(gtin)} · Código de bolsa habitual ${datos.codigo_general.replace(/^0+$/, '') || 'Pendiente'}`;
      campos.tipo_embalaje.append(...datos.embalajes.map(e => new Option(e.dato, e.id)));
      campos.enlace_variedad.append(...datos.variedades.map(v => new Option(v.dato, v.id)));

      const regla = edicion.regla;
      if (regla) {
        for (const [campo, valor, texto] of [
          [campos.tipo_embalaje, regla.tipo_embalaje, regla.embalaje],
          [campos.enlace_variedad, regla.enlace_variedad, regla.variedad],
        ]) {
          if (valor && ![...campo.options].some(opcion => opcion.value === String(valor))) {
            campo.add(new Option(`${texto} (no disponible)`, valor));
          }
          campo.value = valor ?? '';
        }
      }
      seleccion.lista = Boolean(regla) || datos.embalajes.length > 0;
      campos.tipo_embalaje.disabled = campos.enlace_variedad.disabled = guardar.disabled = !seleccion.lista;
      mostrarEstadoOpciones(seleccion.lista ? '' : 'Este GTIN no tiene embalajes disponibles para configurar una excepción.');
    } catch (error) {
      if (vigente()) mostrarEstadoOpciones('No se pudieron cargar las opciones. Selecciona el GTIN de nuevo o vuelve a abrir el formulario.');
    }
  }

  function abrirFormulario(actual, regla = null) {
    if (!actual?.gtins || sesion !== actual || solicitudGuardado || (!regla && !actual.permiteAgregar)) return;
    const edicion = { regla };
    actual.edicion = edicion;
    const gtins = [...actual.gtins.values()].filter(gtin => gtin.activo || gtin.id === regla?.gtin_id);
    campos.gtin.replaceChildren(new Option('Elige un GTIN', ''), ...gtins.map(gtin => new Option(encabezadoGtin(gtin), gtin.id)));
    const id = String(regla?.gtin_id ?? filtro.value);
    campos.gtin.value = gtins.some(gtin => String(gtin.id) === id) ? id : '';
    campos.gtin.disabled = Boolean(regla);
    campos.codigo.value = regla?.codigo ?? '';
    campos.activo.checked = regla?.activo ?? true;
    q('#bolsaTitulo').textContent = regla ? 'Editar excepción' : 'Agregar excepción';
    estado.textContent = '';
    formulario.hidden = false;
    q('#bolsaTitulo').focus();
    cargarOpciones(actual, edicion);
  }

  async function abrir({ permiteAgregar }) {
    const actual = { permiteAgregar };
    sesion = actual;
    panel.hidden = false;
    agregar.hidden = !permiteAgregar;
    agregar.disabled = filtro.disabled = true;
    formulario.hidden = true;
    tabla.replaceChildren();
    estado.textContent = 'Cargando excepciones…';
    try {
      await solicitudGuardado;
      if (sesion !== actual) return;
      const lista = await fetchJSON(panel.dataset.lista);
      if (sesion !== actual) return;
      actual.gtins = new Map(lista.gtins.map(gtin => [String(gtin.id), gtin]));
      actual.reglas = new Map();
      for (const regla of lista.reglas) {
        const id = String(regla.gtin_id);
        if (!actual.reglas.has(id)) actual.reglas.set(id, []);
        actual.reglas.get(id).push(regla);
      }
      filtro.replaceChildren(new Option('Todos los GTIN', ''),
        ...lista.gtins.map(gtin => new Option(encabezadoGtin(gtin), gtin.id)));
      filtro.disabled = false;
      mostrarTabla(actual);
      estado.textContent = '';
    } catch (error) {
      if (sesion === actual) {
        ocultar();
        throw error;
      }
    }
  }

  function ocultar() {
    sesion = null;
    panel.hidden = formulario.hidden = true;
  }

  filtro.addEventListener('change', () => { if (sesion?.gtins) mostrarTabla(sesion); });
  agregar.addEventListener('click', () => abrirFormulario(sesion));
  campos.gtin.addEventListener('change', () => { if (sesion?.edicion) cargarOpciones(sesion, sesion.edicion); });
  q('#bolsaCancelar').addEventListener('click', () => { if (sesion) cerrarFormulario(sesion); });
  formulario.addEventListener('submit', async event => {
    event.preventDefault();
    const actual = sesion;
    const edicion = actual?.edicion;
    if (solicitudGuardado || !edicion?.seleccion?.lista) return;

    const id = edicion.seleccion.id;
    const datos = {
      id: edicion.regla?.id ?? null,
      tipo_embalaje: campos.tipo_embalaje.value,
      enlace_variedad: campos.enlace_variedad.value,
      codigo: campos.codigo.value.trim(),
      activo: campos.activo.checked,
    };
    const fieldset = formulario.querySelector('fieldset');
    fieldset.disabled = agregar.disabled = true;
    estado.textContent = 'Guardando excepción…';
    const solicitud = fetchJSON(rutaGtin(id), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body: JSON.stringify(datos),
    });
    solicitudGuardado = solicitud.catch(() => {});
    try {
      const resultado = await solicitud;
      if (sesion !== actual) return;
      if (!Array.isArray(resultado.reglas)) throw new Error('No se pudo confirmar el guardado. Vuelve a abrir el editor.');
      actual.reglas.set(id, resultado.reglas);
      cerrarFormulario(actual);
      estado.textContent = 'Código de bolsa guardado.';
    } catch (error) {
      if (sesion === actual) estado.textContent = error.message || 'No se pudo guardar la excepción.';
    } finally {
      solicitudGuardado = null;
      fieldset.disabled = false;
      if (sesion === actual) mostrarTabla(actual);
    }
  });

  return { abrir, ocultar };
}
