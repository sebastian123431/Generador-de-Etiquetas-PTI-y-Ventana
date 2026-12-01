using System;
using System.IO;
using System.Net.WebSockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using WindowsFormsApplication1.Data;
using System.Collections.Generic;

namespace WindowsFormsApplication1.Data
{
	/// <summary>
	/// Cliente WebSocket para conectar con el servidor Django
	/// Maneja la sincronizacin en tiempo real de datos
	/// </summary>
	public class WebSocketClient
	{
		private static WebSocketClient _instance;
		private ClientWebSocket _webSocket;
		private CancellationTokenSource _cancellationTokenSource;
		private string _serverUrl;
		private volatile bool _isConnected;
		private readonly object _connectionLock = new object();

		public event EventHandler<bool> ConnectionStatusChanged;
		public event EventHandler<string> MessageReceived;
		public event EventHandler<string> ErrorOccurred;
		public event EventHandler<string> CatalogRefreshed;

		private WebSocketClient()
		{
			_isConnected = false;
		}


		// Map an entity name (from server) to local catalog key used by UI
		private string MapEntidadToCatalogKey(string entidad)
		{
			if (string.IsNullOrWhiteSpace(entidad)) return null;
			return entidad.Trim().ToLowerInvariant();
		}

		// Simple non-blocking refresh: notify listeners that a catalog should be refreshed.
		private Task DebouncedRefreshCatalogAsync(string key)
		{
			try
			{
				// For simplicity, invoke immediately. UI subscribers will reload data.
				CatalogRefreshed?.Invoke(this, key);
			}
			catch { }
			return Task.CompletedTask;
		}

		// Handle generic data update message from server. Stub - currently only notifies listeners.
		private Task HandleDataUpdate(Dictionary<string, object> root)
		{
			try
			{
				MessageReceived?.Invoke(this, "Datos actualizados");
			}
			catch { }
			return Task.CompletedTask;
		}

		


		


		public static WebSocketClient Instance
		{
			get
			{
				if (_instance == null)
				{
					_instance = new WebSocketClient();
				}
				return _instance;
			}
		}

		public bool IsConnected => _isConnected;

		public Task<bool> ConnectAsync(string serverUrl, string tokenPublico = null)
		{
			if (!HttpSyncClient.Instance.TransporteConfigurado)
				return Task.FromResult(false);

			var destino = new Uri(serverUrl);
			bool usaHmac = HttpSyncClient.Instance.UsaCifradoHmac;
			if (!usaHmac && tokenPublico != null && destino.Scheme != "wss")
				throw new InvalidOperationException("La credencial de sincronización requiere WSS.");

			lock (_connectionLock)
			{
				if (_isConnected && _serverUrl == serverUrl)
					return Task.FromResult(true);
				_cancellationTokenSource?.Cancel();
				_serverUrl = serverUrl;
				_isConnected = false;
				_webSocket = null;
				var conexion = new CancellationTokenSource();
				_cancellationTokenSource = conexion;
				var primerIntento = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
				_ = Task.Run(() => MantenerConexionAsync(destino, tokenPublico, conexion, primerIntento));
				return primerIntento.Task;
			}
		}

		private async Task MantenerConexionAsync(Uri destino, string tokenPublico, CancellationTokenSource conexion,
			TaskCompletionSource<bool> primerIntento)
		{
			var token = conexion.Token;
			int espera = 0;
			try
			{
				while (!token.IsCancellationRequested)
				{
					using (var socket = new ClientWebSocket())
					{
						try
						{
							var cliente = HttpSyncClient.Instance;
							var ruta = await cliente.ResolverWebSocketAsync(destino, token).ConfigureAwait(false);
							string nonce = null;
							using (var limite = CancellationTokenSource.CreateLinkedTokenSource(token))
							{
								limite.CancelAfter(TimeSpan.FromSeconds(5));
								if (cliente.UsaCifradoHmac)
								{
									var headersHmac = await cliente.FirmarHandshakeWebSocketAsync(ruta, limite.Token)
										.ConfigureAwait(false);
									nonce = headersHmac["X-PTI-Nonce"];
									foreach (var kvp in headersHmac)
										socket.Options.SetRequestHeader(kvp.Key, kvp.Value);
								}
								else if (tokenPublico != null && ruta.Scheme == "wss")
								{
									socket.Options.SetRequestHeader("Authorization", "Bearer " + tokenPublico);
								}
								await socket.ConnectAsync(ruta, limite.Token).ConfigureAwait(false);
							}
							token.ThrowIfCancellationRequested();
							espera = 0;
							ActualizarConexion(conexion, socket);
							primerIntento.TrySetResult(true);
							await ReceiveLoop(socket, nonce, token).ConfigureAwait(false);
						}
						catch (Exception ex) when (!token.IsCancellationRequested)
						{
							ErrorOccurred?.Invoke(this, $"Error de conexi?n con el cat?logo: {ex.Message}");
						}
						finally
						{
							ActualizarConexion(conexion, null);
						}
					}
					primerIntento.TrySetResult(false);
					espera = Math.Min(30, espera + 5);
					await Task.Delay(TimeSpan.FromSeconds(espera), token).ConfigureAwait(false);
				}
			}
			catch (Exception) when (token.IsCancellationRequested)
			{
			}
			finally
			{
				primerIntento.TrySetResult(false);
				lock (_connectionLock)
				{
					if (ReferenceEquals(_cancellationTokenSource, conexion))
						_cancellationTokenSource = null;
					conexion.Dispose();
				}
			}
		}

