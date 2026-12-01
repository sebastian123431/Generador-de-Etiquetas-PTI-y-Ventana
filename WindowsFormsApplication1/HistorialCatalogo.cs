using System;
using System.Drawing;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using WindowsFormsApplication1.Data;

namespace WindowsFormsApplication1
{
    internal sealed class HistorialCatalogo : ToolStripDropDown
    {
        private static readonly Color Azul = Color.FromArgb(18, 63, 105);
        private static readonly Color TextoSecundario = Color.FromArgb(82, 100, 119);
        private readonly Font _destacado = new Font(SystemFonts.MessageBoxFont, FontStyle.Bold);
        private readonly Font _titulo = new Font(SystemFonts.MessageBoxFont.FontFamily, 13F, FontStyle.Bold);
        private readonly ListBox _lista = new ListBox
        {
            Name = "listaMensajes",
            AccessibleName = "Lista de mensajes",
            BorderStyle = BorderStyle.None,
            BackColor = Color.FromArgb(243, 247, 250),
            DrawMode = DrawMode.OwnerDrawFixed,
            ItemHeight = 54,
            IntegralHeight = false,
            Dock = DockStyle.Fill
        };
        private readonly Label _asunto = new Label { Dock = DockStyle.Top, Height = 32, AutoEllipsis = true };
        private readonly Label _referencia = new Label { Dock = DockStyle.Top, Height = 24, ForeColor = TextoSecundario };
        private readonly RichTextBox _cuerpo = new RichTextBox
        {
            Name = "textoMensajesCatalogo",
            AccessibleName = "Contenido del mensaje",
            Dock = DockStyle.Fill,
            BorderStyle = BorderStyle.None,
            ReadOnly = true,
            DetectUrls = false,
            BackColor = Color.White
        };
        private readonly Label _sinLeer = new Label
        {
            Dock = DockStyle.Right,
            Width = 128,
            TextAlign = ContentAlignment.MiddleRight,
            ForeColor = Azul
        };
        private readonly Button _marcarTodos = new Button
        {
            Name = "marcarTodosLeidos",
            Text = "Marcar todos como leídos",
            Dock = DockStyle.Right,
            AutoSize = true,
            Enabled = false
        };
        private readonly Label _actualizaciones = new Label
        {
            Dock = DockStyle.Top,
            Height = 48,
            Padding = new Padding(9, 6, 9, 6),
            BackColor = Color.FromArgb(255, 246, 224),
            ForeColor = Color.FromArgb(107, 61, 0),
            Visible = false
        };
        private readonly Label _estado = new Label { Dock = DockStyle.Bottom, Height = 24, ForeColor = Color.DarkRed, Visible = false };
        private readonly Button _anteriores = new Button { Text = "Más antiguos", AutoSize = true, Enabled = false };
        private readonly Button _recientes = new Button { Text = "Más recientes", AutoSize = true, Enabled = false };
        private readonly Button _actualizarCatalogo = new Button { Text = "Actualizar catálogo", AutoSize = true };
        public event EventHandler ActualizacionSolicitada;
        private readonly System.Windows.Forms.Timer _actualizacion = new System.Windows.Forms.Timer { Interval = 10000 };
        private readonly SeguimientoActualizacionesEtiquetas _seguimiento;
        private readonly ToolStripControlHost _contenido;
        private CancellationTokenSource _sesion;
        private CancellationTokenSource _consulta;
        private int _pagina = 1;
        private bool _actualizandoLista;
        private bool _marcandoTodos;
        private int _cantidadSinLeer;

