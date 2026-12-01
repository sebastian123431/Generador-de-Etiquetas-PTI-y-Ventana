using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Printing;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Windows.Forms;
using System.Threading.Tasks;
using WindowsFormsApplication1.Data; // Asegurar que el tipo Item esté disponible

namespace WindowsFormsApplication1
{
	/// <summary>
	/// Formulario generador de etiquetas tipo VENTANA para productos CÍTRICOS
	/// Genera etiquetas especializadas para productos cítricos con información específica del sector
	/// Utiliza formato 8045 para códigos de barras
	/// </summary>
	public partial class frm_generadorVentana_Citricos : Form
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

				// Si ya hay data de cítricos cacheada, no sincronizamos de nuevo al abrir la vista
				if (db.GetVariedadesCitricoItems().Count > 0 && db.GetTiposEmbalajeCitricoItems().Count > 0)
				{
					_syncTried = true;
					return;
				}

				var http = HttpSyncClient.Instance;

				// URL solo para diagnóstico
				string testUrl = $"{HttpSyncClient.EsquemaDjango}://{HttpSyncClient.ServidorDjango}:{HttpSyncClient.PuertoDjango}/api/variedad-citrico/";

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
					System.Diagnostics.Debug.WriteLine($"[SYNC][Cítricos] {p.Item1}% - {p.Item2}");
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
		/// Constructor del formulario generador de etiquetas de ventana para cítricos
		/// Inicializa todos los componentes visuales del formulario
		/// </summary>
		public frm_generadorVentana_Citricos() : this(null)
		{
		}

		internal frm_generadorVentana_Citricos(SeguimientoActualizacionesEtiquetas seguimiento)
		{
		    _seguimiento = seguimiento;
			this.InitializeComponent();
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
            RecargarTodosLosCombos();
    }));
}