		private void ActualizarConexion(CancellationTokenSource conexion, ClientWebSocket socket)
		{
			lock (_connectionLock)
			{
				if (!ReferenceEquals(_cancellationTokenSource, conexion))
					return;
				_webSocket = socket;
				bool conectado = socket != null;
				if (_isConnected == conectado)
					return;
				_isConnected = conectado;
				ConnectionStatusChanged?.Invoke(this, conectado);
			}
		}

		private async Task ReceiveLoop(ClientWebSocket socket, string nonce, CancellationToken token)
		{
			var buffer = new byte[4096];
			long sequence = 0;
			using (var mensaje = new MemoryStream())
			{
				while (socket.State == WebSocketState.Open && !token.IsCancellationRequested)
				{
					var fragmento = await socket.ReceiveAsync(new ArraySegment<byte>(buffer), token).ConfigureAwait(false);
					if (fragmento.MessageType == WebSocketMessageType.Close)
						return;
					mensaje.Write(buffer, 0, fragmento.Count);
					if (fragmento.EndOfMessage)
					{
						string texto = Encoding.UTF8.GetString(mensaje.GetBuffer(), 0, (int)mensaje.Length);
						if (nonce != null)
							texto = HttpSyncClient.Instance.DecryptWebSocketMessage(texto, nonce, ++sequence);
						await ProcessMessage(texto).ConfigureAwait(false);
						mensaje.SetLength(0);
					}
				}
			}
		}

		private async Task ProcessMessage(string message)
		{
			try
			{
				var root = JsonMini.AsDict(JsonMini.Parse(message));
				string tipo = JsonMini.GetString(root, "tipo");

				switch (tipo)
				{
					case "initial_data":
						if (root != null && root.ContainsKey("data") && root["data"] != null)
						{
							// await SyncInitialData(root["data"]);
						}
						else
						{
							ErrorOccurred?.Invoke(this, "Error: No se recibió información de datos iniciales del servidor.");
						}
						break;

					case "catalogo_actualizado":
						MessageReceived?.Invoke(this, "Catálogo actualizado");
						// Si el servidor incluye 'catalogo', refrescamos ese catálogo.
						var catalogo = JsonMini.GetString(root, "catalogo", "entidad");
						if (!string.IsNullOrWhiteSpace(catalogo))
						{
							var key = MapEntidadToCatalogKey(catalogo);
							if (!string.IsNullOrWhiteSpace(key))
								_ = DebouncedRefreshCatalogAsync(key);
						}
						break;

					case "data_update":
						await HandleDataUpdate(root);
						break;
					case "mensajes_actualizados":
						MessageReceived?.Invoke(this, "Mensajes actualizados");
						break;

					default:
						ErrorOccurred?.Invoke(this, $"Tipo de mensaje desconocido: {tipo}");
						break;
				}
			}
			catch (Exception ex)
			{
				ErrorOccurred?.Invoke(this, $"Error al procesar mensaje: {ex.Message}");
			}
		}



		public Task DisconnectAsync()
		{
			lock (_connectionLock)
			{
				_serverUrl = null;
				_cancellationTokenSource?.Cancel();
				_cancellationTokenSource = null;
				_webSocket = null;
				if (_isConnected)
				{
					_isConnected = false;
					ConnectionStatusChanged?.Invoke(this, false);
				}
			}
			return Task.CompletedTask;
		}

		public async Task SendMessageAsync(string message)
		{
			var socket = _webSocket;
			if (socket != null && socket.State == WebSocketState.Open)
			{
				byte[] buffer = Encoding.UTF8.GetBytes(message);
				await socket.SendAsync(new ArraySegment<byte>(buffer), WebSocketMessageType.Text, true, CancellationToken.None);
			}
		}
	}
}
