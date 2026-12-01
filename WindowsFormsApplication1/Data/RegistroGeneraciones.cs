using System;
using System.Collections.Generic;
using System.Data;
using System.Data.SQLite;
using System.Globalization;
using System.IO;

namespace WindowsFormsApplication1.Data
{
    internal sealed class RegistroGeneraciones
    {
        private readonly string _conexion;
        private readonly string _instalacion;

        public RegistroGeneraciones(Guid instalacion, string carpeta)
        {
            _instalacion = instalacion.ToString("D");
            Directory.CreateDirectory(carpeta);
            // Las restauraciones del catálogo no afectan a las etiquetas pendientes de reportar.
            _conexion = new SQLiteConnectionStringBuilder
            {
                DataSource = Path.Combine(carpeta, "actividad_etiquetas.db"),
                Version = 3,
                DefaultTimeout = 2
            }.ToString();
            using (var conexion = new SQLiteConnection(_conexion))
            {
                conexion.Open();
                using (var comando = new SQLiteCommand(@"
                    CREATE TABLE IF NOT EXISTS GeneracionesPendientes (
                        id TEXT PRIMARY KEY,
                        instalacion TEXT NOT NULL,
                        modulo TEXT NOT NULL,
                        fecha TEXT NOT NULL
                    )", conexion))
                {
                    comando.ExecuteNonQuery();
                }
            }
        }

        public void Guardar(string modulo)
        {
            using (var conexion = new SQLiteConnection(_conexion))
            {
                conexion.Open();
                using (var comando = new SQLiteCommand(@"
                    INSERT INTO GeneracionesPendientes (id, instalacion, modulo, fecha)
                    VALUES (@id, @instalacion, @modulo, @fecha)", conexion))
                {
                    comando.Parameters.AddWithValue("@id", Guid.NewGuid().ToString("D"));
                    comando.Parameters.AddWithValue("@instalacion", _instalacion);
                    comando.Parameters.AddWithValue("@modulo", modulo);
                    comando.Parameters.AddWithValue("@fecha", DateTime.UtcNow.ToString("O", CultureInfo.InvariantCulture));
                    comando.ExecuteNonQuery();
                }
            }
        }

        public List<GeneracionPendiente> LeerPendientes()
        {
            var pendientes = new List<GeneracionPendiente>();
            using (var conexion = new SQLiteConnection(_conexion))
            {
                conexion.Open();
                using (var comando = new SQLiteCommand(@"
                    SELECT id, modulo, fecha FROM GeneracionesPendientes
                    WHERE instalacion = @instalacion ORDER BY rowid LIMIT 100", conexion))
                {
                    comando.Parameters.AddWithValue("@instalacion", _instalacion);
                    using (var lector = comando.ExecuteReader())
                    {
                        while (lector.Read())
                            pendientes.Add(new GeneracionPendiente(lector.GetString(0), lector.GetString(1), lector.GetString(2)));
                    }
                }
            }
            return pendientes;
        }

        public void Confirmar(IEnumerable<string> ids)
        {
            using (var conexion = new SQLiteConnection(_conexion))
            {
                conexion.Open();
                using (var transaccion = conexion.BeginTransaction())
                using (var comando = new SQLiteCommand(
                    "DELETE FROM GeneracionesPendientes WHERE instalacion = @instalacion AND id = @id", conexion, transaccion))
                {
                    comando.Parameters.AddWithValue("@instalacion", _instalacion);
                    var idActual = comando.Parameters.Add("@id", DbType.String);
                    foreach (string id in ids)
                    {
                        idActual.Value = id;
                        comando.ExecuteNonQuery();
                    }
                    transaccion.Commit();
                }
            }
        }
    }

    internal sealed class GeneracionPendiente
    {
        public GeneracionPendiente(string id, string modulo, string fecha)
        {
            Id = id;
            Modulo = modulo;
            Fecha = fecha;
        }

        public string Id { get; }
        public string Modulo { get; }
        public string Fecha { get; }
    }

    internal sealed class RespuestaInstalacion
    {
        public Dictionary<string, long> Revisiones { get; set; }
        public string[] GeneracionesRecibidas { get; set; }
    }
}
