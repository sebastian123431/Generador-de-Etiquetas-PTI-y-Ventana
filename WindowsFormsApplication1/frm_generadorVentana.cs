using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Printing;
using System.Linq;
using System.Text;
using System.Windows.Forms;
using WindowsFormsApplication1.Data;
using Item = WindowsFormsApplication1.Data.Item;

using System.Threading.Tasks;
namespace WindowsFormsApplication1
{
	/// <summary>
	/// Formulario generador de etiquetas tipo VENTANA
	/// Genera etiquetas de precio y descripción para exhibición en ventanas de tienda
	/// Utiliza formato 8045 para códigos de barras
	/// </summary>
	public partial class frm_generadorVentana : Form
	{
		private readonly SeguimientoActualizacionesEtiquetas _seguimiento;
		// ==========================
		// SYNC AUTOMÁTICO (API -> SQLite)
		// ==========================
		private bool _syncInProgress = false;
		private bool _syncTried = false;

		private async Task EnsureCatalogosAsync()
		{
			if (_syncInProgress || _syncTried || HttpSyncClient.Instance.TieneCatalogoLocal) return;
			_syncInProgress = true;

			try
			{
				var db = DatabaseManager.Instance;

				// Si ya hay data cacheada, no sincronizamos de nuevo al abrir la vista
				if (db.GetProductoresItems().Count > 0 && db.GetVariedadesItems().Count > 0 && db.GetVariedadesImprime().Count > 0)
				{
					_syncTried = true;
					return;
				}

				var http = HttpSyncClient.Instance;

				// URL solo para diagnóstico (por si la API no responde)
				string testUrl = $"{HttpSyncClient.EsquemaDjango}://{HttpSyncClient.ServidorDjango}:{HttpSyncClient.PuertoDjango}/api/productor/";

				bool okConn = await http.VerificarConexionAsync();
				if (!okConn)
				{
					MessageBox.Show(
						$"No logro conectar con la API.\n\nProbé: {testUrl}\n\nRevisa IP/puerto (tabla ConfiguracionSync) o que el servidor esté arriba.",
						"Sincronización",
						MessageBoxButtons.OK,
						MessageBoxIcon.Warning
					);

					_syncTried = true;
					return;
				}

				var progress = new Progress<(int, string)>(p =>
				{
					System.Diagnostics.Debug.WriteLine($"[SYNC][Ventana] {p.Item1}% - {p.Item2}");
				});

				var (success, message) = await http.SincronizarTodoAsync(progress);

				if (!success)
				{
					MessageBox.Show(message, "Sincronización", MessageBoxButtons.OK, MessageBoxIcon.Error);
				}

				_syncTried = true;
			}
			catch (Exception ex)
			{
				MessageBox.Show(ex.Message, "Sincronización", MessageBoxButtons.OK, MessageBoxIcon.Error);
				_syncTried = true;
			}
			finally
			{
				_syncInProgress = false;
			}
		}

		/// <summary>
		/// Constructor del formulario generador de etiquetas de ventana
		/// Inicializa todos los componentes visuales del formulario
		/// </summary>
		public frm_generadorVentana() : this(null)
		{
		}

		internal frm_generadorVentana(SeguimientoActualizacionesEtiquetas seguimiento)
		{
		    _seguimiento = seguimiento;
			this.InitializeComponent();
			if (components == null) components = new Container();
			this.Icon = MarcaAplicacion.Icono;
			this.AcceptButton = this.button5;
			SubscribeCatalogUpdates();
		}


private bool _catalogosCargados;
private bool _recargandoCatalogos;

private void SubscribeCatalogUpdates()
{
    var cliente = HttpSyncClient.Instance;
    cliente.CatalogoAplicado += CatalogoAplicado;
    this.Disposed += (s, e) => cliente.CatalogoAplicado -= CatalogoAplicado;
}

private void CatalogoAplicado(object sender, EventArgs e)
{
    if (IsDisposed || !IsHandleCreated) return;
    BeginInvoke(new Action(() =>
    {
        if (!IsDisposed && _catalogosCargados)
            RecargarCatalogosVisibles();
    }));
}

private void RecargarCatalogosVisibles()
{
    _recargandoCatalogos = true;
    try
    {
            SeleccionCatalogo.Recargar(true, cmb_tipo_embalaje, LlenaEmbalaje);
            SeleccionCatalogo.Recargar(true, cmb_productor, Llena_Productor);
            SeleccionCatalogo.Recargar(true, cmb_variedad, LlenaVariedad);
            SeleccionCatalogo.Recargar(true, cmb_lote, Llena_lotes);
            SeleccionCatalogo.Recargar(true, cmb_variedad_Imprime, Llena_variedad_imprime);
            SeleccionCatalogo.Recargar(true, cbx_sdp, Llena_SDP);
            SeleccionCatalogo.Recargar(true, cmb_Recibidor, Llena_Recibidor);
            SeleccionCatalogo.Recargar(true, cmb_packing, Llena_Packing);
            SeleccionCatalogo.Recargar(true, cmb_titulo2, Llena_Peso);
            SeleccionCatalogo.Recargar(true, cmb_calibre, Llena_Calibre);
            SeleccionCatalogo.Recargar(true, cmb_cat1, Llena_CategoriaSAG);
            SeleccionCatalogo.Recargar(true, cbx_pallets, LlenaCantidadCajas);
            pb_etiqueta.ImageLocation = null;
            pb_etiqueta.Image = null;
    }
    finally
    {
        _recargandoCatalogos = false;
    }
}


// Overload that accepts strongly-typed list returned by DatabaseManager
private static void BindComboItems(ComboBox cmb, List<WindowsFormsApplication1.Data.Item> items)
{
	// Forward to the IEnumerable implementation
	BindComboItems(cmb, (System.Collections.IEnumerable)items);
}

// New unambiguous helper that accepts an enumerable of objects
private static void PopulateCombo(ComboBox cmb, IEnumerable<object> items)
{
	if (cmb == null) return;
	try
	{
		cmb.DataSource = null;
		cmb.DisplayMember = "Dato";
		cmb.ValueMember = "Id";
		cmb.DataSource = items?.ToList() ?? new List<object>();
	}
	catch
	{
		try
		{
			cmb.Items.Clear();
			if (items != null)
			{
				foreach (var it in items)
					cmb.Items.Add(it);
			}
		}
		catch { }
	}
}

private static void PopulateCombo(ComboBox cmb, List<WindowsFormsApplication1.Data.Item> items)
{
	PopulateCombo(cmb, items?.Cast<object>().ToList());
}

