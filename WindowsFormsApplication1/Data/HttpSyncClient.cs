using System;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using System.Data.SQLite;
using System.Collections.Generic;

namespace WindowsFormsApplication1.Data
{
    /// <summary>
    /// Cliente HTTP para sincronización con la API REST de Django
    /// </summary>
    public class HttpSyncClient
    {
        public const string EsquemaDjango = "http";
        public const string ServidorDjango = "192.168.3.30";
        public const string PuertoDjango = "8000";
        private const string UrlLan = EsquemaDjango + "://" + ServidorDjango + ":" + PuertoDjango;
        private const string UrlPublicaRespaldo = "http://200.54.219.18:8000";

        private static HttpSyncClient _instance;
        private readonly string _baseUrl;
        private readonly string _fallbackUrl;
        private readonly HttpClient _httpClient;
        private readonly byte[] _cryptoKeyBytes;
        private readonly SemaphoreSlim _routeGate = new SemaphoreSlim(1, 1);
        private string _activeRoute;
        private DateTimeOffset _nextRouteCheck;
        private readonly SemaphoreSlim _syncGate = new SemaphoreSlim(1, 1);
        public event EventHandler CatalogoAplicado;

        private struct RespuestaHttp
        {
            public HttpStatusCode StatusCode;
            public bool IsSuccessStatusCode;
            public string MediaType;
            public string Body;

            public void EnsureSuccessStatusCode()
            {
                if (!IsSuccessStatusCode)
                    throw new HttpRequestException($"Error HTTP {(int)StatusCode} ({StatusCode})");
            }
        }

        static HttpSyncClient()
        {
            try
            {
                ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12 | (SecurityProtocolType)12288;
            }
            catch
            {
                try { ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12; } catch { }
            }
        }

        private HttpSyncClient()
        {
            string urlPublica = Environment.GetEnvironmentVariable("PTI_SYNC_URL")?.Trim();
            string urlRespaldo = Environment.GetEnvironmentVariable("PTI_SYNC_FALLBACK_URL")?.Trim();
            string tokenPublico = Environment.GetEnvironmentVariable("PTI_SYNC_TOKEN")?.Trim();
            string cryptoKeyEnv = Environment.GetEnvironmentVariable("PTI_SYNC_CRYPTO_KEY")?.Trim();
            string fixedKeyEnv = Environment.GetEnvironmentVariable("PTI_SYNC_FIXED_KEY")?.Trim();
            string installEnv = Environment.GetEnvironmentVariable("PTI_SYNC_INSTALL")?.Trim();
            if (string.IsNullOrEmpty(urlPublica) && string.IsNullOrEmpty(urlRespaldo) &&
                string.IsNullOrEmpty(tokenPublico) && string.IsNullOrEmpty(cryptoKeyEnv) &&
                string.IsNullOrEmpty(fixedKeyEnv) && string.IsNullOrEmpty(installEnv))
            {
                (fixedKeyEnv, installEnv) = FixedTransportConfiguration.Load();
            }
            bool usaClaveFija = !string.IsNullOrEmpty(fixedKeyEnv);

            if (usaClaveFija)
            {
                _cryptoKeyBytes = CryptoSyncHelper.ParseHexKey(fixedKeyEnv);
                if (_cryptoKeyBytes == null)
                    throw new InvalidOperationException("PTI_SYNC_FIXED_KEY debe contener 64 caracteres hexadecimales.");
            }
            else if (!string.IsNullOrEmpty(cryptoKeyEnv))
            {
                if (cryptoKeyEnv.Length == 101 && cryptoKeyEnv[36] == '.' &&
                    Guid.TryParseExact(cryptoKeyEnv.Substring(0, 36), "D", out var installFromCrypto))
                {
                    InstalacionPublica = installFromCrypto;
                    _cryptoKeyBytes = CryptoSyncHelper.ParseHexKey(cryptoKeyEnv.Substring(37));
                }
                else
                {
                    _cryptoKeyBytes = CryptoSyncHelper.ParseHexKey(cryptoKeyEnv);
                }
                if (_cryptoKeyBytes == null)
                    throw new InvalidOperationException("PTI_SYNC_CRYPTO_KEY debe contener una llave hexadecimal de 256 bits válida.");
            }

            if (!string.IsNullOrEmpty(urlPublica) || !string.IsNullOrEmpty(tokenPublico) || _cryptoKeyBytes != null ||
                !string.IsNullOrEmpty(urlRespaldo))
            {
                bool permiteHttp = _cryptoKeyBytes != null;
                _baseUrl = NormalizarRuta(permiteHttp && string.IsNullOrEmpty(urlPublica) ? UrlLan : urlPublica,
                    permiteHttp, "PTI_SYNC_URL");

                if (permiteHttp && _baseUrl == UrlLan && string.IsNullOrEmpty(urlRespaldo))
                    urlRespaldo = UrlPublicaRespaldo;
                if (!string.IsNullOrEmpty(urlRespaldo))
                {
                    if (!permiteHttp)
                        throw new InvalidOperationException("PTI_SYNC_FALLBACK_URL requiere una llave HMAC.");
                    var respaldo = NormalizarRuta(urlRespaldo, true, "PTI_SYNC_FALLBACK_URL");
                    if (respaldo != _baseUrl)
                        _fallbackUrl = respaldo;
                }

                if (!string.IsNullOrEmpty(tokenPublico))
                {
                    if (tokenPublico.Length != 101 || tokenPublico[36] != '.' ||
                        !Guid.TryParseExact(tokenPublico.Substring(0, 36), "D", out var instalacionPublica) ||
                        !Regex.IsMatch(tokenPublico.Substring(37), @"\A[0-9a-fA-F]{64}\z"))
                        throw new InvalidOperationException("PTI_SYNC_TOKEN debe contener una credencial de instalación válida.");
                    InstalacionPublica = instalacionPublica;
                    TokenPublico = tokenPublico;
                }
                else if (!InstalacionPublica.HasValue && Guid.TryParseExact(installEnv, "D", out var installParsed))
                {
                    InstalacionPublica = installParsed;
                }

                if (!InstalacionPublica.HasValue)
                    throw new InvalidOperationException("Falta el UUID de instalación (PTI_SYNC_TOKEN o PTI_SYNC_INSTALL).");

                if (usaClaveFija)
                    _cryptoKeyBytes = CryptoSyncHelper.DeriveInstallationKey(_cryptoKeyBytes, InstalacionPublica.Value);

                _httpClient = new HttpClient(new HttpClientHandler { AllowAutoRedirect = false })
                {
                    Timeout = TimeSpan.FromMinutes(2)
                };
                if (!string.IsNullOrEmpty(TokenPublico) && _cryptoKeyBytes == null)
                    _httpClient.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", TokenPublico);
                return;
            }

            _baseUrl = UrlLan;
        }

