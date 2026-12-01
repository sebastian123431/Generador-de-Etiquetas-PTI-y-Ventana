# Generador de escritorio

## SdP en PTI

- Mantén `cbx_sdp` deshabilitado y con `DropDownList`. El operador cambia los filtros y el formulario asigna el SdP automáticamente.
- Usa la trazabilidad de Vicuña en SQLite para cruzar productor, variedad, lote y variedad impresa. Conserva la selección automática del primer SdP compatible según el orden del catálogo. Un cruce vacío deja el campo vacío.
- Al verificar cambios, usa `Voice Pick Code.exe` como referencia. Su formulario PTI también muestra el SdP en una lista deshabilitada y lo obtiene de `Catrastro.xml` por productor, variedad y lote.
