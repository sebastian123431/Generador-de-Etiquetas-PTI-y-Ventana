# Motor de etiquetas PTI y Ventana

Django ejecuta `motor_pti/bin/MotorPti.exe`. Al mover el portal a otra carpeta o a otro servidor Windows, copia `motor_pti` con el resto del proyecto. En el servidor se necesita .NET Framework 4.7.2 o posterior y las fuentes Arial e Impact.

Para recompilar desde esta carpeta con el SDK de .NET y las referencias de .NET Framework 4.7.2:

```powershell
dotnet build .\MotorPti.csproj -c Release -o .\bin
.\bin\MotorPti.exe --ping
```

`src/DibujoPti.cs` conserva las coordenadas de `frm_generador.DibujarEtiquetaPTI` del programa de escritorio. `BarcodeGenerator.cs` y `BarcodeGenerator_PLU.cs` vienen de sus carpetas `LabelKit_2022` y `LabelKit_PLU_2022`. Si se modifican las coordenadas o el dibujo de las barras, hay que trasladar y recompilar el mismo cambio aquí.

El PNG se genera a 1280 × 1040 píxeles y 406 DPI para conservar el tamaño nominal de 80 × 65 mm de la etiqueta.
La barra superior ajusta el ancho de sus módulos en puntos enteros del PNG a 406 DPI. Esto evita que los códigos con más barras tengan que reducirse al siguiente tamaño disponible a 203 DPI.

`src/DibujoVentana.cs` incorpora las rutinas `DibujaEtiquetaCOMPLETA` de `frm_generadorVentana.cs` y `frm_generadorVentana_Citricos.cs`. Usa el mismo `LabelDrawingHelper.cs` del escritorio para ajustar los textos. Las dos vistas previas generan un PNG de 1600 × 800 píxeles. Django prepara los datos del formulario y llama al motor con `--render-ventana-uva` o `--render-ventana-citrico`. La variable de entorno `VENTANA_RENDERER_EXE` permite seleccionar otra copia compilada del ejecutable.
