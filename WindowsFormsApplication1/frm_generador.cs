using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.ComponentModel;
using System.Data;
using System.Data.SQLite;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Printing;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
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
            if (components == null) components = new Container();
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

        private async void Form1_Load(object sender, EventArgs e)
        {
            await RecargarCatalogosPtiAsync(comprobarCatalogoLocal: true);
        }

        private async Task ComprobarCatalogoAnteriorAsync(CancellationToken cancelacion)
        {
            // Compatibilidad con bases locales anteriores al orden sincronizado.
            cancelacion.ThrowIfCancellationRequested();
            var db = DatabaseManager.Instance;
            if (db.GetProductoresItems().Count == 0 || db.GetVariedadesItems().Count == 0 ||
                db.GetVariedadesImprime().Count == 0 || db.GetGTINs().Count == 0 || TrazabilidadVacia(db))
                await SincronizarDatosDesdeAPI_Interno(mostrarMensaje: false, cancelacion: cancelacion);
        }

        private static (string PackDate, string YYMMDD) ObtenerFechasPti(string codigo)
        {
            var fecha = DB.FechaAgricola.Resolver(codigo);
            if (!fecha.HasValue)
                return ("ERROR", "ERROR");

            return (fecha.Value.ToString("MMM dd", CultureInfo.InvariantCulture),
                    fecha.Value.ToString("yyMMdd", CultureInfo.InvariantCulture));
        }

        // Evita re-entradas/duplicados al sincronizar (por eventos o múltiples aperturas)
        private bool _syncInProgress = false;
        private bool _syncMensajeMostrado = false;


        // Evita re-entradas de eventos al rebindear combos
        private bool _updatingCombos = false;

        private string _revisionVisible;
        private int _revisionEtiqueta;
        private CancellationTokenSource _cargaCatalogosPti;
        private bool _recargaCatalogoPendiente;

        private void SubscribeCatalogUpdates()
        {
            var cliente = HttpSyncClient.Instance;
            cliente.CatalogoAplicado += CatalogoAplicado;
            Disposed += (sender, e) =>
            {
                cliente.CatalogoAplicado -= CatalogoAplicado;
                _cargaCatalogosPti?.Cancel();
            };
        }

        private void CatalogoAplicado(object sender, EventArgs e)
        {
            if (IsDisposed || Disposing || !IsHandleCreated)
                return;

            try
            {
                BeginInvoke(new Action(async () => await RecargarCatalogosPtiAsync(conservar: true)));
            }
            catch (InvalidOperationException) when (IsDisposed || Disposing || !IsHandleCreated)
            {
                // El formulario se cerró antes de poder recibir el aviso.
            }
        }

        /// <summary>
        /// Llena el combo box de tipos de embalaje según el modo seleccionado
        /// Si el checkbox de peso fijo está marcado, carga tipos de embalaje para peso fijo (CL, PG)
        /// Si no, carga tipos de embalaje estándar (BP, BSU, BZU, PP, SL)
        /// </summary>
        private void LlenaEmbalaje()
        {
            var embalajes = ObtenerEmbalajes(chb_pesofijo.Checked);
            cmb_tipo_embalaje.DisplayMember = nameof(DB.Item.Dato);
            cmb_tipo_embalaje.ValueMember = nameof(DB.Item.Id);
            cmb_tipo_embalaje.DataSource = embalajes;
            cmb_tipo_embalaje.SelectedIndex = embalajes.Count > 0 ? 0 : -1;
        }

        private List<DB.Item> ObtenerEmbalajes(bool pesoFijo, DatabaseManager.OrdenCatalogos ordenes = null)
        {
            var db = DatabaseManager.Instance;
            List<DB.Item> embalajes;
            try
            {
                embalajes = db.GetTipoEmbalajePorPesoFijo(pesoFijo, ordenes);
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[ObtenerEmbalajes] {ex.Message}");
                embalajes = new List<DB.Item>();
            }

            if (embalajes.Count == 0 || embalajes.All(item => string.IsNullOrWhiteSpace(item?.Dato)))
            {
                var listaSegura = GetTipoEmbalajeSeguro(pesoFijo);
                if (listaSegura.Count > 0)
                    embalajes = listaSegura;
            }

            if (embalajes.Count == 0)
                embalajes = GetTipoEmbalajeActivosSeguro();

            return db.OrdenarCatalogo(ordenes, "tipo_embalaje", embalajes, item => item.Id);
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
            InvalidarEtiquetaPti();
        }

        private void cmb_gtin_SelectedIndexChanged(object sender, EventArgs e)
        {
            if (_cargaCatalogosPti != null) return;
            InvalidarEtiquetaPti();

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
        }

        // Token: 0x0600011A RID: 282
        private void cmb_variedad_SelectedIndexChanged(object sender, EventArgs e)
        {
            if (_updatingCombos) return;
            InvalidarEtiquetaPti();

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
        }

        private void Llena_variedad_imprime()
        {
            var variedadesImprime = ObtenerVariedadesImprimePti(
                TryGetSelectedId(cmb_productor), TryGetSelectedId(cmb_variedad), TryGetSelectedId(cmb_lote),
                chb_pesofijo.Checked);

            cmb_variedad_Imprime.DisplayMember = nameof(DB.VariedadImprimeItem.Opcion);
            cmb_variedad_Imprime.ValueMember = nameof(DB.Item.Id);
            cmb_variedad_Imprime.DataSource = variedadesImprime;
            cmb_variedad_Imprime.SelectedIndex = variedadesImprime.Count > 0 ? 0 : -1;
        }

        private List<DB.VariedadImprimeItem> ObtenerVariedadesImprimePti(
            int? productor, int? variedad, int? lote, bool pesoFijo, DatabaseManager.OrdenCatalogos ordenes = null)
        {
            var items = GetVariedadImprimePorSeleccionStrict(productor, variedad, lote, pesoFijo);
            return DatabaseManager.Instance.OrdenarCatalogo(ordenes, "variedad_imprime", items, item => item.Id, "pti", variedad);
        }

        private void Llena_GTIN()
        {
            var gtins = ObtenerGtinsPti(TryGetSelectedId(cmb_variedad_Imprime), chb_pesofijo.Checked);
            cmb_gtin.DisplayMember = nameof(DB.GTINItem.Gtin);
            cmb_gtin.ValueMember = nameof(DB.GTINItem.Id);
            cmb_gtin.DataSource = gtins;
            cmb_gtin.SelectedIndex = gtins.Count > 0 ? 0 : -1;
            _gtinSeleccionado = gtins.Count > 0 ? gtins[0] : null;
        }

        private List<DB.GTINItem> ObtenerGtinsPti(int? variedadImprime, bool pesoFijo,
            DatabaseManager.OrdenCatalogos ordenes = null)
        {
            var items = GetGTINsPorVariedadImprimeStrict(variedadImprime, pesoFijo);
            return DatabaseManager.Instance.OrdenarCatalogo(ordenes, "gtin", items, item => item.Id, variedadImprime, pesoFijo ? 1 : 0);
        }

        private async void button7_Click(object sender, EventArgs e)
        {
            if (_cargaCatalogosPti != null) return;

            string revision = HttpSyncClient.Instance.RevisionCatalogoAplicada;
            if (_revisionVisible != revision)
            {
                await RecargarCatalogosPtiAsync(conservar: true);
                return;
            }
            InvalidarEtiquetaPti();
            int revisionEtiqueta = _revisionEtiqueta;
            string fechaAgricola = txt_fecha_agricola.Text.Trim();

            // Validar que todos los campos necesarios estén seleccionados
            if (this.cmb_productor.SelectedItem == null ||
                this.cmb_variedad.SelectedItem == null ||
                this.cmb_lote.SelectedItem == null ||
                !(this.cmb_variedad_Imprime.SelectedItem is DB.VariedadImprimeItem variedadImprime) ||
                !(this.cmb_gtin.SelectedItem is DB.GTINItem gtinSeleccionado) ||
                this.cbx_sdp.SelectedItem == null ||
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

            if (!(GetCspSeleccionado() > 0))
            {
                MessageBox.Show("Selecciona un packing con CSP registrado.", "Falta CSP", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            if (fechaAgricola.Length != 4)
            {
                MessageBox.Show("Favor ingresar Fecha Agrícola de 4 caracteres.", "Fecha inválida", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            var li = txt_linea.Text.Trim();

            if (li.Length != 2)
            {
                MessageBox.Show("Línea debe tener exactamente 2 caracteres.", "Línea inválida", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            string rawGtin = (gtinSeleccionado.Gtin ?? "").Trim();
            if (!Regex.IsMatch(rawGtin, @"\A(?:[0-9]{1,14}|[0-9]{13}K)\z"))
            {
                MessageBox.Show("Selecciona un GTIN numérico de hasta 14 dígitos o un código de catálogo de 13 dígitos terminado en K.", "GTIN inválido", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }

            // Recopilar TODOS los datos de UI ANTES de entrar al hilo secundario
            try
            {
                System.Diagnostics.Debug.WriteLine("[button7_Click] Recopilando datos de UI...");
                int packingId = TryGetSelectedId(cmb_packing) ?? 0;
                var origen = ObtenerUbicacionDesdeSQLite(packingId);
                if (new[] { origen.region, origen.provincia, origen.comuna, origen.ggn, origen.gln }.Any(string.IsNullOrWhiteSpace))
                {
                    MessageBox.Show("Completa la ubicación, GGN y GLN del packing en el portal y sincroniza el catálogo.",
                        "Falta el origen del packing", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                    return;
                }
                var embalaje = cmb_tipo_embalaje.Text.Trim();
                int? embalajeId = TryGetSelectedId(cmb_tipo_embalaje);
                bool incluyeCodigoBolsa = IncluyeCodigoBolsaPti(embalaje);
                var codigoBolsa = incluyeCodigoBolsa
                    ? DatabaseManager.Instance.ResolverCodigoBolsa(gtinSeleccionado.Id,
                        embalajeId, variedadImprime.Id)
                    : "";
                if (incluyeCodigoBolsa && string.IsNullOrEmpty(codigoBolsa)
                    && !DatabaseManager.Instance.OmitirCodigoBolsa(embalajeId))
                {
                    MessageBox.Show("Falta un código de bolsa para este embalaje y variedad. La vista previa quedará sin la barra inferior.",
                        "Falta código de bolsa", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }

                // Capturar datos de controles UI en el hilo principal (CRÍTICO)
                var uiData = new
                {
                    FechaAgricola = fechaAgricola,
                    Linea = li,
                    LoteTxt = cmb_lote.Text.Trim(),
                    ProductorDato = cmb_productor.Text.Trim(),
                    ProductorId = TryGetSelectedId(cmb_productor) ?? 0,
                    VariedadImpDato = variedadImprime.Dato.Trim(),
                    VariedadImpId = variedadImprime.Id,
                    EspecieColor = cmb_titulo1.Text.Trim(),
                    PesoNeto = cmb_titulo2.Text.Trim(),
                    Calibre = cmb_calibre.Text.Trim(),
                    TipoEmb = embalaje,
                    Sdp = cbx_sdp.Text.Trim(),
                    PackingId = packingId,
                    Ubicacion = $"{origen.region}, {origen.provincia}, {origen.comuna}",
                    Ggn = "GGN: " + origen.ggn,
                    Gln = "GLN: " + origen.gln,
                    CspSeleccionado = GetCspSeleccionado(),
                    Gtin = rawGtin,
                    Plu = gtinSeleccionado.Plu ?? "",
                    CodigoBolsa = codigoBolsa,
                    EsPesoFijo = chb_pesofijo.Checked,
                    TxtDate = txt_date.Text.Trim()
                };

                // AHORA sí generar en hilo secundario (sin acceso a UI)
                System.Diagnostics.Debug.WriteLine("[button7_Click] Generando etiqueta en hilo de fondo...");
                Bitmap etiqueta = await Task.Run(() => GenerarEtiquetaPTI_Optimizado(uiData));

                // Asignar resultado en el hilo UI (thread-safe con await)
                if (!IsDisposed && !Disposing && revisionEtiqueta == _revisionEtiqueta
                    && revision == HttpSyncClient.Instance.RevisionCatalogoAplicada)
                {
                    this.pb_etiqueta.Image = etiqueta;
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
                if (!IsDisposed && !Disposing && revisionEtiqueta == _revisionEtiqueta)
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
            if (_cargaCatalogosPti != null) return;
            InvalidarEtiquetaPti();

            ActualizarCspDesdePacking();
        }

        private void InvalidarEtiquetaPti()
        {
            _revisionEtiqueta++;
            var imagenAnterior = pb_etiqueta.Image;
            pb_etiqueta.Image = null;
            imagenAnterior?.Dispose();
        }

        private void DatosEtiquetaPtiCambiados(object sender, EventArgs e)
        {
            InvalidarEtiquetaPti();
        }

        private void chb_pesofijo_CheckedChanged(object sender, EventArgs e)
        {
            if (_updatingCombos) return;
            InvalidarEtiquetaPti();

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
        }


        private void cmb_variedad_Imprime_SelectedIndexChanged(object sender, EventArgs e)
        {
            if (_updatingCombos) return;
            InvalidarEtiquetaPti();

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
        }


        private void cmb_cat1_SelectedIndexChanged(object sender, EventArgs e)
        {
            // Implementar lógica si es necesario
        }

        private void cmb_lote_SelectedIndexChanged(object sender, EventArgs e)
        {
            if (_updatingCombos) return;
            InvalidarEtiquetaPti();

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
        }

        private void cmb_productor_SelectedIndexChanged(object sender, EventArgs e)
        {
            if (_updatingCombos) return;
            InvalidarEtiquetaPti();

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

        private List<DB.Item> ObtenerPackings(DatabaseManager.OrdenCatalogos ordenes)
        {
            try
            {
                return DatabaseManager.Instance.GetPackingItems(mostrarCodigoSector: true, ordenes: ordenes, mostrarCsp: false);
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[ObtenerPackings] {ex.Message}");
                return new List<DB.Item>();
            }
        }

        private void ActualizarCspDesdePacking()
        {
            int? packingId = TryGetSelectedId(cmb_packing);
            _cspSeleccionado = packingId.HasValue ? DatabaseManager.Instance.GetCspByPackingId(packingId.Value) : null;
        }

        // =====================================================
        // SDP + Color (filtrados por Trazabilidad)
        // =====================================================
        private void RefrescarFiltros()
        {
            try
            {
                int? productorId = TryGetSelectedId(cmb_productor);
                int? variedadId = TryGetSelectedId(cmb_variedad);
                int? loteId = TryGetSelectedId(cmb_lote);
                int? variedadImprimeId = TryGetSelectedId(cmb_variedad_Imprime);

                var sdps = ObtenerSdpsPti(productorId, variedadId, loteId, variedadImprimeId);
                EnlazarCatalogo(cbx_sdp, SeleccionarCatalogo(sdps, null, item => item.Id));
                Llena_Colores();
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

        // =====================================================
        // Sincronización y Caché de Datos
        // =====================================================
        /// <summary>
        ///
        /// </summary>
        private async Task<bool> SincronizarDatosDesdeAPI_Interno(bool mostrarMensaje, CancellationToken cancelacion = default)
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

                var (success, message) = await httpClient.SincronizarTodoAsync(progress, cancelacion);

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
            await SincronizarDatosDesdeAPI_Interno(mostrarMensaje: true);
        }

        private async Task RecargarCatalogosPtiAsync(bool conservar = false, bool comprobarCatalogoLocal = false)
        {
            if (IsDisposed || Disposing) return;
            if (_cargaCatalogosPti != null)
            {
                _recargaCatalogoPendiente = true;
                return;
            }

            string titulo = groupBox1.Text;
            bool datosHabilitados = groupBox1.Enabled;
            bool generarHabilitado = button7.Enabled;
            using (var cancelacion = new CancellationTokenSource())
            {
                _cargaCatalogosPti = cancelacion;
                try
                {
                    var seleccion = CapturarSeleccionPti(conservar);
                    InvalidarEtiquetaPti();
                    groupBox1.Text = "Cargando catálogos de PTI…";
                    groupBox1.Enabled = false;
                    button7.Enabled = false;

                    while (!cancelacion.IsCancellationRequested)
                    {
                        _recargaCatalogoPendiente = false;
                        var datos = await Task.Run(
                            () => LeerCatalogosPtiAsync(seleccion, comprobarCatalogoLocal, cancelacion.Token),
                            cancelacion.Token);
                        comprobarCatalogoLocal = false;

                        if (cancelacion.IsCancellationRequested || IsDisposed || Disposing) return;
                        if (_recargaCatalogoPendiente || datos == null)
                            continue;

                        AplicarCatalogosPti(datos);
                        return;
                    }
                }
                catch (OperationCanceledException) when (cancelacion.IsCancellationRequested)
                {
                }
                catch (Exception ex)
                {
                    _revisionVisible = null;
                    System.Diagnostics.Debug.WriteLine($"[RecargarCatalogosPti] {ex}");
                    if (!IsDisposed && !Disposing)
                        MessageBox.Show(this, "No se pudieron cargar los catálogos de PTI. Presiona Generar para volver a intentar.",
                            "Catálogos de PTI", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
                finally
                {
                    _cargaCatalogosPti = null;
                    if (!IsDisposed && !Disposing)
                    {
                        groupBox1.Text = titulo;
                        groupBox1.Enabled = datosHabilitados;
                        button7.Enabled = generarHabilitado;
                    }
                }
            }
        }

        private SeleccionPti CapturarSeleccionPti(bool conservar)
        {
            var seleccion = new SeleccionPti { PesoFijo = chb_pesofijo.Checked };
            if (!conservar)
                return seleccion;

            seleccion.Embalaje = TryGetSelectedId(cmb_tipo_embalaje);
            seleccion.Productor = TryGetSelectedId(cmb_productor);
            seleccion.Variedad = TryGetSelectedId(cmb_variedad);
            seleccion.Lote = TryGetSelectedId(cmb_lote);
            seleccion.VariedadImprime = TryGetSelectedId(cmb_variedad_Imprime);
            seleccion.Gtin = TryGetSelectedId(cmb_gtin);
            seleccion.Packing = TryGetSelectedId(cmb_packing);
            seleccion.Categoria = TryGetSelectedId(cmb_cat1);
            seleccion.Calibre = TryGetSelectedId(cmb_calibre);
            seleccion.Peso = TryGetSelectedId(cmb_titulo2);
            seleccion.Color = TryGetSelectedId(cmb_titulo1);
            return seleccion;
        }

        private async Task<CatalogosPti> LeerCatalogosPtiAsync(
            SeleccionPti seleccion, bool comprobarCatalogoLocal, CancellationToken cancelacion)
        {
            cancelacion.ThrowIfCancellationRequested();
            var db = DatabaseManager.Instance;
            var sincronizacion = HttpSyncClient.Instance;
            string revision = sincronizacion.RevisionCatalogoAplicada;
            var ordenes = db.LeerOrdenCatalogos();
            if (comprobarCatalogoLocal && !ordenes.Guardado)
            {
                await ComprobarCatalogoAnteriorAsync(cancelacion).ConfigureAwait(false);
                cancelacion.ThrowIfCancellationRequested();
                revision = sincronizacion.RevisionCatalogoAplicada;
                ordenes = db.LeerOrdenCatalogos();
            }

            Func<DB.Item, int> idItem = item => item.Id;
            var datos = new CatalogosPti { Revision = revision };
            datos.Embalajes = SeleccionarCatalogo(ObtenerEmbalajes(seleccion.PesoFijo, ordenes), seleccion.Embalaje, idItem);
            datos.Productores = SeleccionarCatalogo(
                db.GetProductoresItems(ordenes, mostrarCsg: true), seleccion.Productor, idItem);
            int? productor = datos.Productores.Id;
            datos.Variedades = SeleccionarCatalogo(ObtenerVariedadesPti(productor, ordenes), seleccion.Variedad, idItem);
            int? variedad = datos.Variedades.Id;
            datos.Lotes = SeleccionarCatalogo(ObtenerLotesPti(productor, variedad, ordenes), seleccion.Lote, idItem);
            int? lote = datos.Lotes.Id;

            cancelacion.ThrowIfCancellationRequested();
            datos.VariedadesImprime = SeleccionarCatalogo(
                ObtenerVariedadesImprimePti(productor, variedad, lote, seleccion.PesoFijo, ordenes),
                seleccion.VariedadImprime, item => item.Id);
            int? variedadImprime = datos.VariedadesImprime.Id;
            datos.Gtins = SeleccionarCatalogo(ObtenerGtinsPti(variedadImprime, seleccion.PesoFijo, ordenes),
                seleccion.Gtin, item => item.Id);
            datos.Sdps = SeleccionarCatalogo(
                ObtenerSdpsPti(productor, variedad, lote, variedadImprime, ordenes), null, idItem);
            datos.Colores = SeleccionarCatalogo(ObtenerColoresPti(productor, variedad, lote, variedadImprime, datos.Sdps.Id, ordenes),
                seleccion.Color, idItem);

            cancelacion.ThrowIfCancellationRequested();
            datos.Packings = SeleccionarCatalogo(ObtenerPackings(ordenes), seleccion.Packing, idItem);
            datos.Csp = datos.Packings.Id.HasValue ? db.GetCspByPackingId(datos.Packings.Id.Value) : null;
            datos.Categorias = SeleccionarCatalogo(db.GetCategoriaSAGItems(ordenes), seleccion.Categoria, idItem);
            datos.Calibres = SeleccionarCatalogo(db.GetCalibresItems(ordenes), seleccion.Calibre, idItem);
            datos.Pesos = SeleccionarCatalogo(db.GetPesoItems(ordenes), seleccion.Peso, idItem);

            // Si cambia la revisión durante la lectura, volver a consultar todos los cuadros.
            return revision == sincronizacion.RevisionCatalogoAplicada ? datos : null;
        }

        private void AplicarCatalogosPti(CatalogosPti datos)
        {
            _updatingCombos = true;
            groupBox1.SuspendLayout();
            try
            {
                EnlazarCatalogo(cmb_tipo_embalaje, datos.Embalajes);
                EnlazarCatalogo(cmb_productor, datos.Productores);
                EnlazarCatalogo(cmb_variedad, datos.Variedades);
                EnlazarCatalogo(cmb_lote, datos.Lotes);
                EnlazarCatalogo(cmb_variedad_Imprime, datos.VariedadesImprime, nameof(DB.VariedadImprimeItem.Opcion));
                EnlazarCatalogo(cmb_gtin, datos.Gtins, nameof(DB.GTINItem.Gtin));
                _gtinSeleccionado = cmb_gtin.SelectedItem as DB.GTINItem;
                EnlazarCatalogo(cmb_packing, datos.Packings);
                _cspSeleccionado = datos.Csp;
                EnlazarCatalogo(cmb_cat1, datos.Categorias);
                EnlazarCatalogo(cmb_calibre, datos.Calibres);
                EnlazarCatalogo(cmb_titulo2, datos.Pesos);

                EnlazarCatalogo(cbx_sdp, datos.Sdps);
                EnlazarCatalogo(cmb_titulo1, datos.Colores);
                cmb_titulo1.Enabled = datos.Colores.Items.Count > 1;

                _revisionVisible = datos.Revision;
            }
            finally
            {
                groupBox1.ResumeLayout();
                _updatingCombos = false;
            }
        }

        private static (List<T> Items, int Indice, int? Id) SeleccionarCatalogo<T>(
            List<T> items, int? anterior, Func<T, int> obtenerId)
        {
            int indice = anterior.HasValue
                ? items.FindIndex(item => obtenerId(item) == anterior.Value)
                : items.Count > 0 ? 0 : -1;
            return (items, indice, indice >= 0 ? (int?)obtenerId(items[indice]) : null);
        }

        private static void EnlazarCatalogo<T>(ComboBox control, (List<T> Items, int Indice, int? Id) datos,
            string propiedadVisible = nameof(DB.Item.Dato))
        {
            control.BeginUpdate();
            try
            {
                control.DataSource = null;
                control.DisplayMember = propiedadVisible;
                control.ValueMember = nameof(DB.Item.Id);
                control.DataSource = datos.Items;
                if (control.SelectedIndex != datos.Indice)
                    control.SelectedIndex = datos.Indice;
            }
            finally
            {
                control.EndUpdate();
            }
        }

        private sealed class SeleccionPti
        {
            internal bool PesoFijo;
            internal int? Embalaje;
            internal int? Productor;
            internal int? Variedad;
            internal int? Lote;
            internal int? VariedadImprime;
            internal int? Gtin;
            internal int? Packing;
            internal int? Categoria;
            internal int? Calibre;
            internal int? Peso;
            internal int? Color;
        }

        private sealed class CatalogosPti
        {
            internal string Revision;
            internal long? Csp;
            internal (List<DB.Item> Items, int Indice, int? Id) Embalajes;
            internal (List<DB.Item> Items, int Indice, int? Id) Productores;
            internal (List<DB.Item> Items, int Indice, int? Id) Variedades;
            internal (List<DB.Item> Items, int Indice, int? Id) Lotes;
            internal (List<DB.Item> Items, int Indice, int? Id) Packings;
            internal (List<DB.Item> Items, int Indice, int? Id) Categorias;
            internal (List<DB.Item> Items, int Indice, int? Id) Calibres;
            internal (List<DB.Item> Items, int Indice, int? Id) Pesos;
            internal (List<DB.Item> Items, int Indice, int? Id) Sdps;
            internal (List<DB.Item> Items, int Indice, int? Id) Colores;
            internal (List<DB.VariedadImprimeItem> Items, int Indice, int? Id) VariedadesImprime;
            internal (List<DB.GTINItem> Items, int Indice, int? Id) Gtins;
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
        private static HashSet<string> LeerColumnas(SQLiteConnection conexion, string tabla)
        {
            var columnas = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            try
            {
                using (var comando = new SQLiteCommand($"PRAGMA table_info({tabla})", conexion))
                using (var lector = comando.ExecuteReader())
                {
                    while (lector.Read())
                        columnas.Add(lector["name"].ToString());
                }
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[LeerColumnas] {ex.Message}");
            }
            return columnas;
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

        private List<DB.VariedadImprimeItem> GetVariedadImprimePorSeleccionStrict(int? productorId, int? variedadId, int? loteId, bool pesoFijo)
        {
            var result = new List<DB.VariedadImprimeItem>();
            if (!productorId.HasValue || productorId.Value <= 0) return result;

            using (var conn = DatabaseManager.Instance.GetConnection())
            {
                conn.Open();

                var columnas = LeerColumnas(conn, "GTIN");
                string gtinCol = columnas.Contains("gtin") ? "gtin" : "dato";
                bool hasPeso = columnas.Contains("peso_fijo");

                var sb = new StringBuilder();
                sb.Append($@"SELECT vi.id, vi.dato, COALESCE(vi.var_interno, ''), MIN(g.{gtinCol}) AS min_gtin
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

                sb.Append(" GROUP BY vi.id, vi.dato, vi.var_interno ");
                sb.Append(" ORDER BY min_gtin ASC, vi.dato ASC, vi.var_interno ASC ");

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
                            result.Add(new DB.VariedadImprimeItem(r.GetString(1), r.GetInt32(0), r.GetString(2)));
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

                var columnas = LeerColumnas(conn, "GTIN");
                string gtinCol = columnas.Contains("gtin") ? "gtin" : "dato";
                string codCol = columnas.Contains("cod_bolsa") ? "cod_bolsa" : columnas.Contains("codBolsa") ? "codBolsa" : null;
                bool hasPlu = columnas.Contains("plu");
                bool hasPeso = columnas.Contains("peso_fijo");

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
                if (!LeerColumnas(conn, "Trazabilidad").Contains("color"))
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


        private void Llena_Variedad()
        {
            BindCombo(cmb_variedad, ObtenerVariedadesPti(TryGetSelectedId(cmb_productor)));
        }

        private List<DB.Item> ObtenerVariedadesPti(int? productor, DatabaseManager.OrdenCatalogos ordenes = null)
        {
            var items = GetVariedadesPorProductorStrict(productor);
            return DatabaseManager.Instance.OrdenarCatalogo(ordenes, "variedad", items, item => item.Id, productor);
        }

        private void Llena_lotes()
        {
            BindCombo(cmb_lote, ObtenerLotesPti(TryGetSelectedId(cmb_productor), TryGetSelectedId(cmb_variedad)));
        }

        private List<DB.Item> ObtenerLotesPti(int? productor, int? variedad, DatabaseManager.OrdenCatalogos ordenes = null)
        {
            var items = GetLotesPorProductorYVariedadStrict(productor, variedad);
            return DatabaseManager.Instance.OrdenarCatalogo(ordenes, "lote", items, item => item.Id, productor, variedad);
        }

        private List<DB.Item> ObtenerSdpsPti(int? productor, int? variedad, int? lote, int? variedadImprime,
            DatabaseManager.OrdenCatalogos ordenes = null)
        {
            return productor.HasValue && variedad.HasValue && lote.HasValue && variedadImprime.HasValue
                ? DatabaseManager.Instance.GetSDPsPorSeleccion(productor, variedad, lote, variedadImprime, ordenes)
                : new List<DB.Item>();
        }

        private void Llena_Colores()
        {
            try
            {
                var colores = ObtenerColoresPti(TryGetSelectedId(cmb_productor), TryGetSelectedId(cmb_variedad),
                    TryGetSelectedId(cmb_lote), TryGetSelectedId(cmb_variedad_Imprime), TryGetSelectedId(cbx_sdp));
                BindCombo(cmb_titulo1, colores);
                cmb_titulo1.Enabled = colores.Count > 1;
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[Llena_Colores] {ex}");
                MessageBox.Show(this, $"Error al cargar colores:\n\n{ex.Message}", "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
                BindCombo(cmb_titulo1, new List<DB.Item>());
                cmb_titulo1.Enabled = false;
            }
        }

        private List<DB.Item> ObtenerColoresPti(int? productor, int? variedad, int? lote, int? variedadImprime,
            int? sdp, DatabaseManager.OrdenCatalogos ordenes = null)
        {
            var items = GetColoresPorSeleccionStrict(productor, variedad, lote, variedadImprime, sdp);
            return DatabaseManager.Instance.OrdenarCatalogo(ordenes, "color", items, item => item.Id);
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
            string gtin = uiData.Gtin;
            string plu = uiData.Plu;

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
            // Voice Pick Code imprime los códigos terminados en K como Code 128.
            bool esGs1 = !gtin.EndsWith("K", StringComparison.Ordinal);
            string gtinBarra = esGs1 ? gtin.PadLeft(14, '0') : gtin;
            string gs1 = "01" + gtinBarra + "13" + fechaYYMMDD + "10" + lot;

            // =========================
            // 5) PLU Bar Data
            // =========================
            string pluBarData = uiData.CodigoBolsa;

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
            string ggn = uiData.Ggn;
            string gln = uiData.Gln;

            string nombreVarImp = Regex.Replace(variedadImpDato ?? "", @"^\s*\d+\s*[-_.:]?\s*", "").Replace("_", " ");
            string locationText = uiData.Ubicacion;

            return DibujarEtiquetaPTI(
                gs1, $"(01){gtinBarra}(13){fechaYYMMDD}(10){lot}", especieColor, nombreVarImp, pesoNeto,
                locationText, csg, csp, sdp, calibre, tipoEmb, ggn, gln, $"{fechaAgr} / {loteTxt}{linea}",
                fechaPTI, pluBarData, esPesoFijo ? "" : "PLU #" + pluNumber, voice,
                mostrarCodigoBolsa: !string.IsNullOrEmpty(pluBarData), esGs1: esGs1);
        }

        // Voice Pick Code omite el bloque del PLU y la bolsa en GRANEL y BWR.
        private static bool IncluyeCodigoBolsaPti(string embalaje)
        {
            return !string.Equals(embalaje, "GRANEL", StringComparison.OrdinalIgnoreCase)
                && !string.Equals(embalaje, "BWR", StringComparison.OrdinalIgnoreCase);
        }

        public static Bitmap DibujarEtiquetaPTI(
            string gs1, string gs1Legible, string especie, string variedad, string peso,
            string ubicacion, string csg, long? csp, string sdp, string calibre, string embalaje,
            string ggn, string gln, string fechaLote, string fechaPTI, string codigoBolsa,
            string tituloPlu, string voice, bool mostrarCodigoBolsa = true, bool esGs1 = true)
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
            const int izquierda = 9;
            const int derecha = 623;
            const int ancho = derecha - izquierda;
            const int barrasY = 8;
            const int altoBarras = 60;
            const int tablaY = 188;
            const int sizeY = 271;
            const int panelDerecho = 480;
            const int anchoPanelDerecho = derecha - panelDerecho;
            const int fechaY = 355;
            const int altoFecha = 32;
            const int voiceY = 390;
            const int altoVoice = 65;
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
                        Brush pincel = null, bool alinearAbajo = false, bool ocuparAncho = false)
                    {
                        if (string.IsNullOrWhiteSpace(texto)) return;

                        using (var trazo = new GraphicsPath())
                        {
                            trazo.AddString(texto, fuente, (int)estilo, tamano, PointF.Empty, formato);
                            RectangleF limites = trazo.GetBounds();
                            if (limites.Width == 0 || limites.Height == 0) return;

                            // Ajustar por el contorno real, incluidos acentos y descendentes.
                            float factorAncho = caja.Width / limites.Width;
                            float factorY = Math.Min(1f, caja.Height / limites.Height);
                            if (!ocuparAncho) factorY = Math.Min(factorY, factorAncho);
                            float factorX = ocuparAncho ? factorAncho : factorY;
                            float sobrante = caja.Width - limites.Width * factorX;
                            float x = caja.X;
                            if (alineacion == StringAlignment.Center) x += sobrante / 2;
                            if (alineacion == StringAlignment.Far) x += sobrante;
                            float y = caja.Y + (caja.Height - limites.Height * factorY) * (alinearAbajo ? 1f : 0.5f);

                            using (var ajuste = new Matrix(factorX, 0, 0, factorY, x - limites.X * factorX, y - limites.Y * factorY))
                                trazo.Transform(ajuste);

                            gr.SmoothingMode = SmoothingMode.AntiAlias;
                            gr.FillPath(pincel ?? Brushes.Black, trazo);
                            gr.SmoothingMode = SmoothingMode.None;
                        }
                    }

                    using (var barras = (Bitmap)new BarcodeGenerator().DrawCode128(gr, gs1, 0, 0, gs1: esGs1))
                    {
                        RectangleF areaBarras = DibujarBarrasPTI(gr, barras, new Rectangle(55, barrasY, 508, altoBarras),
                            anchoMaximo: 576, escalaModulo: escala);
                        float anchoTextoGs1 = areaBarras.Width * 0.95f;
                        float textoGs1X = areaBarras.Left + (areaBarras.Width - anchoTextoGs1) / 2;
                        Texto(gs1Legible, new RectangleF(textoGs1X, areaBarras.Bottom + 3, anchoTextoGs1, 17), 25,
                            ocuparAncho: true);
                    }

                    Texto(especie, new RectangleF(izquierda, 89, ancho, 35), 36);
                    Texto(variedad, new RectangleF(izquierda, 123, ancho, 34), 33);
                    Texto("Net weight when packed: " + peso, new RectangleF(izquierda, 155, ancho, 32),
                        27, FontStyle.Regular);

                    int[] columnas = { izquierda, 97, 460, derecha };
                    int[] filas = { tablaY, 216, 243, sizeY };
                    foreach (int x in columnas)
                        gr.FillRectangle(Brushes.Black, x - grosorLinea / 2, tablaY, grosorLinea, sizeY - tablaY);
                    foreach (int y in filas)
                        gr.FillRectangle(Brushes.Black, izquierda, y - grosorLinea / 2, ancho, grosorLinea);

                    string[] etiquetas = { "Grower", "Packing", "SdP" };
                    string[] codigos = { "CSG:" + csg, "CSP:" + csp, "SdP: " + sdp };
                    for (int fila = 0; fila < etiquetas.Length; fila++)
                    {
                        int y = filas[fila] + 1;
                        int alto = filas[fila + 1] - y - 1;
                        Texto(etiquetas[fila], new RectangleF(16, y, 77, alto), 21,
                            FontStyle.Regular, StringAlignment.Near);
                        Texto(ubicacion, new RectangleF(107, y, 346, alto), 21,
                            alineacion: StringAlignment.Near);
                        Texto(codigos[fila], new RectangleF(467, y, 151, alto), 23,
                            alineacion: StringAlignment.Near);
                    }

                    gr.FillRectangle(Brushes.Black, izquierda, sizeY, 379, 55);
                    Texto("Size:" + calibre + " / " + embalaje, new RectangleF(15, sizeY, 366, 48), 36,
                        alineacion: StringAlignment.Near, pincel: Brushes.White);
                    Texto(ggn, new RectangleF(13, 324, 290, 30), 23, FontStyle.Regular, StringAlignment.Near);
                    Texto(gln, new RectangleF(13, 352, 290, 30), 23, FontStyle.Regular, StringAlignment.Near);
                    Texto("Produce of Chile", new RectangleF(15, 379, 295, 41), 34,
                        alineacion: StringAlignment.Near);
                    Texto("TREATED WITH SULFUR", new RectangleF(13, 416, 295, 21), 17,
                        alineacion: StringAlignment.Near);
                    Texto("DIOXIDE FOR FUNGICIDE USE", new RectangleF(13, 435, 295, 20), 17,
                        alineacion: StringAlignment.Near);

                    Texto(fechaLote, new RectangleF(394, sizeY, 224, 35), 32, alineacion: StringAlignment.Far);
                    Texto("Cat 1 / US #1", new RectangleF(473, 305, 145, 27), 23,
                        alineacion: StringAlignment.Far);
                    Texto("Pack Date", new RectangleF(panelDerecho, 330, anchoPanelDerecho, 25),
                        21, FontStyle.Regular);

                    gr.FillRectangle(Brushes.Black, panelDerecho, fechaY, anchoPanelDerecho, altoFecha);
                    gr.FillRectangle(Brushes.White, panelDerecho + grosorLinea, fechaY + grosorLinea,
                        anchoPanelDerecho - 2 * grosorLinea, altoFecha - 2 * grosorLinea);
                    Texto(fechaPTI, new RectangleF(panelDerecho + 2, fechaY + 1, anchoPanelDerecho - 4, altoFecha - 2), 24);

                    if (mostrarCodigoBolsa && IncluyeCodigoBolsaPti(embalaje))
                    {
                        Texto(tituloPlu, new RectangleF(302, 324, 150, 25), 22, FontStyle.Regular);
                        using (var barras = (Bitmap)new BarcodeGenerator_PLU().DrawCode128(gr, codigoBolsa, 0, 0))
                        {
                            DibujarBarrasPTI(gr, barras, new Rectangle(323, 352, 101, 79), anchoMaximo: 145);
                        }
                        Texto(codigoBolsa, new RectangleF(304, 430, 145, 26), 22, FontStyle.Regular);
                    }

                    gr.FillRectangle(Brushes.Black, panelDerecho, voiceY, anchoPanelDerecho, altoVoice);
                    Texto(voice.Substring(0, 2), new RectangleF(488, voiceY, 49, altoVoice - 7), 43,
                        pincel: Brushes.White, alinearAbajo: true);
                    Texto(voice.Substring(2, 2), new RectangleF(539, voiceY, 76, altoVoice - 7), 65,
                        pincel: Brushes.White, alinearAbajo: true);

                    gr.FillRectangle(Brushes.Black, izquierda, 458, ancho, grosorLinea);
                    Texto("EXPORTED BY FRUTICOLA Y EXPORTADORA ATACAMA LIMITADA",
                        new RectangleF(izquierda, 460, ancho, 23), 17.5f);
                    Texto("Santiago  -  Chile  -  Phone:(56-2)25696000  -  Email:atc@atacamagrapes.cl",
                        new RectangleF(izquierda, 482, ancho, 22), 16);
                }

                return imagen;
            }
            catch
            {
                imagen.Dispose();
                throw;
            }
        }

        private static RectangleF DibujarBarrasPTI(Graphics gr, Bitmap barras, RectangleF destino, int anchoMaximo, int escalaModulo = 1)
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
                // La barra superior se puede ajustar en puntos enteros del PNG a 406 DPI.
                int modulos = anchoBarras / pixelesPorModulo;
                int puntosPorModulo = Math.Max(1, (int)Math.Round(destino.Width * escalaModulo / modulos));
                int maximoPorModulo = anchoMaximo * escalaModulo / modulos;
                float anchoAjustado = modulos * Math.Min(puntosPorModulo, maximoPorModulo) / (float)escalaModulo;
                if (anchoAjustado > 0)
                {
                    int desplazamiento = (int)((destino.Width - anchoAjustado) * escalaModulo / 2);
                    destino.X += desplazamiento / (float)escalaModulo;
                    destino.Width = anchoAjustado;
                }
            }

            gr.DrawImage(barras, destino, new RectangleF(primera, 0, anchoBarras, barras.Height), GraphicsUnit.Pixel);
            return destino;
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

    }
}