        public HistorialCatalogo(SeguimientoActualizacionesEtiquetas seguimiento)
        {
            _seguimiento = seguimiento;
            var panel = new Panel { BackColor = Color.White, Padding = new Padding(12) };
            var encabezado = new Panel { Dock = DockStyle.Top, Height = 36 };
            encabezado.Controls.Add(new Label
            {
                Text = "Mensajes del generador",
                Dock = DockStyle.Fill,
                Font = _titulo,
                ForeColor = Azul
            });
            encabezado.Controls.Add(_marcarTodos);
            encabezado.Controls.Add(_sinLeer);

            var bandeja = new TableLayoutPanel
            {
                Dock = DockStyle.Fill,
                ColumnCount = 2,
                RowCount = 1,
                GrowStyle = TableLayoutPanelGrowStyle.FixedSize
            };
            bandeja.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 40F));
            bandeja.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 60F));
            bandeja.RowStyles.Add(new RowStyle(SizeType.Percent, 100F));
            bandeja.Controls.Add(_lista, 0, 0);
            var detalle = new Panel { Dock = DockStyle.Fill, Padding = new Padding(12, 8, 5, 8) };
            _asunto.Font = _destacado;
            _asunto.ForeColor = Azul;
            detalle.Controls.Add(_cuerpo);
            detalle.Controls.Add(_referencia);
            detalle.Controls.Add(_asunto);
            bandeja.Controls.Add(detalle, 1, 0);

            var navegacion = new FlowLayoutPanel
            {
                Dock = DockStyle.Bottom,
                FlowDirection = FlowDirection.RightToLeft,
                Height = 35,
                Padding = new Padding(0, 5, 0, 0),
                WrapContents = false
            };
            navegacion.Controls.Add(_anteriores);
            navegacion.Controls.Add(_recientes);
            navegacion.Controls.Add(_actualizarCatalogo);
            panel.Controls.Add(bandeja);
            panel.Controls.Add(navegacion);
            panel.Controls.Add(_estado);
            panel.Controls.Add(_actualizaciones);
            panel.Controls.Add(encabezado);
            _contenido = new ToolStripControlHost(panel)
            {
                AutoSize = false,
                Margin = Padding.Empty,
                Size = new Size(700, 450)
            };
            Padding = new Padding(1);
            Items.Add(_contenido);

            _lista.DrawItem += DibujarMensaje;
            _lista.SelectedIndexChanged += async (sender, e) => await SeleccionarAsync();
            _anteriores.Click += async (sender, e) => await CargarAsync(_pagina + 1);
            _recientes.Click += async (sender, e) => await CargarAsync(_pagina - 1);
            _marcarTodos.Click += async (sender, e) => await MarcarTodosAsync();
            _actualizarCatalogo.Click += (sender, e) =>
            {
                Close();
                ActualizacionSolicitada?.Invoke(this, EventArgs.Empty);
            };
            Opened += async (sender, e) =>
            {
                _sesion = new CancellationTokenSource();
                ActualizarBotonLectura();
                _pagina = 1;
                _anteriores.Enabled = false;
                _recientes.Enabled = false;
                _estado.Hide();
                CambiarLista(Array.Empty<MensajeCatalogo>(), null);
                _cuerpo.Text = "Cargando mensajes…";
                _actualizacion.Start();
                await CargarAsync(1);
            };
            Closed += (sender, e) => DetenerConsultas();
            _actualizacion.Tick += async (sender, e) =>
            {
                if (_consulta == null && !_marcandoTodos)
                    await CargarAsync(_pagina);
            };
        }

        public void MostrarEstado(int sinLeer, string[] modulos)
        {
            MostrarContador(sinLeer);
            _actualizaciones.Visible = modulos.Length > 0;
            _actualizaciones.Text = modulos.Length == 0 ? "" :
                $"Actualizaciones pendientes en {string.Join(", ", modulos)}.{Environment.NewLine}Pulsa Actualizar catálogo para aplicarlas.";
        }

        private void MostrarContador(int sinLeer)
        {
            _cantidadSinLeer = sinLeer;
            _sinLeer.Text = sinLeer == 0 ? "Todos leídos" : $"{sinLeer} sin leer";
            ActualizarBotonLectura();
        }

        private void ActualizarBotonLectura()
        {
            _marcarTodos.Enabled = _sesion != null && _seguimiento != null && _cantidadSinLeer > 0 && !_marcandoTodos;
        }

        public void Alternar(Button boton)
        {
            if (Visible)
            {
                Close();
                return;
            }

            var pantalla = Screen.FromControl(boton).WorkingArea;
            _contenido.Size = new Size(Math.Min(700, pantalla.Width - 24), Math.Min(450, pantalla.Height - 80));
            Show(boton, new Point(boton.Width - _contenido.Width - Padding.Horizontal, boton.Height + 6));
        }

        private void DibujarMensaje(object sender, DrawItemEventArgs e)
        {
            if (e.Index < 0) return;
            var mensaje = (MensajeCatalogo)_lista.Items[e.Index];
            bool seleccionado = (e.State & DrawItemState.Selected) != 0;
            var fondo = seleccionado ? Color.FromArgb(220, 235, 249) : _lista.BackColor;
            using (var pincel = new SolidBrush(fondo)) e.Graphics.FillRectangle(pincel, e.Bounds);
            if (!mensaje.Leido)
            {
                using (var punto = new SolidBrush(Azul))
                    e.Graphics.FillEllipse(punto, e.Bounds.Left + 9, e.Bounds.Top + 12, 7, 7);
            }

            var nombre = new Rectangle(e.Bounds.Left + 22, e.Bounds.Top + 6, Math.Max(1, e.Bounds.Width - 30), 20);
            var origen = new Rectangle(nombre.Left, e.Bounds.Top + 28, nombre.Width, 19);
            const TextFormatFlags formato = TextFormatFlags.SingleLine | TextFormatFlags.EndEllipsis | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix;
            TextRenderer.DrawText(e.Graphics, mensaje.Titulo, mensaje.Leido ? _lista.Font : _destacado, nombre, Azul, formato);
            TextRenderer.DrawText(e.Graphics, mensaje.Referencia, _lista.Font, origen, TextoSecundario, formato);
            e.DrawFocusRectangle();
        }

        private async Task CargarAsync(int pagina)
        {
            if (_sesion == null) return;
            _consulta?.Cancel();
            var consulta = CancellationTokenSource.CreateLinkedTokenSource(_sesion.Token);
            _consulta = consulta;
            try
            {
                var resultado = _seguimiento != null
                    ? await _seguimiento.ConsultarBandejaAsync(pagina, consulta.Token)
                    : await HttpSyncClient.Instance.ConsultarMensajesCatalogoAsync(pagina, consulta.Token);
                if (consulta.IsCancellationRequested || !Visible) return;

                var elegido = _lista.SelectedItem as MensajeCatalogo;
                CambiarLista(resultado.Mensajes, _pagina == resultado.Pagina ? elegido?.Id : null);
                _pagina = resultado.Pagina;
                _anteriores.Enabled = resultado.Siguiente;
                _recientes.Enabled = resultado.Anterior;
                MostrarContador(resultado.SinLeer);
                _estado.Hide();
            }
            catch (Exception ex)
            {
                if (!consulta.IsCancellationRequested && Visible)
                {
                    System.Diagnostics.Debug.WriteLine($"[Bandeja] {ex.Message}");
                    MostrarError("No se pudieron cargar los mensajes.");
                }
            }
            finally
            {
                if (_consulta == consulta) _consulta = null;
                consulta.Dispose();
            }
        }

        private void CambiarLista(MensajeCatalogo[] mensajes, long? conservar)
        {
            _actualizandoLista = true;
            int primeraFila = conservar.HasValue ? _lista.TopIndex : 0;
            _lista.BeginUpdate();
            try
            {
                _lista.Items.Clear();
                _lista.Items.AddRange(mensajes);
                _lista.SelectedIndex = conservar.HasValue ? Array.FindIndex(mensajes, m => m.Id == conservar.Value) : -1;
                if (mensajes.Length > 0) _lista.TopIndex = Math.Min(primeraFila, mensajes.Length - 1);
            }
            finally
            {
                _lista.EndUpdate();
                _actualizandoLista = false;
            }
            MostrarMensaje(_lista.SelectedItem as MensajeCatalogo);
        }

        private void MostrarMensaje(MensajeCatalogo mensaje)
        {
            _asunto.Text = mensaje?.Titulo ?? "";
            _referencia.Text = mensaje?.Referencia ?? "";
            string texto = mensaje?.Texto ?? (_lista.Items.Count == 0
                ? "Todavía no hay mensajes."
                : "Selecciona un mensaje para leerlo.");
            if (_cuerpo.Text != texto) _cuerpo.Text = texto;
        }

        private async Task SeleccionarAsync()
        {
            if (_actualizandoLista || _sesion == null) return;
            var mensaje = _lista.SelectedItem as MensajeCatalogo;
            MostrarMensaje(mensaje);
            if (mensaje == null || mensaje.Leido || _seguimiento == null || _marcandoTodos) return;

            var token = _sesion.Token;
            try
            {
                await _seguimiento.MarcarMensajeLeidoAsync(mensaje.Id, token);
                if (token.IsCancellationRequested || !Visible) return;
                foreach (MensajeCatalogo fila in _lista.Items)
                    if (fila.Id == mensaje.Id) fila.Leido = true;
                _lista.Invalidate();
                _estado.Hide();
            }
            catch (Exception ex)
            {
                if (!token.IsCancellationRequested && Visible)
                {
                    System.Diagnostics.Debug.WriteLine($"[Bandeja] {ex.Message}");
                    MostrarError("No se pudo registrar la lectura. Vuelve a seleccionar el mensaje.");
                }
            }
        }

        private async Task MarcarTodosAsync()
        {
            if (_sesion == null || _seguimiento == null || _marcandoTodos || _cantidadSinLeer == 0) return;

            var token = _sesion.Token;
            _marcandoTodos = true;
            _marcarTodos.Text = "Marcando…";
            ActualizarBotonLectura();
            _estado.Hide();
            _consulta?.Cancel();
            try
            {
                await _seguimiento.MarcarTodosMensajesLeidosAsync(token);
                if (!token.IsCancellationRequested && Visible && (_consulta == null || _consulta.IsCancellationRequested))
                    await CargarAsync(_pagina);
            }
            catch (Exception ex)
            {
                if (!token.IsCancellationRequested && Visible)
                {
                    System.Diagnostics.Debug.WriteLine($"[Bandeja] {ex.Message}");
                    MostrarError("No se pudieron marcar todos los mensajes. Vuelve a intentarlo.");
                }
            }
            finally
            {
                _marcandoTodos = false;
                if (!_marcarTodos.IsDisposed)
                {
                    _marcarTodos.Text = "Marcar todos como leídos";
                    ActualizarBotonLectura();
                }
            }
        }

        private void MostrarError(string texto)
        {
            _estado.Text = texto;
            _estado.Show();
        }

        private void DetenerConsultas()
        {
            _actualizacion.Stop();
            _consulta?.Cancel();
            _sesion?.Cancel();
            _sesion?.Dispose();
            _sesion = null;
            ActualizarBotonLectura();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                DetenerConsultas();
                _actualizacion.Dispose();
                _destacado.Dispose();
                _titulo.Dispose();
            }
            base.Dispose(disposing);
        }
    }
}
