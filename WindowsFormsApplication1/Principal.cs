using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Data;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using WindowsFormsApplication1.Data;

namespace WindowsFormsApplication1
{
    /// <summary>
    /// Formulario principal de la aplicación
    /// Actúa como menú principal para seleccionar el tipo de generador de etiquetas a usar
    /// Incluye indicador de conexión WebSocket en tiempo real, alertas y notificaciones visuales
    /// </summary>
    public partial class Principal : Form
    {
        [StructLayout(LayoutKind.Sequential)]
        private struct FLASHWINFO
        {
            public uint cbSize;
            public IntPtr hwnd;
            public uint dwFlags;
            public uint uCount;
            public uint dwTimeout;
        }

        [DllImport("user32.dll")]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool FlashWindowEx(ref FLASHWINFO pwfi);

        private const uint FLASHW_STOP = 0;
        private const uint FLASHW_CAPTION = 1;
        private const uint FLASHW_TRAY = 2;
        private const uint FLASHW_ALL = 3;
        private const uint FLASHW_TIMER = 4;
        private const uint FLASHW_TIMERNOFG = 12;

        private readonly SeguimientoActualizacionesEtiquetas _seguimiento;
        private Button _botonMensajes;
        private ToolTip _ayudaMensajes;
        private HistorialCatalogo _historial;
        private int _tamanoBotonBase;
        private int _margenHeader;
        private int _alertasActuales;
        private string[] _modulosPendientes = Array.Empty<string>();
        private bool _estaParpadeando;
        private bool _sincronizacionAbierta;

        /// <summary>
        /// Constructor del formulario principal
        /// </summary>
        public Principal() : this(null)
        {
        }

        internal Principal(SeguimientoActualizacionesEtiquetas seguimiento)
        {
            _seguimiento = seguimiento;
            this.InitializeComponent();
            this.Icon = MarcaAplicacion.Icono;

            _margenHeader = this.panelHeader.Height / 6;
            int tamanoLogo = this.panelHeader.Height - 2 * _margenHeader;
            var logo = new PictureBox
            {
                Name = "logoAplicacion",
                Image = MarcaAplicacion.Logo,
                SizeMode = PictureBoxSizeMode.Zoom,
                Location = new Point(_margenHeader, _margenHeader),
                Size = new Size(tamanoLogo, tamanoLogo)
            };
            this.panelHeader.Controls.Add(logo);

            _tamanoBotonBase = this.panelHeader.Height / 2;
            _botonMensajes = new Button
            {
                Name = "botonMensajesCatalogo",
                Text = "",
                AccessibleName = "Mensajes del generador",
                BackColor = Color.FromArgb(15, 78, 130),
                ForeColor = Color.White,
                FlatStyle = FlatStyle.Flat,
                Size = new Size(_tamanoBotonBase, _tamanoBotonBase),
                Location = new Point(this.panelHeader.Width - _margenHeader - _tamanoBotonBase,
                    (this.panelHeader.Height - _tamanoBotonBase) / 2),
                Anchor = AnchorStyles.Top | AnchorStyles.Right,
                Cursor = Cursors.Hand
            };
            _botonMensajes.FlatAppearance.BorderSize = 0;
            _botonMensajes.Paint += BotonMensajes_Paint;
            this.panelHeader.Controls.Add(_botonMensajes);

            if (this.components == null)
                this.components = new Container();
            _historial = new HistorialCatalogo(_seguimiento);
            _historial.ActualizacionSolicitada += (sender, e) => AbrirSincronizacion(this);
            this.components.Add(_historial);
            _ayudaMensajes = new ToolTip(this.components);
            _ayudaMensajes.SetToolTip(_botonMensajes, _botonMensajes.AccessibleName);

            _botonMensajes.MouseEnter += BotonMensajes_MouseEnter;
            _botonMensajes.MouseLeave += BotonMensajes_MouseLeave;

            _botonMensajes.Click += (sender, e) =>
            {
                DetenerParpadeoBarraTareas();
                _historial.Alternar(_botonMensajes);
            };

            this.Activated += (sender, e) => DetenerParpadeoBarraTareas();

            if (_seguimiento != null)
            {
                _seguimiento.NotificacionEstadoCambiado += Seguimiento_NotificacionEstadoCambiado;
            }

            if (WebSocketClient.Instance != null)
            {
                WebSocketClient.Instance.CatalogRefreshed += (sender, modulo) =>
                {
                    _seguimiento?.VerificarInmediato();
                };
                WebSocketClient.Instance.MessageReceived += (sender, msg) =>
                {
                    _seguimiento?.VerificarInmediato();
                };
            }

            AjustarAnchoTitulos();
        }