        private static string NormalizarRuta(string valor, bool permiteHttp, string variable)
        {
            if (!Uri.TryCreate(valor, UriKind.Absolute, out var uri) ||
                (uri.Scheme != Uri.UriSchemeHttps && (!permiteHttp || uri.Scheme != Uri.UriSchemeHttp)) ||
                uri.AbsolutePath != "/" || !string.IsNullOrEmpty(uri.UserInfo) ||
                !string.IsNullOrEmpty(uri.Query) || !string.IsNullOrEmpty(uri.Fragment))
                throw new InvalidOperationException($"{variable} debe ser la dirección HTTPS (o HTTP con llave HMAC) del portal, sin ruta.");
            return uri.GetLeftPart(UriPartial.Authority);
        }

        public static HttpSyncClient Instance
        {
            get
            {
                if (_instance == null)
                {
                    _instance = new HttpSyncClient();
                }
                return _instance;
            }
        }

        internal string ClaveRevisionesAplicadas => "pti_revisiones_aplicadas:" + _baseUrl;
        internal string TokenPublico { get; }
        internal Guid? InstalacionPublica { get; }
        internal bool TransporteConfigurado => _httpClient != null;
        internal bool UsaCifradoHmac => _cryptoKeyBytes != null && InstalacionPublica.HasValue;
        private string ClaveRevisionCatalogo => "revision_catalogo_aplicado:" + _baseUrl;
        internal string RevisionCatalogoAplicada => DatabaseManager.Instance.GetConfigValue(ClaveRevisionCatalogo);
        internal bool TieneCatalogoLocal => !string.IsNullOrEmpty(DatabaseManager.Instance.GetConfigValue(DatabaseManager.ClaveOrdenCatalogos));
        internal string UrlNotificaciones => UrlWebSocket(_baseUrl).AbsoluteUri;

        private static Uri UrlWebSocket(string ruta)
        {
            var uri = new Uri(ruta);
            return new UriBuilder(uri) {
                Scheme = uri.Scheme == Uri.UriSchemeHttps ? "wss" : "ws",
                Port = uri.Port,
                Path = "/ws/catalogo/notificacion/",
            }.Uri;
        }

        internal async Task<Uri> ResolverWebSocketAsync(Uri destino, CancellationToken token)
        {
            if (_fallbackUrl == null || destino.AbsoluteUri != UrlNotificaciones)
                return destino;
            return UrlWebSocket(await ResolverRutaAsync(token).ConfigureAwait(false));
        }

        private async Task<string> ResolverRutaAsync(CancellationToken token)
        {
            if (_fallbackUrl == null)
                return _baseUrl;

            await _routeGate.WaitAsync(token).ConfigureAwait(false);
            try
            {
                var activa = Volatile.Read(ref _activeRoute);
                if (activa != null && DateTimeOffset.UtcNow < _nextRouteCheck)
                    return activa;

                foreach (var ruta in new[] { _baseUrl, _fallbackUrl })
                {
                    try
                    {
                        var limite = TimeSpan.FromSeconds(ruta == _baseUrl ? 5 : 4);
                        var prueba = await EnviarPorRutaAsync(ruta, HttpMethod.Get, "/api/", null, limite, token)
                            .ConfigureAwait(false);
                        prueba.EnsureSuccessStatusCode();
                        Volatile.Write(ref _activeRoute, ruta);
                        _nextRouteCheck = DateTimeOffset.UtcNow.AddSeconds(15);
                        return ruta;
                    }
                    catch (Exception ex) when (!token.IsCancellationRequested && EsFalloDeRuta(ex))
                    {
                        System.Diagnostics.Debug.WriteLine($"[PTI] {ruta}: {ex.Message}");
                    }
                }

                throw new HttpRequestException("No se pudo autenticar la API por LAN ni por la IP pública.");
            }
            finally
            {
                _routeGate.Release();
            }
        }

        private static bool EsFalloDeRuta(Exception error) => error is HttpRequestException ||
            error is OperationCanceledException || error is InvalidOperationException ||
            error is CryptographicException || error is JsonException || error is FormatException;

        private async Task<(string nonce, long timestamp)> ObtenerNonceAsync(string ruta, CancellationToken cancellationToken)
        {
            using (var response = await _httpClient.GetAsync($"{ruta}/api/auth/challenge/", cancellationToken).ConfigureAwait(false))
            {
                response.EnsureSuccessStatusCode();
                var payload = JObject.Parse(await response.Content.ReadAsStringAsync().ConfigureAwait(false));
                string nonce = payload["nonce"]?.Value<string>();
                long ts = payload["server_time_utc"]?.Value<long>() ?? DateTimeOffset.UtcNow.ToUnixTimeSeconds();
                if (string.IsNullOrEmpty(nonce))
                    throw new InvalidOperationException("El servidor no emitió un nonce de desafío válido.");
                return (nonce, ts);
            }
        }

        internal async Task<Dictionary<string, string>> FirmarHandshakeWebSocketAsync(Uri destino, CancellationToken cancellationToken)
        {
            if (!UsaCifradoHmac)
                return null;
            var ruta = new UriBuilder(destino) {
                Scheme = destino.Scheme == "wss" ? Uri.UriSchemeHttps : Uri.UriSchemeHttp,
                Port = destino.Port,
            }.Uri.GetLeftPart(UriPartial.Authority);
            if (ruta != _baseUrl && ruta != _fallbackUrl)
                throw new InvalidOperationException("El WebSocket debe usar una de las rutas configuradas.");
            var (nonce, ts) = await ObtenerNonceAsync(ruta, cancellationToken).ConfigureAwait(false);
            string sig = CryptoSyncHelper.ComputeRequestSignature(
                _cryptoKeyBytes, nonce, ts, "GET", destino.PathAndQuery, Array.Empty<byte>());
            return new Dictionary<string, string>
            {
                { "X-PTI-Install", InstalacionPublica.Value.ToString("D") },
                { "X-PTI-Nonce", nonce },
                { "X-PTI-Timestamp", ts.ToString(System.Globalization.CultureInfo.InvariantCulture) },
                { "X-PTI-Signature", sig },
            };
        }

        internal string DecryptWebSocketMessage(string envelopeJson, string wsNonce, long sequence)
        {
            if (_cryptoKeyBytes == null)
                throw new InvalidOperationException("No hay llave criptográfica configurada para WebSocket.");
            return CryptoSyncHelper.DecryptPayload(_cryptoKeyBytes, envelopeJson,
                FormattableString.Invariant($"ws:{wsNonce}:{sequence}"));
        }

