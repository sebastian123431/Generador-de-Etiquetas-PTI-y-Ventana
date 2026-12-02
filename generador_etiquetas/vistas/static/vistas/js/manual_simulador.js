(() => {
  const form = document.getElementById('manualSimulador');
  if (!form) return;

  const selects = [...form.querySelectorAll('select')];
  const fields = Object.fromEntries(selects.map(select => [select.name, select]));
  const fixedWeight = form.elements.es_peso_fijo;
  const origin = [...form.querySelectorAll('[data-sim-origen]')];
  const generate = document.getElementById('btnSimGenerar');
  const removeGtin = document.getElementById('btnSimRomperEnlace');
  const restoreGtin = document.getElementById('btnSimRestaurar');
  const status = document.getElementById('simEstado');
  const image = document.getElementById('simLabelImg');
  const placeholder = document.getElementById('simVistaVacia');
  const resultArea = document.getElementById('simResultado');
  const parts = document.getElementById('simPartes');
  const marker = document.getElementById('simMarca');
  const partTitle = document.getElementById('simParteTitulo');
  const details = document.getElementById('simCamposEtiqueta');
  let catalog;
  let optionsRequest;
  let imageRequest;
  let missingGtin = false;

  function params() {
    const values = new URLSearchParams(new FormData(form));
    origin.forEach(field => values.set(field.dataset.simOrigen, catalog?.seleccion[field.dataset.simOrigen] ?? ''));
    return values;
  }

  function clearImage() {
    imageRequest?.abort();
    imageRequest = null;
    resultArea.hidden = true;
    image.removeAttribute('src');
    placeholder.hidden = false;
  }

  function setOptions(select, items, value) {
    select.replaceChildren(...items.map(item => new Option(item.texto, item.id)));
    if (!items.length) select.add(new Option('Sin opciones', ''));
    select.value = value ?? '';
  }

  function setLoading(loading) {
    selects.forEach(select => {
      select.disabled = loading || (select === fields.gtin && missingGtin);
    });
    fixedWeight.disabled = loading;
  }

  function setGtin() {
    fields.gtin.disabled = missingGtin;
    if (missingGtin) {
      fields.gtin.replaceChildren(new Option('Sin GTIN', ''));
    } else {
      setOptions(fields.gtin, catalog.opciones.gtin, catalog.seleccion.gtin);
    }
  }

  function showStatus() {
    const ready = catalog && !optionsRequest
      && selects.every(select => select.value)
      && origin.every(field => catalog.seleccion[field.dataset.simOrigen]);
    generate.disabled = !ready || Boolean(imageRequest);
    removeGtin.hidden = missingGtin;
    removeGtin.disabled = !catalog || Boolean(optionsRequest) || !fields.gtin.value;
    restoreGtin.hidden = !missingGtin;
    restoreGtin.disabled = !catalog || Boolean(optionsRequest);

    if (optionsRequest) {
      status.textContent = 'Buscando las opciones…';
    } else if (missingGtin) {
      status.textContent = 'Sin un GTIN para esta Variedad Imprime, la etiqueta queda pendiente. Pulsa Recuperar GTIN para seguir.';
    } else {
      status.textContent = ready ? '' : 'Quedaron campos sin opciones. Prueba con otro productor, variedad o lote.';
    }
  }

  async function getOptions(values, signal) {
    const response = await fetch(form.dataset.opciones + '?' + values, { signal });
    if (!response.ok) throw new Error();
    return response.json();
  }

  async function loadOptions(initial = false) {
    optionsRequest?.abort();
    clearImage();
    const request = new AbortController();
    optionsRequest = request;
    const values = params();
    // Esperar las listas nuevas evita elegir un GTIN de la selección anterior.
    setLoading(true);
    showStatus();
    try {
      let result = await getOptions(values, request.signal);
      if (initial) {
        const example = {
          productor: 'EL TAMBITO',
          packing: '127 P. Maitencillo',
          peso: '18 lb - 8.2 kg',
          calibre_sag: 'XXJ',
          tipo_embalaje: 'BP'
        };
        Object.entries(example).forEach(([name, text]) => {
          const item = result.opciones[name].find(option => option.texto === text);
          if (item) values.set(name, item.id);
        });
        if ([...values].some(([name, id]) => name in example && String(result.seleccion[name]) !== id)) {
          result = await getOptions(values, request.signal);
        }
      }
      if (request.signal.aborted) return;
      optionsRequest = null;
      catalog = result;
      selects.forEach(select => setOptions(select, result.opciones[select.name], result.seleccion[select.name]));
      setGtin();
      origin.forEach(field => {
        const name = field.dataset.simOrigen;
        field.textContent = result.opciones[name].find(option => option.id === result.seleccion[name])?.texto || '—';
      });
      setLoading(false);
      showStatus();
    } catch {
      if (request.signal.aborted) return;
      optionsRequest = null;
      catalog = null;
      setLoading(false);
      generate.disabled = true;
      removeGtin.disabled = true;
      restoreGtin.disabled = true;
      status.textContent = 'No se pudieron cargar los datos. Vuelve a abrir el simulador para intentarlo de nuevo.';
    }
  }

  // Se consultan las opciones al mostrar el simulador por primera vez.
  form.addEventListener('manual:mostrar', () => {
    if (!catalog && !optionsRequest) loadOptions(true);
  });
  form.addEventListener('change', event => {
    if (['productor', 'variedad', 'lote', 'variedad_imprime', 'es_peso_fijo'].includes(event.target.name)) {
      loadOptions();
      return;
    }
    clearImage();
    if (catalog && event.target === fields.gtin) catalog.seleccion.gtin = Number(fields.gtin.value);
    showStatus();
  });
  form.addEventListener('input', event => {
    if (event.target.type !== 'text') return;
    clearImage();
    showStatus();
  });

  // El ejercicio solo cambia lo que se ve en este formulario.
  function toggleGtin() {
    missingGtin = !missingGtin;
    clearImage();
    setGtin();
    showStatus();
    (missingGtin ? restoreGtin : removeGtin).focus();
  }
  removeGtin.addEventListener('click', toggleGtin);
  restoreGtin.addEventListener('click', toggleGtin);

  // Cada botón señala en la imagen la parte que se está explicando.
  function showBreakdown(zones) {
    function selectZone(zone, button) {
      parts.querySelector('[aria-pressed="true"]')?.setAttribute('aria-pressed', 'false');
      button.setAttribute('aria-pressed', 'true');
      marker.dataset.zona = zone.zona;
      partTitle.textContent = zone.titulo;
      details.replaceChildren(...zone.campos.map(field => {
        const row = document.createElement('div');
        const name = document.createElement('dt');
        const description = document.createElement('dd');
        const value = document.createElement('strong');
        const source = document.createElement('small');
        name.textContent = field.nombre;
        value.textContent = field.valor;
        source.textContent = field.origen;
        description.append(value, source);
        row.append(name, description);
        return row;
      }));
    }

    parts.replaceChildren(...zones.map(zone => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'portal-button';
      button.textContent = zone.titulo;
      button.setAttribute('aria-pressed', 'false');
      button.setAttribute('aria-controls', 'simExplicacion');
      button.addEventListener('click', () => selectZone(zone, button));
      return button;
    }));
    selectZone(zones[0], parts.firstElementChild);
  }

  image.addEventListener('load', () => resultArea.scrollIntoView({ block: 'start' }));

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (generate.disabled || missingGtin) return;
    clearImage();
    const request = new AbortController();
    imageRequest = request;
    generate.disabled = true;
    status.textContent = 'Generando la etiqueta de práctica…';
    const values = params();
    values.set('catalogo', '1');
    values.set('desglose', '1');
    try {
      const response = await fetch(form.dataset.vista + '?' + values, { signal: request.signal });
      if (response.status === 400 || response.status === 503) throw new Error(await response.text());
      if (!response.ok || !response.headers.get('Content-Type')?.startsWith('application/json')) throw new Error();
      const { imagen, zonas } = await response.json();
      if (request.signal.aborted) return;
      showBreakdown(zonas);
      resultArea.hidden = false;
      image.src = 'data:image/png;base64,' + imagen;
      placeholder.hidden = true;
      status.textContent = 'Selecciona una parte de la etiqueta para ver sus datos.';
    } catch (error) {
      if (!request.signal.aborted) status.textContent = error.message || 'No se pudo generar la etiqueta de práctica.';
    } finally {
      if (!request.signal.aborted) {
        imageRequest = null;
        generate.disabled = false;
      }
    }
  });
})();
