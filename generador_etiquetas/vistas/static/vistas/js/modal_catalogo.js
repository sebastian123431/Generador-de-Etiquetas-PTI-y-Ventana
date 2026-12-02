function confirmarBorradoCatalogo(impacto, pregunta = `¿Eliminar «${impacto.nombre}»?`) {
  const detalles = impacto.relaciones.map(grupo => `${grupo.cantidad} ${grupo.nombre}`).join('\n');
  return window.confirm(detalles ? `${pregunta}\n\nTambién se eliminarán:\n${detalles}` : pregunta);
}

function crearModalCatalogo({ url, fetchJSON, csrfToken, showToast, alGuardar }) {
  const modalElement = document.getElementById('catalogModal');
  const modal = new bootstrap.Modal(modalElement);
  const q = selector => modalElement.querySelector(selector);
  const modelo = q('#catalogModel');
  const registro = q('#catalogPick');
  const campos = q('#catalogFields');
  const guardar = q('#catalogSubmit');
  const info = q('#catalogInfo');
  const pesoFijo = q('#catalogPesoFijo');
  const ayuda = q('#catalogPickHelp');
  const botones = {
    add: ['Agregar un dato', 'Guardar', 'create'],
    edit: ['Editar un dato', 'Guardar', 'update'],
    delete: ['Eliminar un dato', 'Eliminar', 'delete'],
    toggle: ['Activar o desactivar un dato', 'Confirmar', 'toggle'],
  };
  let accion;
  let esquema;
  let solicitud;
  let seleccionCargada;
  let ubicacion;
  let guardando = false;

  function agregarUbicacion(campo, editable) {
    const columna = document.createElement('div');
    columna.className = 'col-12';
    const etiqueta = document.createElement('label');
    etiqueta.className = 'form-label';
    etiqueta.textContent = campo.label;
    etiqueta.htmlFor = 'catalogUbicacion';
    const selector = document.createElement('select');
    selector.id = etiqueta.htmlFor;
    selector.className = 'form-select';
    selector.disabled = !editable;
    selector.add(new Option('Elige una ubicación', ''));
    for (const opcion of campo.opciones) selector.add(new Option(opcion.text, opcion.id));
    if (editable && campo.campos_nuevos.length) selector.add(new Option('Crear ubicación', 'nueva'));
    const datos = document.createElement('div');
    datos.className = 'row g-2 mt-1';
    datos.hidden = true;
    for (const campoNuevo of campo.campos_nuevos) {
      const bloque = document.createElement('div');
      bloque.className = 'col-md-4';
      const label = document.createElement('label');
      label.className = 'form-label';
      label.textContent = campoNuevo.label;
      label.htmlFor = `catalogUbicacion-${campoNuevo.name}`;
      const entrada = document.createElement('input');
      entrada.id = label.htmlFor;
      entrada.className = 'form-control';
      entrada.dataset.ubicacion = campoNuevo.name;
      entrada.maxLength = campoNuevo.max_length;
      if (['ggn', 'gln'].includes(campoNuevo.name)) entrada.inputMode = 'numeric';
      bloque.append(label, entrada);
      datos.append(bloque);
    }
    selector.addEventListener('change', () => { datos.hidden = selector.value !== 'nueva'; });
    columna.append(etiqueta, selector, datos);
    campos.append(columna);
    return { selector, datos, campo };
  }

  function mensaje(texto, tipo = 'secondary') {
    info.style.display = texto ? 'block' : 'none';
    info.className = `alert alert-${tipo} mb-0 py-2 small`;
    info.textContent = texto;
  }

  function nuevaSolicitud() {
    modalElement.dispatchEvent(new CustomEvent('catalogo:seleccion'));
    solicitud?.abort();
    solicitud = new AbortController();
    seleccionCargada = null;
    guardar.disabled = true;
    mensaje('');
    return solicitud.signal;
  }

  function cargar(ruta, tipo, signal, id = null) {
    const params = new URLSearchParams({ model: tipo });
    if (id !== null) params.set('id', id);
    return fetchJSON(`${url}${ruta}/?${params}`, { signal });
  }

  async function cargarRegistro(signal) {
    const tipo = modelo.value;
    const id = accion === 'add' ? null : registro.value;
    [...campos.querySelectorAll('input')].forEach(input => { input.value = ''; });
    if (pesoFijo) pesoFijo.checked = false;
    if (!esquema || esquema.model !== tipo || id === '') return;
    const datos = id === null ? {} : (await cargar('get', tipo, signal, id)).obj;
    if (signal.aborted || modelo.value !== tipo || (id !== null && id !== registro.value)) return;
    for (const input of campos.querySelectorAll('input')) {
      input.value = datos[input.dataset.field] ?? '';
    }
    if (ubicacion) {
      const { selector, campo } = ubicacion;
      selector.querySelector('[data-ubicacion-anterior]')?.remove();
      const anterior = datos.ubicacion_id;
      if (anterior && !campo.opciones.some(opcion => opcion.id === anterior)) {
        const opcion = new Option(datos.ubicacion_texto, anterior);
        opcion.dataset.ubicacionAnterior = '';
        selector.add(opcion);
      }
      selector.value = anterior ?? (accion === 'add' && !campo.campos_nuevos.length && campo.opciones.length === 1
        ? campo.opciones[0].id : '');
      ubicacion.datos.hidden = true;
    }
    if (pesoFijo) pesoFijo.checked = Boolean(datos.peso_fijo);
    if (accion === 'toggle' && !esquema.has_activo) {
      mensaje('Este tipo de dato no se puede activar ni desactivar.');
      return;
    }
    if (accion === 'toggle' && typeof datos.activo === 'boolean') {
      guardar.textContent = datos.activo ? 'Desactivar' : 'Activar';
      mensaje(datos.activo ? 'El registro está activo.' : 'El registro está desactivado.');
    }
    seleccionCargada = { tipo, id, activo: datos.activo };
    guardar.disabled = false;
    modalElement.dispatchEvent(new CustomEvent('catalogo:seleccion', { detail: { tipo, id, accion } }));
  }

  async function cargarCatalogo(idPreferido = null) {
    const signal = nuevaSolicitud();
    const tipo = modelo.value;
    esquema = null;
    ubicacion = null;
    campos.replaceChildren();
    registro.replaceChildren();
    registro.disabled = true;
    if (pesoFijo) q('#catalogPesoFijoWrap').style.display = 'none';
    if (!tipo) return;
    try {
      const nuevo = await cargar('schema', tipo, signal);
      if (signal.aborted || modelo.value !== tipo) return;
      esquema = nuevo;
      const editable = accion === 'add' || accion === 'edit';
      if (editable) guardar.textContent = tipo === 'gtin' ? 'Guardar GTIN' : botones[accion][1];
      if (pesoFijo) {
        q('#catalogPesoFijoWrap').style.display = esquema.has_peso_fijo ? 'block' : 'none';
        pesoFijo.disabled = !editable;
      }
      for (const campo of esquema.fields) {
        if (campo.tipo === 'ubicacion') {
          ubicacion = agregarUbicacion(campo, editable);
          continue;
        }
        const columna = document.createElement('div');
        columna.className = 'col-md-6';
        const label = document.createElement('label');
        label.className = 'form-label';
        label.textContent = campo.label;
        label.htmlFor = `catalogField-${campo.name}`;
        const input = document.createElement('input');
        input.className = 'form-control';
        input.id = label.htmlFor;
        input.dataset.field = campo.name;
        input.placeholder = campo.placeholder || '';
        input.readOnly = !editable || Boolean(campo.readonly);
        columna.append(label, input);
        if (editable && campo.ayuda) {
          const ayudaCampo = document.createElement('div');
          ayudaCampo.id = `${input.id}-ayuda`;
          ayudaCampo.className = 'form-text';
          ayudaCampo.textContent = campo.ayuda;
          input.setAttribute('aria-describedby', ayudaCampo.id);
          columna.append(ayudaCampo);
        }
        campos.append(columna);
      }
      if (accion !== 'add') {
        const { results } = await cargar('list', tipo, signal);
        if (signal.aborted || modelo.value !== tipo) return;
        registro.replaceChildren(...results.map(dato => new Option(dato.text, dato.id)));
        registro.disabled = false;
        if (idPreferido !== null) registro.value = String(idPreferido);
        if (!registro.value) {
          mensaje(idPreferido === null ? 'Este catálogo no tiene registros.' : 'El registro seleccionado ya no está disponible.');
          return;
        }
      }
      await cargarRegistro(signal);
    } catch {
      if (!signal.aborted) mensaje('No se pudo cargar el catálogo. Vuelve a seleccionarlo.', 'danger');
    }
  }

  function abrir(nuevaAccion, tipo = null, id = null, tiposPermitidos = null) {
    if (guardando) return;
    accion = nuevaAccion;
    q('#catalogModalTitle').lastChild.textContent = ' ' + (tiposPermitidos ? 'Datos de origen de Cítrico' : botones[accion][0]);
    guardar.textContent = botones[accion][1];
    const peligro = accion === 'delete';
    if (guardar.classList.contains('ep-btn')) {
      guardar.classList.toggle('ep-btn-danger', peligro);
      guardar.classList.toggle('ep-btn-primary', !peligro);
    } else {
      guardar.classList.toggle('btn-danger', peligro);
      guardar.classList.toggle('btn-primary', !peligro);
    }
    q('#catalogPickWrap').style.display = accion === 'add' ? 'none' : 'block';
    if (ayuda) ayuda.textContent = accion === 'toggle'
      ? 'Al confirmar, se cambia el estado del dato seleccionado.'
      : '';
    for (const opcion of modelo.options) {
      opcion.hidden = opcion.disabled = Boolean(tiposPermitidos && !tiposPermitidos.includes(opcion.value));
    }
    if (tipo) modelo.value = tipo;
    modal.show();
    cargarCatalogo(id);
  }

  modelo.addEventListener('change', () => cargarCatalogo());
  registro.addEventListener('change', async () => {
    const signal = nuevaSolicitud();
    try {
      await cargarRegistro(signal);
    } catch {
      if (!signal.aborted) mensaje('No se pudo cargar el registro. Vuelve a seleccionarlo.', 'danger');
    }
  });
  modalElement.addEventListener('hide.bs.modal', event => {
    if (guardando) event.preventDefault();
    else {
      solicitud?.abort();
      modalElement.dispatchEvent(new CustomEvent('catalogo:seleccion'));
    }
  });

  guardar.addEventListener('click', async () => {
    const id = accion === 'add' ? null : registro.value;
    if (guardando || seleccionCargada?.tipo !== modelo.value || seleccionCargada.id !== id) return;
    const payload = { model: seleccionCargada.tipo };
    if (id !== null) payload.id = id;
    if (accion === 'add' || accion === 'edit') {
      campos.querySelectorAll('input[data-field]').forEach(input => { payload[input.dataset.field] = input.value; });
      if ((payload.model === 'gtin' || seleccionCargada?.tipo === 'gtin') && payload.gtin !== undefined) {
        let rawGtin = (payload.gtin || '').trim();
        if (rawGtin) {
          if (!/^\d+$/.test(rawGtin) || rawGtin.length > 14) {
            mensaje('El GTIN debe tener exactamente 14 dígitos numéricos.', 'danger');
            guardando = false;
            guardar.disabled = modelo.disabled = registro.disabled = false;
            return;
          }
          if (rawGtin.length < 14) {
            rawGtin = rawGtin.padStart(14, '0');
            payload.gtin = rawGtin;
            const inputGtin = campos.querySelector('input[data-field="gtin"]');
            if (inputGtin) inputGtin.value = rawGtin;
            showToast('El GTIN fue normalizado a 14 dígitos.', true);
          }
        }
      }
      if (esquema.has_peso_fijo && pesoFijo) payload.peso_fijo = pesoFijo.checked;
      if (ubicacion) {
        payload.ubicacion_id = ubicacion.selector.value;
        if (payload.ubicacion_id === 'nueva') {
          payload.nueva_ubicacion = Object.fromEntries(
            [...ubicacion.datos.querySelectorAll('input')].map(input => [input.dataset.ubicacion, input.value])
          );
        }
      }
    }
    if (accion === 'toggle' && typeof seleccionCargada.activo === 'boolean') {
      payload.activo = !seleccionCargada.activo;
    }
    guardando = true;
    guardar.disabled = modelo.disabled = registro.disabled = true;
    let cerrar = false;
    try {
      if (accion === 'delete') {
        const impacto = await cargar('delete', seleccionCargada.tipo, solicitud.signal, id);
        if (!confirmarBorradoCatalogo(impacto)) return;
        payload.confirmacion = impacto.confirmacion;
      }
      const respuesta = await fetchJSON(`${url}${botones[accion][2]}/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify(payload),
      });
      if (!respuesta.ok) throw new Error(respuesta.message || 'No pudimos guardar el cambio.');
      if (respuesta.created === false) {
        mensaje(respuesta.message || 'El registro ya existe.', 'warning');
      } else {
        cerrar = true;
        alGuardar();
        showToast('Los cambios se guardaron.', true);
      }
    } catch (error) {
      mensaje(error.message, 'danger');
    } finally {
      guardando = false;
      modelo.disabled = registro.disabled = false;
      guardar.disabled = cerrar;
      if (cerrar) modal.hide();
    }
  });
  return abrir;
}