        private async Task<RespuestaHttp> EnviarYDescifrarAsync(
            HttpMethod method, string pathAndQuery, string jsonBody, TimeSpan? timeout, CancellationToken cancellationToken,
            string rutaFijada = null)
        {
            if (!TransporteConfigurado)
                throw new InvalidOperationException("Para sincronizar, abre Iniciar-Generador.bat y configura la conexión segura.");

            string ruta = rutaFijada ?? await ResolverRutaAsync(cancellationToken).ConfigureAwait(false);
            try
            {
                return await EnviarPorRutaAsync(ruta, method, pathAndQuery, jsonBody, timeout, cancellationToken)
                    .ConfigureAwait(false);
            }
            catch (Exception ex) when (_fallbackUrl != null && !cancellationToken.IsCancellationRequested && EsFalloDeRuta(ex))
            {
                Interlocked.CompareExchange(ref _activeRoute, null, ruta);
                if (rutaFijada != null || method != HttpMethod.Get)
                    throw;

                string nuevaRuta = await ResolverRutaAsync(cancellationToken).ConfigureAwait(false);
                if (nuevaRuta == ruta)
                    throw;
                return await EnviarPorRutaAsync(nuevaRuta, method, pathAndQuery, jsonBody, timeout, cancellationToken)
                    .ConfigureAwait(false);
            }
        }

        private async Task<RespuestaHttp> EnviarPorRutaAsync(string ruta,
            HttpMethod method, string pathAndQuery, string jsonBody, TimeSpan? timeout, CancellationToken cancellationToken)
        {
            CancellationTokenSource linkedTimeout = null;
            CancellationToken effectiveToken = cancellationToken;
            if (timeout.HasValue || _fallbackUrl != null)
            {
                linkedTimeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
                linkedTimeout.CancelAfter(timeout ?? TimeSpan.FromSeconds(8));
                effectiveToken = linkedTimeout.Token;
            }

            try
            {
                using (var request = new HttpRequestMessage(method, ruta + pathAndQuery))
                {
                    byte[] wireBody = Array.Empty<byte>();
                    string reqNonce = "";
                    if (UsaCifradoHmac)
                    {
                        var (nonce, ts) = await ObtenerNonceAsync(ruta, effectiveToken).ConfigureAwait(false);
                        reqNonce = nonce;
                        if (jsonBody != null)
                        {
                            string encryptedJson = CryptoSyncHelper.EncryptPayload(_cryptoKeyBytes, jsonBody, reqNonce, 0);
                            wireBody = Encoding.UTF8.GetBytes(encryptedJson);
                            request.Content = new ByteArrayContent(wireBody);
                            request.Content.Headers.ContentType = new MediaTypeHeaderValue(CryptoSyncHelper.EncMediaType)
                            {
                                CharSet = "utf-8"
                            };
                            request.Headers.TryAddWithoutValidation("X-PTI-Enc", CryptoSyncHelper.EncVersion);
                        }

                        string sig = CryptoSyncHelper.ComputeRequestSignature(
                            _cryptoKeyBytes, reqNonce, ts, method.Method, pathAndQuery, wireBody);
                        request.Headers.TryAddWithoutValidation("X-PTI-Install", InstalacionPublica.Value.ToString("D"));
                        request.Headers.TryAddWithoutValidation("X-PTI-Nonce", reqNonce);
                        request.Headers.TryAddWithoutValidation("X-PTI-Timestamp", ts.ToString(System.Globalization.CultureInfo.InvariantCulture));
                        request.Headers.TryAddWithoutValidation("X-PTI-Signature", sig);
                        request.Headers.TryAddWithoutValidation("X-PTI-Accept-Enc", CryptoSyncHelper.EncVersion);
                    }
                    else if (jsonBody != null)
                    {
                        request.Content = new StringContent(jsonBody, Encoding.UTF8, "application/json");
                    }

                    using (var response = await _httpClient.SendAsync(request, effectiveToken).ConfigureAwait(false))
                    {
                        string rawBody = await response.Content.ReadAsStringAsync().ConfigureAwait(false);
                        string mediaType = response.Content.Headers.ContentType?.MediaType;
                        bool isEncrypted =
                            string.Equals(mediaType, CryptoSyncHelper.EncMediaType, StringComparison.OrdinalIgnoreCase) ||
                            (response.Headers.TryGetValues("X-PTI-Enc", out var encValues) &&
                             System.Linq.Enumerable.Contains(encValues, CryptoSyncHelper.EncVersion, StringComparer.OrdinalIgnoreCase));

                        if (UsaCifradoHmac)
                        {
                            if (!isEncrypted)
                            {
                                if (!response.IsSuccessStatusCode)
                                    throw new HttpRequestException($"Error HTTP {(int)response.StatusCode} ({response.StatusCode}) del servidor sin cifrado en modo HMAC.");
                                throw new InvalidOperationException("El servidor devolvió una respuesta sin cifrado en modo HMAC.");
                            }
                            rawBody = CryptoSyncHelper.DecryptPayload(_cryptoKeyBytes, rawBody, reqNonce, (int)response.StatusCode);
                            mediaType = "application/json";
                        }
                        else if (isEncrypted)
                        {
                            throw new InvalidOperationException("Se recibió una respuesta cifrada sin modo HMAC activo.");
                        }

                        return new RespuestaHttp
                        {
                            StatusCode = response.StatusCode,
                            IsSuccessStatusCode = response.IsSuccessStatusCode,
                            MediaType = mediaType,
                            Body = rawBody,
                        };
                    }
                }
            }
            finally
            {
                linkedTimeout?.Dispose();
            }
        }

        internal async Task<PaginaMensajesCatalogo> ConsultarMensajesCatalogoAsync(
            int pagina, CancellationToken cancellationToken, Guid? instalacion = null)
        {
            string path = $"/api/catalogo/historial/?pagina={pagina}";
            if (instalacion.HasValue)
                path += $"&instalacion={instalacion.Value:D}";
            var respuesta = await EnviarYDescifrarAsync(
                HttpMethod.Get, path, null, TimeSpan.FromSeconds(5), cancellationToken).ConfigureAwait(false);
            respuesta.EnsureSuccessStatusCode();
            return JsonConvert.DeserializeObject<PaginaMensajesCatalogo>(respuesta.Body);
        }

        internal async Task<int> MarcarMensajeLeidoAsync(Guid instalacion, long id, CancellationToken cancellationToken)
        {
            var sinLeer = await RegistrarLecturaAsync(instalacion, new JObject { ["mensaje"] = id },
                cancellationToken).ConfigureAwait(false);
            return sinLeer.Value;
        }

        internal Task<int?> MarcarTodosMensajesLeidosAsync(Guid instalacion, CancellationToken cancellationToken)
        {
            return RegistrarLecturaAsync(instalacion, new JObject { ["todos"] = true }, cancellationToken);
        }

        private async Task<int?> RegistrarLecturaAsync(Guid instalacion, JObject datos, CancellationToken cancellationToken)
        {
            datos["instalacion"] = instalacion.ToString("D");
            var respuesta = await EnviarYDescifrarAsync(
                HttpMethod.Post, "/api/catalogo/marcar-leido/", datos.ToString(), TimeSpan.FromSeconds(5), cancellationToken).ConfigureAwait(false);

            if (datos.Value<bool>("todos") && respuesta.StatusCode == HttpStatusCode.BadRequest
                && respuesta.MediaType == "application/json")
            {
                if (JObject.Parse(respuesta.Body)["mensaje"] != null)
                    return null; // La versión anterior de la API exige un identificador.
            }

            respuesta.EnsureSuccessStatusCode();
            return (int)JObject.Parse(respuesta.Body)["sin_leer"];
        }