		public string Busca_Fecha_PTI()
		{
			var fecha = FechaAgricola.Resolver(this.txt_fecha_agricola.Text.Trim());
			return fecha?.ToString("MMM/dd/yyyy", System.Globalization.CultureInfo.InvariantCulture) ?? "ERROR";
		}

		public string Busca_Fecha_YYMMDD()
		{
			var fecha = FechaAgricola.Resolver(this.txt_fecha_agricola.Text.Trim());
			return fecha?.ToString("yyMMdd", System.Globalization.CultureInfo.InvariantCulture) ?? "ERROR";
		}

		/// <summary>
		/// Evento de validación de tecla presionada en el campo GTIN
		/// Solo permite la entrada de dígitos, teclas de control y separadores
		/// </summary>
		/// <param name="sender">Control que disparó el evento</param>
		/// <param name="e">Argumentos con la tecla presionada</param>
		private void txt_gtin_KeyPress(object sender, KeyPressEventArgs e)
		{
			if (char.IsDigit(e.KeyChar))
			{
				e.Handled = false;
			}
			else if (char.IsControl(e.KeyChar))
			{
				e.Handled = false;
			}
			else if (char.IsSeparator(e.KeyChar))
			{
				e.Handled = false;
			}
			else
			{
				e.Handled = true;
			}
		}


		// Token: 0x060000D6 RID: 214 RVA: 0x0000AB10 File Offset: 0x00008D10
		private async void Form1_Load(object sender, EventArgs e)
		{

			// Si la BD local está vacía, sincronizamos desde la API antes de cargar combos.
			await EnsureCatalogosAsync();


this.LlenaEmbalaje();
this.Llena_Productor();
this.Llena_Recibidor();
this.Llena_Packing();
this.Llena_Peso();
this.Llena_Calibre();
this.Llena_CategoriaSAG();
this.LlenaCantidadCajas();

// Cargar variedades / lotes / etc.
SafeSelectFirst(this.cmb_productor);
this.LlenaVariedad();
SafeSelectFirst(this.cmb_variedad);
this.Llena_lotes();
SafeSelectFirst(this.cmb_lote);
this.Llena_variedad_imprime();
SafeSelectFirst(this.cmb_variedad_Imprime);
this.Llena_SDP();

this.pb_etiqueta.Image = null;

// Selecciones iniciales (solo si hay datos)
SafeSelectFirst(this.cmb_titulo2);
SafeSelectFirst(this.cmb_Recibidor);
SafeSelectFirst(this.cmb_packing);
SafeSelectFirst(this.cmb_cat1);

SafeSelectFirst(this.cbx_pallets);
			_catalogosCargados = true;
		}

		// Token: 0x060000D7 RID: 215 RVA: 0x0000ABB0 File Offset: 0x00008DB0
		private void Llena_Recibidor()
		{
			var recibidores = DatabaseManager.Instance.GetRecibidoresItems();
			PopulateCombo(cmb_Recibidor, recibidores.Cast<object>().ToList());
		}

		// Token: 0x060000D8 RID: 216 RVA: 0x0000AC74 File Offset: 0x00008E74
		private void Llena_Productor()
		{
			var productores = DatabaseManager.Instance.GetProductoresItems(ordenes: null, mostrarCsg: true);
			BindComboItems(cmb_productor, productores);
		}

