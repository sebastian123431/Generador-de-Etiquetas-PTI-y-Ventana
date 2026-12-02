document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('ventanaPreviewForm');
  if (!form) return;

  const modal = document.getElementById('ventanaPreviewModal');
  const selects = [...form.querySelectorAll('select')];
  const sdp = form.querySelector('[name="sdp"]');
  const sinSdp = 'Este origen no tiene SdP disponible. La etiqueta se genera sin esa fila.';
  const generate = document.getElementById('btnActualizarVentanaPreview');
  const download = document.getElementById('btnDescargarVentanaPreview');
  const image = document.getElementById('ventanaModalPreviewImg');
  const spinner = document.getElementById('ventanaModalSpinner');
  const status = document.getElementById('ventanaPreviewEstado');

  let loadingOptions;
  let rendering;
  let imageUrl;

  function params() {
    const result = new URLSearchParams(new FormData(form));
    selects.forEach(select => {
      if (select.value) result.set(select.name, select.value);
    });
    return result;
  }

  function clearImage() {
    rendering?.abort();
    if (imageUrl) URL.revokeObjectURL(imageUrl);
    imageUrl = null;
    image.hidden = true;
    image.removeAttribute('src');
    if (download) {
      download.hidden = true;
      download.removeAttribute('href');
    }
    spinner.hidden = true;
  }

  function showSelectionStatus() {
    if (loadingOptions) return;
    const complete = selects.every(select => select === sdp || select.value);
    const fechaInput = form.querySelector('[name="fecha_agricola"]');
    const lineaInput = form.querySelector('[name="linea"]');
    const fechaOk = !fechaInput || /^\d{4}$/.test((fechaInput.value || '').trim());
    const lineaOk = !lineaInput || /^[A-Za-z0-9]{2}$/.test((lineaInput.value || '').trim());

    generate.disabled = !(complete && fechaOk && lineaOk);
    if (!complete) {
      status.textContent = 'La selección tiene datos pendientes. Completa los campos.';
    } else if (!fechaOk) {
      status.textContent = 'La fecha agrícola debe tener exactamente 4 dígitos.';
    } else if (!lineaOk) {
      status.textContent = 'La línea debe tener exactamente 2 caracteres.';
    } else {
      status.textContent = sdp && !sdp.value ? sinSdp : 'Listo para generar la vista previa.';
    }
  }

  async function loadOptions() {
    loadingOptions?.abort();
    const request = new AbortController();
    loadingOptions = request;
    clearImage();
    generate.disabled = true;
    status.textContent = 'Cargando opciones…';
    try {
      const response = await fetch(form.dataset.opciones + '?' + params(), { signal: request.signal });
      if (!response.ok) throw new Error();
      const { opciones, seleccion } = await response.json();
      if (request.signal.aborted) return;
      selects.forEach(select => {
        const items = opciones[select.name] || [];
        select.replaceChildren(...items.map(item => new Option(item.texto, item.id)));
        if (!items.length) select.add(new Option(select === sdp ? 'Sin SdP disponible' : 'Sin opciones', ''));
        if (seleccion && seleccion[select.name] !== undefined) {
          select.value = seleccion[select.name] ?? '';
        }
      });

      // Rellenar valores de texto si vienen en seleccion
      if (seleccion) {
        ['fecha_agricola', 'linea', 'lote_txt'].forEach(name => {
          const input = form.querySelector(`[name="${name}"]`);
          if (input && !input.value && seleccion[name]) {
            input.value = seleccion[name];
          }
        });
      }

      loadingOptions = null;
      showSelectionStatus();
    } catch {
      if (request.signal.aborted) return;
      loadingOptions = null;
      status.textContent = 'No se pudieron cargar las opciones. Intente nuevamente.';
    }
  }

  if (modal) {
    modal.addEventListener('show.bs.modal', loadOptions);
  }

  const fieldsWithDependencies = ['productor', 'packing', 'variedad', 'lote', 'variedad_imprime', 'es_peso_fijo'];
  form.addEventListener('change', event => {
    if (fieldsWithDependencies.includes(event.target.name)) {
      loadOptions();
    } else if (event.target.tagName === 'SELECT') {
      clearImage();
      showSelectionStatus();
    }
  });

  form.addEventListener('input', event => {
    if (event.target.type !== 'text') return;
    clearImage();
    showSelectionStatus();
  });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (generate.disabled) return;

    const fechaInput = form.querySelector('[name="fecha_agricola"]');
    if (fechaInput && !/^\d{4}$/.test((fechaInput.value || '').trim())) {
      status.textContent = 'La fecha agrícola debe tener exactamente 4 dígitos.';
      return;
    }
    const lineaInput = form.querySelector('[name="linea"]');
    if (lineaInput && !/^[A-Za-z0-9]{2}$/.test((lineaInput.value || '').trim())) {
      status.textContent = 'La línea debe tener exactamente 2 caracteres.';
      return;
    }

    clearImage();
    const request = new AbortController();
    rendering = request;
    generate.disabled = true;
    spinner.hidden = false;
    status.textContent = '';
    const query = params();
    query.set('catalogo', '1');

    try {
      const response = await fetch(form.dataset.preview + '?' + query, { signal: request.signal });
      if (response.status === 400 || response.status === 503) {
        throw new Error(await response.text());
      }
      if (!response.ok || response.headers.get('Content-Type') !== 'image/png') {
        throw new Error('Error al renderizar la imagen de la etiqueta.');
      }
      const png = await response.blob();
      if (request.signal.aborted) return;
      imageUrl = URL.createObjectURL(png);
      image.src = imageUrl;
      image.hidden = false;
      if (download) {
        download.href = imageUrl;
        download.hidden = false;
      }
      status.textContent = sdp && !sdp.value ? sinSdp : '';
    } catch (error) {
      if (!request.signal.aborted) {
        status.textContent = error.message || 'No se pudo generar la etiqueta.';
      }
    } finally {
      if (!request.signal.aborted) {
        rendering = null;
        spinner.hidden = true;
        generate.disabled = false;
      }
    }
  });
});