        internal async Task<RespuestaInstalacion> ReportarInstalacionAsync(Guid instalacion,
            Dictionary<string, long?> revisionesAplicadas, bool enUso, DateTime inicioPrograma,
            List<GeneracionPendiente> generaciones, CancellationToken cancellationToken, DateTimeOffset? mensajesVistosHasta)
        {
            var reporte = new JObject
            {
                ["instalacion"] = instalacion.ToString("D"),
                ["equipo"] = Environment.MachineName,
                ["revisiones_aplicadas"] = JObject.FromObject(revisionesAplicadas),
                ["en_uso"] = enUso,
                ["inicio_programa"] = inicioPrograma.ToString("O", System.Globalization.CultureInfo.InvariantCulture),
            };
            if (mensajesVistosHasta.HasValue)
                reporte["mensajes_vistos_hasta"] = mensajesVistosHasta.Value.ToString("O");
            if (generaciones != null)
            {
                var eventos = new JArray();
                foreach (var generacion in generaciones)
                {
                    eventos.Add(new JObject
                    {
                        ["id"] = generacion.Id,
                        ["modulo"] = generacion.Modulo,
                        ["fecha"] = generacion.Fecha
                    });
                }
                reporte["generaciones"] = eventos;
            }
            try
            {
                var response = await EnviarYDescifrarAsync(
                    HttpMethod.Post, "/api/pti/estado-instalacion/", reporte.ToString(), TimeSpan.FromSeconds(5), cancellationToken).ConfigureAwait(false);
                if (!response.IsSuccessStatusCode) return null;
                var data = JObject.Parse(response.Body);
                return new RespuestaInstalacion
                {
                    Revisiones = data["revisiones"]?.ToObject<Dictionary<string, long>>(),
                    GeneracionesRecibidas = data["generaciones_recibidas"]?.ToObject<string[]>()
                };
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[PTI] No se pudo consultar la revisión: {ex.Message}");
                return null;
            }
        }

