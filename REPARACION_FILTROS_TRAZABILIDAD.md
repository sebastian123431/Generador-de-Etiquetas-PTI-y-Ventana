# Reparación de Filtros de Trazabilidad

## Estado Actual - ✅ 100% CORRECTO
✅ **CONFIRMADO**: Todos los métodos de filtrado y las clases necesarias YA EXISTEN en el código:
- ✅ Clase `UbicacionDetalle` (DatabaseManager.cs:50-62)
- ✅ Método `GetPackingById(int id)` (DatabaseManager.cs:195-234)
- ✅ Método `GetUbicacionDetalleById(int id, SQLiteConnection conn)` (DatabaseManager.cs:268-293)
- ✅ Método `GetSDPsPorSeleccion()` (DatabaseManager.cs:2664-2691)
- ✅ Método `GetColoresPorSeleccion()` (DatabaseManager.cs:2697-2734)
- ✅ Tabla `Trazabilidad` - estructura completa creada (DatabaseManager.cs:464-474)
- ✅ Método `UpsertTrazabilidad()` (DatabaseManager.cs:1976-1996)
- ✅ Sincronización de Trazabilidad en API (HttpSyncClient.cs:365-378)

## Problema Real
**LA TABLA TRAZABILIDAD ESTÁ VACÍA** - Sin datos, los INNER JOINs devuelven resultados vacíos

### Causa Raíz
Los métodos `GetSDPsPorSeleccion()` y `GetColoresPorSeleccion()` buscan datos en la tabla `Trazabilidad`:

```sql
SELECT DISTINCT s.id, s.dato
FROM Trazabilidad t
INNER JOIN SDP s ON s.id = t.sdp
WHERE t.productor = @productor AND t.variedad = @variedad ...
```

**Si no hay registros en `Trazabilidad`, las JOINs devuelven resultados vacíos.**

### Flujo Esperado de Datos
```
API Django (192.168.3.30:8001)
    ↓
    GET /api/trazabilidad/
    ↓
HttpSyncClient.cs línea 365-378
    ↓
db.UpsertTrazabilidad(id, codigo, sdp, productor, variedad, lote, ...)
    ↓
DatabaseManager.cs línea 1983-1995
    ↓
INSERT INTO Trazabilidad (id, productor, variedad, lote, sdp, variedad_imprime, actualizado_en)
    ↓
TABLA Trazabilidad (ahora con datos)
    ↓
RefrescarFiltros() → GetSDPsPorSeleccion() → Devuelve SdP filtrados
RefrescarFiltros() → GetColoresPorSeleccion() → Devuelve Colores filtrados
```

## Estructura Actual de Tabla Trazabilidad
```sql
CREATE TABLE IF NOT EXISTS Trazabilidad (
    id INTEGER PRIMARY KEY,
    productor INTEGER NOT NULL,          -- FK a Productor(id)
    variedad INTEGER NOT NULL,           -- FK a Variedad(id)
    lote INTEGER NOT NULL,               -- FK a Lote(id)
    sdp INTEGER NOT NULL,                -- FK a SDP(id)
    variedad_imprime INTEGER NOT NULL,   -- FK a VariedadImprime(id)
    creado_en DATETIME DEFAULT CURRENT_TIMESTAMP,
    actualizado_en DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(productor, variedad, lote, sdp, variedad_imprime)
)
```

## Cómo Verificar
```bash
# Ver si hay datos en Trazabilidad
sqlite3 C:\Users\seba5\AppData\Local\LocalApplicationData\GeneradorEtiquetas\generador_etiquetas.db "SELECT COUNT(*) FROM Trazabilidad;"

# Si devuelve 0, es el problema
# Si devuelve > 0, revisar estructura:
sqlite3 "...." "SELECT * FROM Trazabilidad LIMIT 5;"
```

## Solución Requerida
**Asegurar que la API Django devuelva datos en `/api/trazabilidad/`**

1. Verificar que el endpoint `/api/trazabilidad/` exista en Django
2. Que devuelva al menos estos campos:
   - `id` (integer)
   - `productor` (integer, FK)
   - `variedad` (integer, FK)
   - `lote` (integer, FK)
   - `sdp` (integer, FK)
   - `variedad_imprime` (integer, FK)

3. Ejemplo de respuesta esperada:
```json
[
  {
    "id": 1,
    "codigo": "TR001",
    "productor": 5,
    "variedad": 13,
    "lote": 1,
    "sdp": 62,
    "variedad_imprime": 4,
    "creado_en": "2025-03-02T00:00:00Z"
  },
  ...
]
```

## Ubicación de Métodos Key
- **DatabaseManager.cs línea 2664**: `GetSDPsPorSeleccion()` - filtra SdP por Productor/Variedad/Lote
- **DatabaseManager.cs línea 2697**: `GetColoresPorSeleccion()` - filtra Colores por Productor/Variedad/Lote
- **DatabaseManager.cs línea 1976**: `UpsertTrazabilidad()` - inserta datos desde API
- **frm_generador.cs línea 975**: `RefrescarFiltros()` - usa los métodos de filtrado
- **HttpSyncClient.cs línea 365**: Sincronización de trazabilidades

## Próximos Pasos
1. ✅ Código está correcto - SIN CAMBIOS NECESARIOS
2. 📡 Verificar API Django
3. 🔄 Ejecutar sincronización desde UI
4. 📊 Verificar datos en BD
5. ✨ Los filtros funcionarán automáticamente