		// Token: 0x060000DB RID: 219 RVA: 0x0000AD9C File Offset: 0x00008F9C
		private void btn_copiar_Click(object sender, EventArgs e)
		{
			try
			{
				if (this.pb_etiqueta.Image == null)
				{
					MessageBox.Show("No hay una imagen generada para copiar.", "Advertencia", MessageBoxButtons.OK, MessageBoxIcon.Warning);
					return;
				}

				this.pb_etiqueta.Image.RotateFlip(RotateFlipType.Rotate90FlipNone);
				Clipboard.SetDataObject(this.pb_etiqueta.Image, true);
				this.pb_etiqueta.Image.RotateFlip(RotateFlipType.Rotate270FlipNone);
			}
			catch (Exception ex)
			{
				MessageBox.Show("Ocurrió un error al intentar copiar la imagen: " + ex.Message, "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
			}
		}

		// Token: 0x060000DC RID: 220 RVA: 0x0000ADFC File Offset: 0x00008FFC
		private void btn_imprimir_Click(object sender, EventArgs e)
		{
			try
			{
				PrintDocument printDocument = new PrintDocument();
				printDocument.PrintPage += this.documentoAimprimir;
				printDocument.PrinterSettings.PrinterName = "ZDesigner S4M-203dpi ZPL";
				PageSettings pageSettings = new PageSettings();
				pageSettings.Margins = new Margins(0, 0, 0, 0);
				printDocument.DefaultPageSettings.Margins = pageSettings.Margins;
				PaperSize paperSize = new PaperSize("Custom", 315, 168);
				printDocument.DefaultPageSettings.PaperSize = paperSize;
				printDocument.Print();
			}
			catch (Exception ex)
			{
				MessageBox.Show("Impresion: " + ex.Message);
			}
		}

		// Token: 0x060000DD RID: 221 RVA: 0x0000AEB8 File Offset: 0x000090B8
		private void documentoAimprimir(object sender, PrintPageEventArgs e)
		{
			try
			{
				using (Graphics graphics = e.Graphics)
				{
					graphics.DrawImage(this.pb_etiqueta.Image, 0, 0);
				}
			}
			catch (Exception ex)
			{
				MessageBox.Show("Impresion:" + ex.Message);
			}
		}

		// Token: 0x060000DE RID: 222 RVA: 0x0000AF34 File Offset: 0x00009134
		private void btn_guardar_Click(object sender, EventArgs e)
		{
			try
			{
				if (this.sfd.ShowDialog(this) == DialogResult.OK)
				{
					ImageFormat jpeg = ImageFormat.Jpeg;
					try
					{
						this.pb_etiqueta.Image.Save(this.sfd.FileName, jpeg);
					}
					catch (Exception)
					{
						MessageBox.Show(this, "Error al guardar la Imagen", "Error", MessageBoxButtons.OK, MessageBoxIcon.Hand);
					}
				}
			}
			catch (Exception)
			{
			}
		}

		// Token: 0x060000DF RID: 223 RVA: 0x0000AFC4 File Offset: 0x000091C4
		private void LlenaEmbalaje()
		{

try
{
    var db = DatabaseManager.Instance;
	bool pesoFijo = this.chb_pesofijo.Checked;
	PopulateCombo(this.cmb_tipo_embalaje, db.GetTipoEmbalajePorPesoFijo(pesoFijo).Cast<object>().ToList());
}
catch (Exception)
{
    // mantener comportamiento antiguo: no cortar el flujo si falla la carga
}
		}

		// Token: 0x060000E0 RID: 224 RVA: 0x0000B311 File Offset: 0x00009511
		private void cmb_titulo1_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000E1 RID: 225 RVA: 0x0000B321 File Offset: 0x00009521
		private void cmb_gtin_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000E2 RID: 226 RVA: 0x0000B331 File Offset: 0x00009531
		private void cmb_variedad_SelectedIndexChanged(object sender, EventArgs e)
		{
			if (_recargandoCatalogos) return;
			this.Llena_lotes();
			this.Llena_variedad_imprime();
			this.Llena_SDP();
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000E3 RID: 227 RVA: 0x0000B350 File Offset: 0x00009550
		private void Llena_variedad_imprime()
		{

try
{
	// ==========================
	// DESDE BD - FILTRADO POR TRAZABILIDAD
	// ==========================
	var db = DatabaseManager.Instance;

	int? productorId = TryGetSelectedId(this.cmb_productor);
	int? variedadId = TryGetSelectedId(this.cmb_variedad);
	int? loteId = TryGetSelectedId(this.cmb_lote);

	// Si aún no hay variedad seleccionada, limpiamos
	if (!variedadId.HasValue || variedadId.Value <= 0)
	{
		PopulateCombo(this.cmb_variedad_Imprime, new List<object>());
		return;
	}

	// Filtrar desde Trazabilidad
	var items = db.GetVariedadImprimePorTrazabilidad(productorId, variedadId, loteId);
	System.Diagnostics.Debug.WriteLine($"[Llena_variedad_imprime-Ventana] Trazabilidad: {items.Count} items (prod={productorId}, var={variedadId}, lote={loteId})");

	PopulateCombo(this.cmb_variedad_Imprime, items.Cast<object>().ToList());
	if (items.Count > 0)
		this.cmb_variedad_Imprime.DisplayMember = nameof(VariedadImprimeItem.Opcion);
}
catch (Exception)
{
	// mantener comportamiento antiguo
}
		}

		// Token: 0x060000E4 RID: 228 RVA: 0x0000BC54 File Offset: 0x00009E54
	private void Llena_lotes()
	{

try
{
	// ==========================
	// DESDE BD - FILTRADO POR TRAZABILIDAD
	// ==========================
	var db = DatabaseManager.Instance;
	int? productorId = TryGetSelectedId(this.cmb_productor);
	int? variedadId = TryGetSelectedId(this.cmb_variedad);

	List<WindowsFormsApplication1.Data.Item> lotes = new List<WindowsFormsApplication1.Data.Item>();

	// Filtrar por productor + variedad si ambos están seleccionados
	if (productorId.HasValue && productorId.Value > 0 && variedadId.HasValue && variedadId.Value > 0)
	{
		lotes = db.GetLotesPorProductorYVariedad(productorId.Value, variedadId.Value);
		System.Diagnostics.Debug.WriteLine($"[Llena_lotes-Ventana] Filtrados {lotes.Count} lotes por productor {productorId.Value} + variedad {variedadId.Value}");
	}
	else if (variedadId.HasValue && variedadId.Value > 0)
	{
		lotes = db.GetLotePorVariedad(variedadId.Value);
		System.Diagnostics.Debug.WriteLine($"[Llena_lotes-Ventana] Filtrados {lotes.Count} lotes por variedad {variedadId.Value}");
	}

	PopulateCombo(this.cmb_lote, lotes.Cast<object>().ToList());
	System.Diagnostics.Debug.WriteLine($"[Llena_lotes-Ventana] Cargados {lotes.Count} lotes");
}
catch (Exception ex)
{
	System.Diagnostics.Debug.WriteLine($"[Llena_lotes-Ventana ERROR] {ex.Message}");
}
	}

		// Token: 0x060000E5 RID: 229 RVA: 0x0000BCE0 File Offset: 0x00009EE0
		private void LlenaCalibres()
		{

try
{
    var db = DatabaseManager.Instance;
	PopulateCombo(this.cmb_calibre, db.GetCalibresItems(null, incluirSoloVentanaUva: true).Cast<object>().ToList());
}
catch (Exception)
{
    // mantener comportamiento antiguo
}
		}

		// Token: 0x060000E6 RID: 230 RVA: 0x0000BFF1 File Offset: 0x0000A1F1
		private void txt_productor_TextChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000E7 RID: 231 RVA: 0x0000C001 File Offset: 0x0000A201
		private void txt_lote_TextChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000E8 RID: 232 RVA: 0x0000C011 File Offset: 0x0000A211
		private void cmb_titulo2_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000E9 RID: 233 RVA: 0x0000C021 File Offset: 0x0000A221
		private void cmb_fecha_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000EA RID: 234 RVA: 0x0000C034 File Offset: 0x0000A234
		private void txt_productor_KeyPress(object sender, KeyPressEventArgs e)
		{
			if (char.IsDigit(e.KeyChar))
			{
				e.Handled = false;
			}
			else if (char.IsControl(e.KeyChar))
			{
				e.Handled = false;
			}
			else if (char.IsSeparator(e.KeyChar))
			{
				e.Handled = false;
			}
			else
			{
				e.Handled = true;
			}
		}

		// Token: 0x060000EB RID: 235 RVA: 0x0000C0A6 File Offset: 0x0000A2A6
		private void txt_fecha_agricola_TextChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000EC RID: 236 RVA: 0x0000C0B6 File Offset: 0x0000A2B6
		private void txt_linea_TextChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000ED RID: 237 RVA: 0x0000C0C6 File Offset: 0x0000A2C6
		private void cmb_tipo_embalaje_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000EE RID: 238 RVA: 0x0000C0D6 File Offset: 0x0000A2D6
		private void cmb_packing_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000EF RID: 239 RVA: 0x0000C0E6 File Offset: 0x0000A2E6
		private void cmb_calibre_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000F0 RID: 240 RVA: 0x0000C0F6 File Offset: 0x0000A2F6
		private void cmb_cat1_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000F1 RID: 241 RVA: 0x0000C108 File Offset: 0x0000A308
		private void button5_Click(object sender, EventArgs e)
		{
			this.Text = "L-" + this.txt_linea.Text + " - Generador PTI";
			try
			{
				if (this.cmb_variedad_Imprime.Text.Trim() == "")
				{
					MessageBox.Show("Favor ingresar Variedad correcta.");
					this.pb_etiqueta.Image = null;
					this.cmb_variedad_Imprime.Focus();
				}
				else if (this.txt_fecha_agricola.Text.Trim().Length != 4)
				{
					MessageBox.Show("Favor ingresar Fecha Agricola de 4 caracteres.");
					this.pb_etiqueta.Image = null;
					this.txt_fecha_agricola.Focus();
				}
				else if (this.txt_linea.Text.Trim().Length != 2)
				{
					MessageBox.Show("Favor ingresar Linea de 2 caracteres.");
					this.pb_etiqueta.Image = null;
					this.txt_linea.Focus();
				}
				else
				{
					this.DibujaEtiquetaCOMPLETA();
				}
			}
			catch (Exception)
			{
				MessageBox.Show("Error al generar el Voice Pick Code");
				this.pb_etiqueta.Image = null;
			}
		}

		// Token: 0x060000F2 RID: 242 RVA: 0x0000C3B4 File Offset: 0x0000A5B4
		private void DibujaEtiquetaCOMPLETA()
		{
			string productorCsg = this.GetSelectedProductorCsg();
			int? packingId = TryGetSelectedId(this.cmb_packing);
			var packing = packingId.HasValue ? DatabaseManager.Instance.GetPackingById(packingId.Value) : null;
			long? csp = packing?.Csp;
			if (!csp.HasValue && packingId.HasValue)
				csp = DatabaseManager.Instance.GetCspByPackingId(packingId.Value);
			string packingCsp = csp?.ToString() ?? string.Empty;
			var ubicacionPacking = packing?.Ubicacion_Detalle;
			string packingProvinciaComuna = string.Join(", ", new[] { ubicacionPacking?.Provincia, ubicacionPacking?.Comuna }
				.Where(valor => !string.IsNullOrWhiteSpace(valor)).Select(valor => valor.Trim().ToUpperInvariant()));

			string ubicacionProductor = DatabaseManager.Instance.GetUbicacionProvinciaComunaPorProductor(TryGetSelectedId(this.cmb_productor));
			int? sdpId = TryGetSelectedId(this.cbx_sdp);
			string ubicacionSdp = DatabaseManager.Instance.GetUbicacionProvinciaComunaPorSdp(sdpId);
			int width = 1600;
			int height = 800;
            Bitmap bitmap = new Bitmap(width, height, PixelFormat.Format32bppArgb);

			// Replace slow per-pixel SetPixel loop with fast Graphics operations.
			// Clearing and drawing filled rectangles is much faster and avoids the bottleneck.
			Graphics graphics2 = Graphics.FromImage(bitmap);
			try
			{
				graphics2.Clear(Color.White);
				graphics2.SmoothingMode = SmoothingMode.AntiAlias;

				// horizontal thin lines (converted from pixel ranges)
				// original: i>390 && i<928 => x=391..927, width=537
				int hx = 391;
				int hwidth = 927 - 391 + 1; // 537
				// first three fixed horizontal lines
				graphics2.FillRectangle(Brushes.Black, hx, 201, hwidth, 2); // j>200 && j<203 -> y=201..202
				graphics2.FillRectangle(Brushes.Black, hx, 251, hwidth, 2); // j>250 && j<253
				graphics2.FillRectangle(Brushes.Black, hx, 301, hwidth, 2); // j>300 && j<303

				// optional SDP horizontal line
				if (this.cbx_sdp.Text.ToString() != "")
				{
					graphics2.FillRectangle(Brushes.Black, hx, 351, hwidth, 2); // j>350 && j<353

					// three small vertical blocks inside the SDP area
					graphics2.FillRectangle(Brushes.Black, 391, 304, 2, 49); // i>390 && i<393 && j>303 && j<353
					graphics2.FillRectangle(Brushes.Black, 736, 304, 2, 49); // i>735 && i<738
					graphics2.FillRectangle(Brushes.Black, 926, 304, 2, 49); // i>925 && i<928
				}

				// main vertical separators
				graphics2.FillRectangle(Brushes.Black, 391, 201, 2, 102); // i>390 && i<393 && j>200 && j<303
				graphics2.FillRectangle(Brushes.Black, 736, 201, 2, 102); // i>735 && i<738
				graphics2.FillRectangle(Brushes.Black, 926, 201, 2, 102); // i>925 && i<928
			}
			catch
			{
				// if something unexpected happens, ensure we still have a white background
				graphics2.Clear(Color.White);
			}
			int[] array = new int[]
			{
				36,
				34,
				32,
				30,
				28,
				26,
				24,
				22,
				20,
				18,
				16,
				14,
				12,
				10,
				8,
				6,
				4
			};
			// Calibre auto-ajustable al cuadro
			LabelDrawingHelper.DrawTextFitCentered(graphics2, this.cmb_calibre.Text, 190f, 110f, 350f, 120f, 20f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);

			// Pallets auto-ajustable al cuadro
			LabelDrawingHelper.DrawTextFitCentered(graphics2, this.cbx_pallets.Text, 190f, 450f, 350f, 160f, 24f, FontStyle.Regular, Color.Black, "Impact", GraphicsUnit.Point);

			// Variedad Imprime: texto completo auto-ajustable dentro del cuadro superior derecho
			var variedadImprime = this.cmb_variedad_Imprime.SelectedItem as VariedadImprimeItem;
			string text5 = variedadImprime?.Dato.Trim() ?? this.cmb_variedad_Imprime.Text.Trim();
			RectangleF varietyRect = new RectangleF(1060f, 40f, 440f, 230f);
			LabelDrawingHelper.DrawTextFitBox(graphics2, text5, varietyRect, 80f, 20f, FontStyle.Bold, Color.Black, StringAlignment.Center, StringAlignment.Center, "arial", GraphicsUnit.Point);

			string opcionVariedad = this.cmb_variedad_Imprime.Text.Trim();
			if (text5.IndexOf("Unknown Variety", StringComparison.OrdinalIgnoreCase) < 0
				&& (opcionVariedad == "06 Black Seedless" || opcionVariedad == "10 T Seedless"
					|| opcionVariedad == "00 Green Seedless" || opcionVariedad == "00 Red Seedless"))
			{
				LabelDrawingHelper.DrawTextFitCentered(graphics2, "''Unknown Variety''", 1280f, 290f, 440f, 30f, 18f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
			}

			// Recibidor: división limpia en hasta 3 líneas con espaciado vertical fiel al original y auto-ajuste de ancho
			string[] array4 = LabelDrawingHelper.SplitIntoLines(this.cmb_Recibidor.Text, maxLines: 3);
			if (array4.Length == 1)
			{
				LabelDrawingHelper.DrawTextFitCentered(graphics2, array4[0], 670f, 550f, 480f, 60f, 20f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
			}
			else if (array4.Length == 2)
			{
				LabelDrawingHelper.DrawTextFitCentered(graphics2, array4[0], 670f, 480f, 480f, 54f, 18f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
				LabelDrawingHelper.DrawTextFitCentered(graphics2, array4[1], 670f, 580f, 480f, 54f, 18f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
			}
			else if (array4.Length >= 3)
			{
				LabelDrawingHelper.DrawTextFitCentered(graphics2, array4[0], 670f, 450f, 480f, 48f, 16f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
				LabelDrawingHelper.DrawTextFitCentered(graphics2, array4[1], 670f, 550f, 480f, 48f, 16f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
				LabelDrawingHelper.DrawTextFitCentered(graphics2, array4[2], 670f, 650f, 480f, 48f, 16f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
			}

			// Cuadrícula Central: celdas de origen y códigos ajustados a sus límites de píxeles
			// CSG (celda derecha, ancho 190px, centro en 831px)
			LabelDrawingHelper.DrawTextFitCentered(graphics2, "CSG " + productorCsg, 831f, 260f, 180f, 22f, 12f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);

			// CSP (celda derecha, ancho 190px, centro en 831px)
			LabelDrawingHelper.DrawTextFitCentered(graphics2, "CSP " + packingCsp, 831f, 210f, 180f, 22f, 12f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);

			// Ubicaciones (celda izquierda, ancho 345px, centro en 563px)
			LabelDrawingHelper.DrawTextFitCentered(graphics2, packingProvinciaComuna, 563f, 215f, 335f, 17f, 10f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
			LabelDrawingHelper.DrawTextFitCentered(graphics2, ubicacionProductor, 563f, 265f, 335f, 17f, 10f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);

			if (this.cbx_sdp.Text.ToString() != "")
			{
				LabelDrawingHelper.DrawTextFitCentered(graphics2, ubicacionSdp, 563f, 315f, 335f, 17f, 10f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
				LabelDrawingHelper.DrawTextFitCentered(graphics2, "SdP " + this.cbx_sdp.Text.Trim().ToString(), 831f, 310f, 180f, 22f, 11f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
			}

			// DATE, LOTE, INNER PACK, Tipo Embalaje (auto-ajustables a sus zonas)
			LabelDrawingHelper.DrawTextFitNear(graphics2, "DATE: " + this.txt_fecha_agricola.Text, 380f, 95f, 520f, 34f, 20f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
			LabelDrawingHelper.DrawTextFitNear(graphics2, "LOTE: " + this.cmb_lote.Text + this.txt_linea.Text, 380f, 145f, 520f, 34f, 20f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
			LabelDrawingHelper.DrawTextFitNear(graphics2, "INNER PACK: ", 380f, 45f, 300f, 34f, 20f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
			// La casilla termina en x=960 al superponer el JPG sobre la etiqueta de 200 × 100 mm.
			LabelDrawingHelper.DrawTextFitNear(graphics2, this.cmb_tipo_embalaje.Text, 685f, 36f, 260f, 44f, 18f, FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
            // Assign generated bitmap directly to the PictureBox to avoid slow disk IO.
			bool creada = false;
			try
			{
				Image old = this.pb_etiqueta.Image;
				// Clone so we can dispose the local bitmap and graphics safely
				this.pb_etiqueta.Image = (Image)bitmap.Clone();
				creada = true;
				try { old?.Dispose(); } catch { }
			}
			catch
			{
				// Fallback: if cloning fails, set image location via temporary save
				try { bitmap.Save("etiqueta.jpg", ImageFormat.Jpeg); this.pb_etiqueta.ImageLocation = "etiqueta.jpg"; creada = true; } catch { }
			}
			finally
			{
				graphics2.Dispose();
				try { bitmap.Dispose(); } catch { }
			}
			if (creada)
				_seguimiento?.RegistrarGeneracion("ventana_uva");
		}

		// Token: 0x060000F3 RID: 243 RVA: 0x0000DFC4 File Offset: 0x0000C1C4
		private void chb_pesofijo_CheckedChanged(object sender, EventArgs e)
		{

		// Al cambiar el modo peso fijo solo recargar los embalajes.
		// No tocar `Llena_variedad_imprime()` aquí para evitar filtrar la lista de Variedad Imprime.
		this.LlenaEmbalaje();
		this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000F4 RID: 244 RVA: 0x0000DFCE File Offset: 0x0000C1CE
		private void cmb_productor_SelectedIndexChanged(object sender, EventArgs e)
		{
			if (_recargandoCatalogos) return;
			this.LlenaVariedad();
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000F5 RID: 245 RVA: 0x0000E01C File Offset: 0x0000C21C
	private void LlenaVariedad()
	{

try
{
	// ==========================
	// DESDE BD - FILTRADO POR TRAZABILIDAD
	// ==========================
	var db = DatabaseManager.Instance;

	// Preservar selección si es posible
	int? current = TryGetSelectedId(this.cmb_variedad);
	int? productorId = TryGetSelectedId(this.cmb_productor);

	List<WindowsFormsApplication1.Data.Item> variedades;

	if (productorId.HasValue && productorId.Value > 0)
	{
		variedades = db.GetVariedadesItemsPorProductor(productorId.Value);
		System.Diagnostics.Debug.WriteLine($"[LlenaVariedad-Ventana] Filtradas {variedades.Count} variedades por productor {productorId.Value}");
	}
	else
	{
		// Sin productor seleccionado: mostrar todas las variedades activas
		variedades = db.GetVariedadesItems();
	}

	PopulateCombo(this.cmb_variedad, variedades.Cast<object>().ToList());

	if (current.HasValue)
	{
		try { this.cmb_variedad.SelectedValue = current.Value; } catch { }
	}
}
catch (Exception)
{
	// mantener comportamiento antiguo
}
		}

		// Token: 0x060000F6 RID: 246 RVA: 0x0000E0A8 File Offset: 0x0000C2A8
		private void cmb_lote_SelectedIndexChanged(object sender, EventArgs e)
		{
			if (_recargandoCatalogos) return;
			this.Llena_variedad_imprime();
			this.Llena_SDP();
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000F7 RID: 247 RVA: 0x0000E13C File Offset: 0x0000C33C
	private void Llena_SDP()
	{

try
{
	// ==========================
	// DESDE BD (NUEVO)
	// ==========================
	var db = DatabaseManager.Instance;

	int? productorId = TryGetSelectedId(this.cmb_productor);
	int? variedadId = TryGetSelectedId(this.cmb_variedad);
	int? loteId = TryGetSelectedId(this.cmb_lote);

	if (!productorId.HasValue || !variedadId.HasValue || !loteId.HasValue)
	{
		BindComboItems(this.cbx_sdp, new List<WindowsFormsApplication1.Data.Item>());
		return;
	}

	// Voice Pick Code asocia el SdP al productor, la variedad de campo y el lote.
	var sdps = db.GetSDPsPorSeleccion(productorId, variedadId, loteId, null)
		.Where(item => !string.IsNullOrWhiteSpace(item.Dato)).ToList();

	BindComboItems(this.cbx_sdp, sdps);
	if (sdps.Count > 0 && this.cbx_sdp.SelectedIndex < 0)
		this.cbx_sdp.SelectedIndex = 0;
	System.Diagnostics.Debug.WriteLine($"[Llena_SDP-Ventana] Cargados {sdps.Count} SDPs");
}
catch (Exception ex)
{
	System.Diagnostics.Debug.WriteLine($"[Llena_SDP-Ventana ERROR] {ex.Message}");
}
	}

		// Token: 0x060000F8 RID: 248 RVA: 0x0000E1C8 File Offset: 0x0000C3C8
		private void cmb_Recibidor_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		// Token: 0x060000F9 RID: 249 RVA: 0x0000E1D8 File Offset: 0x0000C3D8
		private void cmb_variedad_Imprime_SelectedIndexChanged(object sender, EventArgs e)
		{
			if (_recargandoCatalogos) return;
			this.LlenaCalibres();
			this.pb_etiqueta.Image = null;
		}



// ==========================
// CARGA DE DATOS DESDE BD
// ==========================
private void Llena_Packing()
{
    try
    {
        var packings = DatabaseManager.Instance.GetPackingItems(mostrarCodigoSector: true, ordenes: null, mostrarCsp: false);
        BindComboItems(cmb_packing, packings);
    }
    catch (Exception ex)
    {
        System.Diagnostics.Debug.WriteLine($"[Llena_Packing] {ex.Message}");
    }
}

private void LlenaCantidadCajas()
{
    BindComboItems(this.cbx_pallets, DatabaseManager.Instance.GetCantidadCajasItems());
}

private void Llena_Peso()
{
    try
    {
        var db = DatabaseManager.Instance;
        BindComboItems(this.cmb_titulo2, (System.Collections.IEnumerable)db.GetPesoItems());
    }
    catch { }
}

private void Llena_Calibre()
{
    try
    {
        var db = DatabaseManager.Instance;
        BindComboItems(this.cmb_calibre, (System.Collections.IEnumerable)db.GetCalibresItems(null, incluirSoloVentanaUva: true));
    }
    catch { }
}

private void Llena_CategoriaSAG()
{
    try
    {
        var db = DatabaseManager.Instance;
        BindComboItems(this.cmb_cat1, (System.Collections.IEnumerable)db.GetCategoriaSAGItems());
    }
    catch { }
}

// ==========================
// HELPERS
// ==========================
private static void SafeSelectFirst(ComboBox cmb)
{
    try
    {
        if (cmb == null) return;
        if (cmb.Items != null && cmb.Items.Count > 0)
            cmb.SelectedIndex = 0;
    }
    catch { }
}

private static void BindComboItems(ComboBox cmb, System.Collections.IEnumerable items)
{
    if (cmb == null) return;

    object prev = null;
    try { prev = cmb.SelectedValue; } catch { prev = null; }

    try
    {
        cmb.DataSource = null;
        cmb.DisplayMember = "Dato";
        cmb.ValueMember = "Id";
        cmb.DataSource = items ?? new object[0];

        // Mantener selección si es posible
        try
        {
            if (prev != null)
                cmb.SelectedValue = prev;
        }
        catch { }
    }
    catch
    {
        // Si falla el binding (por estilo del control), dejamos el fallback por texto
        try
        {
            cmb.Items.Clear();
            if (items != null)
            {
                foreach (var it in items)
                    cmb.Items.Add(it);
            }
        }
        catch { }
    }
}


private static int? TryGetSelectedId(ComboBox cmb)
{
    if (cmb == null) return null;

    try
    {
        if (cmb.SelectedValue != null)
        {
            int id;
            if (int.TryParse(cmb.SelectedValue.ToString(), out id))
                return id;
        }

        // Fallback: intentar extraer Id/Value/ValueMember dinámicamente
		var sel = cmb.SelectedItem;
		if (sel != null)
		{
			// Si tiene propiedad "Id"
			var propId = sel.GetType().GetProperty("Id");
			if (propId != null)
			{
				try { return Convert.ToInt32(propId.GetValue(sel)); } catch { }
			}

			// Si tiene propiedad "Value"
			var propValue = sel.GetType().GetProperty("Value");
			if (propValue != null)
			{
				try { return Convert.ToInt32(propValue.GetValue(sel)); } catch { }
			}

			// Intentar usar ToString() parseable
			try
			{
				int v;
				if (int.TryParse(sel.ToString(), out v)) return v;
			}
			catch { }
		}
    }
    catch { }

    return null;
}

private static string OnlyDigits(string s)
{
    if (string.IsNullOrWhiteSpace(s)) return "";
    var sb = new System.Text.StringBuilder();
    foreach (char ch in s)
    {
        if (char.IsDigit(ch)) sb.Append(ch);
    }
    return sb.ToString();
}

private static string ExtractLeadingDigits(string s)
{
    if (string.IsNullOrWhiteSpace(s)) return "";
    s = s.TrimStart();
    var sb = new System.Text.StringBuilder();
    foreach (char ch in s)
    {
        if (char.IsDigit(ch)) sb.Append(ch);
        else break;
    }
    return sb.ToString();
}

private string GetSelectedProductorCsg()
{
    try
    {
        int? productorId = TryGetSelectedId(this.cmb_productor);
        if (productorId.HasValue)
        {
            string csg = DatabaseManager.Instance.GetProductorCsgById(productorId.Value);
            string digits = OnlyDigits(csg);
            if (!string.IsNullOrWhiteSpace(digits)) return digits;
        }
    }
    catch { }

    // fallback: extraer dígitos del texto mostrado
    try
    {
        string t = (this.cmb_productor.Text ?? "").Trim();
        string lead = ExtractLeadingDigits(t);
        if (!string.IsNullOrWhiteSpace(lead)) return lead;
        return OnlyDigits(t);
    }
    catch { }

    return "";
}

private string GetSelectedPackingCsp()
{
    try
    {
        int? packingId = TryGetSelectedId(this.cmb_packing);
        if (packingId.HasValue)
        {
            var csp = DatabaseManager.Instance.GetCspByPackingId(packingId.Value);
            if (csp.HasValue) return csp.Value.ToString();
        }
    }
    catch { }

    // fallback: último token numérico
    try
    {
        string t = (this.cmb_packing.Text ?? "").Trim();
        string[] parts = t.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length > 0)
        {
            long v;
            if (long.TryParse(parts[parts.Length - 1], out v)) return v.ToString();
        }
    }
    catch { }

    return "";
}

		// Token: 0x0200001E RID: 30
		public static class VoiceCodesinFecha
		{
			// Token: 0x06000101 RID: 257 RVA: 0x000100AC File Offset: 0x0000E2AC
			public static string Compute(string GTIN, string lot, DateTime? packDate)
			{
				ushort num = frm_generadorVentana.Crc16.ComputeChecksum(Encoding.ASCII.GetBytes(string.Format("{0}{1}{2}", GTIN, lot, string.Empty)));
				return string.Format("{0:0000}", (int)(num % 10000));
			}
		}

		// Token: 0x0200001F RID: 31
		public static class VoiceCodeconFecha
		{
			// Token: 0x06000102 RID: 258 RVA: 0x000100F8 File Offset: 0x0000E2F8
			public static string Compute(string GTIN, string lot, DateTime? packDate)
			{
				ushort num = frm_generadorVentana.Crc16.ComputeChecksum(Encoding.ASCII.GetBytes(string.Format("{0}{1}{2}", GTIN, lot, (packDate != null) ? packDate.Value.ToString("yyMMdd") : string.Empty)));
				return string.Format("{0:0000}", (int)(num % 10000));
			}
		}

		// Token: 0x02000020 RID: 32
		public static class Crc16
		{
			// Token: 0x06000103 RID: 259 RVA: 0x00010164 File Offset: 0x0000E364
			static Crc16()
			{
				ushort num = 0;
				while ((int)num < frm_generadorVentana.Crc16.table.Length)
				{
					ushort num2 = 0;
					ushort num3 = num;
					for (byte b = 0; b < 8; b += 1)
					{
						if (0 != ((num2 ^ num3) & 1))
						{
							num2 = (ushort)(num2 >> 1 ^ 40961);
						}
						else
						{
							num2 = (ushort)(num2 >> 1);
						}
						num3 = (ushort)(num3 >> 1);
					}
					frm_generadorVentana.Crc16.table[(int)num] = num2;
					num += 1;
				}
			}

			// Token: 0x06000104 RID: 260 RVA: 0x000101E8 File Offset: 0x0000E3E8
			public static ushort ComputeChecksum(byte[] bytes)
			{
				ushort num = 0;
				for (int i = 0; i < bytes.Length; i++)
				{
					byte b = (byte)(num ^ (ushort)bytes[i]);
					num = (ushort)(num >> 8 ^ (int)frm_generadorVentana.Crc16.table[(int)b]);
				}
				return num;
			}

			// Token: 0x040000E0 RID: 224
			private const ushort polynomial = 40961;

			// Token: 0x040000E1 RID: 225
			private static ushort[] table = new ushort[256];
		}

        private void label6_Click(object sender, EventArgs e)
        {

        }

        private void sfd_FileOk(object sender, CancelEventArgs e)
        {

        }

        private void cbx_pallets_SelectedIndexChanged(object sender, EventArgs e)
        {
            this.pb_etiqueta.ImageLocation = null;
            this.pb_etiqueta.Image = null;
        }
    }
}
