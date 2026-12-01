using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows.Forms;
using WindowsFormsApplication1.Data;

namespace WindowsFormsApplication1
{
    static class Program
    {
        /// <summary>
        ///  The main entry point for the application.
        /// </summary>
        [STAThread]
        static int Main(string[] args)
        {
            if (args != null && args.Length > 0)
            {
                return PtiCliHandler.Execute(args);
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            _ = DatabaseManager.Instance;
            HttpSyncClient sincronizacion;
            try
            {
                sincronizacion = HttpSyncClient.Instance;
            }
            catch (InvalidOperationException error)
            {
                MessageBox.Show(error.Message, "Configuración de sincronización", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }

            using (var seguimiento = new SeguimientoActualizacionesEtiquetas())
            {
                DialogResult result = DialogResult.OK;
                if (!HttpSyncClient.Instance.TieneCatalogoLocal)
                {
                    using (var syncForm = new frm_Sincronizacion(seguimiento))
                        result = syncForm.ShowDialog();
                }
                // Si el usuario cancela o hay error, continuar con datos locales
                if (result == DialogResult.OK || result == DialogResult.Cancel)
                {
                    using (var principal = new Principal(seguimiento))
                    {
                        var notificaciones = WebSocketClient.Instance;
                        EventHandler<bool> alConectar = (sender, conectado) =>
                        {
                            if (conectado)
                                seguimiento.VerificarInmediato();
                        };
                        notificaciones.ConnectionStatusChanged += alConectar;
                        principal.Shown += async (sender, e) =>
                        {
                            seguimiento.Iniciar(principal.AvisarCambioCatalogoAsync);
                            var conectar = DatabaseManager.Instance.GetConfigValue("auto_conectar", "true");
                            if (string.Equals(conectar, "true", StringComparison.OrdinalIgnoreCase))
                                await notificaciones.ConnectAsync(sincronizacion.UrlNotificaciones, sincronizacion.TokenPublico);
                        };
                        Application.Run(principal);
                        notificaciones.ConnectionStatusChanged -= alConectar;
                        notificaciones.DisconnectAsync().GetAwaiter().GetResult();
                        seguimiento.FinalizarAsync().GetAwaiter().GetResult();
                    }
                }
            }

            return 0;
        }    
    }
}