        internal async Task AvisarCambioCatalogoAsync(CancellationToken token)
        {
            if (IsDisposed || !IsHandleCreated) return;
            var mostrado = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
            using (token.Register(() => mostrado.TrySetResult(false)))
            {
                BeginInvoke(new Action(() =>
                {
                    if (IsDisposed || token.IsCancellationRequested || _sincronizacionAbierta)
                    {
                        mostrado.TrySetResult(false);
                        return;
                    }
                    try
                    {
                        var propietario = Form.ActiveForm ?? this;
                        var decision = MessageBox.Show(propietario,
                            "Hay cambios recientes en la información del portal. ¿Deseas actualizar el catálogo ahora?\n\n" +
                            "Puedes actualizar más tarde desde Mensajes del generador. Si sigue pendiente, se te volverá a preguntar al abrir el programa.",
                            "Actualización del catálogo", MessageBoxButtons.YesNo, MessageBoxIcon.Question,
                            MessageBoxDefaultButton.Button2);
                        if (decision == DialogResult.Yes)
                            AbrirSincronizacion(propietario);
                        mostrado.TrySetResult(true);
                    }
                    catch (Exception ex) { mostrado.TrySetException(ex); }
                }));
                await mostrado.Task.ConfigureAwait(false);
            }
        }

        private void AbrirSincronizacion(IWin32Window propietario)
        {
            if (_sincronizacionAbierta) return;
            _sincronizacionAbierta = true;
            try
            {
                using (var ventana = new frm_Sincronizacion(_seguimiento))
                    ventana.ShowDialog(propietario);
            }
            finally { _sincronizacionAbierta = false; }
        }

        private void AjustarAnchoTitulos()
        {
            if (_botonMensajes == null) return;
            foreach (Label titulo in new[] { this.labelTitle, this.labelSubtitle })
            {
                if (titulo != null && !titulo.IsDisposed)
                {
                    int logoDerecha = _margenHeader + (this.panelHeader.Height - 2 * _margenHeader);
                    titulo.Left = logoDerecha + _margenHeader;
                    titulo.Width = _botonMensajes.Left - titulo.Left - _margenHeader;
                    titulo.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
                }
            }
        }

        private void BotonMensajes_Paint(object sender, PaintEventArgs e)
        {
            var btn = (Button)sender;
            var g = e.Graphics;
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;

            // 1. Dibujar el sobre centrado idéntico siempre
            using (var fontSobre = new Font("Segoe UI Symbol", 18F, FontStyle.Regular))
            using (var brushTexto = new SolidBrush(btn.ForeColor))
            using (var sf = new StringFormat
            {
                Alignment = StringAlignment.Center,
                LineAlignment = StringAlignment.Center
            })
            {
                var rectSobre = new Rectangle(0, 0, btn.Width, btn.Height);
                g.DrawString("\u2709", fontSobre, brushTexto, rectSobre, sf);
            }

            // 2. Mostrar el número exacto de mensajes sin leer en la esquina superior derecha.
            if (_alertasActuales > 0)
            {
                string textoBadge = _alertasActuales.ToString();
                int diametro = Math.Max(20, Math.Min(24, btn.Height / 3 + 4));
                int paddingBadge = 3;
                using (var fontNumero = new Font("Segoe UI", 8.5F, FontStyle.Bold))
                using (var brushBadge = new SolidBrush(Color.White))
                using (var penBorde = new Pen(Color.FromArgb(220, 53, 69), 2f))
                using (var brushNumero = new SolidBrush(Color.FromArgb(220, 53, 69)))
                using (var sfBadge = new StringFormat
                {
                    Alignment = StringAlignment.Center,
                    LineAlignment = StringAlignment.Center
                })
                {
                    int ancho = Math.Max(diametro, TextRenderer.MeasureText(textoBadge, fontNumero).Width + 3);
                    var rectBadge = new Rectangle(btn.Width - ancho - paddingBadge, paddingBadge, ancho, diametro);
                    // Fondo blanco, borde rojo y número centrado.
                    g.FillEllipse(brushBadge, rectBadge);
                    g.DrawEllipse(penBorde, rectBadge);
                    g.DrawString(textoBadge, fontNumero, brushNumero, rectBadge, sfBadge);
                }
            }
        }

        private void BotonMensajes_MouseEnter(object sender, EventArgs e)
        {
            if (_botonMensajes == null) return;
            if (_alertasActuales > 0)
                _botonMensajes.BackColor = Color.FromArgb(235, 70, 85);
            else
                _botonMensajes.BackColor = Color.FromArgb(25, 100, 160);
            _botonMensajes.Invalidate();
        }

        private void BotonMensajes_MouseLeave(object sender, EventArgs e)
        {
            if (_botonMensajes == null) return;
            if (_alertasActuales > 0)
                _botonMensajes.BackColor = Color.FromArgb(220, 53, 69);
            else
                _botonMensajes.BackColor = Color.FromArgb(15, 78, 130);
            _botonMensajes.Invalidate();
        }

        private void Seguimiento_NotificacionEstadoCambiado(object sender, NotificacionEstadoEventArgs e)
        {
            if (this.IsDisposed || !this.IsHandleCreated) return;

            if (this.InvokeRequired)
            {
                try
                {
                    this.BeginInvoke(new Action(() => ActualizarVisualNotificacion(e)));
                }
                catch (ObjectDisposedException) { }
            }
            else
            {
                ActualizarVisualNotificacion(e);
            }
        }

