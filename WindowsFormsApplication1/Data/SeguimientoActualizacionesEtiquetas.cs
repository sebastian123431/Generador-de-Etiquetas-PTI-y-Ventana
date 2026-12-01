using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;

namespace WindowsFormsApplication1.Data
{
    public class NotificacionEstadoEventArgs : EventArgs
    {
        public int MensajesSinLeer { get; set; }
        public string[] ModulosPendientes { get; set; }
    }

    internal sealed class SeguimientoActualizacionesEtiquetas : IDisposable
    {
        private const string ClaveInstalacion = "pti_instalacion_id";
        private static readonly Dictionary<string, string> Modulos = new Dictionary<string, string>
        {
            ["pti"] = "PTI",
            ["ventana_uva"] = "Ventana Uva",
            ["ventana_citrico"] = "Ventana Cítrico",
        };
        private readonly Guid? _instalacion;
        private readonly DateTime _inicioPrograma = DateTime.UtcNow;
        private readonly RegistroGeneraciones _registro;
        private readonly DateTimeOffset? _mensajesVistosHasta;
        private readonly SemaphoreSlim _consultasBandeja = new SemaphoreSlim(1, 1);
        private readonly CancellationTokenSource _cierre = new CancellationTokenSource();
        private readonly System.Windows.Forms.Timer _temporizador = new System.Windows.Forms.Timer { Interval = 30000 };
        private Dictionary<string, long?> _revisionesAplicadas = new Dictionary<string, long?>();
        private readonly object _controlConsulta = new object();
        private Task _consultaEnCurso = Task.CompletedTask;
        private Func<CancellationToken, Task> _avisarCambio;
        private string _ultimaRevisionAvisada;
        private bool _enUso;
        private int _mensajesSinLeer;
        private string[] _modulosPendientes = Array.Empty<string>();

        public event EventHandler<NotificacionEstadoEventArgs> NotificacionEstadoCambiado;

        public SeguimientoActualizacionesEtiquetas()
        {
            foreach (string modulo in Modulos.Keys)
                _revisionesAplicadas[modulo] = null;

            try
            {
                var db = DatabaseManager.Instance;
                Guid? instalacionPublica = HttpSyncClient.Instance.InstalacionPublica;
                if (instalacionPublica.HasValue)
                {
                    _instalacion = instalacionPublica.Value;
                }
                else
                {
                    if (!Guid.TryParse(db.GetConfigValue(ClaveInstalacion), out Guid instalacion))
                    {
                        instalacion = Guid.NewGuid();
                        db.SetConfigValue(ClaveInstalacion, instalacion.ToString("D"));
                    }
                    _instalacion = instalacion;
                }
                // Importa el último visto de la bandeja anterior como punto de partida.
                if (DateTimeOffset.TryParse(db.GetConfigValue("ultimo_mensaje_catalogo_visto"), out var fechaVistos))
                    _mensajesVistosHasta = fechaVistos;
                try
                {
                    _registro = new RegistroGeneraciones(_instalacion.Value, db.CarpetaDatos);
                }
                catch (Exception ex)
                {
                    Debug.WriteLine($"[Actividad] No se pudo abrir el registro local: {ex.Message}");
                }

                string json = db.GetConfigValue(HttpSyncClient.Instance.ClaveRevisionesAplicadas);
                if (string.IsNullOrWhiteSpace(json)) return;

                var locales = JsonConvert.DeserializeObject<Dictionary<string, long?>>(json);
                foreach (string modulo in Modulos.Keys)
                {
                    if (locales != null && locales.TryGetValue(modulo, out long? revision) && revision > 0)
                        _revisionesAplicadas[modulo] = revision;
                }
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"[Actualizaciones] No se pudo leer la instalación: {ex.Message}");
            }
        }

        public Task<Dictionary<string, long>> ConsultarRevisionesAsync()
        {
            return _instalacion.HasValue && !_cierre.IsCancellationRequested
                ? EnviarReporteAsync(_enUso, _cierre.Token)
                : Task.FromResult<Dictionary<string, long>>(null);
        }