private void RecargarTodosLosCombos()
{
    _recargandoCatalogos = true;
    try
    {
            SeleccionCatalogo.Recargar(true, cmb_variedad, LlenaVariedad);
            SeleccionCatalogo.Recargar(true, cmb_packing, LlenaPacking);
            SeleccionCatalogo.Recargar(true, cmb_tipo_embalaje, LlenaEmbalaje);
            SeleccionCatalogo.Recargar(true, cmb_calibre, LlenaCalibres);
            SeleccionCatalogo.Recargar(true, cmb_Recibidor, LlenaRecibidor);
            SeleccionCatalogo.Recargar(true, cmb_productor, LlenaProductor);
            SeleccionCatalogo.Recargar(true, cbx_pallets, LlenaCantidadCajas);
            ActualizarNumeroInternoVariedad();
            pb_etiqueta.ImageLocation = null;
            pb_etiqueta.Image = null;
    }
    finally
    {
        _recargandoCatalogos = false;
    }
}


		// Helper para obtener id seleccionado de un ComboBox (compatibilidad con otros formularios)
		private int? TryGetSelectedId(ComboBox cmb)
		{
			try
			{
				if (cmb == null) return null;
				if (cmb.SelectedValue is int id) return id;
				if (cmb.SelectedValue != null && int.TryParse(cmb.SelectedValue.ToString(), out var idParsed)) return idParsed;
				if (cmb.SelectedItem is WindowsFormsApplication1.Data.Item item) return item.Id;
				return null;
			}
			catch
			{
				return null;
			}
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

		/// <summary>
		/// Evento al salir del campo de fecha
		/// Valida que la fecha ingresada esté en formato correcto dd-MM-yyyy
		/// Si el formato es incorrecto, muestra un mensaje y devuelve el foco al campo
		/// </summary>
		/// <param name="sender">Control que disparó el evento</param>
		/// <param name="e">Argumentos del evento</param>
		private void txt_date_Leave(object sender, EventArgs e)
		{
			if (this.txt_date.Text.Trim() != "")
			{
				try
				{
					// Intenta parsear la fecha en formato dd-MM-yyyy
					DateTime dateTime = DateTime.ParseExact(this.txt_date.Text.Trim(), "dd-MM-yyyy", null);
				}
				catch
				{
					MessageBox.Show("Formato de Fecha Incorrecto.");
					this.txt_date.Focus();
				}
			}
		}

		/// <summary>
		/// Evento de carga del formulario de cítricos
		/// Inicializa los datos cargando variedades, tipos de embalaje y estableciendo valores predeterminados
		/// </summary>
		/// <param name="sender">Objeto que disparó el evento</param>
		/// <param name="e">Argumentos del evento</param>
		private async void Form1_Load(object sender, EventArgs e)
		{

			// Si la BD local está vacía, sincronizamos desde la API antes de cargar combos.
			await EnsureCatalogosAsync();

         // Llena los combos desde BD (tablas específicas para cítricos)
			this.LlenaVariedad();
			this.LlenaPacking();
			this.LlenaEmbalaje();
			this.LlenaCalibres();
			this.LlenaRecibidor();
			this.LlenaProductor();
			this.LlenaCantidadCajas();
			// Limpia la imagen de vista previa
			this.pb_etiqueta.Image = null;
			// Establece valores predeterminados en los combos
         if (this.cmb_titulo2.Items.Count > 0) this.cmb_titulo2.SelectedIndex = 0;
			if (this.cmb_Recibidor.Items.Count > 0) this.cmb_Recibidor.SelectedIndex = 0;
			if (this.cmb_packing.Items.Count > 0) this.cmb_packing.SelectedIndex = 0;
			if (this.cmb_calibre.Items.Count > 0) this.cmb_calibre.SelectedIndex = 0;
			if (this.cmb_cat1.Items.Count > 0) this.cmb_cat1.SelectedIndex = 0;
			if (this.cmb_productor.Items.Count > 0) this.cmb_productor.SelectedIndex = 0;
            if (this.cbx_pallets.Items.Count > 0)
                this.cbx_pallets.SelectedIndex = 0;
            // si no hay items no hacemos nada
			_catalogosCargados = true;
        }

        /// <summary>
        /// Evento clic del botón Copiar
        /// Copia la imagen de la etiqueta al portapapeles rotándola 90 grados para orientación correcta
        /// Después de copiar, restaura la rotación original de la imagen
        /// </summary>
        /// <param name="sender">Botón que disparó el evento</param>
        /// <param name="e">Argumentos del evento</param>
        private void btn_copiar_Click(object sender, EventArgs e)
		{
			try
			{
				if (this.pb_etiqueta.Image == null)
				{
					MessageBox.Show("No hay una imagen generada para copiar.", "Advertencia", MessageBoxButtons.OK, MessageBoxIcon.Warning);
					return;
				}

				// Rota la imagen 90 grados para orientación de impresión
				this.pb_etiqueta.Image.RotateFlip(RotateFlipType.Rotate90FlipNone);
				// Copia al portapapeles
				Clipboard.SetDataObject(this.pb_etiqueta.Image, true);
				// Restaura la rotación original (270 grados = -90 grados)
				this.pb_etiqueta.Image.RotateFlip(RotateFlipType.Rotate270FlipNone);
			}
			catch (Exception ex)
			{
				MessageBox.Show("Ocurrió un error al intentar copiar la imagen: " + ex.Message, "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
			}
		}

		/// <summary>
		/// Evento clic del botón Imprimir
		/// Envía la etiqueta generada a una impresora Zebra específica
		/// Configura el tamaño de papel personalizado (315x168 puntos) y sin márgenes
		/// </summary>
		/// <param name="sender">Botón que disparó el evento</param>
		/// <param name="e">Argumentos del evento</param>
		private void btn_imprimir_Click(object sender, EventArgs e)
		{
			try
			{
				// Crea el documento de impresión
				PrintDocument printDocument = new PrintDocument();
				// Asigna el manejador del evento de impresión
				printDocument.PrintPage += this.documentoAimprimir;
				// Especifica la impresora Zebra
				printDocument.PrinterSettings.PrinterName = "ZDesigner S4M-203dpi ZPL";
				// Configura márgenes en cero
				PageSettings pageSettings = new PageSettings();
				pageSettings.Margins = new Margins(0, 0, 0, 0);
				printDocument.DefaultPageSettings.Margins = pageSettings.Margins;
				// Define tamaño de papel personalizado (315x168 puntos)
				PaperSize paperSize = new PaperSize("Custom", 315, 168);
				printDocument.DefaultPageSettings.PaperSize = paperSize;
				// Ejecuta la impresión
				printDocument.Print();
			}
			catch (Exception ex)
			{
				MessageBox.Show("Impresion: " + ex.Message);
			}
		}

		/// <summary>
		/// Manejador del evento PrintPage - Renderiza la etiqueta en la página de impresión
		/// Dibuja la imagen de la etiqueta en las coordenadas (0,0) del área de impresión
		/// </summary>
		/// <param name="sender">Objeto PrintDocument que disparó el evento</param>
		/// <param name="e">Argumentos con el contexto gráfico de impresión</param>
		private void documentoAimprimir(object sender, PrintPageEventArgs e)
		{
			try
			{
				// Usa el contexto gráfico de la impresora
				using (Graphics graphics = e.Graphics)
				{
					// Dibuja la imagen de la etiqueta en la esquina superior izquierda
					graphics.DrawImage(this.pb_etiqueta.Image, 0, 0);
				}
			}
			catch (Exception ex)
			{
				MessageBox.Show("Impresion:" + ex.Message);
			}
		}

		/// <summary>
		/// Evento clic del botón Guardar
		/// Abre un diálogo para guardar la imagen de la etiqueta generada como archivo JPEG
		/// </summary>
		/// <param name="sender">Botón que disparó el evento</param>
		/// <param name="e">Argumentos del evento</param>
		private void btn_guardar_Click(object sender, EventArgs e)
		{
			try
			{
				// Muestra el diálogo de guardar archivo
				if (this.sfd.ShowDialog(this) == DialogResult.OK)
				{
					ImageFormat jpeg = ImageFormat.Jpeg;
					try
					{
						// Guarda la imagen en formato JPEG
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

		/// <summary>
		/// Llena el combo box de variedades de cítricos
		/// Incluye variedades: ORONULE, OROGRANDE, CLEMENULE, TANGO
		/// Cada variedad tiene un código numérico asociado
		/// </summary>
		private void LlenaVariedad()
		{
             try
			{
              var db = DatabaseManager.Instance;
             var items = db.GetVariedadesCitricoItems();
				this.cmb_variedad.DisplayMember = "Name";
				this.cmb_variedad.ValueMember = "Value";
				this.cmb_variedad.DataSource = items;
				ActualizarNumeroInternoVariedad();
			}
			catch
			{
				// Fallback: dejar vacío el combo
				this.cmb_variedad.DataSource = new List<WindowsFormsApplication1.Data.Item>();
			}
		}

		// Al cambiar la selección de variedad, además de limpiar la vista, cargamos y mostramos el numero_interno
		private void cmb_variedad_SelectionChangeCommitted(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
			ActualizarNumeroInternoVariedad();
		}

		private void ActualizarNumeroInternoVariedad()
		{
			try
			{
				// Intentamos obtener el id seleccionado (Item)
				int? id = TryGetSelectedId(this.cmb_variedad);
				string numero = string.Empty;
				if (id.HasValue && id.Value > 0)
				{
					numero = WindowsFormsApplication1.Data.DatabaseManager.Instance.GetNumeroInternoVariedadCitricoById(id.Value);
				}
				else
				{
					// fallback por nombre
					numero = WindowsFormsApplication1.Data.DatabaseManager.Instance.GetNumeroInternoVariedadCitricoByDato(this.cmb_variedad?.Text ?? string.Empty);
				}
          // Guardamos solo los dígitos del valor (evita letras como 'n') en la propiedad temporal
			string sanitized = string.Empty;
			if (!string.IsNullOrWhiteSpace(numero))
			{
				sanitized = new string(numero.Where(char.IsDigit).ToArray());
			}
			this._variedadNumeroInterno = string.IsNullOrWhiteSpace(sanitized) ? string.Empty : sanitized;
			}
			catch { this._variedadNumeroInterno = string.Empty; }
		}

		// Campo privado para almacenar el numero_interno de la variedad seleccionada
		private string _variedadNumeroInterno = string.Empty;

		/// <summary>
		/// Llena el combo box de tipos de embalaje para cítricos
		/// Incluye diferentes formatos CG (Citrus Grower) con variantes A, S y PM
		/// CG145A/CG150A/CG163A = Cajas estándar de diferentes tamaños
		/// Sufijo A = Abierto, S = Sellado, APM/SPM = variantes especiales
		/// Nota: Actualmente el checkbox peso fijo no cambia los tipos disponibles
		/// </summary>
		private void LlenaEmbalaje()
		{
            try
			{
              var db = DatabaseManager.Instance;
				var items = db.GetTiposEmbalajeCitricoItems();
				this.cmb_tipo_embalaje.DisplayMember = "Name";
				this.cmb_tipo_embalaje.ValueMember = "Value";
				this.cmb_tipo_embalaje.DataSource = items;
				if (items.Count > 0) this.cmb_tipo_embalaje.SelectedIndex = 0;
			}
			catch
			{
				this.cmb_tipo_embalaje.DataSource = new List<WindowsFormsApplication1.Data.Item>();
			}
		}

		/// <summary>
		/// Evento de cambio de selección en el combo de título 1
		/// Limpia la vista previa de la etiqueta al cambiar la selección
		/// </summary>
		private void cmb_titulo1_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de cambio de selección en el combo de GTIN
		/// Limpia la vista previa de la etiqueta al cambiar la selección
		/// </summary>
		private void cmb_gtin_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de cambio de selección en el combo de variedad
		/// Recarga los calibres disponibles para la variedad seleccionada
		/// y limpia la vista previa de la etiqueta
		/// </summary>
		private void cmb_variedad_SelectedIndexChanged(object sender, EventArgs e)
		{
			if (_recargandoCatalogos) return;
           this.LlenaCalibres();
			this.pb_etiqueta.Image = null;
			// Actualizar numero_interno de la variedad seleccionada para usar en el dibujo
			try
			{
				int? id = TryGetSelectedId(this.cmb_variedad);
				string numero = string.Empty;
				if (id.HasValue && id.Value > 0)
				{
					numero = WindowsFormsApplication1.Data.DatabaseManager.Instance.GetNumeroInternoVariedadCitricoById(id.Value);
				}
				else
				{
					numero = WindowsFormsApplication1.Data.DatabaseManager.Instance.GetNumeroInternoVariedadCitricoByDato(this.cmb_variedad?.Text ?? string.Empty);
				}
            // Keep only digits to avoid unexpected letters showing in the label
			string sanitized = string.Empty;
			if (!string.IsNullOrWhiteSpace(numero))
			{
				sanitized = new string(numero.Where(char.IsDigit).ToArray());
			}
			this._variedadNumeroInterno = string.IsNullOrWhiteSpace(sanitized) ? string.Empty : sanitized;
			}
			catch { this._variedadNumeroInterno = string.Empty; }
		}

		/// <summary>
		/// Llena el combo box de calibres disponibles para cítricos
		/// Los calibres representan el tamaño/clasificación de los cítricos
		/// Incluye: 1, 2, 3, 4, 5, 5A, 1XX, 1X (ordenados por valor numérico asociado)
		/// </summary>
		private void LlenaCalibres()
		{
         try
			{
              var db = DatabaseManager.Instance;
				var items = db.GetCalibresCitricoItems();
				this.cmb_calibre.DisplayMember = "Dato";
				this.cmb_calibre.ValueMember = "Id";
				this.cmb_calibre.DataSource = items;
			}
			catch
			{
				this.cmb_calibre.DataSource = new List<WindowsFormsApplication1.Data.Item>();
			}
		}

		/// <summary>
		/// Evento de cambio de texto en el campo productor
		/// Limpia la vista previa de la etiqueta al modificar el productor
		/// </summary>
		private void txt_productor_TextChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de cambio de texto en el campo lote
		/// Limpia la vista previa de la etiqueta al modificar el lote
		/// </summary>
		private void txt_lote_TextChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de cambio de selección en el combo de título 2
		/// Limpia la vista previa de la etiqueta al cambiar la selección
		/// </summary>
		private void cmb_titulo2_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de cambio de selección en el combo de fecha
		/// Limpia la vista previa de la etiqueta al cambiar la selección
		/// </summary>
		private void cmb_fecha_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de validación de tecla presionada en el campo productor
		/// Solo permite la entrada de dígitos, teclas de control y separadores
		/// </summary>
		/// <param name="sender">Control que disparó el evento</param>
		/// <param name="e">Argumentos con la tecla presionada</param>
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

		/// <summary>
		/// Evento de cambio de texto en el campo fecha agrícola
		/// Limpia la vista previa de la etiqueta al modificar la fecha
		/// </summary>
		private void txt_fecha_agricola_TextChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de cambio de texto en el campo línea
		/// Limpia la vista previa de la etiqueta al modificar la línea de producción
		/// </summary>
		private void txt_linea_TextChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de cambio de selección en el combo de tipo de embalaje
		/// Limpia la vista previa de la etiqueta al cambiar el tipo de embalaje
		/// </summary>
		private void cmb_tipo_embalaje_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de cambio de selección en el combo de packing
		/// Limpia la vista previa de la etiqueta al cambiar la planta empacadora
		/// </summary>
		private void cmb_packing_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		private void LlenaPacking()
		{
			try
			{
				var db = DatabaseManager.Instance;
				var items = db.GetPackingsCitricoItems();
				this.cmb_packing.DisplayMember = "Name";
				this.cmb_packing.ValueMember = "Value";
				this.cmb_packing.DataSource = items;
			}
			catch
			{
				this.cmb_packing.DataSource = new List<WindowsFormsApplication1.Data.Item>();
			}
		}

		private void LlenaRecibidor()
		{
			try
			{
				var db = DatabaseManager.Instance;
				var items = db.GetRecibidoresCitricoItems();
				items.Insert(0, new WindowsFormsApplication1.Data.Item(string.Empty, 0));
				this.cmb_Recibidor.DisplayMember = "Name";
				this.cmb_Recibidor.ValueMember = "Value";
				this.cmb_Recibidor.DataSource = items;
			}
			catch
			{
				this.cmb_Recibidor.DataSource = new List<WindowsFormsApplication1.Data.Item>();
			}
		}

		private void LlenaProductor()
		{
			try
			{
				var db = DatabaseManager.Instance;
				var items = db.GetProductoresCitricoItems();
				this.cmb_productor.DisplayMember = "Name";
				this.cmb_productor.ValueMember = "Value";
				this.cmb_productor.DataSource = items;
			}
			catch
			{
				this.cmb_productor.DataSource = new List<WindowsFormsApplication1.Data.Item>();
			}
		}

		private void LlenaCantidadCajas()
		{
			try
			{
				var db = DatabaseManager.Instance;
				var items = db.GetCantidadCajasCitricoItems();
				// Usar el combo de pallets (cbx_pallets) en el diseñador para cantidad de cajas
				this.cbx_pallets.DisplayMember = "Dato";
				this.cbx_pallets.ValueMember = "Id";
				this.cbx_pallets.DataSource = items;
			}
			catch
			{
               this.cbx_pallets.DataSource = new List<WindowsFormsApplication1.Data.Item>();
			}
		}

		/// <summary>
		/// Evento de cambio de selección en el combo de calibre
		/// Limpia la vista previa de la etiqueta al cambiar el calibre
		/// </summary>
		private void cmb_calibre_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de cambio de selección en el combo de categoría 1
		/// Limpia la vista previa de la etiqueta al cambiar la categoría
		/// </summary>
		private void cmb_cat1_SelectedIndexChanged(object sender, EventArgs e)
		{
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento clic del botón Generar (button5)
		/// Valida todos los campos requeridos y genera la etiqueta completa de cítricos
		/// Realiza múltiples validaciones: formato de fecha, lote, variedad, etc.
		/// Si todas las validaciones pasan, llama a DibujaEtiquetaCOMPLETA() para crear la imagen
		/// </summary>
		/// <param name="sender">Botón que disparó el evento</param>
		/// <param name="e">Argumentos del evento</param>
		private void button5_Click(object sender, EventArgs e)
		{
			try
			{
				string fechaAgricola = this.txt_fecha_agricola.Text.Trim();
				if (!DateTime.TryParseExact(fechaAgricola, "dd-MM-yyyy", CultureInfo.InvariantCulture, DateTimeStyles.None, out _))
				{
					MessageBox.Show(this, "Ingresa una fecha agrícola válida en formato DD-MM-AAAA.", "Fecha inválida", MessageBoxButtons.OK, MessageBoxIcon.Warning);
					this.pb_etiqueta.Image = null;
					this.txt_fecha_agricola.Focus();
					return;
				}
				
				// Validación 2: Verificar que el lote no esté vacío
				if (this.txt_lote.Text.Trim() == "")
				{
					MessageBox.Show("Favor ingresar Lote correcto.");
					this.pb_etiqueta.Image = null;
					this.txt_lote.Focus();
				}
				// Validación 3: Verificar longitud mínima del lote (4 caracteres)
				else if (this.txt_lote.Text.Trim().Length < 4)
				{
					MessageBox.Show("Favor ingresar Lote de 4 o 5 caracteres.");
					this.pb_etiqueta.Image = null;
					this.txt_lote.Focus();
				}
				// Validación 4: Verificar que la variedad esté seleccionada
				else if (this.cmb_variedad.Text.Trim() == "")
				{
					MessageBox.Show("Favor ingresar Variedad correcta.");
					this.pb_etiqueta.Image = null;
					this.cmb_variedad.Focus();
				}
				else
				{
					// Validar CSG y CSP con los IDs del catálogo de cítricos.
					var db = DatabaseManager.Instance;
					int? productorId = TryGetSelectedId(this.cmb_productor);
					string csg = productorId.HasValue ? db.GetCsgByProductorCitricoId(productorId.Value) : string.Empty;
					if (string.IsNullOrWhiteSpace(csg))
					{
						MessageBox.Show("Selecciona un productor de cítricos con CSG registrado.");
						this.pb_etiqueta.Image = null;
						this.cmb_productor.Focus();
						return;
					}

					int? packingId = TryGetSelectedId(this.cmb_packing);
					long? csp = packingId.HasValue ? db.GetCspByPackingCitricoId(packingId.Value) : null;
					if (!csp.HasValue)
					{
						MessageBox.Show("Selecciona un packing de cítricos con CSP registrado.");
						this.pb_etiqueta.Image = null;
						this.cmb_packing.Focus();
						return;
					}

					ActualizarNumeroInternoVariedad();
					this.DibujaEtiquetaCOMPLETA(csg, csp.Value, fechaAgricola);
					_seguimiento?.RegistrarGeneracion("ventana_citrico");
				}
			}
			catch (Exception)
			{
				MessageBox.Show(this, "No se pudo generar la etiqueta de cítricos.", "Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
				this.pb_etiqueta.Image = null;
			}
		}

		/// <summary>
		/// Genera el JPG de 1600 × 800 con la cuadrícula, posiciones y tipografía de Voice Pick Code.
		/// </summary>
		private void DibujaEtiquetaCOMPLETA(string csg, long csp, string fechaAgricola)
		{
			const string ubicacion = "ELQUI, COQUIMBO";
			using (var bitmap = new Bitmap(1600, 800, PixelFormat.Format32bppArgb))
			{
				using (var dibujo = Graphics.FromImage(bitmap))
				using (var centrado = new StringFormat { Alignment = StringAlignment.Center })
				using (var izquierda = new StringFormat { Alignment = StringAlignment.Near })
				{
					dibujo.Clear(Color.White);
					dibujo.FillRectangle(Brushes.Black, 391, 211, 537, 2);
					dibujo.FillRectangle(Brushes.Black, 391, 251, 537, 2);
					dibujo.FillRectangle(Brushes.Black, 391, 301, 537, 2);
					dibujo.FillRectangle(Brushes.Black, 391, 351, 537, 2);
					dibujo.FillRectangle(Brushes.Black, 391, 211, 2, 142);
					dibujo.FillRectangle(Brushes.Black, 736, 211, 2, 142);
					dibujo.FillRectangle(Brushes.Black, 926, 211, 2, 142);
					dibujo.SmoothingMode = SmoothingMode.AntiAlias;

					string calibre = this.cmb_calibre.Text;
					DibujarTextoEtiqueta(dibujo, calibre, 190, 110, calibre.Length > 3 ? 80 : 120, centrado);
					DibujarTextoEtiqueta(dibujo, this.cbx_pallets.Text, 190, 450, 160, centrado, FontStyle.Regular, "Impact");
					DibujarTextoEtiqueta(dibujo, "Province and Township", 570, 215, 22, centrado, FontStyle.Regular);
					DibujarTextoEtiqueta(dibujo, "Code", 830, 215, 22, centrado, FontStyle.Regular);
					DibujarTextoEtiqueta(dibujo, this._variedadNumeroInterno, 1280, 100, 180, centrado);
					DibujarRecibidor(dibujo, this.cmb_Recibidor.Text, centrado);
					DibujarTextoEtiqueta(dibujo, "CSG " + csg, 832, 260, 22, centrado);
					DibujarTextoEtiqueta(dibujo, "CSP " + csp, 832, 310, 22, centrado);
					DibujarTextoEtiqueta(dibujo, ubicacion, 563, 265, 17, centrado);
					DibujarTextoEtiqueta(dibujo, ubicacion, 563, 315, 17, centrado);
					DibujarTextoEtiqueta(dibujo, "INNER PACK: " + this.cmb_tipo_embalaje.Text, 380, 45, 34, izquierda);
					DibujarTextoEtiqueta(dibujo, "DATE: " + fechaAgricola, 380, 95, 34, izquierda);
					DibujarTextoEtiqueta(dibujo, "LOTE: " + this.txt_lote.Text, 380, 145, 34, izquierda);
				}
				bitmap.Save("etiqueta.jpg", ImageFormat.Jpeg);
			}
			this.pb_etiqueta.ImageLocation = "etiqueta.jpg";
		}

		private static void DibujarTextoEtiqueta(Graphics dibujo, string texto, int x, int y, int puntos,
			StringFormat formato, FontStyle estilo = FontStyle.Bold, string familia = "Arial")
		{
			using (var fuente = new Font(familia, puntos, estilo))
				dibujo.DrawString(texto, fuente, Brushes.Black, new Point(x, y), formato);
		}

		private static void DibujarRecibidor(Graphics dibujo, string recibidor, StringFormat centrado)
		{
			string[] lineas = LabelDrawingHelper.SplitIntoLines(recibidor);
			if (lineas.Length == 0)
				return;

			bool variasLineas = lineas.Length > 1;
			int puntos = 24;
			for (int candidato = 68; candidato >= 24; candidato -= 4)
			{
				using (var fuente = new Font("Arial", candidato, FontStyle.Bold))
				{
					if (dibujo.MeasureString(lineas[0], fuente).Width < 400
						&& (!variasLineas || dibujo.MeasureString(lineas[1], fuente).Width < 350))
					{
						// El original usa el paso de tamaño anterior cuando hay varias líneas.
						puntos = variasLineas ? Math.Min(68, candidato + 4) : candidato;
						break;
					}
				}
			}

			int y = variasLineas ? 450 : 550;
			using (var fuente = new Font("Arial", puntos, FontStyle.Bold))
			{
				foreach (string linea in lineas)
				{
					dibujo.DrawString(linea, fuente, Brushes.Black, new Point(670, y), centrado);
					y += 100;
				}
			}
		}

		/// <summary>
		/// Limpia la vista previa cuando cambian el productor, el recibidor o la cantidad de cajas.
		/// </summary>
		private void DatosEtiqueta_SelectedIndexChanged(object sender, EventArgs e)
		{
			if (_recargandoCatalogos) return;
			this.pb_etiqueta.ImageLocation = null;
			this.pb_etiqueta.Image = null;
		}

		/// <summary>
		/// Evento de cambio del checkbox de peso fijo
		/// Recarga los tipos de embalaje disponibles según el modo seleccionado
		/// </summary>
		private void chb_pesofijo_CheckedChanged(object sender, EventArgs e)
		{
			this.LlenaEmbalaje();
		}

		/// <summary>
		/// Clase estática para calcular Voice Pick Codes SIN fecha
		/// Genera un código de 4 dígitos basado en GTIN y lote usando CRC16
		/// </summary>
		public static class VoiceCodesinFecha
		{
			/// <summary>
			/// Calcula el Voice Pick Code basado en GTIN y lote (sin incluir fecha)
			/// Usa algoritmo CRC16 para generar un código único de 4 dígitos
			/// </summary>
			/// <param name="GTIN">Código GTIN del producto</param>
			/// <param name="lot">Número de lote</param>
			/// <param name="packDate">Fecha de empaque (no se usa en este método)</param>
			/// <returns>Código de 4 dígitos (0000-9999)</returns>
			public static string Compute(string GTIN, string lot, DateTime? packDate)
			{
				// Calcula CRC16 de la concatenación GTIN + lote
				ushort num = frm_generadorVentana_Citricos.Crc16.ComputeChecksum(Encoding.ASCII.GetBytes(string.Format("{0}{1}{2}", GTIN, lot, string.Empty)));
				// Retorna los últimos 4 dígitos del CRC16 (módulo 10000)
				return string.Format("{0:0000}", (int)(num % 10000));
			}
		}

		/// <summary>
		/// Clase estática para calcular Voice Pick Codes CON fecha
		/// Genera un código de 4 dígitos basado en GTIN, lote y fecha usando CRC16
		/// </summary>
		public static class VoiceCodeconFecha
		{
			/// <summary>
			/// Calcula el Voice Pick Code basado en GTIN, lote y fecha de empaque
			/// Usa algoritmo CRC16 para generar un código único de 4 dígitos
			/// </summary>
			/// <param name="GTIN">Código GTIN del producto</param>
			/// <param name="lot">Número de lote</param>
			/// <param name="packDate">Fecha de empaque en formato yyMMdd</param>
			/// <returns>Código de 4 dígitos (0000-9999)</returns>
			public static string Compute(string GTIN, string lot, DateTime? packDate)
			{
				// Calcula CRC16 de la concatenación GTIN + lote + fecha (yyMMdd)
				ushort num = frm_generadorVentana_Citricos.Crc16.ComputeChecksum(Encoding.ASCII.GetBytes(string.Format("{0}{1}{2}", GTIN, lot, (packDate != null) ? packDate.Value.ToString("yyMMdd") : string.Empty)));
				// Retorna los últimos 4 dígitos del CRC16 (módulo 10000)
				return string.Format("{0:0000}", (int)(num % 10000));
			}
		}

		/// <summary>
		/// Clase estática para cálculo de CRC16 (Cyclic Redundancy Check de 16 bits)
		/// Implementa el algoritmo CRC16 con polinomio 0xA001 (40961 decimal)
		/// Usado para generar checksums únicos para Voice Pick Codes
		/// </summary>
		public static class Crc16
		{
			/// <summary>
			/// Constructor estático - Inicializa la tabla de lookup para CRC16
			/// La tabla precalcula valores para acelerar el cálculo del checksum
			/// Se ejecuta una sola vez cuando se carga la clase
			/// </summary>
			static Crc16()
			{
				// Genera tabla de 256 entradas para CRC16
				ushort num = 0;
				while ((int)num < frm_generadorVentana_Citricos.Crc16.table.Length)
				{
					ushort num2 = 0;
					ushort num3 = num;
					// Procesa cada bit (8 bits por entrada)
					for (byte b = 0; b < 8; b += 1)
					{
						if (0 != ((num2 ^ num3) & 1))
						{
							// Aplica el polinomio CRC16 (0xA001)
							num2 = (ushort)(num2 >> 1 ^ 40961);
						}
						else
						{
							num2 = (ushort)(num2 >> 1);
						}
						num3 = (ushort)(num3 >> 1);
					}
					frm_generadorVentana_Citricos.Crc16.table[(int)num] = num2;
					num += 1;
				}
			}

			/// <summary>
			/// Calcula el checksum CRC16 de un array de bytes
			/// Procesa cada byte usando la tabla de lookup precalculada
			/// </summary>
			/// <param name="bytes">Array de bytes para calcular el checksum</param>
			/// <returns>Valor CRC16 de 16 bits (0-65535)</returns>
			public static ushort ComputeChecksum(byte[] bytes)
			{
				ushort num = 0; // Inicializa el CRC en 0
				// Procesa cada byte del array
				for (int i = 0; i < bytes.Length; i++)
				{
					// XOR del byte actual con los 8 bits inferiores del CRC
					byte b = (byte)(num ^ (ushort)bytes[i]);
					// Actualiza el CRC usando la tabla de lookup
					num = (ushort)(num >> 8 ^ (int)frm_generadorVentana_Citricos.Crc16.table[(int)b]);
				}
				return num;
			}

			// Polinomio CRC16: 0xA001 (40961 en decimal)
			private const ushort polynomial = 40961;

			// Tabla de lookup precalculada para acelerar el cálculo
			private static ushort[] table = new ushort[256];
		}

        // Use WindowsFormsApplication1.Data.Item (shared type) for combo items

		/// <summary>
		/// Evento clic en label16 (sin implementación)
		/// </summary>
        private void label16_Click(object sender, EventArgs e)
        {

        }

		/// <summary>
		/// Evento clic en label2 (sin implementación)
		/// </summary>
        private void label2_Click(object sender, EventArgs e)
        {

        }
    }
}