        private void ActualizarVisualNotificacion(NotificacionEstadoEventArgs estado)
        {
            if (_botonMensajes == null || _botonMensajes.IsDisposed) return;

            int cantidad = estado.MensajesSinLeer;
            bool hayNovedad = cantidad > _alertasActuales || estado.ModulosPendientes.Except(_modulosPendientes).Any();
            _alertasActuales = cantidad;
            _modulosPendientes = estado.ModulosPendientes;
            _historial.MostrarEstado(cantidad, _modulosPendientes);

            if (cantidad > 0)
            {
                _botonMensajes.BackColor = Color.FromArgb(220, 53, 69);
                string mensajeAyuda = cantidad == 1 ? "1 mensaje sin leer" : $"{cantidad} mensajes sin leer";
                _ayudaMensajes?.SetToolTip(_botonMensajes, mensajeAyuda);
            }
            else
            {
                _botonMensajes.BackColor = Color.FromArgb(15, 78, 130);
                _ayudaMensajes?.SetToolTip(_botonMensajes, "Mensajes del generador");
            }

            if (hayNovedad && (Form.ActiveForm != this || this.WindowState == FormWindowState.Minimized))
                IniciarParpadeoBarraTareas();
            if (cantidad == 0 && _modulosPendientes.Length == 0)
                DetenerParpadeoBarraTareas();
            _botonMensajes.Invalidate();
        }

        private void IniciarParpadeoBarraTareas()
        {
            if (this.IsDisposed || !this.IsHandleCreated) return;
            try
            {
                _estaParpadeando = true;
                FLASHWINFO fi = new FLASHWINFO();
                fi.cbSize = (uint)Marshal.SizeOf(typeof(FLASHWINFO));
                fi.hwnd = this.Handle;
                fi.dwFlags = FLASHW_ALL | FLASHW_TIMERNOFG;
                fi.uCount = uint.MaxValue;
                fi.dwTimeout = 0;
                FlashWindowEx(ref fi);
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[Notificaciones] Error al activar parpadeo: {ex.Message}");
            }
        }

        private void DetenerParpadeoBarraTareas()
        {
            if (this.IsDisposed || !this.IsHandleCreated || !_estaParpadeando) return;
            try
            {
                _estaParpadeando = false;
                FLASHWINFO fi = new FLASHWINFO();
                fi.cbSize = (uint)Marshal.SizeOf(typeof(FLASHWINFO));
                fi.hwnd = this.Handle;
                fi.dwFlags = FLASHW_STOP;
                fi.uCount = 0;
                fi.dwTimeout = 0;
                FlashWindowEx(ref fi);
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[Notificaciones] Error al detener parpadeo: {ex.Message}");
            }
        }

        /// <summary>
        /// Evento clic del menú PTI
        /// Abre el formulario para generar etiquetas tipo PTI (Producción Tienda Industrial)
        /// </summary>
        private async void pTIToolStripMenuItem_Click(object sender, EventArgs e)
        {
            frm_generador frm_generador = new frm_generador(_seguimiento);
            frm_generador.Show();
        }

        /// <summary>
        /// Evento clic del menú VENTANA
        /// Abre el formulario para generar etiquetas tipo VENTANA (etiquetas de ventana estándar)
        /// </summary>
        private void vENTANAToolStripMenuItem_Click(object sender, EventArgs e)
        {
            frm_generadorVentana frm_generadorVentana = new frm_generadorVentana(_seguimiento);
            frm_generadorVentana.Show();
        }

        /// <summary>
        /// Evento de carga del formulario principal
        /// </summary>
        private async void Principal_Load(object sender, EventArgs e)
        {
        }

        /// <summary>
        /// Evento cuando el mouse entra en el área de un botón
        /// </summary>
        private void Button_MouseEnter(object sender, EventArgs e)
        {
            Button btn = sender as Button;
            if (btn != null)
            {
                btn.BackColor = Color.FromArgb(76, 175, 80);
            }
        }

        /// <summary>
        /// Evento cuando el mouse sale del área de un botón
        /// </summary>
        private void Button_MouseLeave(object sender, EventArgs e)
        {
            Button btn = sender as Button;
            if (btn != null)
            {
                btn.BackColor = Color.FromArgb(0, 51, 102);
            }
        }

        /// <summary>
        /// Evento clic del menú VENTANA CITRICOS
        /// Abre el formulario para generar etiquetas especiales de ventana para productos cítricos
        /// </summary>
        private void vENTANACITRICOSToolStripMenuItem_Click(object sender, EventArgs e)
        {
            frm_generadorVentana_Citricos frm_generadorVentana_Citricos = new frm_generadorVentana_Citricos(_seguimiento);
            frm_generadorVentana_Citricos.Show();
        }

        /// <summary>
        /// Limpia los recursos cuando el formulario se cierra
        /// </summary>
        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            DetenerParpadeoBarraTareas();
            if (_seguimiento != null)
            {
                _seguimiento.NotificacionEstadoCambiado -= Seguimiento_NotificacionEstadoCambiado;
            }
            base.OnFormClosing(e);
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
        }
    }
}