        /// <summary>
        /// Sincroniza todos los datos desde la API REST
        /// </summary>
        public async Task<(bool success, string message)> SincronizarTodoAsync(
            IProgress<(int, string)> progress = null, CancellationToken cancellationToken = default)
        {
            await _syncGate.WaitAsync(cancellationToken).ConfigureAwait(false);
            try
            {
                var db = DatabaseManager.Instance;
                if (TieneCatalogoLocal)
                {
                    progress?.Report((0, "Preparando el respaldo del catálogo actual..."));
                    try { db.CrearRespaldoCatalogo(); }
                    catch (Exception ex)
                    {
                        System.Diagnostics.Debug.WriteLine(ex.Message);
                        return (false, "No se pudo guardar el respaldo previo.");
                    }
                }
                string ruta = await ResolverRutaAsync(cancellationToken).ConfigureAwait(false);
                var contextoInicial = await LeerContextoCatalogoAsync(ruta, cancellationToken).ConfigureAwait(false);
                string revision = contextoInicial["revision"].ToString();

                var endpoints = new Dictionary<string, string>
                {
                    { "productores", "/api/productor/" },
                    { "variedades", "/api/variedad/" },
                    { "lotes", "/api/lote/" },
                    { "packings", "/api/packing/" },
                    { "recibidores", "/api/recibidor/" },
                    { "tipos_embalaje", "/api/tipo-embalaje/" },
                    { "calibres", "/api/calibre/" },
                    { "gtins", "/api/gtin/" },
                    { "sdps", "/api/sdp/" },
                    { "pesos", "/api/peso/" },
                    { "categorias_sag", "/api/categoria-sag/" },
                    { "colores", "/api/color/" },
                    { "variedades_imprime", "/api/variedad-imprime/" },
                    { "ubicaciones", "/api/ubicacion/" },
                    { "variedades_variedad_imprimir", "/api/variedad-variedadimprime/" },
                    { "trazabilidades", "/api/trazabilidad/" },
                    { "variedad_imprime_gtin", "/api/variedad-imprime-gtin/" },
                    { "reglas_bolsa", "/api/reglas-bolsa/" },
                    { "cantidad_cajas", "/api/cantidad-cajas/" },
                    { "variedad_citrico", "/api/variedad-citrico/" },
                    { "packing_citrico", "/api/packing-citrico/" },
                    { "calibre_citrico", "/api/calibre-citrico/" },
                    { "tipo_embalaje_citrico", "/api/tipo-embalaje-citrico/" },
                    { "recibidor_citrico", "/api/recibidor-citrico/" },
                    { "productor_citrico", "/api/productor-citrico/" },
                    { "cantidad_cajas_citrico", "/api/cantidad-cajas-citrico/" }
                };

                int total = endpoints.Count;
                int current = 0;

                var catalogos = new Dictionary<string, JArray>();
                var idsCatalogos = new Dictionary<string, HashSet<int>>();
                foreach (var endpoint in endpoints)
                {
                    current++;
                    int percentage = current * 85 / total;
                    progress?.Report((percentage, $"Sincronizando {endpoint.Key}..."));

                    JArray jsonArray;
                    var response = await EnviarYDescifrarAsync(HttpMethod.Get, endpoint.Value, null, null, cancellationToken, ruta).ConfigureAwait(false);
                    if (!response.IsSuccessStatusCode)
                        throw new HttpRequestException($"Error HTTP {response.StatusCode} en {ruta}{endpoint.Value}");
                    jsonArray = ParseJsonArrayCompleto(response.Body, endpoint.Key);

                    var ids = new HashSet<int>();
                    foreach (var item in jsonArray)
                    {
                        if (!(item is JObject row) || !int.TryParse(row["id"]?.ToString(), out int id) ||
                            id <= 0 || !ids.Add(id))
                            throw new FormatException($"Hay un ID inválido o duplicado en {endpoint.Key}.");
                    }
                    catalogos.Add(endpoint.Key, jsonArray);
                    idsCatalogos.Add(endpoint.Key, ids);
                }

                var ordenes = await LeerOrdenesCatalogoAsync(idsCatalogos, ruta, cancellationToken).ConfigureAwait(false);
                var contextoFinal = await LeerContextoCatalogoAsync(ruta, cancellationToken).ConfigureAwait(false);
                if (!JToken.DeepEquals(contextoInicial, contextoFinal))
                    throw new InvalidOperationException("El portal cambió durante la descarga. Intenta sincronizar nuevamente.");

                ValidarReferencias(catalogos, idsCatalogos);
                FiltrarTrazabilidadVicuna(catalogos, idsCatalogos);

                progress?.Report((90, "Aplicando el catálogo completo..."));
                using (var conexion = db.GetConnection())
                {
                    conexion.Open();
                    using (var comando = new SQLiteCommand("PRAGMA synchronous = FULL", conexion))
                        comando.ExecuteNonQuery();
                    using (var transaccion = conexion.BeginTransaction())
                    {
                        foreach (var endpoint in endpoints)
                        {
                            cancellationToken.ThrowIfCancellationRequested();
                            var tabla = GetTableNameForEndpoint(endpoint.Key);
                            var remoteIds = idsCatalogos.ContainsKey(endpoint.Key) ? new List<int>(idsCatalogos[endpoint.Key]) : new List<int>();
                            // Las reglas se reemplazan como conjunto dentro de la transacción. Una regla puede cambiar de combinación entre revisiones.
                            db.PruneByIds(tabla, endpoint.Key == "reglas_bolsa" ? null : remoteIds, transaccion);
                            foreach (var item in catalogos[endpoint.Key])
                            {
                                int remoteId = item["id"].Value<int>();
                                switch (endpoint.Key)
                                {
                                    case "productores":
                                        db.UpsertProductor(
                                            item["id"].Value<int>(),
                                            item["dato"]?.ToString() ?? item["nombre"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            item["csg"]?.ToString() ?? item["CSG"]?.ToString() ?? "",
                                            transaccion: transaccion,
                                            ubicacion: item["ubicacion"]?.Value<int?>()
                                        );
                                        break;

                                    case "variedades":
                                        db.UpsertVariedad(
                                            item["id"].Value<int>(),
                                            item["dato"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "lotes":
                                        db.UpsertLote(
                                            item["id"].Value<int>(),
                                            item["dato"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "packings":
                                        // Intentamos leer csp y ubicacion si vienen en la API
                                        long? csp = null;
                                        int? ubicacion = null;
                                        try
                                        {
                                            var cspToken = item["csp"] ?? item["CSP"];
                                            if (cspToken != null && cspToken.Type != JTokenType.Null)
                                            {
                                                if (cspToken.Type == JTokenType.Integer) csp = cspToken.Value<long>();
                                                else if (long.TryParse(cspToken.ToString(), out var cspv)) csp = cspv;
                                            }
                                        }
                                        catch { }

                                        try
                                        {
                                            var ubicToken = item["ubicacion"];
                                            if (ubicToken != null && ubicToken.Type != JTokenType.Null)
                                            {
                                                if (ubicToken.Type == JTokenType.Integer) ubicacion = ubicToken.Value<int>();
                                                else if (int.TryParse(ubicToken.ToString(), out var u)) ubicacion = u;
                                            }
                                        }
                                        catch { }

                                        // Debug: informa lo que vamos a insertar para facilitar diagnóstico
                                        try
                                        {
                                            Console.WriteLine($"[Sync][Packing] id={item["id"]?.ToString() ?? "?"} dato={item["dato"]?.ToString() ?? ""} parsed_csp={(csp.HasValue? csp.Value.ToString():"NULL")} parsed_ubicacion={(ubicacion.HasValue? ubicacion.Value.ToString():"NULL")}");
                                        }
                                        catch { }

                                        db.UpsertPacking(
                                            item["id"].Value<int>(),
                                            item["dato"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            csp,
                                            ubicacion,
                                            item["codigo_sector"]?.Value<string>(),
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "recibidores":
                                        db.UpsertRecibidor(
                                            item["id"].Value<int>(),
                                            item["dato"]?.ToString() ?? "",
                                            item["nota"]?.ToString() ?? "",
                                            transaccion: transaccion,
                                            activo: item["activo"]?.Value<bool>() ?? true
                                        );
                                        break;

                                    case "tipos_embalaje":
                                        db.UpsertTipoEmbalaje(
                                            item["id"].Value<int>(),
                                            item["dato"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            item["peso_fijo"]?.Value<bool>() ?? false,
                                            transaccion: transaccion,
                                            omitirCodigoBolsa: item["omitir_codigo_bolsa"]?.Value<bool>() ?? false
                                        );
                                        break;

                                    case "calibres":
                                        db.UpsertCalibre(
                                            item["id"].Value<int>(),
                                            item["dato"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            transaccion: transaccion,
                                            soloVentanaUva: item["solo_ventana_uva"]?.Value<bool>() ?? false
                                        );
                                        break;

                                    case "gtins":
                                        {
                                            bool? pesoFijo = null;
                                            var pfToken = item["peso_fijo"];
                                            if (pfToken != null)
                                            {
                                                try
                                                {
                                                    if (pfToken.Type == JTokenType.Boolean) pesoFijo = pfToken.Value<bool>();
                                                    else if (int.TryParse(pfToken.ToString(), out var pfInt)) pesoFijo = pfInt != 0;
                                                }
                                                catch { pesoFijo = null; }
                                            }

                                            db.UpsertGTIN(
                                                item["id"].Value<int>(),
                                                item["gtin"]?.ToString() ?? item["dato"]?.ToString() ?? "",
                                                item["activo"]?.Value<bool>() ?? true,
                                                item["plu"]?.ToString() ?? "",
                                                item["cod_bolsa"]?.ToString() ?? item["codBolsa"]?.ToString() ?? "",
                                                pesoFijo,
                                                transaccion: transaccion
                                            );
                                        }
                                        break;

                                    case "sdps":
                                        db.UpsertSDP(
                                            item["id"].Value<int>(),
                                            item["dato"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            transaccion: transaccion,
                                            ubicacion: item["ubicacion"]?.Value<int?>()
                                        );
                                        break;

                                    case "pesos":
                                        db.UpsertPeso(
                                            item["id"].Value<int>(),
                                            item["dato"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "categorias_sag":
                                        db.UpsertCategoriaSAG(
                                            item["id"].Value<int>(),
                                            item["nombre"]?.ToString() ?? "",
                                            item["orden"]?.Value<int?>() ?? 0,
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "colores":
                                        db.UpsertColor(
                                            item["id"].Value<int>(),
                                            item["nombre"]?.ToString() ?? "",
                                            item["descripcion"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "variedades_imprime":
                                        {
                                            bool? pesoFijo = null;
                                            var pfToken = item["peso_fijo"];
                                            if (pfToken != null)
                                            {
                                                try
                                                {
                                                    if (pfToken.Type == JTokenType.Boolean) pesoFijo = pfToken.Value<bool>();
                                                    else if (int.TryParse(pfToken.ToString(), out var pfInt)) pesoFijo = pfInt != 0;
                                                }
                                                catch { pesoFijo = null; }
                                            }

                                            db.UpsertVariedadImprima(
                                                item["id"].Value<int>(),
                                                item["dato"]?.ToString() ?? item["nombre"]?.ToString() ?? "",
                                                item["activo"]?.Value<bool>() ?? true,
                                                pesoFijo,
                                                item["var_interno"]?.ToString() ?? "",
                                                transaccion: transaccion
                                            );
                                        }
                                        break;

                                    case "ubicaciones":
                                        db.UpsertUbicacion(
                                            item["id"].Value<int>(),
                                            item["region"]?.ToString() ?? "",
                                            item["provincia"]?.ToString() ?? "",
                                            item["comuna"]?.ToString() ?? "",
                                            item["gln"]?.ToString() ?? "",
                                            item["ggn"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            item["creado_en"]?.ToString() ?? "",
                                            item["actualizado_en"]?.ToString() ?? "",
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "variedades_variedad_imprimir":
                                        db.UpsertVariedadVariedadImprimir(
                                            item["id"].Value<int>(),
                                            item["variedad"]?.Value<int>() ?? 0,
                                            item["variedad_imprime"]?.Value<int>() ?? 0,
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "trazabilidades":
                                        db.UpsertTrazabilidad(
                                            item["id"].Value<int>(),
                                            item["codigo"]?.ToString() ?? "",
                                            item["sdp"]?.Value<int>() ?? 0,
                                            item["productor"]?.Value<int>() ?? 0,
                                            item["variedad"]?.Value<int>() ?? 0,
                                            item["lote"]?.Value<int>() ?? 0,
                                            item["tipo_embalaje"]?.Value<int>() ?? 0,
                                            item["calibre"]?.Value<int>() ?? 0,
                                            item["packing"]?.Value<int>() ?? 0,
                                            item["peso"]?.Value<int>() ?? 0,
                                            item["recibidor"]?.Value<int>() ?? 0,
                                            item["color"]?.Value<int?>() ?? 0,
                                            item["variedad_imprime"]?.Value<int>() ?? 0,
                                            item["categoria_sag"]?.Value<int>() ?? 0,
                                            item["fecha"]?.ToString() ?? "",
                                            item["hora"]?.ToString() ?? "",
                                            item["cantidad"]?.Value<int>() ?? 0,
                                            item["observaciones"]?.ToString() ?? "",
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "variedad_imprime_gtin":
                                        db.UpsertVariedadImprimeGTIN(
                                            item["id"].Value<int>(),
                                            item["variedad_imprime"]?.Value<int>() ?? 0,
                                            item["gtin"]?.Value<int>() ?? 0,
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "reglas_bolsa":
                                        db.GuardarReglaCodigoBolsa(
                                            remoteId, item["gtin_id"].Value<int>(), item["tipo_embalaje_id"].Value<int>(),
                                            item["enlace_variedad_id"].Value<int?>(), item["codigo"].Value<string>(), transaccion
                                        );
                                        break;

                                    case "cantidad_cajas":
                                        db.UpsertCantidadCajas(
                                            item["id"].Value<int>(),
                                            item["cantidad"]?.ToString() ?? item["dato"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            transaccion: transaccion
                                        );
                                        break;

                                    case "variedad_citrico":
                                        // Usa el upsert centralizado para persistir el numero_interno en SQLite.
                                        db.UpsertVariedadCitrico(remoteId, item["variedad"]?.ToString() ?? item["dato"]?.ToString() ?? "",
                                            item["numero_interno"]?.ToString() ?? item["numeroInterno"]?.ToString() ?? "", item["activo"]?.Value<bool>() ?? true, transaccion: transaccion);
                                        break;

                                    case "packing_citrico":
                                        db.UpsertPackingCitrico(
                                            remoteId,
                                            item["packing"]?.ToString() ?? item["dato"]?.ToString() ?? "",
                                            item["activo"]?.Value<bool>() ?? true,
                                            item["csp"]?.Value<long?>(), transaccion: transaccion);
                                        break;

                                    case "calibre_citrico":
                                        db.UpsertCalibreCitrico(remoteId, item["dato"]?.ToString() ?? "", item["activo"]?.Value<bool>() ?? true, transaccion: transaccion);
                                        break;

                                    case "tipo_embalaje_citrico":
                                        db.UpsertTipoEmbalajeCitrico(remoteId, item["tipo_embalaje"]?.ToString() ?? item["dato"]?.ToString() ?? "", item["activo"]?.Value<bool>() ?? true, transaccion: transaccion);
                                        break;

                                    case "recibidor_citrico":
                                        db.UpsertRecibidorCitrico(remoteId, item["recibidor"]?.ToString() ?? item["dato"]?.ToString() ?? "", item["activo"]?.Value<bool>() ?? true, transaccion: transaccion);
                                        break;

                                    case "productor_citrico":
                                        db.UpsertProductorCitrico(remoteId, item["dato"]?.ToString() ?? "",
                                            item["CSG"]?.ToString() ?? item["csg"]?.ToString() ?? "", item["activo"]?.Value<bool>() ?? true, transaccion: transaccion);
                                        break;

                                    case "cantidad_cajas_citrico":
                                        db.UpsertCantidadCajasCitrico(remoteId, item["cantidad_cajas"]?.ToString() ?? item["dato"]?.ToString() ?? "", item["activo"]?.Value<bool>() ?? true, transaccion: transaccion);
                                        break;
                                }
                            }

                            ValidarIdsLocales(tabla, idsCatalogos[endpoint.Key], transaccion);
                        }
                        db.SetConfigValue(DatabaseManager.ClaveOrdenCatalogos, ordenes.ToString(Formatting.None), transaccion);
                        db.SetConfigValue(ClaveRevisionCatalogo, revision, transaccion);
                        GuardarTemporada(db, contextoFinal, transaccion);
                        cancellationToken.ThrowIfCancellationRequested();
                        transaccion.Commit();
                    }
                }

                var avisos = CatalogoAplicado;
                if (avisos != null)
                    foreach (EventHandler aviso in avisos.GetInvocationList())
                        try { aviso(this, EventArgs.Empty); }
                        catch (Exception ex) { System.Diagnostics.Debug.WriteLine(ex.Message); }
                try { progress?.Report((100, "Sincronización completada")); }
                catch (Exception ex) { System.Diagnostics.Debug.WriteLine(ex.Message); }

                return (true, "Sincronización completada exitosamente");
            }
            catch (Exception ex)
            {
                return (false, cancellationToken.IsCancellationRequested ? "Se canceló la sincronización." : FormatearError(ex));
            }
            finally
            {
                _syncGate.Release();
            }
        }

        internal static string FormatearError(Exception ex)
        {
            if (ex == null) return "";
            var mensajes = new List<string>();
            for (var actual = ex; actual != null; actual = actual.InnerException)
            {
                if (!string.IsNullOrWhiteSpace(actual.Message) && !mensajes.Contains(actual.Message))
                    mensajes.Add(actual.Message);
            }
            return string.Join(" -> ", mensajes);
        }

        private async Task<JObject> LeerOrdenesCatalogoAsync(Dictionary<string, HashSet<int>> ids, string ruta, CancellationToken token)
        {
            var response = await EnviarYDescifrarAsync(HttpMethod.Get, "/api/orden-catalogos/", null, null, token, ruta).ConfigureAwait(false);
            response.EnsureSuccessStatusCode();
            var ordenes = JObject.Parse(response.Body);
            {
                var catalogos = new Dictionary<string, string>
                {
                    { "peso", "pesos" }, { "packing", "packings" }, { "cat_sag", "categorias_sag" },
                    { "productor", "productores" }, { "variedad", "variedades" }, { "lote", "lotes" },
                    { "variedad_imprime", "variedades_imprime" }, { "color", "colores" }, { "gtin", "gtins" },
                    { "tipo_embalaje", "tipos_embalaje" }, { "recibidor", "recibidores" },
                    { "calibre", "calibres" }, { "sdp", "sdps" }, { "cantidad_cajas", "cantidad_cajas" },
                    { "variedad_citrico", "variedad_citrico" },
                    { "packing_citrico", "packing_citrico" }, { "calibre_citrico", "calibre_citrico" },
                    { "tipo_embalaje_citrico", "tipo_embalaje_citrico" }, { "recibidor_citrico", "recibidor_citrico" },
                    { "productor_citrico", "productor_citrico" }, { "cantidad_cajas_citrico", "cantidad_cajas_citrico" }
                };
                foreach (var catalogo in catalogos)
                {
                    if (!(ordenes[catalogo.Key] is JArray lista) || lista.Count != ids[catalogo.Value].Count ||
                        !ids[catalogo.Value].SetEquals(lista.Values<int>()))
                        throw new FormatException($"El orden de {catalogo.Key} no coincide con el catálogo descargado.");
                }
                foreach (var orden in ordenes.Properties())
                {
                    int separador = orden.Name.IndexOf(':');
                    if (separador < 0) continue;
                    var catalogo = orden.Name.Substring(0, separador);
                    if (!catalogos.TryGetValue(catalogo, out string clave) || !(orden.Value is JArray lista))
                        throw new FormatException($"El orden contextual de {orden.Name} no es válido.");
                    var encontrados = new HashSet<int>();
                    foreach (int id in lista.Values<int>())
                    {
                        if (!ids[clave].Contains(id) || !encontrados.Add(id))
                            throw new FormatException($"El orden de {orden.Name} no corresponde al catálogo descargado.");
                    }
                }
                return ordenes;
            }
        }

        private async Task<JObject> LeerContextoCatalogoAsync(string ruta, CancellationToken token)
        {
            var response = await EnviarYDescifrarAsync(HttpMethod.Get, "/api/catalogo/contexto/", null, null, token, ruta).ConfigureAwait(false);
            response.EnsureSuccessStatusCode();
            var contexto = JObject.Parse(response.Body);
            {
                long? revision = contexto["revision"]?.Value<long?>();
                int? anio = contexto["temporada_inicio"]?.Value<int?>();
                if (!revision.HasValue || revision.Value < 1 || !anio.HasValue || anio.Value < 2000 || anio.Value > 2100)
                    throw new FormatException("El portal no informó una temporada activa y una revisión válidas.");
                return contexto;
            }
        }

        private void GuardarTemporada(DatabaseManager db, JObject contexto, SQLiteTransaction transaccion)
        {
            var inicio = contexto["temporada_inicio"]?.Value<int?>();
            var revision = contexto["revision"]?.Value<long?>();
            if (!inicio.HasValue || inicio.Value < 2000 || inicio.Value > 2100 || !revision.HasValue)
                return;

            var clave = "temporada_revision:" + _baseUrl;
            db.SetConfigValue("temporada_activa_inicio", inicio.Value.ToString(), transaccion);
            db.SetConfigValue(clave, revision.Value.ToString(), transaccion);
        }

        private static void FiltrarTrazabilidadVicuna(
            Dictionary<string, JArray> catalogos, Dictionary<string, HashSet<int>> idsCatalogos)
        {
            var ubicaciones = new HashSet<int>();
            var catalogoUbicaciones = new JArray();
            foreach (var ubicacion in catalogos["ubicaciones"])
            {
                string comuna = ubicacion["comuna"]?.ToString().Trim() ?? "";
                if (string.Equals(comuna, "Vicuña", StringComparison.OrdinalIgnoreCase)
                    || string.Equals(comuna, "Vicuna", StringComparison.OrdinalIgnoreCase)
                    || string.Equals(comuna, "Diaguitas", StringComparison.OrdinalIgnoreCase))
                {
                    ubicaciones.Add(ubicacion["id"].Value<int>());
                    catalogoUbicaciones.Add(ubicacion);
                }
            }
            catalogos["ubicaciones"] = catalogoUbicaciones;
            idsCatalogos["ubicaciones"] = ubicaciones;

            var productores = new HashSet<int>();
            var catalogoProductores = new JArray();
            foreach (var productor in catalogos["productores"])
            {
                if (ubicaciones.Contains(productor["ubicacion"]?.Value<int?>() ?? 0))
                {
                    productores.Add(productor["id"].Value<int>());
                    catalogoProductores.Add(productor);
                }
            }
            if (catalogos["productores"].Count > 0 && productores.Count == 0)
                throw new FormatException("El catálogo no identifica productores de Vicuña.");

            var sdps = FiltrarOrigen("sdps", false);
            FiltrarOrigen("packings", true);

            var filtradas = new JArray();
            var ids = new HashSet<int>();
            foreach (var enlace in catalogos["trazabilidades"])
            {
                if (!productores.Contains(enlace["productor"].Value<int>()) || !sdps.Contains(enlace["sdp"].Value<int>()))
                    continue;
                filtradas.Add(enlace);
                ids.Add(enlace["id"].Value<int>());
            }

            catalogos["productores"] = catalogoProductores;
            idsCatalogos["productores"] = productores;
            catalogos["trazabilidades"] = filtradas;
            idsCatalogos["trazabilidades"] = ids;

            HashSet<int> FiltrarOrigen(string clave, bool admitePendientes)
            {
                var permitidos = new HashSet<int>();
                var filas = new JArray();
                foreach (var fila in catalogos[clave])
                {
                    var ubicacion = fila["ubicacion"]?.Value<int?>();
                    bool sinCodigoSdp = clave == "sdps" && string.IsNullOrWhiteSpace(fila["dato"]?.ToString());
                    if ((ubicacion.HasValue && ubicaciones.Contains(ubicacion.Value)) || (!ubicacion.HasValue && admitePendientes) || sinCodigoSdp)
                    {
                        filas.Add(fila);
                        permitidos.Add(fila["id"].Value<int>());
                    }
                }
                catalogos[clave] = filas;
                idsCatalogos[clave] = permitidos;
                return permitidos;
            }
        }

        private static void ValidarReferencias(
            Dictionary<string, JArray> catalogos, Dictionary<string, HashSet<int>> ids)
        {
            foreach (var enlace in catalogos["variedades_variedad_imprimir"])
            {
                VerificarReferencia(enlace, "variedad", ids["variedades"]);
                VerificarReferencia(enlace, "variedad_imprime", ids["variedades_imprime"]);
            }
            var gtinPorEnlace = new Dictionary<int, int>();
            foreach (var enlace in catalogos["variedad_imprime_gtin"])
            {
                VerificarReferencia(enlace, "variedad_imprime", ids["variedades_imprime"]);
                VerificarReferencia(enlace, "gtin", ids["gtins"]);
                gtinPorEnlace.Add(enlace["id"].Value<int>(), enlace["gtin"].Value<int>());
            }
            foreach (var regla in catalogos["reglas_bolsa"])
            {
                VerificarReferencia(regla, "gtin_id", ids["gtins"]);
                VerificarReferencia(regla, "tipo_embalaje_id", ids["tipos_embalaje"]);
                var enlace = regla["enlace_variedad_id"];
                if (enlace == null || (enlace.Type != JTokenType.Null &&
                    (!int.TryParse(enlace.ToString(), out int enlaceId) ||
                     !gtinPorEnlace.TryGetValue(enlaceId, out int gtinId) || gtinId != regla["gtin_id"].Value<int>())))
                    throw new FormatException($"La excepción {regla["id"]} no tiene un enlace válido para su GTIN.");
                if (regla["codigo"]?.Type != JTokenType.String || !DatabaseManager.CodigoBolsaValido(regla["codigo"].Value<string>()))
                    throw new FormatException($"La excepción {regla["id"]} no tiene un código de bolsa válido.");
            }
            foreach (var enlace in catalogos["trazabilidades"])
            {
                VerificarReferencia(enlace, "productor", ids["productores"]);
                VerificarReferencia(enlace, "variedad", ids["variedades"]);
                VerificarReferencia(enlace, "lote", ids["lotes"]);
                VerificarReferencia(enlace, "variedad_imprime", ids["variedades_imprime"]);
                VerificarReferencia(enlace, "sdp", ids["sdps"]);
                if (enlace["color"] != null && enlace["color"].Type != JTokenType.Null)
                    VerificarReferencia(enlace, "color", ids["colores"]);
            }
        }

        private static void VerificarReferencia(JToken enlace, string campo, HashSet<int> ids)
        {
            if (!int.TryParse(enlace[campo]?.ToString(), out int id) || !ids.Contains(id))
                throw new FormatException($"El enlace {enlace["id"]} apunta a un registro ausente en {campo}.");
        }

        private static void ValidarIdsLocales(string tabla, HashSet<int> esperados, SQLiteTransaction transaccion)
        {
            var guardados = new HashSet<int>();
            using (var comando = new SQLiteCommand($"SELECT id FROM {tabla}", transaccion.Connection, transaccion))
            using (var lector = comando.ExecuteReader())
                while (lector.Read())
                    guardados.Add(lector.GetInt32(0));

            if (!guardados.SetEquals(esperados))
                throw new InvalidOperationException($"Los registros de {tabla} no coinciden después de aplicarlos. Revisa si hay códigos en conflicto.");
        }

        /// <summary>
        /// Lee una respuesta JSON que contiene el catálogo completo.
        /// Admite un array directo o agrupado en results, data o items sin páginas pendientes.
        /// </summary>
        private static JArray ParseJsonArrayCompleto(string content, string catalogo)
        {
            var token = JToken.Parse(content);
            if (token is JArray lista)
                return lista;
            if (token is JObject obj && (obj["next"] == null || obj["next"].Type == JTokenType.Null))
            {
                if ((obj["results"] ?? obj["data"] ?? obj["items"]) is JArray results)
                    return results;
            }
            throw new FormatException($"El servidor no devolvió el catálogo completo de {catalogo}.");
        }

        /// <summary>
        /// Verifica si el servidor Django está disponible 5010
        /// </summary>
        

/// <summary>
/// Mapea la clave del endpoint a su tabla local en SQLite.
/// </summary>
private static string GetTableNameForEndpoint(string endpointKey)
{
    switch (endpointKey)
    {
        case "productores": return "Productor";
        case "variedades": return "Variedad";
        case "lotes": return "Lote";
        case "packings": return "Packing";
        case "recibidores": return "Recibidores";
        case "tipos_embalaje": return "TipoEmbalaje";
        case "calibres": return "Calibre";
        case "gtins": return "GTIN";
        case "sdps": return "SDP";
        case "pesos": return "Peso";
        case "categorias_sag": return "CategoriaSAG";
        case "colores": return "Color";
        case "variedades_imprime": return "VariedadImprime";
        case "ubicaciones": return "Ubicacion";
        case "variedades_variedad_imprimir": return "VariedadVariedadImprime_variedad";
        case "trazabilidades": return "Trazabilidad";
        case "variedad_imprime_gtin": return "VariedadImprime_GTIN";
        case "reglas_bolsa": return "ReglaCodigoBolsa";
        case "cantidad_cajas": return "CantidadCajas";
        case "variedad_citrico": return "VariedadCitrico";
        case "packing_citrico": return "PackingCitrico";
        case "calibre_citrico": return "CalibreCitrico";
        case "tipo_embalaje_citrico": return "TipoEmbalajeCitrico";
        case "recibidor_citrico": return "RecibidorCitrico";
        case "productor_citrico": return "ProductorCitrico";
        case "cantidad_cajas_citrico": return "CantidadCajasCitrico";
        default: return null;
    }
}

public async Task<bool> VerificarConexionAsync()
        {
            try
            {
                var response = await EnviarYDescifrarAsync(HttpMethod.Get, "/api/", null, null, CancellationToken.None).ConfigureAwait(false);
                return response.IsSuccessStatusCode;
            }
            catch
            {
                return false;
            }
        }

        /// <summary>
        /// Prueba la conexión con la API
        /// </summary>
        public async Task<(bool success, string message)> TestConnectionAsync()
        {
            try
            {
                var response = await EnviarYDescifrarAsync(
                    HttpMethod.Get, "/api/", null, TimeSpan.FromSeconds(10), CancellationToken.None).ConfigureAwait(false);
                return response.IsSuccessStatusCode
                    ? (true, "Conexión exitosa con la API")
                    : (false, $"Error HTTP: {response.StatusCode}");
            }
            catch (Exception ex)
            {
                return (false, $"Error de conexión: {ex.Message}");
            }
        }

		// Método usado solo para pruebas desde frm_generador (debug5010)
		public async Task<List<ColorApiItem>> GetColoresDesdeAPI()
		{
			var result = new List<ColorApiItem>();
			try
			{
				var response = await EnviarYDescifrarAsync(
                    HttpMethod.Get, "/api/color/", null, null, CancellationToken.None).ConfigureAwait(false);
				response.EnsureSuccessStatusCode();
				var data = JArray.Parse(response.Body);
				foreach (var item in data)
				{
					result.Add(new ColorApiItem
					{
						Id = item["id"]?.Value<int>() ?? 0,
						Nombre = item["nombre"]?.ToString() ?? item["dato"]?.ToString() ?? "",
						Activo = item["activo"]?.Value<bool>() ?? true
					});
				}
			}
			catch
			{
				// Devuelve vacío si falla
			}
			return result;
		}
    }

	public class ColorApiItem
	{
		public int Id { get; set; }
		public string Nombre { get; set; }
		public bool Activo { get; set; }
	}



}
