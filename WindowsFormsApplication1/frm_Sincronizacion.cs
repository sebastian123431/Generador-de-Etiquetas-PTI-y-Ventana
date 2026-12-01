using System;
using System.Threading;
using System.Windows.Forms;
using WindowsFormsApplication1.Data;

namespace WindowsFormsApplication1
{
    public partial class frm_Sincronizacion : Form
    {
        private readonly SeguimientoActualizacionesEtiquetas _seguimiento;
        private CancellationTokenSource _cancelacion;
        public string ErrorMessage { get; set; }

        public frm_Sincronizacion() : this(null)
        {
        }

        internal frm_Sincronizacion(SeguimientoActualizacionesEtiquetas seguimiento)
        {
            InitializeComponent();
            this.Icon = MarcaAplicacion.Icono;
            _seguimiento = seguimiento;
        }

        private async void frm_Sincronizacion_Shown(object sender, EventArgs e)
        {
            progressBar.Style = ProgressBarStyle.Continuous;
            lbl_Status.Text = "Consultando el catálogo del portal...";
            var cliente = HttpSyncClient.Instance;
            bool catalogoAnterior = cliente.TieneCatalogoLocal;
            bool aplicado = false;
            using (var cancelacion = new CancellationTokenSource())
            {
                _cancelacion = cancelacion;
                var token = cancelacion.Token;
                var progress = new Progress<(int, string)>(avance =>
                {
                    if (IsDisposed || token.IsCancellationRequested) return;
                    progressBar.Value = avance.Item1;
                    lbl_Status.Text = avance.Item2;
                });

                try
                {
                    var revisionesIniciales = _seguimiento != null ? await _seguimiento.ConsultarRevisionesAsync() : null;
                    var resultado = await cliente.SincronizarTodoAsync(progress, token);
                    aplicado = resultado.success;
                    ErrorMessage = aplicado ? null : resultado.message;
                    if (aplicado && _seguimiento != null)
                        await _seguimiento.ConfirmarSincronizacionAsync(revisionesIniciales);
                }
                catch (OperationCanceledException) when (token.IsCancellationRequested) { }
                catch (Exception ex) { ErrorMessage = HttpSyncClient.FormatearError(ex); }
                finally { _cancelacion = null; }

                if (IsDisposed) return;
                if (!aplicado && !token.IsCancellationRequested)
                {
                    System.Diagnostics.Debug.WriteLine(ErrorMessage);
                    string mensaje = catalogoAnterior
                        ? "La actualización se interrumpió. Puedes seguir trabajando con el catálogo anterior."
                        : "No se pudo descargar el catálogo inicial. Comprueba la conexión e inténtalo de nuevo.";
                    if (!string.IsNullOrWhiteSpace(ErrorMessage))
                        mensaje += "\n\nDetalle: " + ErrorMessage;
                    MessageBox.Show(this, mensaje, "Actualización del catálogo", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                }
                DialogResult = aplicado ? DialogResult.OK : DialogResult.Cancel;
                Close();
            }
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (_cancelacion != null && e.CloseReason == CloseReason.UserClosing)
            {
                e.Cancel = true;
                _cancelacion.Cancel();
                lbl_Status.Text = "Cancelando la actualización...";
            }
            base.OnFormClosing(e);
        }
    }
}
