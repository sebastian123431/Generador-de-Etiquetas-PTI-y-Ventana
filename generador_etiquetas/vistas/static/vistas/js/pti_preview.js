document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('ptiPreviewForm');
  if (!form) return;

  const selects = [...form.querySelectorAll('select')];
  const generate = document.getElementById('btnActualizarPreview');
  const download = document.getElementById('btnDescargarPreview');
  const image = document.getElementById('ptiModalPreviewImg');
  const spinner = document.getElementById('ptiModalSpinner');
  const status = document.getElementById('ptiPreviewEstado');
  const bolsa = document.getElementById('ptiPreviewBolsa');
  const origenesBolsa = {
    variedad: 'excepción por embalaje y variedad',
    embalaje: 'excepción por embalaje',
    gtin: 'código general del GTIN',
  };
  let loadingOptions;
  let rendering;
  let imageUrl;

  function params() {
    const result = new URLSearchParams(new FormData(form));
    // Los selectores automáticos están deshabilitados y FormData omite sus valores.
    selects.forEach(select => result.set(select.name, select.value));
    return result;
  }

  function clearImage() {
    rendering?.abort();
    if (imageUrl) URL.revokeObjectURL(imageUrl);
    imageUrl = null;
    image.hidden = true;
    image.removeAttribute('src');
    download.hidden = true;
    download.removeAttribute('href');
    spinner.hidden = true;
    bolsa.hidden = true;
  }

  function showSelectionStatus() {
    if (loadingOptions) return;
    const complete = selects.every(select => select.value);
    generate.disabled = !complete;
    status.textContent = complete
      ? 'Ingresa la línea y genera la etiqueta.'
      : 'La selección tiene datos pendientes. Revisa las conexiones del catálogo.';
  }

  async function loadOptions() {
    loadingOptions?.abort();
    const request = new AbortController();
    loadingOptions = request;
    clearImage();
    generate.disabled = true;
    status.textContent = 'Cargando los datos…';
    try {
      const response = await fetch(form.dataset.opciones + '?' + params(), { signal: request.signal });
      if (!response.ok) throw new Error();
      const { opciones, seleccion } = await response.json();
      if (request.signal.aborted) return;
      selects.forEach(select => {
        const items = opciones[select.name];
        select.replaceChildren(...items.map(item => new Option(item.texto, item.id)));
        if (!items.length) select.add(new Option('Sin opciones', ''));
        select.value = seleccion[select.name] ?? '';
      });
      loadingOptions = null;
      showSelectionStatus();
    } catch {
      if (request.signal.aborted) return;
      loadingOptions = null;
      status.textContent = 'No se pudieron cargar los datos. Vuelve a abrir la vista previa.';
    }
  }

  document.getElementById('ptiPreviewModal').addEventListener('show.bs.modal', loadOptions);
  const fieldsWithDependencies = ['productor', 'variedad', 'lote', 'variedad_imprime', 'es_peso_fijo', 'sdp'];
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
    query.set('requiere_motor', '1');
    try {
      const response = await fetch(form.dataset.preview + '?' + query, { signal: request.signal });
      if (response.status === 400 || response.status === 503) throw new Error(await response.text());
      if (!response.ok || response.headers.get('Content-Type') !== 'image/png') throw new Error();
      const png = await response.blob();
      if (request.signal.aborted) return;
      imageUrl = URL.createObjectURL(png);
      image.src = imageUrl;
      image.hidden = false;
      const origen = response.headers.get('X-PTI-Origen-Bolsa');
      const codigo = response.headers.get('X-PTI-Codigo-Bolsa');
      if (codigo && origenesBolsa[origen]) {
        bolsa.textContent = `Código de bolsa ${codigo} · ${origenesBolsa[origen]}`;
        bolsa.hidden = false;
      } else if (origen === 'granel' || origen === 'faltante') {
        bolsa.textContent = origen === 'granel'
          ? 'GRANEL omite el código de bolsa.'
          : 'Falta un código de bolsa para este embalaje y variedad.';
        bolsa.hidden = false;
      }
      const advertencia = response.headers.get('X-PTI-Advertencia');
      if (advertencia === 'fecha_invalida') {
        status.textContent = 'Corrige la fecha agrícola y vuelve a generar la vista previa para descargar la etiqueta.';
      } else if (advertencia === 'csp_faltante') {
        status.textContent = 'Registra el CSP del packing para descargar la etiqueta.';
      } else if (advertencia === 'origen_incompleto') {
        status.textContent = 'Completa los datos de ubicación, GGN y GLN del packing para descargar la etiqueta.';
      } else {
        download.href = imageUrl;
        download.hidden = false;
      }
    } catch (error) {
      if (!request.signal.aborted) status.textContent = error.message || 'No se pudo generar la etiqueta.';
    } finally {
      if (!request.signal.aborted) {
        rendering = null;
        spinner.hidden = true;
        generate.disabled = false;
      }
    }
  });
});
