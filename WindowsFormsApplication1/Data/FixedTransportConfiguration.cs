using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace WindowsFormsApplication1.Data
{
    internal static class FixedTransportConfiguration
    {
        internal static (string key, string installation) Load()
        {
            string carpeta = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "GeneradorEtiquetas");
            return Load(carpeta, AppDomain.CurrentDomain.BaseDirectory);
        }

        internal static (string key, string installation) Load(string carpeta, string carpetaPrograma)
        {
            string configuracion = Path.Combine(carpeta, "conexion-fija.json");
            try
            {
                if (File.Exists(configuracion))
                    return LeerConfiguracion(configuracion);

                string portable = Path.Combine(carpetaPrograma, "pti-clave-fija.txt");
                if (!File.Exists(portable))
                    return (null, null);

                string clave = File.ReadAllText(portable).Trim();
                if (CryptoSyncHelper.ParseHexKey(clave) == null)
                    return (null, null);

                string instalacion = Guid.NewGuid().ToString("D");
                string anterior = Path.Combine(carpeta, "conexion-web.json");
                if (File.Exists(anterior))
                {
                    var datosAnteriores = JObject.Parse(File.ReadAllText(anterior));
                    if (Guid.TryParseExact((string)datosAnteriores["Instalacion"], "D", out var uuidAnterior))
                        instalacion = uuidAnterior.ToString("D");
                }

                Directory.CreateDirectory(carpeta);
                string temporal = Path.Combine(carpeta, Path.GetRandomFileName());
                try
                {
                    var datos = new JObject {
                        ["Instalacion"] = instalacion,
                        ["ClaveProtegida"] = CryptoSyncHelper.ProtectSecret(clave),
                    };
                    File.WriteAllText(temporal, datos.ToString(Formatting.None), Encoding.UTF8);
                    File.Move(temporal, configuracion);
                }
                catch (IOException) when (File.Exists(configuracion))
                {
                    return LeerConfiguracion(configuracion);
                }
                finally
                {
                    File.Delete(temporal);
                }

                return (clave, instalacion);
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException ||
                error is CryptographicException || error is JsonException || error is FormatException ||
                error is ArgumentException)
            {
                System.Diagnostics.Debug.WriteLine("[PTI] La conexión guardada no está disponible. Se mantiene el catálogo local.");
                return (null, null);
            }
        }

        private static (string key, string installation) LeerConfiguracion(string configuracion)
        {
            var datos = JObject.Parse(File.ReadAllText(configuracion));
            string clave = CryptoSyncHelper.UnprotectSecret((string)datos["ClaveProtegida"]);
            if (CryptoSyncHelper.ParseHexKey(clave) == null ||
                !Guid.TryParseExact((string)datos["Instalacion"], "D", out var instalacion))
                return (null, null);

            return (clave, instalacion.ToString("D"));
        }
    }
}