        public void RegistrarGeneracion(string modulo)
        {
            try
            {
                _registro?.Guardar(modulo);
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"[Actividad] No se pudo guardar la generación: {ex.Message}");
            }
        }

        public void VerificarInmediato()
        {
            lock (_controlConsulta)
            {
                if (_enUso && _consultaEnCurso.IsCompleted)
                    _consultaEnCurso = ConsultarYAvisarAsync();
            }
        }

        private async Task ConsultarYAvisarAsync()
        {
            try
            {
                var token = _cierre.Token;
                var revisiones = await ConsultarRevisionesAsync().ConfigureAwait(false);
                if (_avisarCambio == null || revisiones == null || token.IsCancellationRequested)
                    return;
                bool hayCambios = false;
                foreach (var revision in revisiones)
                    hayCambios |= !_revisionesAplicadas.TryGetValue(revision.Key, out long? local) || local != revision.Value;
                if (!hayCambios)
                {
                    _ultimaRevisionAvisada = null;
                    return;
                }
                var versiones = new List<string>();
                foreach (var modulo in Modulos.Keys)
                    if (revisiones.TryGetValue(modulo, out long revision))
                        versiones.Add(modulo + "=" + revision);
                var clave = string.Join("|", versiones);
                if (clave == _ultimaRevisionAvisada) return;
                _ultimaRevisionAvisada = clave;
                await _avisarCambio(token).ConfigureAwait(false);
            }
            catch (OperationCanceledException) { }
            catch (Exception ex) { Debug.WriteLine($"[Actualizaciones] {ex.Message}"); }
        }

        public async Task<PaginaMensajesCatalogo> ConsultarBandejaAsync(int pagina, CancellationToken token)
        {
            await _consultasBandeja.WaitAsync(token).ConfigureAwait(false);
            try
            {
                var resultado = await HttpSyncClient.Instance.ConsultarMensajesCatalogoAsync(pagina, token, _instalacion)
                    .ConfigureAwait(false);
                _mensajesSinLeer = resultado.SinLeer;
                Notificar();
                return resultado;
            }
            finally
            {
                _consultasBandeja.Release();
            }
        }

        public async Task MarcarMensajeLeidoAsync(long id, CancellationToken token)
        {
            if (!_instalacion.HasValue) return;
            await _consultasBandeja.WaitAsync(token).ConfigureAwait(false);
            try
            {
                _mensajesSinLeer = await HttpSyncClient.Instance.MarcarMensajeLeidoAsync(_instalacion.Value, id, token)
                    .ConfigureAwait(false);
                Notificar();
            }
            finally
            {
                _consultasBandeja.Release();
            }
        }

        public async Task MarcarTodosMensajesLeidosAsync(CancellationToken token)
        {
            if (!_instalacion.HasValue) return;
            await _consultasBandeja.WaitAsync(token).ConfigureAwait(false);
            try
            {
                var cliente = HttpSyncClient.Instance;
                var instalacion = _instalacion.Value;
                int? sinLeer = await cliente.MarcarTodosMensajesLeidosAsync(instalacion, token).ConfigureAwait(false);
                if (sinLeer.HasValue)
                {
                    _mensajesSinLeer = sinLeer.Value;
                    return;
                }

                // Los servidores anteriores permiten registrar cada lectura por separado.
                var pendientes = new HashSet<long>();
                for (int pagina = 1; ; pagina++)
                {
                    var resultado = await cliente.ConsultarMensajesCatalogoAsync(pagina, token, instalacion)
                        .ConfigureAwait(false);
                    _mensajesSinLeer = resultado.SinLeer;
                    if (_mensajesSinLeer == 0)
                        return;

                    foreach (var mensaje in resultado.Mensajes)
                        if (!mensaje.Leido)
                            pendientes.Add(mensaje.Id);
                    if (!resultado.Siguiente)
                        break;
                }

                foreach (long id in pendientes)
                {
                    _mensajesSinLeer = await cliente.MarcarMensajeLeidoAsync(instalacion, id, token)
                        .ConfigureAwait(false);
                    if (_mensajesSinLeer == 0)
                        break;
                }
            }
            finally
            {
                _consultasBandeja.Release();
                Notificar();
            }
        }

        private void Notificar()
        {
            NotificacionEstadoCambiado?.Invoke(this, new NotificacionEstadoEventArgs
            {
                MensajesSinLeer = _mensajesSinLeer,
                ModulosPendientes = _modulosPendientes,
            });
        }

        private async Task<Dictionary<string, long>> EnviarReporteAsync(bool enUso, CancellationToken token)
        {
            List<GeneracionPendiente> pendientes = null;
            try
            {
                pendientes = _registro?.LeerPendientes();
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"[Actividad] No se pudieron leer las etiquetas pendientes: {ex.Message}");
            }

            var respuesta = await HttpSyncClient.Instance.ReportarInstalacionAsync(
                _instalacion.Value, _revisionesAplicadas, enUso, _inicioPrograma, pendientes, token, _mensajesVistosHasta)
                .ConfigureAwait(false);
            if (respuesta?.GeneracionesRecibidas?.Length > 0)
            {
                try
                {
                    _registro?.Confirmar(respuesta.GeneracionesRecibidas);
                }
                catch (Exception ex)
                {
                    Debug.WriteLine($"[Actividad] No se pudo confirmar el envío local: {ex.Message}");
                }
            }

            if (enUso && respuesta?.Revisiones != null && !token.IsCancellationRequested)
                await RevisarNotificacionesAsync(respuesta.Revisiones, token).ConfigureAwait(false);

            return respuesta?.Revisiones;
        }

        private async Task RevisarNotificacionesAsync(Dictionary<string, long> revisiones, CancellationToken token)
        {
            var pendientes = new List<string>();
            foreach (var modulo in Modulos)
            {
                _revisionesAplicadas.TryGetValue(modulo.Key, out long? local);
                if (revisiones.TryGetValue(modulo.Key, out long servidor) && (!local.HasValue || servidor > local.Value))
                    pendientes.Add(modulo.Value);
            }
            _modulosPendientes = pendientes.ToArray();
            try
            {
                await ConsultarBandejaAsync(1, token).ConfigureAwait(false);
            }
            catch (Exception ex)
            {
                if (token.IsCancellationRequested) return;
                Debug.WriteLine($"[Actualizaciones] Error al consultar la bandeja: {ex.Message}");
                Notificar();
            }
        }

        public async Task ConfirmarSincronizacionAsync(Dictionary<string, long> revisionesIniciales)
        {
            if (revisionesIniciales == null) return;
            var actuales = await ConsultarRevisionesAsync();
            if (actuales == null) return;

            // Cada módulo se confirma solo si su revisión se mantuvo durante la descarga.
            var aplicadas = new Dictionary<string, long?>(_revisionesAplicadas);
            foreach (string modulo in Modulos.Keys)
            {
                if (revisionesIniciales.TryGetValue(modulo, out long inicial) && inicial > 0
                    && actuales.TryGetValue(modulo, out long actual) && inicial == actual)
                    aplicadas[modulo] = actual;
            }

            try
            {
                DatabaseManager.Instance.SetConfigValue(HttpSyncClient.Instance.ClaveRevisionesAplicadas,
                    JsonConvert.SerializeObject(aplicadas));
                _revisionesAplicadas = aplicadas;
                await ConsultarRevisionesAsync();
            }
            catch (Exception ex)
            {
                Debug.WriteLine($"[Actualizaciones] No se pudo guardar la revisión aplicada: {ex.Message}");
            }
        }

        public void Iniciar(Func<CancellationToken, Task> avisarCambio = null)
        {
            if (!_instalacion.HasValue || _enUso) return;

            _avisarCambio = avisarCambio;
            _enUso = true;
            _temporizador.Tick += EnviarPulso;
            _temporizador.Start();
            EnviarPulso(this, EventArgs.Empty);
        }

        private void EnviarPulso(object sender, EventArgs e)
        {
            VerificarInmediato();
        }

        public async Task FinalizarAsync()
        {
            if (!_enUso) return;

            _enUso = false;
            _temporizador.Stop();
            _cierre.Cancel();
            await _consultaEnCurso.ConfigureAwait(false);
            await EnviarReporteAsync(false, CancellationToken.None).ConfigureAwait(false);
        }

        public void Dispose()
        {
            _cierre.Cancel();
            _temporizador.Dispose();
            _cierre.Dispose();
        }
    }
}
