# Bitácora de formatos PTI

## 22 de noviembre de 2026

El formato **01 · Actual** está activo en escritorio y portal. La selección final queda pendiente.

| Formato | Diseño | Archivos |
| --- | --- | --- |
| **01 · Actual** | Calibre y embalaje en la franja negra. Es el respaldo del formulario vigente. | [Código](01-Actual/frm_generador.cs) · [Diseñador](01-Actual/frm_generador.Designer.cs) · [Recursos](01-Actual/frm_generador.resx) · [Vista previa](01-Actual/vista-previa.png) |
| **02 · Primera referencia** | Calibre y embalaje sobre blanco, GGN y GLN a la izquierda y origen debajo. La etiqueta reproduce la distribución de la imagen anotada. | [Código](02-Referencia-anotada/frm_generador.cs) · [Vista previa](02-Referencia-anotada/vista-previa.png) |
| **03 · Segunda referencia** | Origen y calibre en la columna izquierda, con separador vertical y sitio web. PLU, lote, fecha y Voice Pick Code a la derecha. | [Código](03-Columna-de-origen/frm_generador.cs) · [Vista previa](03-Columna-de-origen/vista-previa.png) |

Las tres vistas previas usan los mismos datos de ejemplo de la segunda referencia. Cada variante modifica únicamente `DibujarEtiquetaPTI` y utiliza el diseñador y los recursos del proyecto. El tamaño nominal es de **80 × 65 mm**. Los archivos PNG son de 1280 × 1040 píxeles a 406 DPI.

Se compilaron los tres formatos y se comprobaron los códigos de barras en los PNG de etiqueta normal, peso fijo y granel. La integración de Django generó las mismas vistas previas de los formatos 02 y 03 al usar sus compilaciones de prueba. Queda pendiente la validación con una impresión física.

## Activación y vuelta al formato anterior

1. Registrar el formato elegido y respaldar el `frm_generador.cs` activo antes de aplicar el cambio.
2. Copiar el `frm_generador.cs` de la carpeta elegida a [`WindowsFormsApplication1/frm_generador.cs`](../WindowsFormsApplication1/frm_generador.cs) en el proyecto de escritorio. Si el formulario activo recibió cambios después de este respaldo, trasladar solo el método `DibujarEtiquetaPTI` de la variante para conservar esos cambios.
3. Recompilar `Generador de Etiquetas PTI y Ventana.csproj` y generar una etiqueta de prueba. Para activar también el formato en el portal, aplicar el mismo método al proyecto `generador_etiquetas/csharp_engine`, recompilar y configurar `PTI_RENDERER_EXE` con la ruta al nuevo ejecutable. La configuración predeterminada del portal apunta a `motor_pti/bin/MotorPti.exe`.
4. Registrar la fecha, el formato y el destino de la activación. Para revertir, restaurar el respaldo del paso 1 y recompilar. En el portal, restaurar también el valor anterior de `PTI_RENDERER_EXE` si se cambió.

## 30 de noviembre de 2026

El usuario pidió conservar el **diseño 01** hasta que se confirme el formato definitivo. Las etiquetas PTI normal y `BWR` de la entrega actual coincidieron píxel por píxel con la entrega inmediatamente anterior y conservaron sus **1280 × 1040 px a 406 DPI** para el formato nominal de **80 × 65 mm**. En `BWR`, el cliente omite el bloque de bolsa como Voice Pick Code y genera la vista previa sin el aviso de bolsa faltante. La validación impresa sigue pendiente. [Registro de la entrega y las pruebas](../../CONTEXTO_PROYECTO_Y_BITACORA.md#11-entrega-y-validación-del-30-de-noviembre-de-2026)
