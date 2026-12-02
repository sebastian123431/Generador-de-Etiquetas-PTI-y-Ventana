function crearExploradorCatalogo({ selector, buscador, tabla, ayuda, fetchJSON, csrfToken, showToast, editarFila }) {
  let registros = null;
  let versionCarga = 0;
  let guardado = null;
  let sortable = null;
  const contenedor = tabla.closest('table');

  function detenerArrastre() {
    const instancia = sortable;
    sortable = null;
    instancia?.destroy();
  }

  function mostrarMensaje(texto, error = false) {
    tabla.innerHTML = '<tr><td colspan="4" class="text-center py-4"></td></tr>';
    const celda = tabla.querySelector('td');
    celda.classList.add(error ? 'text-danger' : 'text-muted');
    celda.textContent = texto;
  }

  async function cargar({ conservarPosicion = false } = {}) {
    const modelo = selector.value;
    const zona = contenedor.closest('.portal-table-wrap');
    const desplazamiento = conservarPosicion ? zona?.scrollTop : null;
    const version = ++versionCarga;
    detenerArrastre();
    registros = null;
    if (ayuda) ayuda.style.display = 'none';
    mostrarMensaje('Cargando datos…');
    try {
      await guardado;
      if (version !== versionCarga) return;
      const datos = await fetchJSON(`/vistas/pti/catalog/list/?model=${encodeURIComponent(modelo)}`);
      if (version !== versionCarga) return;
      registros = datos.results;
      renderizar();
      if (desplazamiento != null) zona.scrollTop = desplazamiento;
    } catch (error) {
      if (version !== versionCarga) return;
      console.error(error);
      mostrarMensaje('No pudimos cargar los datos. Vuelve a intentarlo.', true);
    }
  }

  function renderizar() {
    if (!registros) return;
    detenerArrastre();
    const modelo = selector.value;
    const busqueda = buscador.value.trim().toLowerCase();
    const filas = registros.filter(({ id, text }) => !busqueda
      || String(text).toLowerCase().includes(busqueda) || String(id).includes(busqueda));
    const zona = contenedor.closest('.portal-table-wrap');
    const visible = zona && (zona.style.display !== 'none');
    const arrastreDisponible = typeof Sortable !== 'undefined';
    const ordenar = arrastreDisponible && !busqueda && !guardado && filas.length > 1;
    contenedor.classList.toggle('portal-catalog-order-active', arrastreDisponible);
    if (ayuda) ayuda.style.display = (ordenar && visible) ? 'flex' : 'none';

    if (!filas.length) {
      mostrarMensaje('No se encontraron datos.');
      return;
    }

    const agarre = ordenar
      ? '<span class="drag-handle" title="Arrastra para cambiar la posición"><i class="bi bi-grip-vertical fs-5" aria-hidden="true"></i></span>'
      : '<span class="drag-handle-disabled" aria-hidden="true"><i class="bi bi-grip-vertical fs-5"></i></span>';
    tabla.innerHTML = filas.map(({ id }) => `
      <tr data-id="${id}">
        <td class="text-center align-middle">${agarre}</td>
        <td class="text-muted">${id}</td>
        <td class="fw-semibold"></td>
        <td class="portal-catalog-actions">
          <button type="button" class="portal-row-action" data-edit-id="${id}" title="Editar" aria-label="Editar dato ${id}">
            <i class="bi bi-pencil" aria-hidden="true"></i> <span>Editar</span>
          </button>
          <button type="button" class="portal-row-action portal-row-action-danger" data-del-id="${id}" title="Eliminar" aria-label="Eliminar dato ${id}">
            <i class="bi bi-trash3" aria-hidden="true"></i> <span>Eliminar</span>
          </button>
        </td>
      </tr>
    `).join('');
    filas.forEach(({ text }, posicion) => {
      tabla.rows[posicion].cells[2].textContent = text ?? '';
    });

    if (!ordenar) return;

    const instancia = new Sortable(tabla, {
      handle: '.drag-handle',
      draggable: 'tr[data-id]',
      direction: 'vertical',
      animation: 150,
      ghostClass: 'ep-sortable-ghost',
      chosenClass: 'ep-sortable-chosen',
      dragClass: 'ep-sortable-drag',
      onEnd() {
        if (sortable !== instancia || selector.value !== modelo || guardado) return;
        const ids = instancia.toArray();
        if (ids.every((id, posicion) => id === String(registros[posicion].id))) return;
        guardarOrden(modelo, ids);
      },
    });
    sortable = instancia;
  }

  function guardarOrden(modelo, ids) {
    const version = versionCarga;
    const anterior = registros;
    const porId = new Map(anterior.map(registro => [String(registro.id), registro]));
    registros = ids.map(id => porId.get(id));
    sortable.option('disabled', true);

    guardado = fetchJSON('/vistas/pti/catalog/reorder/', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
      body: JSON.stringify({ model: modelo, ordered_ids: ids }),
    }).then(respuesta => {
      if (!respuesta.ok) throw new Error(respuesta.message || 'Error al guardar el orden.');
      showToast('Orden guardado correctamente.', true);
    }).catch(error => {
      if (version === versionCarga) registros = anterior;
      console.error(error);
      showToast('No pudimos guardar el orden. Vuelve a intentarlo.', false);
    }).finally(() => {
      guardado = null;
      if (version === versionCarga) renderizar();
    });
  }

  selector.addEventListener('change', () => cargar());
  buscador.addEventListener('input', renderizar);
  ayuda?.querySelector('button')?.addEventListener('click', () => {
    ayuda.style.display = 'none';
  });
  tabla.addEventListener('click', event => {
    const boton = event.target.closest('[data-edit-id], [data-del-id]');
    if (!boton) return;
    const { editId, delId } = boton.dataset;
    editarFila(editId ? 'edit' : 'delete', selector.value, editId ?? delId);
  });

  function prepararOrden(boton = null) {
    const btn = boton || document.querySelector('[data-action="order"]');
    const zona = contenedor.closest('.portal-table-wrap');
    if (!zona) return;
    const estaOculta = zona.style.display === 'none';

    if (estaOculta) {
      if (typeof Sortable === 'undefined') {
        showToast('No pudimos habilitar el arrastre. Recarga la página y vuelve a intentarlo.', false);
        return;
      }
      zona.style.display = '';
      buscador.value = '';
      if (!registros) {
        cargar();
      } else {
        renderizar();
      }
      if (btn) {
        btn.classList.add('active', 'portal-button-active');
        btn.setAttribute('aria-pressed', 'true');
      }
      showToast('Configurar orden activo. Arrastra las filas para cambiar el orden.', true);
      zona.focus();
    } else {
      zona.style.display = 'none';
      if (ayuda) ayuda.style.display = 'none';
      detenerArrastre();
      if (btn) {
        btn.classList.remove('active', 'portal-button-active');
        btn.setAttribute('aria-pressed', 'false');
      }
    }
  }

  return { cargar, prepararOrden };
}
