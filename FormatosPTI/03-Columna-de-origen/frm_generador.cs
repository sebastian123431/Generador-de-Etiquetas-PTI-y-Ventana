using System;
using System.Collections.Generic;
using System.Globalization;
using System.ComponentModel;
using System.Data;
using System.Data.SQLite;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Printing;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows.Forms;
using LabelKit_2022;
using LabelKit_PLU_2022;
using DB = WindowsFormsApplication1.Data;
using WindowsFormsApplication1.Data;

namespace WindowsFormsApplication1
{
    [System.ComponentModel.DesignerCategory("Form")]
    public partial class frm_generador : Form
    {
        private readonly SeguimientoActualizacionesEtiquetas _seguimiento;
        /// <summary>
        /// Constructor del formulario generador PTI
        /// Inicializa todos los componentes visuales del formulario
        /// </summary>
        public frm_generador() : this(null)
        {
        }

        internal frm_generador(SeguimientoActualizacionesEtiquetas seguimiento)
        {
            _seguimiento = seguimiento;
            this.InitializeComponent();
            this.Icon = MarcaAplicacion.Icono;
            this.AcceptButton = this.button7;
            SubscribeCatalogUpdates();
        }

        // ----------------- Handlers y helpers faltantes para que compile el diseñador
        private void btn_copiar_Click(object sender, EventArgs e)
        {
            try
            {
                if (this.pb_etiqueta.Image == null)
                {
                    MessageBox.Show("No hay una etiqueta generada para copiar.", "Advertencia", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }

                // Copiar la etiqueta tal como se ve (horizontal)
                Clipboard.SetDataObject(this.pb_etiqueta.Image, true);
            }
            catch (Exception ex)
            {
                MessageBox.Show("Error al copiar la etiqueta: " + ex.Message, "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        private void btn_guardar_Click(object sender, EventArgs e)
        {
        }

        // Nombre solicitado por el diseñador: Form1_Load
        private async void Form1_Load(object sender, EventArgs e)
        {
            try
            {
                // Invalidar caché para que los combos carguen datos frescos de SQLite
                DataCache.InvalidateAll();

                // Run the database checks and synchronization in a background task
                await Task.Run(async () =>
                {
                    var db = DatabaseManager.Instance;
                    bool needSync =
                        db.GetProductoresItems().Count == 0 ||
                        db.GetVariedadesItems().Count == 0 ||
                        db.GetVariedadesImprime().Count == 0 ||
                        db.GetGTINs().Count == 0 ||
                        TrazabilidadVacia(db);

                    if (needSync)
                    {
                        await SincronizarDatosDesdeAPI_Interno(mostrarMensaje: false);
                    }
                });

                // Reload all combos on the UI thread
                RecargarTodosCombos();
                this.pb_etiqueta.Image = null;
            }
            catch (Exception ex)
            {
                // Log the exception for debugging purposes
                System.Diagnostics.Debug.WriteLine($"[Form1_Load ERROR] {ex.Message}");
            }
        }

        // Temporada 2026/2027 del Voice Pick Code (configurable dinámicamente)
        private static int AnioInicioTemporadaPti
        {
            get
            {
                try
                {
                    string anio = DatabaseManager.Instance.GetConfigValue("temporada_activa_inicio", "2026");
                    if (int.TryParse(anio, out int val) && val >= 2000 && val <= 2100)
                        return val;
                }
                catch { }
                return 2026;
            }
        }

        private static (string PackDate, string YYMMDD) ObtenerFechasPti(string codigo)
        {
            var error = ("ERROR", "ERROR");
            if (codigo == null || !Regex.IsMatch(codigo, @"\A[0-9]{4}\z"))
                return error;

            int periodo = int.Parse(codigo.Substring(0, 2), CultureInfo.InvariantCulture);
            if (periodo < 1 || periodo > 7)
                return error;

            int dia = int.Parse(codigo.Substring(2, 2), CultureInfo.InvariantCulture);
            bool antesDeEnero = periodo <= 2;
            int mes = antesDeEnero ? periodo + 10 : periodo - 2;
            int anio = antesDeEnero ? AnioInicioTemporadaPti : AnioInicioTemporadaPti + 1;
            if (dia < 1 || dia > DateTime.DaysInMonth(anio, mes))
                return error;

            var fecha = new DateTime(anio, mes, dia);
            return (fecha.ToString("MMM dd", CultureInfo.InvariantCulture),
                    fecha.ToString("yyMMdd", CultureInfo.InvariantCulture));
        }

        // Evita re-entradas/duplicados al sincronizar (por eventos o múltiples aperturas)
        private bool _syncInProgress = false;
        private bool _syncMensajeMostrado = false;


        // Evita re-entradas de eventos al rebindear combos
        private bool _updatingCombos = false;

private void SubscribeCatalogUpdates()
{
    try
    {
        if (WebSocketClient.Instance != null)
        {
            // Primero, desuscribir si ya está suscrito (evita duplicados)
            WebSocketClient.Instance.CatalogRefreshed -= WebSocket_CatalogRefreshed;
            // Luego suscribir
            WebSocketClient.Instance.CatalogRefreshed += WebSocket_CatalogRefreshed;
        }

        this.FormClosed += (s, e) =>
        {
            try
            {
                if (WebSocketClient.Instance != null)
                    WebSocketClient.Instance.CatalogRefreshed -= WebSocket_CatalogRefreshed;
            }
            catch { }
        };
    }
    catch { }
}

private void WebSocket_CatalogRefreshed(object sender, string catalogKey)
{
    if (this.IsDisposed) return;

    try
    {
        // Siempre en el hilo de UI
        if (this.InvokeRequired)
        {
            this.BeginInvoke(new Action(() => WebSocket_CatalogRefreshed(sender, catalogKey)));
            return;
        }

        // Refresca lo mínimo para no resetear toda la UI
        switch ((catalogKey ?? "").ToLowerInvariant())
                {
                    case "productores":
                        Llena_Productor();
                        RefrescarFiltros();
                        break;

                    case "variedades":
                        Llena_Variedad();
                        Llena_lotes();
                        RefrescarFiltros();
                        break;

                    case "lotes":
                        Llena_lotes();
                        RefrescarFiltros();
                        break;

                    case "packings":
                        Llena_Packing();
                        break;

                    case "tipos_embalaje":
                        LlenaEmbalaje();
                        Llena_variedad_imprime();
                        Llena_GTIN();
                        break;

                    case "calibres":
                        Llena_Calibre();
                        break;

                    case "gtins":
                        Llena_GTIN();
                        break;

                    case "sdps":
                        RefrescarFiltros();
                        break;

                    case "pesos":
                        Llena_Peso();
                        break;

                    case "categorias_sag":
                        Llena_CategoriaSAG();
                        break;

                    case "colores":
                        Llena_Colores();
                        RefrescarFiltros();
                        break;

                    case "variedades_imprime":
                        Llena_variedad_imprime();
                        Llena_GTIN();
                        RefrescarFiltros();
                        break;
                }

            }
            catch (Exception)
            {
            }
        }

        /// <summary>
        /// Llena el combo box de tipos de embalaje según el modo seleccionado
        /// Si el checkbox de peso fijo está marcado, carga tipos de embalaje para peso fijo (CL, PG)
        /// Si no, carga tipos de embalaje estándar (BP, BSU, BZU, PP, SL)
        /// </summary>
        private void LlenaEmbalaje()
        {
            System.Diagnostics.Debug.WriteLine($"\n[LlenaEmbalaje] ========== INICIO ==========");
            System.Diagnostics.Debug.WriteLine($"[LlenaEmbalaje] Peso fijo: {this.chb_pesofijo.Checked}");

            List<DB.Item> embalajes;

            // 1) Intento (compatibilidad): usar el método existente del DatabaseManager
            try
            {
                var db = DatabaseManager.Instance;
                embalajes = db.GetTipoEmbalajePorPesoFijo(this.chb_pesofijo.Checked);
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[LlenaEmbalaje] ERROR llamando GetTipoEmbalajePorPesoFijo: {ex.Message}");
                embalajes = new List<DB.Item>();
            }

            // 2) Si viene vacío (o con textos vacíos), hacer consulta segura que usa DATO o DESCRIPCION
            if (embalajes == null)
                embalajes = new List<DB.Item>();

            bool todosVacios = embalajes.Count > 0;
            foreach (var it in embalajes)
            {
                if (it != null && !string.IsNullOrWhiteSpace(it.Dato))
                {
                    todosVacios = false;
                    break;
                }
            }

            if (embalajes.Count == 0 || todosVacios)
            {
                var listaSegura = GetTipoEmbalajeSeguro(this.chb_pesofijo.Checked);
                if (listaSegura.Count > 0)
                    embalajes = listaSegura;
            }

            // 3) Fallback final: todos los activos (para no dejar el combo vacío)
            if (embalajes.Count == 0)
                embalajes = GetTipoEmbalajeActivosSeguro();

            System.Diagnostics.Debug.WriteLine($"[LlenaEmbalaje] Items finales: {embalajes.Count}");

            if (embalajes.Count == 0)
            {
                System.Diagnostics.Debug.WriteLine("[LlenaEmbalaje] ⚠️  NO HAY DATOS EN BD (TipoEmbalaje)");
                System.Diagnostics.Debug.WriteLine("[LlenaEmbalaje] Revisa: sincronización API, endpoint tipo-embalaje/tipo_embalaje y tabla TipoEmbalaje.");
            }
            else
            {
                foreach (var e in embalajes)
                    System.Diagnostics.Debug.WriteLine($"[LlenaEmbalaje] ✓ Embalaje: '{e?.Dato}' (ID: {e?.Id})");
            }

            this.cmb_tipo_embalaje.DisplayMember = "Dato";
            this.cmb_tipo_embalaje.ValueMember = "Id";
            this.cmb_tipo_embalaje.DataSource = embalajes;
            this.cmb_tipo_embalaje.SelectedIndex = embalajes.Count > 0 ? 0 : -1;

            System.Diagnostics.Debug.WriteLine($"[LlenaEmbalaje] ========== FIN ==========\n");
        }

        /// <summary>
        /// Carga tipos de embalaje de forma "segura":
        /// - Soporta dato NULL/vacío usando descripcion como fallback
        /// - Filtra por peso_fijo con COALESCE
        /// </summary>
		private List<WindowsFormsApplication1.Data.Item> GetTipoEmbalajeSeguro(bool pesoFijo)
        {
            var result = new List<DB.Item>();

            try
            {
				using (var conn = DatabaseManager.Instance.GetConnection())
                {
                    conn.Open();
                    EnsureTipoEmbalajeTableExists(conn);

                    string query = @"
                SELECT id,
                       COALESCE(NULLIF(TRIM(dato),''), NULLIF(TRIM(descripcion),''), '') AS texto
                FROM TipoEmbalaje
                WHERE activo = 1
                  AND COALESCE(peso_fijo, 0) = @peso_fijo
                ORDER BY texto ASC";

                    using (var cmd = new SQLiteCommand(query, conn))
                    {
                        cmd.Parameters.AddWithValue("@peso_fijo", pesoFijo ? 1 : 0);

                        using (var reader = cmd.ExecuteReader())
                        {
                            while (reader.Read())
                            {
                                int id = reader.IsDBNull(0) ? 0 : reader.GetInt32(0);
                                string texto = reader.IsDBNull(1) ? "" : reader.GetString(1);
                                result.Add(new DB.Item(texto, id));
                            }
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[GetTipoEmbalajeSeguro] ERROR: {ex.Message}\n{ex.StackTrace}");
            }

            return result;
        }

        /// <summary>
        /// Fallback: trae todos los embalajes activos (sin filtrar por peso_fijo),
        /// usando dato/descripcion como texto.
        /// </summary>
        private List<WindowsFormsApplication1.Data.Item> GetTipoEmbalajeActivosSeguro()
        {
            var result = new List<WindowsFormsApplication1.Data.Item>();

            try
            {
				using (var conn = DatabaseManager.Instance.GetConnection())
                {
                    conn.Open();
                    EnsureTipoEmbalajeTableExists(conn);

                    string query = @"
                SELECT id,
                       COALESCE(NULLIF(TRIM(dato),''), NULLIF(TRIM(descripcion),''), '') AS texto
                FROM TipoEmbalaje
                WHERE activo = 1
                ORDER BY texto ASC";

                    using (var cmd = new SQLiteCommand(query, conn))
                    using (var reader = cmd.ExecuteReader())
                    {
                        while (reader.Read())
                        {
                            int id = reader.IsDBNull(0) ? 0 : reader.GetInt32(0);
                            string texto = reader.IsDBNull(1) ? "" : reader.GetString(1);
                            result.Add(new DB.Item(texto, id));
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[GetTipoEmbalajeActivosSeguro] ERROR: {ex.Message}\n{ex.StackTrace}");
            }

            return result;
        }

        private void EnsureTipoEmbalajeTableExists(SQLiteConnection conn)
        {
            // Si no existe la tabla, la creamos para evitar fallos en primera ejecución
            const string createTable = @"
        CREATE TABLE IF NOT EXISTS TipoEmbalaje (
            id INTEGER PRIMARY KEY,
            dato TEXT,
            descripcion TEXT,
            activo INTEGER,
            peso_fijo INTEGER
        )";

            using (var cmd = new SQLiteCommand(createTable, conn))
            {
                cmd.ExecuteNonQuery();
            }
        }


        // Token: 0x06000118 RID: 280 RVA: 0x00014185 File Offset: 0x00012385
        private void cmb_titulo1_SelectedIndexChanged(object sender, EventArgs e)
        {
            // cmb_titulo1 es ahora Color - al cambiar color, limpiar vista previa
            this.pb_etiqueta.Image = null;
        }

        private void cmb_gtin_SelectedIndexChanged(object sender, EventArgs e)
        {
            System.Diagnostics.Debug.WriteLine("\n[cmb_gtin_SelectedIndexChanged] INICIO");

            try
            {
                if (this.cmb_gtin.SelectedItem is DB.GTINItem gtin)
                {
                    _gtinSeleccionado = gtin;
                    System.Diagnostics.Debug.WriteLine($"[cmb_gtin_SelectedIndexChanged] ✓ GTIN capturado directo: {gtin.Gtin}, PLU: {gtin.Plu}, CodBolsa: {gtin.CodBolsa}");
                }
                else
                {
                    // Fallback: cuando el binding no entrega GTINItem, resolvemos por SelectedValue
                    int? gtinId = TryGetSelectedId(this.cmb_gtin);
                    if (gtinId.HasValue)
                    {
                        var gtinDb = DatabaseManager.Instance.GetGTINById(gtinId.Value);
                        if (gtinDb != null)
                        {
                            _gtinSeleccionado = gtinDb;
                            System.Diagnostics.Debug.WriteLine($"[cmb_gtin_SelectedIndexChanged] ✓ GTIN capturado por id={gtinId}: {gtinDb.Gtin}, PLU: {gtinDb.Plu}, CodBolsa: {gtinDb.CodBolsa}");
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[cmb_gtin_SelectedIndexChanged ERROR] {ex.Message}");
            }

            System.Diagnostics.Debug.WriteLine("[cmb_gtin_SelectedIndexChanged] FIN\n");
            this.pb_etiqueta.Image = null;
        }

        // Token: 0x0600011A RID: 282
        private void cmb_variedad_SelectedIndexChanged(object sender, EventArgs e)
        {
            if (_updatingCombos) return;

            try
            {
                _updatingCombos = true;

                this.Llena_lotes();
                this.Llena_variedad_imprime();
                this.Llena_GTIN();
                this.RefrescarFiltros();
            }
            finally
            {
                _updatingCombos = false;
            }

            this.pb_etiqueta.Image = null;
        }

        private void Llena_variedad_imprime()
        {
            var productorId = TryGetSelectedId(this.cmb_productor);
            var variedadId = TryGetSelectedId(this.cmb_variedad);
            var loteId = TryGetSelectedId(this.cmb_lote);

            // STRICT: VariedadImprime permitidas por Trazabilidad + vínculo Variedad<->VariedadImprime
            // y con al menos un GTIN enlazado que calce con peso_fijo.
            var variedadesImprime = GetVariedadImprimePorSeleccionStrict(productorId, variedadId, loteId, this.chb_pesofijo.Checked);

            this.cmb_variedad_Imprime.DisplayMember = "Dato";
            this.cmb_variedad_Imprime.ValueMember = "Id";
            this.cmb_variedad_Imprime.DataSource = variedadesImprime;
            this.cmb_variedad_Imprime.SelectedIndex = variedadesImprime.Count > 0 ? 0 : -1;

            System.Diagnostics.Debug.WriteLine($"[Llena_variedad_imprime] productor={productorId}, variedad={variedadId}, lote={loteId}, peso_fijo={this.chb_pesofijo.Checked}, items={variedadesImprime.Count}");

            // Al cambiar la variedad imprime, refrescamos GTIN
            this.Llena_GTIN();
        }


        private void Llena_GTIN()
        {
            // STRICT: el filtro sale de VariedadImprime_GTIN (sin fallbacks a GTIN completo)
            int? variedadImprimeId = TryGetSelectedId(this.cmb_variedad_Imprime);
            if (!variedadImprimeId.HasValue)
                variedadImprimeId = DatabaseManager.Instance.GetVariedadImprimeIdByDato(this.cmb_variedad_Imprime.Text);

            var gtins = GetGTINsPorVariedadImprimeStrict(variedadImprimeId, this.chb_pesofijo.Checked);

            System.Diagnostics.Debug.WriteLine($"[Llena_GTIN] variedad_imprime_id: {variedadImprimeId}, peso_fijo: {this.chb_pesofijo.Checked}, items: {gtins.Count}");

            this.cmb_gtin.DisplayMember = "Gtin";
            this.cmb_gtin.ValueMember = "Id";
            this.cmb_gtin.DataSource = gtins;
            this.cmb_gtin.SelectedIndex = gtins.Count > 0 ? 0 : -1;

            _gtinSeleccionado = gtins.Count > 0 ? gtins[0] : null;
        }

        private async void button7_Click(object sender, EventArgs e)
        {
            string fechaAgricola = txt_fecha_agricola.Text.Trim();

            // Validar que todos los campos necesarios estén seleccionados
            if (this.cmb_productor.SelectedItem == null ||
                this.cmb_variedad.SelectedItem == null ||
                this.cmb_lote.SelectedItem == null ||
                this.cmb_variedad_Imprime.SelectedItem == null ||
                this.cmb_gtin.SelectedItem == null ||
                this.cmb_tipo_embalaje.SelectedItem == null ||
                this.cmb_titulo2.SelectedItem == null ||
                this.cmb_packing.SelectedItem == null ||
                this.cmb_cat1.SelectedItem == null ||
                this.cmb_calibre.SelectedItem == null ||
                this.cmb_titulo1.SelectedItem == null ||
                string.IsNullOrWhiteSpace(this.txt_linea.Text))
            {
                MessageBox.Show("Por favor, complete todos los campos requeridos antes de generar la etiqueta.", "Campos incompletos", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            var li = txt_linea.Text.Trim();

            if (li.Length < 2)
            {
                MessageBox.Show("Línea debe tener al menos 2 caracteres.");
                return;
            }

            // Recopilar TODOS los datos de UI ANTES de entrar al hilo secundario
            try
            {
                System.Diagnostics.Debug.WriteLine("[button7_Click] Recopilando datos de UI...");

                // Capturar datos de controles UI en el hilo principal (CRÍTICO)
                var uiData = new
                {
                    FechaAgricola = fechaAgricola,
                    Linea = li,
                    LoteTxt = cmb_lote.Text.Trim(),
                    ProductorDato = cmb_productor.Text.Trim(),
                    ProductorId = TryGetSelectedId(cmb_productor) ?? 0,
                    VariedadImpDato = cmb_variedad_Imprime.Text.Trim(),
                    VariedadImpId = TryGetSelectedId(cmb_variedad_Imprime) ?? 0,
                    EspecieColor = cmb_titulo1.Text.Trim(),
                    PesoNeto = cmb_titulo2.Text.Trim(),
                    Calibre = cmb_calibre.Text.Trim(),
                    TipoEmb = cmb_tipo_embalaje.Text.Trim(),
                    Sdp = cbx_sdp.Text.Trim(),
                    PackingId = TryGetSelectedId(cmb_packing) ?? 0,
                    CspSeleccionado = GetCspSeleccionado(),
                    GtinSeleccionado = _gtinSeleccionado,
                    EsPesoFijo = chb_pesofijo.Checked,
                    TxtDate = txt_date.Text.Trim()
                };

                // Liberar imagen anterior ANTES de generar
                var imagenAnterior = this.pb_etiqueta.Image;
                this.pb_etiqueta.Image = null;
                imagenAnterior?.Dispose();

                // AHORA sí generar en hilo secundario (sin acceso a UI)
                System.Diagnostics.Debug.WriteLine("[button7_Click] Generando etiqueta en hilo de fondo...");
                Bitmap etiqueta = await Task.Run(() => GenerarEtiquetaPTI_Optimizado(uiData));

                // Asignar resultado en el hilo UI (thread-safe con await)
                if (txt_fecha_agricola.Text.Trim() == fechaAgricola)
                {
                    var anterior = this.pb_etiqueta.Image;
                    this.pb_etiqueta.Image = etiqueta;
                    anterior?.Dispose();
                    if (etiqueta != null && ObtenerFechasPti(fechaAgricola).PackDate != "ERROR")
                        _seguimiento?.RegistrarGeneracion("pti");
                    System.Diagnostics.Debug.WriteLine("[button7_Click] ✓ Etiqueta generada exitosamente");
                }
                else
                {
                    etiqueta?.Dispose();
                }
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[button7_Click ERROR] {ex.Message}\n{ex.StackTrace}");
                MessageBox.Show("Error al generar la etiqueta: " + ex.Message, "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        private void ButtonSave_MouseLeave(object sender, EventArgs e)
        {
            // Implementar lógica si es necesario
        }

        private void ButtonSave_MouseEnter(object sender, EventArgs e)
        {
            // Implementar lógica si es necesario
        }


        // Handlers genéricos (están referenciados desde Designer)
        private void Button_MouseEnter(object sender, EventArgs e)
        {
            // Efecto hover opcional. Dejar vacío si no se usa.
        }

        private void Button_MouseLeave(object sender, EventArgs e)
        {
            // Efecto hover opcional. Dejar vacío si no se usa.
        }

        private void label1_Click(object sender, EventArgs e)
        {
            // Sin lógica
        }

        private void label8_Click(object sender, EventArgs e)
        {
            // Sin lógica
        }
        private void cmb_packing_SelectedIndexChanged(object sender, EventArgs e)
        {
            // Actualiza el CSP (código packing) en base al valor seleccionado.
            // Importante: el combo puede venir con formato "Nombre .... 176864" (hardcode) o desde BD.
            ActualizarCspDesdePacking();
            this.pb_etiqueta.Image = null;
        }

        private void txt_fecha_agricola_TextChanged(object sender, EventArgs e)
        {
            var imagenAnterior = pb_etiqueta.Image;
            pb_etiqueta.Image = null;
            imagenAnterior?.Dispose();
        }

        private void txt_linea_TextChanged(object sender, EventArgs e)
        {
            // Implementar lógica si es necesario
        }

        private void cmb_tipo_embalaje_SelectedIndexChanged(object sender, EventArgs e)
        {
            // Implementar lógica si es necesario
        }

        private void cmb_titulo2_SelectedIndexChanged(object sender, EventArgs e)
        {
            // Implementar lógica si es necesario
        }

        private void chb_pesofijo_CheckedChanged(object sender, EventArgs e)
        {
            if (_updatingCombos) return;

            try
            {
                _updatingCombos = true;

                // Peso fijo afecta: embalaje, variedad imprime (por GTIN) y GTIN
                this.LlenaEmbalaje();
                this.Llena_variedad_imprime();
                this.Llena_GTIN();
                this.RefrescarFiltros();
            }
            finally
            {
                _updatingCombos = false;
            }

            this.pb_etiqueta.Image = null;
        }


        private void cmb_variedad_Imprime_SelectedIndexChanged(object sender, EventArgs e)
        {
            if (_updatingCombos) return;

            try
            {
                _updatingCombos = true;
                this.Llena_GTIN();
                this.RefrescarFiltros();
            }
            finally
            {
                _updatingCombos = false;
            }

            this.pb_etiqueta.Image = null;
        }


        private void cmb_cat1_SelectedIndexChanged(object sender, EventArgs e)
        {
            // Implementar lógica si es necesario
        }

        private void cmb_lote_SelectedIndexChanged(object sender, EventArgs e)
        {
            if (_updatingCombos) return;

            try
            {
                _updatingCombos = true;

                this.Llena_variedad_imprime();
                this.Llena_GTIN();
                this.RefrescarFiltros();
            }
            finally
            {
                _updatingCombos = false;
            }

            this.pb_etiqueta.Image = null;
        }

        private void cmb_productor_SelectedIndexChanged(object sender, EventArgs e)
        {
            if (_updatingCombos) return;

            try
            {
                _updatingCombos = true;

                // Productor define el universo enlazado (Trazabilidad)
                this.Llena_Variedad();
                this.Llena_lotes();
                this.Llena_variedad_imprime();
                this.Llena_GTIN();
                this.RefrescarFiltros();
            }
            finally
            {
                _updatingCombos = false;
            }

            this.pb_etiqueta.Image = null;
        }

        private void cmb_sdp_SelectedIndexChanged(object sender, EventArgs e)
        {
            RefrescarFiltros();
            this.pb_etiqueta.Image = null;
        }

        private void cmb_calibre_SelectedIndexChanged(object sender, EventArgs e)
        {
            // Implementar lógica si es necesario
        }


        // =====================================================
        // Packing -> CSP (para imprimir en PTI)
        // =====================================================
        private long? _cspSeleccionado = null;
        public long? GetCspSeleccionado() => _cspSeleccionado;

        // =====================================================
        // GTIN Data (para vincular con la etiqueta)
        // =====================================================
        private DB.GTINItem _gtinSeleccionado = null;
        public DB.GTINItem GetGTINSeleccionado() => _gtinSeleccionado;

        /// <summary>
        /// Verifica si la tabla Trazabilidad está vacía o no tiene datos con color real.
        /// Se usa para forzar re-sincronización después de la migración que agregó la columna color.
        /// </summary>
        private bool TrazabilidadVacia(DatabaseManager db)
        {
            try
            {
                using (var conn = db.GetConnection())
                {
                    conn.Open();
                    using (var cmd = new SQLiteCommand("SELECT COUNT(*) FROM Trazabilidad", conn))
                    {
                        var count = Convert.ToInt64(cmd.ExecuteScalar());
                        if (count == 0) return true;
                    }
                    // Si hay filas pero todas tienen color=0, también necesita re-sync
                    using (var cmd = new SQLiteCommand("SELECT COUNT(*) FROM Trazabilidad WHERE color > 0", conn))
                    {
                        var countConColor = Convert.ToInt64(cmd.ExecuteScalar());
                        return countConColor == 0;
                    }
                }
            }
            catch { return true; }
        }

        /// <summary>
        /// Llena el combo de Packing. Si hay datos en SQLite, los usa.
        /// Si no hay datos o falla la consulta, deja el hardcode del Designer.
        /// </summary>
        private void Llena_Packing()
        {
            try
            {
                var db = DatabaseManager.Instance;
                var packings = db.GetPackingItems(mostrarCodigoSector: true); // List<DatabaseManager.Item> (Id, Dato)
                if (packings == null) packings = new List<DB.Item>();

                // Normalizar texto: quitar sufijo 'CSP:xxxxx' si está presente, conservando el Id
                var cleaned = new List<DB.Item>();
                foreach (var p in packings)
                {
                    string dato = p?.Dato ?? "";
                    try
                    {
                        int idx = dato.IndexOf("CSP:", StringComparison.OrdinalIgnoreCase);
                        if (idx >= 0)
                            dato = dato.Substring(0, idx).Trim();
                    }
                    catch { }
                    cleaned.Add(new DB.Item(dato, p?.Id ?? 0));
                }

                BindCombo(this.cmb_packing, cleaned);
            }
            catch
            {
                BindCombo(this.cmb_packing, new List<DB.Item>());
            }
        }

        /// <summary>
        /// Actualiza el CSP seleccionado usando:
        /// 1) Si el combo viene desde BD: usa el CSP del registro seleccionado.
        /// 2) Si viene hardcode: toma el último token numérico.
        /// Nota: si ya separaste CSP en DB y lo traes como campo, lo ideal es mapearlo
        /// en el DataSource a un objeto que contenga Csp directamente.
        /// </summary>
        private void ActualizarCspDesdePacking()
        {
            try
            {
                int? packingId = TryGetSelectedId(this.cmb_packing);
                if (packingId.HasValue)
                {
                    _cspSeleccionado = DatabaseManager.Instance.GetCspByPackingId(packingId.Value);
                    return;
                }
            }
            catch
            {
                // seguimos con fallback textual
            }

            // Fallback (hardcode o texto libre)
            _cspSeleccionado = ExtraerCspDesdeTexto(this.cmb_packing.Text);
        }

        private long? ExtraerCspDesdeTexto(string s)
        {
            if (string.IsNullOrWhiteSpace(s)) return null;
            var parts = s.Trim().Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length == 0) return null;

            // último token
            if (long.TryParse(parts[parts.Length - 1], NumberStyles.Integer, CultureInfo.InvariantCulture, out var csp))
                return csp;

            return null;
        }

        // =====================================================
        // SDP + Color (filtrados por Trazabilidad)
        // =====================================================
        /// <summary>
        /// Refresca SdP, Color y Producto según Productor/Variedad/Lote.
        /// Si no hay trazabilidad, hace fallback a listas completas activas.
        /// </summary>
        private void RefrescarFiltros()
        {
            try
            {
                var db = DatabaseManager.Instance;

                int? productorId = TryGetSelectedId(this.cmb_productor);
                int? variedadId = TryGetSelectedId(this.cmb_variedad);
                int? loteId = TryGetSelectedId(this.cmb_lote);
                int? variedadImprimeId = TryGetSelectedId(this.cmb_variedad_Imprime);

                // SdP (filtrado por Trazabilidad)
                var sdps = db.GetSDPsPorSeleccion(productorId, variedadId, loteId, variedadImprimeId);
                BindCombo(this.cbx_sdp, sdps ?? new List<DB.Item>());
                this.cbx_sdp.Enabled = false;

                // Color (filtrado automáticamente; NO seleccionable por el usuario)
                this.Llena_Colores();
                this.cmb_titulo1.Enabled = false;

                var coloresCount = (this.cmb_titulo1.DataSource as List<DB.Item>)?.Count ?? 0;
                System.Diagnostics.Debug.WriteLine($"[RefrescarFiltros] SdP: {sdps?.Count ?? 0}, Colores: {coloresCount}");

                // Como el Designer no tiene evento para cbx_sdp, lo enganchamos aquí
                this.cbx_sdp.SelectedIndexChanged -= CbxSdpChanged_Data;
                this.cbx_sdp.SelectedIndexChanged += CbxSdpChanged_Data;
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[RefrescarFiltros ERROR] {ex.Message}");
            }
        }

        // Fallback: traer todos los SdP/Colores desde tablas base (cuando Trazabilidad no tiene registros aún)
        private List<DB.Item> GetAllSdpsFromDb()
        {
            var result = new List<DB.Item>();
            try
            {
                using (var conn = DatabaseManager.Instance.GetConnection())
                {
                    conn.Open();
                    using (var cmd = new System.Data.SQLite.SQLiteCommand("SELECT id, dato FROM SDP WHERE activo = 1 ORDER BY dato", conn))
                    using (var reader = cmd.ExecuteReader())
                    {
                        while (reader.Read())
                        {
                            result.Add(new DB.Item(reader.GetString(1), reader.GetInt32(0)));
                        }
                    }
                }
            }
            catch
            {
                // si falla, devolvemos lista vacía
            }
            return result;
        }

        private List<DB.Item> GetAllColoresFromDb()
        {
            var result = new List<DB.Item>();
            try
            {
                using (var conn = DatabaseManager.Instance.GetConnection())
                {
                    conn.Open();
                    // Asegurar que la tabla existe
                    string createTable = @"CREATE TABLE IF NOT EXISTS Color (
				id INTEGER PRIMARY KEY,
				nombre TEXT,
				descripcion TEXT,
				activo INTEGER
			)";
                    using (var cmdCreate = new System.Data.SQLite.SQLiteCommand(createTable, conn))
                    {
                        cmdCreate.ExecuteNonQuery();
                    }
                    using (var cmd = new System.Data.SQLite.SQLiteCommand("SELECT id, nombre FROM Color WHERE activo = 1 ORDER BY nombre", conn))
                    using (var reader = cmd.ExecuteReader())
                    {
                        while (reader.Read())
                        {
                            result.Add(new DB.Item(reader.GetString(1), reader.GetInt32(0)));
                        }
                    }
                }
            }
            catch
            {
                // si falla, devolvemos lista vacía
            }
            return result;
        }

        private void CbxSdpChanged_Data(object sender, EventArgs e)
        {
            RefrescarFiltros();
            this.pb_etiqueta.Image = null;
        }

        // =====================================================
        // Sincronización y Caché de Datos
        // =====================================================
        /// <summary>
        ///
        /// </summary>
        private async Task<bool> SincronizarDatosDesdeAPI_Interno(bool mostrarMensaje)
        {
            if (_syncInProgress) return false;
            _syncInProgress = true;

            try
            {
                var httpClient = HttpSyncClient.Instance;
                var progress = new Progress<(int percentage, string message)>(report =>
                {
                    System.Diagnostics.Debug.WriteLine($"[SYNC] {report.percentage}% - {report.message}");
                });

                var (success, message) = await httpClient.SincronizarTodoAsync(progress);

                if (success)
                {
                    System.Diagnostics.Debug.WriteLine("[SYNC] ✓ Sincronización exitosa");

                    if (mostrarMensaje && !_syncMensajeMostrado)
                    {
                        _syncMensajeMostrado = true;
                        MessageBox.Show(
                            "Sincronización completada exitosamente.\n\nLos datos han sido actualizados.",
                            "Sincronización",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Information
                        );
                    }

                    // Forzar GC después de sincronización masiva
                    GC.Collect(0, GCCollectionMode.Optimized);
                    GC.WaitForPendingFinalizers();

                    return true;
                }

                System.Diagnostics.Debug.WriteLine($"[SYNC] ✗ Error: {message}");
                if (mostrarMensaje)
                    MessageBox.Show($"Error en sincronización:\n{message}", "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return false;
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[SYNC ERROR] {ex.Message}");
                if (mostrarMensaje)
                    MessageBox.Show($"Error al sincronizar:\n{ex.Message}", "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return false;
            }
            finally
            {
                _syncInProgress = false;
            }
        }

        public async void SincronizarDatosDesdeAPI()
        {
            // Mantener firma original por compatibilidad
            bool ok = await SincronizarDatosDesdeAPI_Interno(mostrarMensaje: true);
            if (ok)
            {
                // Invalidar caché después de sincronizar
                System.Diagnostics.Debug.WriteLine("[SYNC] Invalidando caché de datos...");
                DataCache.InvalidateAll();

                // Recargar todos los combos después de sincronizar
                RecargarTodosCombos();
            }
        }

        private void RecargarTodosCombos()
        {
            try
            {
                _updatingCombos = true;

                this.LlenaEmbalaje();
                this.Llena_Productor();

                // Dependientes de productor/trazabilidad
                this.Llena_Variedad();
                this.Llena_lotes();
                this.Llena_variedad_imprime();
                this.Llena_GTIN();

                // Catálogos independientes
                this.Llena_Packing();
                this.Llena_CategoriaSAG();
                this.Llena_Calibre();
                this.Llena_Peso();

                this.Llena_Colores();

                // SdP + Color STRICT
                RefrescarFiltros();
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[RELOAD ERROR] {ex.Message}");
            }
            finally
            {
                _updatingCombos = false;
            }
        }

        private void Llena_Productos()
        {
            // Productos ahora se cargan desde RefrescarFiltros()
            // Esta función se mantiene para compatibilidad pero cmb_titulo1 ahora usa colores
        }

        // =====================================================
        // Lectura XML (si aún aplica)
        // =====================================================
        private void LeerXML()
        {
            // Si aún usas XML para otras configuraciones, déjalo aquí.
            // Por ahora lo mantenemos vacío porque la mayoría de combos vienen desde BD.
        }

        // ==========================
        // Helpers de combos (BD)
        // ==========================
        private int? TryGetSelectedId(ComboBox cmb)
        {
            try
            {
                if (cmb == null) return null;
                if (cmb.SelectedValue is int id) return id;
                if (cmb.SelectedValue != null && int.TryParse(cmb.SelectedValue.ToString(), out var idParsed)) return idParsed;
                if (cmb.SelectedItem is DB.Item item) return item.Id;
                return null;
            }
            catch
            {
                return null;
            }
        }



        // =====================================================
        // Helpers SQL (STRICT: solo enlazados / sin fallbacks)
        // =====================================================
        private bool DbColumnExists(SQLiteConnection conn, string table, string column)
        {
            try
            {
                if (conn == null) return false;
                string safeTable = Regex.Replace(table ?? "", "[^A-Za-z0-9_]", "");
                string safeCol = Regex.Replace(column ?? "", "[^A-Za-z0-9_]", "");
                if (string.IsNullOrWhiteSpace(safeTable) || string.IsNullOrWhiteSpace(safeCol)) return false;

                using (var cmd = new SQLiteCommand($"PRAGMA table_info({safeTable})", conn))
                using (var reader = cmd.ExecuteReader())
                {
                    while (reader.Read())
                    {
                        var name = reader["name"]?.ToString();
                        if (string.Equals(name, safeCol, StringComparison.OrdinalIgnoreCase))
                            return true;
                    }
                }
            }
            catch { }
            return false;
        }

        private string GetGtinColumn(SQLiteConnection conn)
        {
            return DbColumnExists(conn, "GTIN", "gtin") ? "gtin" : "dato";
        }

        private string GetCodBolsaColumn(SQLiteConnection conn)
        {
            if (DbColumnExists(conn, "GTIN", "cod_bolsa")) return "cod_bolsa";
            if (DbColumnExists(conn, "GTIN", "codBolsa")) return "codBolsa";
            return null;
        }

        private List<DB.Item> GetVariedadesPorProductorStrict(int? productorId)
        {
            var result = new List<DB.Item>();
            if (!productorId.HasValue || productorId.Value <= 0) return result;

            using (var conn = DatabaseManager.Instance.GetConnection())
            {
                conn.Open();
                const string q = @"SELECT DISTINCT v.id, v.dato
                                   FROM Trazabilidad t
                                   INNER JOIN Variedad v ON v.id = t.variedad
                                   WHERE v.activo = 1 AND t.productor = @p
                                   ORDER BY v.dato ASC";
                using (var cmd = new SQLiteCommand(q, conn))
                {
                    cmd.Parameters.AddWithValue("@p", productorId.Value);
                    using (var r = cmd.ExecuteReader())
                    {
                        while (r.Read())
                            result.Add(new DB.Item(r.IsDBNull(1) ? "" : r.GetString(1), r.IsDBNull(0) ? 0 : r.GetInt32(0)));
                    }
                }
            }
            return result;
        }

        private List<DB.Item> GetLotesPorProductorYVariedadStrict(int? productorId, int? variedadId)
        {
            var result = new List<DB.Item>();
            if (!productorId.HasValue || productorId.Value <= 0) return result;

            using (var conn = DatabaseManager.Instance.GetConnection())
            {
                conn.Open();
                var sb = new StringBuilder();
                sb.Append(@"SELECT DISTINCT l.id, l.dato
                            FROM Trazabilidad t
                            INNER JOIN Lote l ON l.id = t.lote
                            WHERE l.activo = 1 AND t.productor = @p ");
                if (variedadId.HasValue && variedadId.Value > 0) sb.Append(" AND t.variedad = @v ");
                sb.Append(" ORDER BY l.dato ASC");

                using (var cmd = new SQLiteCommand(sb.ToString(), conn))
                {
                    cmd.Parameters.AddWithValue("@p", productorId.Value);
                    if (variedadId.HasValue && variedadId.Value > 0) cmd.Parameters.AddWithValue("@v", variedadId.Value);
                    using (var r = cmd.ExecuteReader())
                    {
                        while (r.Read())
                            result.Add(new DB.Item(r.IsDBNull(1) ? "" : r.GetString(1), r.IsDBNull(0) ? 0 : r.GetInt32(0)));
                    }
                }
            }
            return result;
        }

        private List<DB.Item> GetVariedadImprimePorSeleccionStrict(int? productorId, int? variedadId, int? loteId, bool pesoFijo)
        {
            var result = new List<DB.Item>();
            if (!productorId.HasValue || productorId.Value <= 0) return result;

            using (var conn = DatabaseManager.Instance.GetConnection())
            {
                conn.Open();

                string gtinCol = GetGtinColumn(conn);
                bool hasPeso = DbColumnExists(conn, "GTIN", "peso_fijo");

                var sb = new StringBuilder();
                sb.Append($@"SELECT vi.id, vi.dato, MIN(g.{gtinCol}) AS min_gtin
                             FROM Trazabilidad t
                             INNER JOIN VariedadImprime vi ON vi.id = t.variedad_imprime AND vi.activo = 1 ");

                // Si hay variedad seleccionada, exigir el vínculo explícito Variedad <-> VariedadImprime
                if (variedadId.HasValue && variedadId.Value > 0)
                    sb.Append(" INNER JOIN VariedadVariedadImprime_variedad mv ON mv.variedad_imprime = vi.id AND mv.variedad = @vmap ");

                sb.Append(@" INNER JOIN VariedadImprime_GTIN mig ON mig.variedad_imprime = vi.id
                             INNER JOIN GTIN g ON g.id = mig.gtin AND g.activo = 1
                             WHERE t.productor = @p ");

                if (variedadId.HasValue && variedadId.Value > 0) sb.Append(" AND t.variedad = @v ");
                if (loteId.HasValue && loteId.Value > 0) sb.Append(" AND t.lote = @l ");
                if (hasPeso) sb.Append(" AND COALESCE(g.peso_fijo,0) = @pf ");

                sb.Append(" GROUP BY vi.id, vi.dato ");
                sb.Append(" ORDER BY min_gtin ASC, vi.dato ASC ");

                using (var cmd = new SQLiteCommand(sb.ToString(), conn))
                {
                    cmd.Parameters.AddWithValue("@p", productorId.Value);
                    if (variedadId.HasValue && variedadId.Value > 0)
                    {
                        cmd.Parameters.AddWithValue("@v", variedadId.Value);
                        cmd.Parameters.AddWithValue("@vmap", variedadId.Value);
                    }
                    if (loteId.HasValue && loteId.Value > 0) cmd.Parameters.AddWithValue("@l", loteId.Value);
                    if (hasPeso) cmd.Parameters.AddWithValue("@pf", pesoFijo ? 1 : 0);

                    using (var r = cmd.ExecuteReader())
                    {
                        while (r.Read())
                            result.Add(new DB.Item(r.IsDBNull(1) ? "" : r.GetString(1), r.IsDBNull(0) ? 0 : r.GetInt32(0)));
                    }
                }
            }

            return result;
        }

        private List<DB.GTINItem> GetGTINsPorVariedadImprimeStrict(int? variedadImprimeId, bool pesoFijo)
        {
            var result = new List<DB.GTINItem>();
            if (!variedadImprimeId.HasValue || variedadImprimeId.Value <= 0) return result;

            using (var conn = DatabaseManager.Instance.GetConnection())
            {
                conn.Open();

                string gtinCol = GetGtinColumn(conn);
                string codCol = GetCodBolsaColumn(conn);
                bool hasPlu = DbColumnExists(conn, "GTIN", "plu");
                bool hasPeso = DbColumnExists(conn, "GTIN", "peso_fijo");

                var sb = new StringBuilder();
                sb.Append("SELECT g.id, g.");
                sb.Append(gtinCol);
                sb.Append(" AS gtin, ");
                sb.Append(hasPlu ? " COALESCE(g.plu,'') AS plu, " : " '' AS plu, ");
                if (!string.IsNullOrWhiteSpace(codCol))
                    sb.Append($" COALESCE(g.{codCol},'') AS cod_bolsa ");
                else
                    sb.Append(" '' AS cod_bolsa ");

                sb.Append(@"FROM VariedadImprime_GTIN mig
                            INNER JOIN GTIN g ON g.id = mig.gtin
                            WHERE g.activo = 1 AND mig.variedad_imprime = @vid ");

                if (hasPeso) sb.Append(" AND COALESCE(g.peso_fijo,0) = @pf ");
                sb.Append(" ORDER BY gtin ASC ");

                using (var cmd = new SQLiteCommand(sb.ToString(), conn))
                {
                    cmd.Parameters.AddWithValue("@vid", variedadImprimeId.Value);
                    if (hasPeso) cmd.Parameters.AddWithValue("@pf", pesoFijo ? 1 : 0);

                    using (var r = cmd.ExecuteReader())
                    {
                        while (r.Read())
                        {
                            int id = r.IsDBNull(0) ? 0 : r.GetInt32(0);
                            string gtin = r.IsDBNull(1) ? "" : r.GetString(1);
                            string plu = r.IsDBNull(2) ? "" : r.GetString(2);
                            string codBolsa = r.IsDBNull(3) ? "" : r.GetString(3);
                            result.Add(new DB.GTINItem(id, gtin, plu, codBolsa));
                        }
                    }
                }
            }

            return result;
        }

        private List<DB.Item> GetColoresPorSeleccionStrict(int? productorId, int? variedadId, int? loteId, int? variedadImprimeId, int? sdpId)
        {
            var result = new List<DB.Item>();
            if (!productorId.HasValue || productorId.Value <= 0) return result;

            using (var conn = DatabaseManager.Instance.GetConnection())
            {
                conn.Open();
                if (!DbColumnExists(conn, "Trazabilidad", "color"))
                    return result; // STRICT: si no hay vínculo, no mostramos nada

                var sb = new StringBuilder();
                sb.Append(@"SELECT DISTINCT c.id, c.nombre
                            FROM Trazabilidad t
                            INNER JOIN Color c ON c.id = t.color
                            WHERE c.activo = 1 AND t.productor = @p ");

                if (variedadId.HasValue && variedadId.Value > 0) sb.Append(" AND t.variedad = @v ");
                if (loteId.HasValue && loteId.Value > 0) sb.Append(" AND t.lote = @l ");
                if (variedadImprimeId.HasValue && variedadImprimeId.Value > 0) sb.Append(" AND t.variedad_imprime = @vi ");
                if (sdpId.HasValue && sdpId.Value > 0) sb.Append(" AND t.sdp = @sdp ");
                sb.Append(" ORDER BY c.nombre ASC");

                using (var cmd = new SQLiteCommand(sb.ToString(), conn))
                {
                    cmd.Parameters.AddWithValue("@p", productorId.Value);
                    if (variedadId.HasValue && variedadId.Value > 0) cmd.Parameters.AddWithValue("@v", variedadId.Value);
                    if (loteId.HasValue && loteId.Value > 0) cmd.Parameters.AddWithValue("@l", loteId.Value);
                    if (variedadImprimeId.HasValue && variedadImprimeId.Value > 0) cmd.Parameters.AddWithValue("@vi", variedadImprimeId.Value);
                    if (sdpId.HasValue && sdpId.Value > 0) cmd.Parameters.AddWithValue("@sdp", sdpId.Value);

                    using (var r = cmd.ExecuteReader())
                    {
                        while (r.Read())
                            result.Add(new DB.Item(r.IsDBNull(1) ? "" : r.GetString(1), r.IsDBNull(0) ? 0 : r.GetInt32(0)));
                    }
                }

                // Fallback: si Trazabilidad tiene registros para esta selección pero el color
                // referenciado no existe en la tabla Color (inconsistencia API), mostrar todos los colores activos.
                if (result.Count == 0)
                {
                    var sbCheck = new StringBuilder();
                    sbCheck.Append("SELECT COUNT(*) FROM Trazabilidad t WHERE t.color > 0 AND t.productor = @p ");
                    if (variedadId.HasValue && variedadId.Value > 0) sbCheck.Append(" AND t.variedad = @v ");
                    if (loteId.HasValue && loteId.Value > 0) sbCheck.Append(" AND t.lote = @l ");

                    using (var cmdCheck = new SQLiteCommand(sbCheck.ToString(), conn))
                    {
                        cmdCheck.Parameters.AddWithValue("@p", productorId.Value);
                        if (variedadId.HasValue && variedadId.Value > 0) cmdCheck.Parameters.AddWithValue("@v", variedadId.Value);
                        if (loteId.HasValue && loteId.Value > 0) cmdCheck.Parameters.AddWithValue("@l", loteId.Value);

                        var trazCount = Convert.ToInt64(cmdCheck.ExecuteScalar());
                        if (trazCount > 0)
                        {
                            System.Diagnostics.Debug.WriteLine($"[GetColoresPorSeleccionStrict] Trazabilidad tiene {trazCount} registros con color pero no coinciden con tabla Color. Fallback a todos los colores activos.");
                            using (var cmdAll = new SQLiteCommand("SELECT id, nombre FROM Color WHERE activo = 1 ORDER BY nombre ASC", conn))
                            using (var rAll = cmdAll.ExecuteReader())
                            {
                                while (rAll.Read())
                                    result.Add(new DB.Item(rAll.IsDBNull(1) ? "" : rAll.GetString(1), rAll.IsDBNull(0) ? 0 : rAll.GetInt32(0)));
                            }
                        }
                    }
                }
            }

            return result;
        }
        private void BindCombo(ComboBox cmb, List<DB.Item> items)
{
            if (cmb == null || items == null) return;

            cmb.BeginUpdate();
            try
            {
                // Guardar selección anterior (por Id) para intentar mantenerla
                int? prevId = null;
                try
                {
                    if (cmb.SelectedValue is int id) prevId = id;
                    else if (cmb.SelectedValue != null && int.TryParse(cmb.SelectedValue.ToString(), out var idParsed)) prevId = idParsed;
                    else if (cmb.SelectedItem is DB.Item it) prevId = it.Id;
                }
                catch { prevId = null; }

                // Re-bind SIEMPRE (evita bug cuando cambia contenido pero el count coincide)
                cmb.DataSource = null;
                cmb.Items.Clear();

                cmb.DisplayMember = "Dato";
                cmb.ValueMember = "Id";
                cmb.DataSource = items;

                if (items.Count == 0)
                {
                    cmb.SelectedIndex = -1;
                    return;
                }

                // Re-seleccionar si aún existe
                if (prevId.HasValue && items.Exists(x => x != null && x.Id == prevId.Value))
                {
                    cmb.SelectedValue = prevId.Value;
                    if (cmb.SelectedIndex < 0) cmb.SelectedIndex = 0;
                }
                else
                {
                    cmb.SelectedIndex = 0;
                }
            }
            finally
            {
                cmb.EndUpdate();
            }
        }


        // =====================================================
        // CACHÉ EN MEMORIA - Para evitar queries repetidas
        // =====================================================
        private static class DataCache
        {
            private static Dictionary<string, (List<DB.Item> data, DateTime timestamp)> _cache = 
                new Dictionary<string, (List<DB.Item>, DateTime)>();
            private static readonly TimeSpan CACHE_DURATION = TimeSpan.FromMinutes(5);
            private static readonly object _cacheLock = new object();

            public static List<DB.Item> GetOrFetch(string key, Func<List<DB.Item>> fetchFunc)
            {
                lock (_cacheLock)
                {
                    if (_cache.ContainsKey(key))
                    {
                        var (data, timestamp) = _cache[key];
                        if (DateTime.Now - timestamp < CACHE_DURATION)
                        {
                            System.Diagnostics.Debug.WriteLine($"[CACHE HIT] {key}");
                            return new List<DB.Item>(data); // Retornar copia
                        }
                    }

                    System.Diagnostics.Debug.WriteLine($"[CACHE MISS] {key} - Fetching...");
                    var freshData = fetchFunc();
                    _cache[key] = (freshData, DateTime.Now);
                    return new List<DB.Item>(freshData);
                }
            }

            public static void Invalidate(string key)
            {
                lock (_cacheLock)
                {
                    if (_cache.ContainsKey(key))
                    {
                        _cache.Remove(key);
                        System.Diagnostics.Debug.WriteLine($"[CACHE INVALIDATED] {key}");
                    }
                }
            }

            public static void InvalidateAll()
            {
                lock (_cacheLock)
                {
                    _cache.Clear();
                    System.Diagnostics.Debug.WriteLine("[CACHE INVALIDATED ALL]");
                }
            }
        }

        private void Llena_Productor()
        {
            var db = DatabaseManager.Instance;
            var productores = DataCache.GetOrFetch("productores", () => db.GetProductoresItems());
            BindCombo(this.cmb_productor, productores);
        }

        private void Llena_Variedad()
        {
            var productorId = TryGetSelectedId(this.cmb_productor);
            var variedades = GetVariedadesPorProductorStrict(productorId);
            BindCombo(this.cmb_variedad, variedades);
        }

        private void Llena_Calibre()
        {
            var db = DatabaseManager.Instance;
            var calibres = DataCache.GetOrFetch("calibres", () => db.GetCalibresItems());
            BindCombo(this.cmb_calibre, calibres);
        }

        private void Llena_Peso()
        {
            var db = DatabaseManager.Instance;
            var pesos = DataCache.GetOrFetch("pesos", () => db.GetPesoItems());
            BindCombo(this.cmb_titulo2, pesos);
        }

        private void Llena_CategoriaSAG()
        {
            var db = DatabaseManager.Instance;
            var categorias = DataCache.GetOrFetch("categorias_sag", () => db.GetCategoriaSAGItems());
            BindCombo(this.cmb_cat1, categorias);
        }

        private void Llena_Colores()
        {
            try
            {
                System.Diagnostics.Debug.WriteLine("\n[Llena_Colores] ========== INICIANDO CARGA DE COLORES ==========");

                var db = DatabaseManager.Instance;
                var productorId = TryGetSelectedId(this.cmb_productor);
                var variedadId = TryGetSelectedId(this.cmb_variedad);
                var loteId = TryGetSelectedId(this.cmb_lote);
                var variedadImprimeId = TryGetSelectedId(this.cmb_variedad_Imprime);

                
                var sdpId = TryGetSelectedId(this.cbx_sdp);

                List<DB.Item> colores = null;

                // STEP 1: STRICT - Intentar obtener colores SOLO desde Trazabilidad
                // (solo si hay vínculo color en tabla Trazabilidad)
                if (productorId.HasValue && productorId.Value > 0)
                {
                    System.Diagnostics.Debug.WriteLine($"[Llena_Colores] STEP 1: Intentando STRICT desde Trazabilidad...");
                    System.Diagnostics.Debug.WriteLine($"  - Productor: {productorId}");
                    System.Diagnostics.Debug.WriteLine($"  - Variedad: {variedadId}");
                    System.Diagnostics.Debug.WriteLine($"  - Lote: {loteId}");
                    System.Diagnostics.Debug.WriteLine($"  - VariedadImprime: {variedadImprimeId}");

                    colores = GetColoresPorSeleccionStrict(productorId, variedadId, loteId, variedadImprimeId, sdpId);

                    System.Diagnostics.Debug.WriteLine($"[Llena_Colores] Colores desde Trazabilidad: {colores?.Count ?? 0}");
                    if (colores != null && colores.Count > 0)
                    {
                        foreach (var c in colores)
                        {
                            System.Diagnostics.Debug.WriteLine($"  ✓ {c?.Dato} (ID: {c?.Id})");
                        }
                    }
                }
                else
                {
                    System.Diagnostics.Debug.WriteLine("[Llena_Colores] STEP 1: Productor no seleccionado, saltando STRICT");
                }

                // STEP 2: Sin fallback (igual que SdP). Si no hay color para la combinación, queda vacío.
                if (colores == null || colores.Count == 0)
                {
                    System.Diagnostics.Debug.WriteLine("[Llena_Colores] STEP 2: No hay color para esta combinación (Trazabilidad).");
                    colores = new List<DB.Item>();
                }


                // STEP 3: SEGURIDAD - Asegurar que siempre tenemos una lista
                if (colores == null)
                {
                    System.Diagnostics.Debug.WriteLine("[Llena_Colores] STEP 3: Colores NULL, inicializando lista vacía");
                    colores = new List<DB.Item>();
                }

                // FINAL: Mostrar resultado final
                System.Diagnostics.Debug.WriteLine($"[Llena_Colores] ✓ RESULTADO FINAL: {colores.Count} colores");

                if (colores.Count == 0)
                {
                    System.Diagnostics.Debug.WriteLine("[Llena_Colores] ⚠️ ADVERTENCIA: No hay colores disponibles");
                }
                else
                {
                    System.Diagnostics.Debug.WriteLine("[Llena_Colores] ✓ Colores a mostrar:");
                    for (int i = 0; i < colores.Count && i < 10; i++)  // Mostrar máximo 10 para no saturar log
                    {
                        System.Diagnostics.Debug.WriteLine($"  {i + 1}. {colores[i]?.Dato} (ID: {colores[i]?.Id})");
                    }
                    if (colores.Count > 10)
                        System.Diagnostics.Debug.WriteLine($"  ... y {colores.Count - 10} más");
                }

                // Asignar al combo
                BindCombo(this.cmb_titulo1, colores);

                // Habilitar/deshabilitar combo según disponibilidad
                this.cmb_titulo1.Enabled = false;

                System.Diagnostics.Debug.WriteLine($"[Llena_Colores] Combo habilitado: {this.cmb_titulo1.Enabled}");
                System.Diagnostics.Debug.WriteLine("[Llena_Colores] ========== FIN ==========\n");
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[ERROR Llena_Colores] EXCEPCIÓN: {ex.Message}");
                System.Diagnostics.Debug.WriteLine($"[ERROR Llena_Colores] STACK: {ex.StackTrace}");

                // Mostrar error al usuario
                MessageBox.Show(
                    $"Error al cargar colores:\n\n{ex.Message}",
                    "Error en Llena_Colores",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Error
                );

                // Fallback seguro: combo vacío pero funcional
                try
                {
                    BindCombo(this.cmb_titulo1, new List<DB.Item>());
                    this.cmb_titulo1.Enabled = false;
                }
                catch { }
            }
        }

        private void Llena_lotes()
        {
            var productorId = TryGetSelectedId(this.cmb_productor);
            var variedadId = TryGetSelectedId(this.cmb_variedad);

            // STRICT: solo los lotes enlazados en Trazabilidad para el productor (y variedad si aplica)
            var lotes = GetLotesPorProductorYVariedadStrict(productorId, variedadId);
            BindCombo(this.cmb_lote, lotes);

            System.Diagnostics.Debug.WriteLine($"[Llena_lotes] productor={productorId}, variedad={variedadId}, lotes={lotes.Count}");
        }
        private Bitmap GenerarEtiquetaPTI_Optimizado(dynamic uiData)
        {
            bool esPesoFijo = uiData.EsPesoFijo;

            // =========================
            // 0) Validaciones mínimas
            // =========================
            string fechaAgr = uiData.FechaAgricola;
            string linea = uiData.Linea;
            if (linea.Length < 2) throw new Exception("Linea inválida (mínimo 2 caracteres).");

            // =========================
            // 1) Datos GTIN
            // =========================
            string gtin = "";
            string plu = "";
            string codBolsa = "";

            if (uiData.GtinSeleccionado != null)
            {
                gtin = uiData.GtinSeleccionado.Gtin ?? "";
                plu = uiData.GtinSeleccionado.Plu ?? "";
                codBolsa = uiData.GtinSeleccionado.CodBolsa ?? "";
            }
            else
            {
                gtin = "";
            }

            if (string.IsNullOrWhiteSpace(gtin))
                throw new Exception("GTIN no seleccionado. Por favor selecciona un GTIN válido.");

            // =========================
            // 2) Datos base desde UI (ya recopilados)
            // =========================
            var (fechaPTI, fechaYYMMDD) = ObtenerFechasPti(fechaAgr);
            string loteTxt = uiData.LoteTxt;

            string productorDato = uiData.ProductorDato;
            string codProductor6 = ExtraerCodigoInicial(productorDato, 6);
            int productorIdForCsg = uiData.ProductorId;
            string csg = DatabaseManager.Instance.GetProductorCsgById(productorIdForCsg);
            if (string.IsNullOrWhiteSpace(csg))
                csg = codProductor6;

            // =========================
            // VARIEDAD IMPRIME
            // =========================
            string variedadImpDato = uiData.VariedadImpDato;
            int variedadImpId = uiData.VariedadImpId;
            string codVarImp2 = DatabaseManager.Instance.GetVariedadImprimeVarInternoById(variedadImpId);
            if (string.IsNullOrWhiteSpace(codVarImp2))
                codVarImp2 = ExtraerCodigoInicial(variedadImpDato, 2);

            string lot = $"{csg}{codVarImp2}{loteTxt}";

            // =========================
            // 3) Voice Pick Code
            // =========================
            string voice;
            DateTime fechaVoice;
            bool tieneFechaVoice = DateTime.TryParse(uiData.TxtDate, out fechaVoice);

            if (tieneFechaVoice)
                voice = frm_generadorVentana.VoiceCodeconFecha.Compute(gtin, lot, new DateTime?(fechaVoice));
            else
                voice = frm_generadorVentana.VoiceCodesinFecha.Compute(gtin, lot, new DateTime?(new DateTime(2001, 1, 1)));

            voice = (voice ?? "0000").Trim();
            if (voice.Length < 4) voice = voice.PadLeft(4, '0');
            if (voice.Length > 4) voice = voice.Substring(voice.Length - 4, 4);

            // =========================
            // 4) GS1 Code128
            // =========================
            string gs1 = "01" + gtin + "13" + fechaYYMMDD + "10" + lot;

            // =========================
            // 5) PLU Bar Data
            // =========================
            string codBolsaNorm = (codBolsa ?? "").Trim();
            bool codBolsaValido = !string.IsNullOrWhiteSpace(codBolsaNorm) && !Regex.IsMatch(codBolsaNorm, @"^0+$");

            string pluBarData;
            if (codBolsaValido)
            {
                pluBarData = codBolsaNorm;
            }
            else
            {
                pluBarData = DerivarPluBarDataDesdeGtin(gtin);
                if (pluBarData == "ERROR" && !string.IsNullOrWhiteSpace(plu))
                    pluBarData = DerivarPluBarDataDesdeGtin(plu);
            }

            if (string.IsNullOrWhiteSpace(pluBarData) || pluBarData == "ERROR")
                pluBarData = "0000000000000";

            string pluNumber = !string.IsNullOrWhiteSpace(plu) ? plu : DerivarPluNumberDesdePluBarData(pluBarData);
            if (string.IsNullOrWhiteSpace(pluNumber)) pluNumber = "----";

            // =========================
            // 6) Datos que se imprimen (ya recopilados)
            // =========================
            string especieColor = uiData.EspecieColor;
            string pesoNeto = uiData.PesoNeto;
            string calibre = uiData.Calibre;
            string tipoEmb = uiData.TipoEmb;
            string sdp = uiData.Sdp;

            int packingIdForCsp = uiData.PackingId;
            long? cspSeleccionado = uiData.CspSeleccionado;
            long? csp = DatabaseManager.Instance.GetCspByPackingId(packingIdForCsp) ?? cspSeleccionado;

            // =========================
            // 7) Ubicación
            // =========================
            var loc = ObtenerUbicacionDesdeSQLite(packingIdForCsp);
            string regionPacking = string.IsNullOrWhiteSpace(loc.region) ? "Atacama" : loc.region;
            string provinciaPacking = string.IsNullOrWhiteSpace(loc.provincia) ? "Copiapó" : loc.provincia;
            string comunaPacking = string.IsNullOrWhiteSpace(loc.comuna) ? "Tierra Amarilla" : loc.comuna;
            string ggn = string.IsNullOrWhiteSpace(loc.ggn) ? "GGN: 4049928844026" : "GGN: " + loc.ggn;
            string gln = string.IsNullOrWhiteSpace(loc.gln) ? "GLN: 7808771800002" : "GLN: " + loc.gln;

            string nombreVarImp = Regex.Replace(variedadImpDato ?? "", @"^\s*\d+\s*[-_.:]?\s*", "").Replace("_", " ");
            string locationText = $"{regionPacking}, {provinciaPacking}, {comunaPacking}";

            return DibujarEtiquetaPTI(
                gs1, $"(01){gtin}(13){fechaYYMMDD}(10){lot}", especieColor, nombreVarImp, pesoNeto,
                locationText, csg, csp, sdp, calibre, tipoEmb, ggn, gln, $"{fechaAgr} / {loteTxt}{linea}",
                fechaPTI, pluBarData, esPesoFijo ? "" : "PLU #" + pluNumber, voice);
        }

        // En GRANEL se imprime el código de la caja y se omite el bloque del PLU y la bolsa.
        private static bool IncluyeCodigoBolsaPti(string embalaje)
        {
            return !string.Equals(embalaje, "GRANEL", StringComparison.OrdinalIgnoreCase);
        }

        public static Bitmap DibujarEtiquetaPTI(
            string gs1, string gs1Legible, string especie, string variedad, string peso,
            string ubicacion, string csg, long? csp, string sdp, string calibre, string embalaje,
            string ggn, string gln, string fechaLote, string fechaPTI, string codigoBolsa,
            string tituloPlu, string voice)
        {
            // Validaciones seguras para evitar excepciones en generadores de código de barras y corte de voice code
            if (string.IsNullOrWhiteSpace(gs1))
            {
                gs1 = "010000000000000013000000100";
            }
            if (string.IsNullOrWhiteSpace(codigoBolsa))
            {
                codigoBolsa = "0000000000000";
            }
            voice = (voice ?? string.Empty).Trim();
            if (voice.Length < 4)
            {
                voice = voice.PadRight(4, '0');
            }

            const int escala = 2;
            const int dpi = 203;
            const int izquierda = 24;
            const int derecha = 618;
            const int ancho = derecha - izquierda;
            const int barrasY = 19;
            const int altoBarras = 60;
            const int tablaY = 197;
            const int finTabla = 277;
            const int separadorOrigen = 297;
            const int pieY = 463;
            const int panelDerecho = 480;
            const int anchoPanelDerecho = derecha - panelDerecho;
            const int fechaY = 360;
            const int altoFecha = 31;
            const int voiceY = 394;
            const int altoVoice = 64;
            const float grosorLinea = 1.5f;

            // Al duplicar los pixeles y los DPI se mantiene el formato físico de 80 x 65 mm.
            var imagen = new Bitmap(640 * escala, 520 * escala, PixelFormat.Format32bppArgb);
            imagen.SetResolution(dpi * escala, dpi * escala);

            try
            {
                using (Graphics gr = Graphics.FromImage(imagen))
                using (var fuente = new FontFamily("Arial"))
                using (var formato = StringFormat.GenericTypographic)
                {
                    gr.Clear(Color.White);
                    gr.PageUnit = GraphicsUnit.Pixel;
                    gr.ScaleTransform(escala, escala);
                    gr.InterpolationMode = InterpolationMode.NearestNeighbor;
                    gr.PixelOffsetMode = PixelOffsetMode.Half;
                    formato.FormatFlags |= StringFormatFlags.NoWrap;

                    void Texto(string texto, RectangleF caja, float tamano,
                        FontStyle estilo = FontStyle.Bold, StringAlignment alineacion = StringAlignment.Center,
                        Brush pincel = null, bool alinearAbajo = false)
                    {
                        if (string.IsNullOrWhiteSpace(texto)) return;

                        using (var trazo = new GraphicsPath())
                        {
                            trazo.AddString(texto, fuente, (int)estilo, tamano, PointF.Empty, formato);
                            RectangleF limites = trazo.GetBounds();
                            if (limites.Width == 0 || limites.Height == 0) return;

                            // Ajustar por el contorno real, incluidos acentos y descendentes.
                            float factor = Math.Min(1f, Math.Min(caja.Width / limites.Width, caja.Height / limites.Height));
                            float sobrante = caja.Width - limites.Width * factor;
                            float x = caja.X;
                            if (alineacion == StringAlignment.Center) x += sobrante / 2;
                            if (alineacion == StringAlignment.Far) x += sobrante;
                            float y = caja.Y + (caja.Height - limites.Height * factor) * (alinearAbajo ? 1f : 0.5f);

                            using (var ajuste = new Matrix(factor, 0, 0, factor, x - limites.X * factor, y - limites.Y * factor))
                                trazo.Transform(ajuste);

                            gr.SmoothingMode = SmoothingMode.AntiAlias;
                            gr.FillPath(pincel ?? Brushes.Black, trazo);
                            gr.SmoothingMode = SmoothingMode.None;
                        }
                    }

                    using (var barras = (Bitmap)new BarcodeGenerator().DrawCode128(gr, gs1, 0, 0, gs1: true))
                    {
                        DibujarBarrasPTI(gr, barras, new Rectangle(55, barrasY, 508, altoBarras), anchoMaximo: 548);
                    }

                    Texto(gs1Legible, new RectangleF(54, barrasY + altoBarras + 3, 548, 20), 21.5f,
                        alineacion: StringAlignment.Near);
                    Texto(especie, new RectangleF(izquierda, 101, ancho, 34), 36);
                    Texto(variedad, new RectangleF(izquierda, 135, ancho, 31), 33);
                    Texto("Net weight when packed: " + peso, new RectangleF(izquierda, 166, ancho, 28),
                        27, FontStyle.Regular);

                    int[] columnas = { izquierda, 109, 461, derecha };
                    int[] filas = { tablaY, 224, 250, finTabla };
                    foreach (int x in columnas)
                        gr.FillRectangle(Brushes.Black, x - grosorLinea / 2, tablaY, grosorLinea, finTabla - tablaY);
                    foreach (int y in filas)
                        gr.FillRectangle(Brushes.Black, izquierda, y - grosorLinea / 2, ancho, grosorLinea);

                    string[] etiquetas = { "Grower", "Packing", "SdP" };
                    string[] codigos = { "CSG:" + csg, "CSP:" + csp, "SdP: " + sdp };
                    for (int fila = 0; fila < etiquetas.Length; fila++)
                    {
                        int y = filas[fila] + 1;
                        int alto = filas[fila + 1] - y - 1;
                        Texto(etiquetas[fila], new RectangleF(29, y, 76, alto), 21,
                            FontStyle.Regular, StringAlignment.Near);
                        Texto(ubicacion, new RectangleF(118, y, 337, alto), 21,
                            alineacion: StringAlignment.Near);
                        Texto(codigos[fila], new RectangleF(468, y, 144, alto), 23,
                            alineacion: StringAlignment.Near);
                    }

                    gr.FillRectangle(Brushes.Black, separadorOrigen - grosorLinea / 2, finTabla,
                        grosorLinea, pieY - finTabla);
                    const int origenX = izquierda + 4;
                    const int anchoOrigen = separadorOrigen - origenX - 7;
                    Texto("Produce of Chile", new RectangleF(origenX, 279, anchoOrigen, 34), 34,
                        alineacion: StringAlignment.Near);
                    Texto("Size:" + calibre + " / " + embalaje, new RectangleF(origenX, 313, anchoOrigen, 26), 29,
                        alineacion: StringAlignment.Near);
                    Texto(ggn, new RectangleF(origenX, 340, anchoOrigen, 25), 23,
                        FontStyle.Regular, StringAlignment.Near);
                    Texto(gln, new RectangleF(origenX, 366, anchoOrigen, 25), 23,
                        FontStyle.Regular, StringAlignment.Near);
                    Texto("TREATED WITH SULFUR", new RectangleF(origenX, 396, anchoOrigen, 17), 17,
                        alineacion: StringAlignment.Near);
                    Texto("DIOXIDE FOR FUNGICIDE USE", new RectangleF(origenX, 413, anchoOrigen, 17), 17,
                        alineacion: StringAlignment.Near);
                    Texto("www.atacamagrapes.cl", new RectangleF(origenX, 433, anchoOrigen, 25), 23,
                        FontStyle.Regular, StringAlignment.Near);

                    Texto(fechaLote, new RectangleF(390, 280, 224, 32), 32, alineacion: StringAlignment.Far);
                    Texto("Cat 1 / US #1", new RectangleF(464, 313, 150, 24), 23,
                        alineacion: StringAlignment.Far);
                    Texto("Pack Date", new RectangleF(panelDerecho, 338, anchoPanelDerecho, 21),
                        21, FontStyle.Regular);

                    gr.FillRectangle(Brushes.Black, panelDerecho, fechaY, anchoPanelDerecho, altoFecha);
                    gr.FillRectangle(Brushes.White, panelDerecho + grosorLinea, fechaY + grosorLinea,
                        anchoPanelDerecho - 2 * grosorLinea, altoFecha - 2 * grosorLinea);
                    Texto(fechaPTI, new RectangleF(panelDerecho + 2, fechaY + 1, anchoPanelDerecho - 4, altoFecha - 2), 24);

                    if (IncluyeCodigoBolsaPti(embalaje))
                    {
                        Texto(tituloPlu, new RectangleF(305, 329, 151, 25), 22, FontStyle.Regular);
                        using (var barras = (Bitmap)new BarcodeGenerator_PLU().DrawCode128(gr, codigoBolsa, 0, 0))
                        {
                            DibujarBarrasPTI(gr, barras, new Rectangle(326, 356, 101, 78), anchoMaximo: 145);
                        }
                        Texto(codigoBolsa, new RectangleF(305, 436, 151, 23), 22, FontStyle.Regular);
                    }

                    gr.FillRectangle(Brushes.Black, panelDerecho, voiceY, anchoPanelDerecho, altoVoice);
                    Texto(voice.Substring(0, 2), new RectangleF(488, voiceY, 49, altoVoice - 7), 43,
                        pincel: Brushes.White, alinearAbajo: true);
                    Texto(voice.Substring(2, 2), new RectangleF(539, voiceY, 76, altoVoice - 7), 65,
                        pincel: Brushes.White, alinearAbajo: true);

                    gr.FillRectangle(Brushes.Black, izquierda, pieY, ancho, grosorLinea);
                    Texto("EXPORTED BY FRUTICOLA Y EXPORTADORA ATACAMA LIMITADA",
                        new RectangleF(izquierda, 465, ancho, 22), 17.5f);
                    Texto("Santiago  -  Chile  -  Phone:(56-2)25696000  -  Email:atc@atacamagrapes.cl",
                        new RectangleF(izquierda, 487, ancho, 20), 16);
                }

                return imagen;
            }
            catch
            {
                imagen.Dispose();
                throw;
            }
        }

        private static void DibujarBarrasPTI(Graphics gr, Bitmap barras, Rectangle destino, int anchoMaximo)
        {
            // El codificador deja márgenes blancos variables. La plantilla reserva sus propios márgenes.
            int y = barras.Height / 2;
            int primera = 0;
            int ultima = barras.Width - 1;
            while (primera < ultima && barras.GetPixel(primera, y).R != 0)
                primera++;
            while (ultima > primera && barras.GetPixel(ultima, y).R != 0)
                ultima--;

            int anchoBarras = ultima - primera + 1;

            // El primer trazo negro de Code 128 mide dos módulos en los juegos B y C.
            int finInicio = primera;
            while (finInicio <= ultima && barras.GetPixel(finInicio, y).R == 0)
                finInicio++;
            int pixelesPorModulo = (finInicio - primera) / 2;
            if (pixelesPorModulo > 0)
            {
                // Cada módulo debe ocupar puntos enteros al imprimir a 203 dpi.
                int modulos = anchoBarras / pixelesPorModulo;
                int puntosPorModulo = Math.Max(1, (int)Math.Round((double)destino.Width / modulos));
                int anchoAjustado = Math.Min(modulos * puntosPorModulo, anchoMaximo / modulos * modulos);
                if (anchoAjustado > 0)
                {
                    destino.X += (destino.Width - anchoAjustado) / 2;
                    destino.Width = anchoAjustado;
                }
            }

            gr.DrawImage(barras, destino, new Rectangle(primera, 0, anchoBarras, barras.Height), GraphicsUnit.Pixel);
        }

        /// <summary>
        /// Genera la imagen de la etiqueta PTI 80x65 usando los datos seleccionados
        /// </summary>
        /// <returns>Bitmap con la etiqueta generada</returns>
        private Bitmap GenerarEtiquetaPTI()
        {
            // Modo: si está marcado, el usuario no usa PLU. En ese caso mostramos sólo el código de barras
            // (derivado del GTIN) y su número, sin el texto "PLU #".
            bool esPesoFijo = this.chb_pesofijo.Checked;

            // =========================
            // 0) Validaciones mínimas
            // =========================
            string fechaAgr = this.txt_fecha_agricola.Text.Trim();
            string linea = this.txt_linea.Text.Trim();
            if (linea.Length < 2) throw new Exception("Linea inválida (mínimo 2 caracteres).");

            // =========================
            // 1) Datos GTIN
            // =========================
            string gtin = "";
            string plu = "";
            string codBolsa = "";

            if (_gtinSeleccionado != null)
            {
                gtin = _gtinSeleccionado.Gtin ?? "";
                plu = _gtinSeleccionado.Plu ?? "";
                codBolsa = _gtinSeleccionado.CodBolsa ?? "";
                System.Diagnostics.Debug.WriteLine($"[GenerarEtiquetaPTI] Usando _gtinSeleccionado: GTIN={gtin}, PLU={plu}, CodBolsa={codBolsa}");
            }
            else if (this.cmb_gtin.SelectedItem is DB.GTINItem gtinItem)
            {
                gtin = gtinItem.Gtin ?? "";
                plu = gtinItem.Plu ?? "";
                codBolsa = gtinItem.CodBolsa ?? "";
                System.Diagnostics.Debug.WriteLine($"[GenerarEtiquetaPTI] Usando SelectedItem: GTIN={gtin}, PLU={plu}, CodBolsa={codBolsa}");
            }
            else
            {
                gtin = this.cmb_gtin.Text.Trim();
                System.Diagnostics.Debug.WriteLine($"[GenerarEtiquetaPTI] Usando cmb_gtin.Text: GTIN={gtin}");
            }

            if (string.IsNullOrWhiteSpace(gtin))
                throw new Exception("GTIN no seleccionado. Por favor selecciona un GTIN válido.");

            // =========================
// 2) Datos base desde UI
// =========================
var (fechaPTI, fechaYYMMDD) = ObtenerFechasPti(fechaAgr);
string loteTxt = this.cmb_lote.Text.Trim();

string productorDato = this.cmb_productor.Text.Trim();
string codProductor6 = ExtraerCodigoInicial(productorDato, 6);
int productorIdForCsg = TryGetSelectedId(this.cmb_productor) ?? 0;
string csg = DatabaseManager.Instance.GetProductorCsgById(productorIdForCsg);
if (string.IsNullOrWhiteSpace(csg))
    csg = codProductor6;

// =========================
// VARIEDAD IMPRIME - USAR var_interno
// =========================
string variedadImpDato = this.cmb_variedad_Imprime.Text.Trim();
int variedadImpId = TryGetSelectedId(this.cmb_variedad_Imprime) ?? 0;

// Obtener var_interno desde SQLite (ej: "13")
string codVarImp2 = DatabaseManager.Instance
                        .GetVariedadImprimeVarInternoById(variedadImpId);

// Respaldo por seguridad (si algo falla)
if (string.IsNullOrWhiteSpace(codVarImp2))
    codVarImp2 = ExtraerCodigoInicial(variedadImpDato, 2);

// Construcción correcta del lote GS1
string lot = $"{csg}{codVarImp2}{loteTxt}";

// =========================
// 3) Voice Pick Code
// =========================
string voice;
DateTime fechaVoice;
bool tieneFechaVoice = DateTime.TryParse(this.txt_date.Text.Trim(), out fechaVoice);

if (tieneFechaVoice)
    voice = frm_generadorVentana.VoiceCodeconFecha.Compute(gtin, lot, new DateTime?(fechaVoice));
else
    voice = frm_generadorVentana.VoiceCodesinFecha.Compute(gtin, lot, new DateTime?(new DateTime(2001, 1, 1)));

voice = (voice ?? "0000").Trim();
if (voice.Length < 4) voice = voice.PadLeft(4, '0');
if (voice.Length > 4) voice = voice.Substring(voice.Length - 4, 4);

this.lbl_codigo1.Text = voice.Substring(0, 2);
this.lbl_codigo2.Text = voice.Substring(2, 2);

// =========================
// 4) GS1 Code128 principal
// =========================
string gs1 = "01" + gtin +
             "13" + fechaYYMMDD +
             "10" + lot;

            // =========================
            // 5) PLU Bar Data + PLU #
            // =========================
            // En "peso fijo" el barcode de la bolsa debe venir desde el campo cod_bolsa (si existe),
            // porque el usuario NO llena PLU.
            string codBolsaNorm = (codBolsa ?? "").Trim();
            bool codBolsaValido = !string.IsNullOrWhiteSpace(codBolsaNorm) && !Regex.IsMatch(codBolsaNorm, @"^0+$");

            string pluBarData;
            if (esPesoFijo && codBolsaValido)
            {
                pluBarData = codBolsaNorm;
            }
            else
            {
                // Por defecto derivamos desde GTIN (compatibilidad con flujo PLU)
                pluBarData = DerivarPluBarDataDesdeGtin(gtin);
                if (pluBarData == "ERROR" && !string.IsNullOrWhiteSpace(plu))
                    pluBarData = DerivarPluBarDataDesdeGtin(plu);
            }

            // Último fallback para evitar crasheos del generador de barcode
            if (string.IsNullOrWhiteSpace(pluBarData) || pluBarData == "ERROR")
                pluBarData = "0000000000000";

            string pluNumber = !string.IsNullOrWhiteSpace(plu) ? plu : DerivarPluNumberDesdePluBarData(pluBarData);
            if (string.IsNullOrWhiteSpace(pluNumber)) pluNumber = "----";

            // =========================
// 6) Datos que se imprimen
            // =========================
            string especieColor = this.cmb_titulo1.Text.Trim();
            string pesoNeto = this.cmb_titulo2.Text.Trim();
            string calibre = this.cmb_calibre.Text.Trim();
            string tipoEmb = this.cmb_tipo_embalaje.Text.Trim();
            string cat = "Cat 1 / US #1";
            string sdp = this.cbx_sdp.Text.Trim();

            int packingIdForCsp = TryGetSelectedId(this.cmb_packing) ?? 0;
            long? csp = DatabaseManager.Instance.GetCspByPackingId(packingIdForCsp) ?? GetCspSeleccionado();

            // =========================
            // 7) Ubicación desde SQLite
            // =========================
            int packingId = packingIdForCsp;
            var loc = ObtenerUbicacionDesdeSQLite(packingId);

            string regionPacking = string.IsNullOrWhiteSpace(loc.region) ? "Atacama" : loc.region;
            string provinciaPacking = string.IsNullOrWhiteSpace(loc.provincia) ? "Copiapó" : loc.provincia;
            string comunaPacking = string.IsNullOrWhiteSpace(loc.comuna) ? "Tierra Amarilla" : loc.comuna;

            string ggn = string.IsNullOrWhiteSpace(loc.ggn) ? "GGN: 4049928844026" : "GGN: " + loc.ggn;
            string gln = string.IsNullOrWhiteSpace(loc.gln) ? "GLN: 7808771800002" : "GLN: " + loc.gln;

            // =========================
            // 8) Crear barcodes
            // =========================
            var bcGs1 = new BarcodeGenerator();
            var bcPlu = new BarcodeGenerator_PLU();

            using (Bitmap tmp1 = new Bitmap(1, 1))
            using (Bitmap tmp2 = new Bitmap(1, 1))
            using (Graphics gTmp = Graphics.FromImage(tmp1))
            using (Graphics gTmp2 = Graphics.FromImage(tmp2))
            using (Image imgGs1 = bcGs1.DrawCode128(gTmp, gs1, 0, 0))
            using (Image imgPlu = IncluyeCodigoBolsaPti(tipoEmb) ? bcPlu.DrawCode128(gTmp2, pluBarData, 0, 0) : null)
            {
                // =========================
                // 9) Bitmap final PTI 80x65 (203 dpi => 640x520)
                // =========================
                int W = 640;
                int H = 520;

                Bitmap bmp = new Bitmap(W, H, PixelFormat.Format32bppArgb);
                bmp.SetResolution(203, 203);

                System.Diagnostics.Debug.WriteLine("[GenerarEtiquetaPTI] Inicializando bitmap con LockBits (optimizado)...");

                // Usar LockBits para acceso rápido a píxeles en lugar de SetPixel
                BitmapData bmpData = bmp.LockBits(
                    new Rectangle(0, 0, bmp.Width, bmp.Height),
                    ImageLockMode.WriteOnly,
                    PixelFormat.Format32bppArgb);

                try
                {
                    int stride = bmpData.Stride;
                    System.IntPtr ptr = bmpData.Scan0;
                    int bytes = Math.Abs(stride) * bmp.Height;
                    byte[] rgbValues = new byte[bytes];

                    // Inicializar todo en blanco
                    for (int i = 0; i < rgbValues.Length; i += 4)
                    {
                        rgbValues[i] = 255;     // B
                        rgbValues[i + 1] = 255; // G
                        rgbValues[i + 2] = 255; // R
                        rgbValues[i + 3] = 255; // A
                    }

                    // Dibujar áreas negras de forma optimizada
                    System.Diagnostics.Debug.WriteLine("[GenerarEtiquetaPTI] Dibujando áreas negras...");

                    // Función auxiliar para establecer pixel en array
                    Action<int, int, bool> setPixel = (x, y, isBlack) =>
                    {
                        if (x >= 0 && x < W && y >= 0 && y < H)
                        {
                            int idx = (y * stride) + (x * 4);
                            if (isBlack)
                            {
                                rgbValues[idx] = 0;
                                rgbValues[idx + 1] = 0;
                                rgbValues[idx + 2] = 0;
                                rgbValues[idx + 3] = 255;
                            }
                            else
                            {
                                rgbValues[idx] = 255;
                                rgbValues[idx + 1] = 255;
                                rgbValues[idx + 2] = 255;
                                rgbValues[idx + 3] = 255;
                            }
                        }
                    };

                    // Dibujar líneas y áreas negras (optimizado con bucles específicos)
                    // Cuadro negro voice pick
                    for (int x = 468; x < 621; x++)
                        for (int y = 405; y < 459; y++)
                            setPixel(x, y, true);

                    // Caja pack date (marco negro)
                    for (int x = 468; x < 621; x++)
                    {
                        for (int y = 368; y < 370; y++) setPixel(x, y, true);
                        for (int y = 398; y < 400; y++) setPixel(x, y, true);
                    }
                    for (int y = 368; y < 400; y++)
                    {
                        for (int x = 468; x < 470; x++) setPixel(x, y, true);
                        for (int x = 619; x < 621; x++) setPixel(x, y, true);
                    }

                    // Tabla: líneas verticales negras
                    for (int y = 194; y < 276; y++)
                    {
                        for (int x = 21; x < 24; x++) setPixel(x, y, true);
                        for (int x = 106; x < 109; x++) setPixel(x, y, true);
                        for (int x = 460; x < 463; x++) setPixel(x, y, true);
                        for (int x = 618; x < 621; x++) setPixel(x, y, true);
                    }

                    // Tabla: líneas horizontales negras
                    for (int x = 21; x < 621; x++)
                    {
                        for (int y = 194; y < 197; y++) setPixel(x, y, true);
                        for (int y = 221; y < 224; y++) setPixel(x, y, true);
                        for (int y = 248; y < 251; y++) setPixel(x, y, true);
                        for (int y = 273; y < 276; y++) setPixel(x, y, true);
                    }

                    // Línea superior footer
                    // Recuadro negro para Size (Calibre / Tipo Embalaje)
                    for (int x = 21; x < 356; x++)
                        for (int y = 282; y < 336; y++)
                            setPixel(x, y, true);

                    for (int x = 21; x < 620; x++)
                        for (int y = 461; y < 463; y++)
                            setPixel(x, y, true);

                    // Copiar el array al bitmap
                    System.Runtime.InteropServices.Marshal.Copy(rgbValues, 0, ptr, bytes);
                }
                finally
                {
                    bmp.UnlockBits(bmpData);
                }

                System.Diagnostics.Debug.WriteLine("[GenerarEtiquetaPTI] Bitmap inicializado. Dibujando contenido...");

                using (Graphics gr = Graphics.FromImage(bmp))
                {
                    gr.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.None;
                    gr.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.NearestNeighbor;
                    gr.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.Half;
                    gr.TextRenderingHint = System.Drawing.Text.TextRenderingHint.SingleBitPerPixelGridFit;

                    // ===== BLOQUE SUPERIOR =====
                    var gs1Rect = new Rectangle(78, 8, 484, 55); // más ancho como referencia
                    gr.DrawImage(imgGs1, gs1Rect);

                    DrawText(gr, "(01)" + gtin + "(13)" + fechaYYMMDD + "(10)" + lot, 18, FontStyle.Bold, Color.Black, 320, 72, center: true);

                    // TITULOS: más gruesos y auto-ajuste de ancho
                    // Evitar quitar los primeros 3 chars incondicionalmente (causa que falten palabras).
                    // Si la variedad viene con un código numérico inicial (ej. "15 Sheegene 20 - Allison™")
                    // eliminamos sólo ese prefijo numérico y separadores. En otros casos, conservamos el texto completo.
                    string nombreVarImp = Regex.Replace(variedadImpDato ?? string.Empty, "^\\s*\\d+\\s*[-_.:]?\\s*", "");
                    nombreVarImp = nombreVarImp.Replace("_", " ");

                    DrawTextFitCentered(gr, especieColor, 320f, 96f, 600f, 30f, 20f, FontStyle.Bold, Color.Black, "Arial");
                    DrawTextFitCentered(gr, nombreVarImp, 320f, 130f, 560f, 30f, 20f, FontStyle.Bold, Color.Black, "Arial");
                    DrawTextFitCentered(gr, "Net weight when packed: " + pesoNeto, 320f, 162f, 560f, 24f, 17f, FontStyle.Regular, Color.Black, "Arial");

                    // ===== TABLA centrada vertical y horizontalmente dentro de cada celda =====
                    // Fila 1: Y=196..221 (25px), Fila 2: Y=224..248 (24px), Fila 3: Y=251..276 (25px)
                    // Col 1: X=21..106 (85px), Col 2: X=109..460 (351px), Col 3: X=463..621 (158px)
                    LabelDrawingHelper.DrawTextFitBox(gr, "Grower", new RectangleF(25, 196, 80, 25), 20f, 12f, FontStyle.Regular, Color.Black, StringAlignment.Near, StringAlignment.Center);
                    LabelDrawingHelper.DrawTextFitBox(gr, "Packing", new RectangleF(25, 224, 80, 24), 20f, 12f, FontStyle.Regular, Color.Black, StringAlignment.Near, StringAlignment.Center);
                    LabelDrawingHelper.DrawTextFitBox(gr, "SdP", new RectangleF(25, 251, 80, 25), 20f, 12f, FontStyle.Regular, Color.Black, StringAlignment.Near, StringAlignment.Center);

                    string locationText = $"{regionPacking}, {provinciaPacking}, {comunaPacking}";
                    LabelDrawingHelper.DrawTextFitBox(gr, locationText, new RectangleF(109, 196, 351, 25), 20f, 11f, FontStyle.Bold, Color.Black, StringAlignment.Center, StringAlignment.Center);
                    LabelDrawingHelper.DrawTextFitBox(gr, locationText, new RectangleF(109, 224, 351, 24), 20f, 11f, FontStyle.Bold, Color.Black, StringAlignment.Center, StringAlignment.Center);
                    LabelDrawingHelper.DrawTextFitBox(gr, locationText, new RectangleF(109, 251, 351, 25), 20f, 11f, FontStyle.Bold, Color.Black, StringAlignment.Center, StringAlignment.Center);

                    LabelDrawingHelper.DrawTextFitBox(gr, "CSG:" + csg, new RectangleF(463, 196, 156, 25), 22f, 12f, FontStyle.Bold, Color.Black, StringAlignment.Center, StringAlignment.Center);
                    LabelDrawingHelper.DrawTextFitBox(gr, "CSP:" + (csp?.ToString() ?? ""), new RectangleF(463, 224, 156, 24), 22f, 12f, FontStyle.Bold, Color.Black, StringAlignment.Center, StringAlignment.Center);
                    LabelDrawingHelper.DrawTextFitBox(gr, "SdP: " + sdp, new RectangleF(463, 251, 156, 25), 22f, 12f, FontStyle.Bold, Color.Black, StringAlignment.Center, StringAlignment.Center);

                    // ===== ZONA CENTRAL REORDENADA SEGÚN ESPECIFICACIÓN OFICIAL =====
                    // 1. Size (Calibre / Tipo Embalaje) en recuadro negro grande
                    LabelDrawingHelper.DrawTextFitBox(gr, "Size:" + calibre + " / " + tipoEmb, new RectangleF(26, 282, 325, 54), 34f, 18f, FontStyle.Bold, Color.White, StringAlignment.Near, StringAlignment.Center);

                    // 2. GGN
                    DrawText(gr, ggn, 21, FontStyle.Bold, Color.Black, 22, 342);

                    // 3. GLN
                    DrawText(gr, gln, 21, FontStyle.Bold, Color.Black, 22, 368);

                    // 4. Produce of Chile
                    DrawText(gr, "Produce of Chile", 32, FontStyle.Bold, Color.Black, 22, 396);

                    // 5 y 6. Fungicida
                    DrawText(gr, "TREATED WITH SULFUR", 13, FontStyle.Bold, Color.Black, 22, 432);
                    DrawText(gr, "DIOXIDE FOR FUNGICIDE USE", 13, FontStyle.Bold, Color.Black, 22, 447);

                    // Fecha Agrícola / Lote (arriba a la derecha)
                    LabelDrawingHelper.DrawTextFitFar(gr, $"{fechaAgr} / {loteTxt}{linea}", 618f, 283f, 255f, 32f, 18f, FontStyle.Bold, Color.Black);

                    string catToPrint = string.IsNullOrWhiteSpace(cat) ? "Cat 1 / US #1" : cat;
                    DrawText(gr, catToPrint, 22, FontStyle.Bold, Color.Black, 616, 318, far: true);
                    DrawText(gr, "Pack Date", 16, FontStyle.Bold, Color.Black, 544, 348, center: true);
                    // Fecha centrada vertical y horizontalmente dentro de la caja Pack Date (X=468..621, Y=368..400)
                    LabelDrawingHelper.DrawTextFitBox(gr, fechaPTI, new RectangleF(468, 368, 153, 32), 22f, 14f, FontStyle.Bold, Color.Black, StringAlignment.Center, StringAlignment.Center);

                    // ===== ZONA PLU =====
                    if (imgPlu != null)
                    {
                        int pluCenterX = 380;
                        // Peso fijo: mantenemos el barcode en la misma posición que NO peso fijo (solo se oculta el texto PLU)
                        int pluBarY = 372;
                        int pluBarWidth = 100;
                        int pluBarHeight = 54;
                        int pluTitleY = 344;
                        int bagCodeY = 432;

                        Rectangle pluRect = new Rectangle(pluCenterX - (pluBarWidth / 2), pluBarY, pluBarWidth, pluBarHeight);

                        // En peso fijo NO mostramos PLU (el usuario no lo ingresa)
                        if (!esPesoFijo)
                            DrawText(gr, "PLU #" + pluNumber, 21, FontStyle.Bold, Color.Black, pluCenterX, pluTitleY, center: true);

                        Rectangle srcPluRect = new Rectangle(0, 0, imgPlu.Width, imgPlu.Height);
                        if (imgPlu.Height > 40)
                        {
                            int cropTop = imgPlu.Height / 5;
                            srcPluRect = new Rectangle(0, cropTop, imgPlu.Width, imgPlu.Height - cropTop);
                        }
                        gr.DrawImage(imgPlu, pluRect, srcPluRect, GraphicsUnit.Pixel);

                        string bagCodeToPrint = esPesoFijo
                            ? (codBolsaValido ? codBolsaNorm : pluBarData)
                            : (!string.IsNullOrWhiteSpace(codBolsaNorm) ? codBolsaNorm : pluBarData);
                        if (!string.IsNullOrWhiteSpace(bagCodeToPrint) && bagCodeToPrint != "ERROR")
                            DrawText(gr, bagCodeToPrint, 18, FontStyle.Bold, Color.Black, pluCenterX, bagCodeY, center: true);
                    }

                    // ===== VOICE PICK =====
                    string vp1 = (this.lbl_codigo1.Text ?? "00").Trim();
                    string vp2 = (this.lbl_codigo2.Text ?? "00").Trim();
                    vp1 = vp1.PadLeft(2, '0');
                    vp2 = vp2.PadLeft(2, '0');

                    // Parecido a ref: izquierda más chico, derecha más grande
                    DrawText(gr, vp1, 38, FontStyle.Bold, Color.White, 506, 412, center: true);
                    DrawText(gr, vp2, 58, FontStyle.Bold, Color.White, 572, 404, center: true);

                    // ===== FOOTER INFERIOR (tamaño ajustado) =====
                    DrawText(gr, "EXPORTED BY FRUTICOLA Y EXPORTADORA ATACAMA LIMITADA", 17, FontStyle.Bold, Color.Black, 320, 468, center: true);
                    DrawText(gr, "Santiago  -  Chile  -  Phone:(56-2)25696000  -  Email:atc@atacamagrapes.cl", 13, FontStyle.Bold, Color.Black, 320, 488, center: true);
                }

                return bmp;
            }
        }

        /// <summary>
        /// Dibuja texto centrado con ajuste automático de tamaño para que respete un ancho máximo.
        /// Útil para títulos largos/cortos manteniendo “mismo ancho visual”.
        /// </summary>
        private void DrawTextFitCentered(
            Graphics gr,
            string text,
            float centerX,
            float y,
            float maxWidth,
            float maxSizePx,
            float minSizePx,
            FontStyle style,
            Color color,
            string fontName)
        {
            if (string.IsNullOrWhiteSpace(text)) return;

            // fallback por si Arial Black no existe en el equipo
            string family = string.IsNullOrWhiteSpace(fontName) ? "Arial" : fontName;

            using (var brush = new SolidBrush(color))
            using (var sf = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Near })
            {
                float size = maxSizePx;

                while (size >= minSizePx)
                {
                    using (var f = new Font(family, size, style, GraphicsUnit.Pixel))
                    {
                        SizeF s = gr.MeasureString(text, f, 2000, StringFormat.GenericTypographic);
                        if (s.Width <= maxWidth)
                        {
                            gr.DrawString(text, f, brush, new PointF(centerX, y), sf);
                            return;
                        }
                    }
                    size -= 1f;
                }

                using (var f = new Font(family, minSizePx, style, GraphicsUnit.Pixel))
                {
                    gr.DrawString(text, f, brush, new PointF(centerX, y), sf);
                }
            }
        }


        private (string region, string provincia, string comuna, string gln, string ggn) ObtenerUbicacionDesdeSQLite(int packingId)
        {
            try
            {
                // Primero intenta usar el helper centralizado en DatabaseManager (lee Packing + Ubicacion_Detalle)
                try
                {
                    var pack = DatabaseManager.Instance.GetPackingById(packingId);
                    if (pack != null && pack.Ubicacion_Detalle != null)
                    {
                        var u = pack.Ubicacion_Detalle;
                        return (
                            u.Region ?? "",
                            u.Provincia ?? "",
                            u.Comuna ?? "",
                            u.Gln ?? "",
                            u.Ggn ?? ""
                        );
                    }
                }
                catch { /* seguir a la consulta directa si falla */ }

                using (var conn = DatabaseManager.Instance.GetConnection())
                {
                    conn.Open();

                    // Intentos de JOIN con distintos nombres de columna (compatibilidad)
                    var tried = new List<string>
                    {
                        // preferimos ubicacion_id (usado por el UI)
                        "SELECT u.region, u.provincia, u.comuna, u.gln, u.ggn FROM Packing p LEFT JOIN Ubicacion u ON u.id = p.ubicacion_id WHERE p.id = @pid LIMIT 1;",
                        // fallback a 'ubicacion'
                        "SELECT u.region, u.provincia, u.comuna, u.gln, u.ggn FROM Packing p LEFT JOIN Ubicacion u ON u.id = p.ubicacion WHERE p.id = @pid LIMIT 1;",
                        // fallback: si no hay columna, leer ubicacion desde Packing directamente (número), luego buscar Ubicacion por id
                        // esto lo hacemos manualmente abajo
                    };

                    foreach (var sql in tried)
                    {
                        try
                        {
                            using (var cmd = new System.Data.SQLite.SQLiteCommand(sql, conn))
                            {
                                cmd.Parameters.AddWithValue("@pid", packingId);
                                using (var r = cmd.ExecuteReader())
                                {
                                    if (!r.Read()) continue;
                                    return (
                                        r.IsDBNull(0) ? "" : r.GetString(0),
                                        r.IsDBNull(1) ? "" : r.GetString(1),
                                        r.IsDBNull(2) ? "" : r.GetString(2),
                                        r.IsDBNull(3) ? "" : r.GetString(3),
                                        r.IsDBNull(4) ? "" : r.GetString(4)
                                    );
                                }
                            }
                        }
                        catch
                        {
                            // intentar siguiente variante
                            continue;
                        }
                    }

                    // Último recurso: leer la columna 'ubicacion' desde Packing y consultar Ubicacion
                    try
                    {
                        using (var cmd = new System.Data.SQLite.SQLiteCommand("SELECT ubicacion FROM Packing WHERE id = @pid LIMIT 1", conn))
                        {
                            cmd.Parameters.AddWithValue("@pid", packingId);
                            var o = cmd.ExecuteScalar();
                            if (o != null && o != DBNull.Value && int.TryParse(o.ToString(), out var uid))
                            {
                                using (var cmd2 = new System.Data.SQLite.SQLiteCommand("SELECT region, provincia, comuna, gln, ggn FROM Ubicacion WHERE id = @uid LIMIT 1", conn))
                                {
                                    cmd2.Parameters.AddWithValue("@uid", uid);
                                    using (var r2 = cmd2.ExecuteReader())
                                    {
                                        if (r2.Read())
                                        {
                                            return (
                                                r2.IsDBNull(0) ? "" : r2.GetString(0),
                                                r2.IsDBNull(1) ? "" : r2.GetString(1),
                                                r2.IsDBNull(2) ? "" : r2.GetString(2),
                                                r2.IsDBNull(3) ? "" : r2.GetString(3),
                                                r2.IsDBNull(4) ? "" : r2.GetString(4)
                                            );
                                        }
                                    }
                                }
                            }
                        }
                    }
                    catch { }
                }
            }
            catch { }

            return ("", "", "", "", "");
        }

        private void label12_Click(object sender, EventArgs e)
        {

        }

        /// <summary>
        /// Método de DEBUG: Prueba obtener colores desde la API y los muestra en consola
        /// </summary>
        private async void TestColoresDesdeAPI()
        {
            try
            {
                var httpClient = HttpSyncClient.Instance;
                var colores = await httpClient.GetColoresDesdeAPI();

                System.Diagnostics.Debug.WriteLine("=== COLORES DESDE API ===");
                System.Diagnostics.Debug.WriteLine($"Total de colores: {colores.Count}");

                foreach (var color in colores)
                {
                    System.Diagnostics.Debug.WriteLine($"  ID: {color.Id}, Nombre: {color.Nombre}, Activo: {color.Activo}");
                }

                System.Diagnostics.Debug.WriteLine("========================");

                // Si hay colores, mostrar en MessageBox también
                if (colores.Count > 0)
                {
                    var colorStrings = new List<string>();
                    foreach (var c in colores)
                    {
                        colorStrings.Add($"- {c.Nombre} (ID: {c.Id})");
                    }
                    string colorList = string.Join("\n", colorStrings);
                    MessageBox.Show($"Se encontraron {colores.Count} colores en la API:\n\n{colorList}", "Colores desde API", MessageBoxButtons.OK, MessageBoxIcon.Information);
                }
                else
                {
                    MessageBox.Show("No se encontraron colores en la API o la API no está disponible.", "Aviso", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"Error en TestColoresDesdeAPI: {ex.Message}");
                MessageBox.Show($"Error al obtener colores desde API:\n{ex.Message}", "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        /// <summary>
        /// Extrae los primeros N caracteres de un texto, descartando separadores
        /// Ejemplo: "ABC_001" con length=3 devuelve "ABC"
        /// </summary>
        private string ExtraerCodigoInicial(string texto, int length)
        {
            if (string.IsNullOrWhiteSpace(texto))
                return "";

            int count = 0;
            foreach (char c in texto)
            {
                if (c != '_' && c != ' ' && c != '-')
                {
                    count++;
                    if (count == length)
                        return texto.Substring(0, texto.IndexOf(c) + 1);
                }
            }
            return texto.Substring(0, Math.Min(length, texto.Length));
        }

        /// <summary>
        /// Derivar PLU Bar Data desde GTIN
        /// Si es GTIN-13, extrae los 10 dígitos medios (posición 2-12)
        /// Si es GTIN-12 (PLU), lo usa directamente
        /// </summary>
        private string DerivarPluBarDataDesdeGtin(string gtin)
        {
            if (string.IsNullOrWhiteSpace(gtin))
                return "ERROR";

            gtin = gtin.Trim();

            if (gtin.Length == 13)
            {
                // GTIN-13: tomar posiciones 2-12 (10 dígitos)
                return gtin.Substring(2, 11);
            }
            else if (gtin.Length == 12)
            {
                // GTIN-12 o PLU: usar como está
                return gtin;
            }

            return "ERROR";
        }

        /// <summary>
        /// Derivar PLU Number desde PLU Bar Data
        /// Si es de 13 dígitos, tomar los últimos 5
        /// Si es de otro formato, devolver como está
        /// </summary>
        private string DerivarPluNumberDesdePluBarData(string pluBarData)
        {
            if (string.IsNullOrWhiteSpace(pluBarData) || pluBarData == "ERROR")
                return "";

            if (pluBarData.Length >= 5)
            {
                return pluBarData.Substring(pluBarData.Length - 5);
            }

            return pluBarData;
        }

        /// <summary>
        /// Dibuja texto en un Graphics object con posicionamiento simple
        /// </summary>
        private void DrawText(Graphics gr, string text, float fontSize, FontStyle style, Color color, float x, float y, bool center = false, bool far = false)
        {
            if (string.IsNullOrWhiteSpace(text)) return;

            using (var brush = new SolidBrush(color))
            using (var font = new Font("Arial", fontSize, style, GraphicsUnit.Pixel))
            {
                SizeF size = gr.MeasureString(text, font);
                if (center)
                {
                    x = x - (size.Width / 2);
                }
                else if (far)
                {
                    x = x - size.Width;
                }
                gr.DrawString(text, font, brush, new PointF(x, y));
            }
        }
    }
}
