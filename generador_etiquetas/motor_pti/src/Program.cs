using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Web.Script.Serialization;

namespace MotorPti
{
    internal static class Program
    {
        private static int Main(string[] args)
        {
            if (args.Length == 1 && args[0] == "--ping")
            {
                Console.WriteLine("pong");
                return 0;
            }

            if (args.Length != 3 || (args[0] != "--render-pti" && args[0] != "--render-ventana-uva"
                && args[0] != "--render-ventana-citrico"))
            {
                Console.Error.WriteLine("Uso: MotorPti.exe <--render-pti | --render-ventana-uva | --render-ventana-citrico> datos.json etiqueta.png");
                return 1;
            }

            try
            {
                var datos = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(args[1]));
                string Leer(string campo) => datos.TryGetValue(campo, out object valor)
                    ? Convert.ToString(valor, CultureInfo.InvariantCulture)
                    : string.Empty;

                using (var etiqueta = args[0] == "--render-pti"
                    ? DibujarPti(Leer)
                    : DibujarVentana(Leer, args[0] == "--render-ventana-citrico"))
                {
                    etiqueta.Save(args[2], ImageFormat.Png);
                }
                return 0;
            }
            catch (Exception error)
            {
                Console.Error.WriteLine(error.Message);
                return 2;
            }
        }

        private static Bitmap DibujarPti(Func<string, string> leer)
        {
            long? csp = long.TryParse(leer("csp"), NumberStyles.Integer, CultureInfo.InvariantCulture, out long numero)
                ? numero
                : (long?)null;
            bool omitirCodigoBolsa = string.Equals(leer("omitir_codigo_bolsa"), "True", StringComparison.OrdinalIgnoreCase)
                || string.Equals(leer("omitir_codigo_bolsa"), "1", StringComparison.OrdinalIgnoreCase);

            return DibujoPti.DibujarEtiquetaPTI(
                leer("gs1"), leer("gs1_legible"), leer("especie"), leer("variedad"), leer("peso"),
                leer("ubicacion"), leer("csg"), csp, leer("sdp"), leer("calibre"), leer("embalaje"),
                leer("ggn"), leer("gln"), leer("fecha_lote"), leer("fecha_pti"), leer("codigo_bolsa"),
                leer("titulo_plu"), leer("voice"), omitirCodigoBolsa,
                esGs1: !string.Equals(leer("es_gs1"), "False", StringComparison.OrdinalIgnoreCase));
        }

        private static Bitmap DibujarVentana(Func<string, string> leer, bool citrico)
        {
            return DibujoVentana.Dibujar(new DatosVentana
            {
                Recibidor = leer("recibidor"),
                Calibre = leer("calibre"),
                CantidadCajas = leer("cantidad_cajas"),
                TipoEmbalaje = leer("tipo_embalaje"),
                FechaAgricola = leer("fecha_agricola"),
                Lote = leer("lote"),
                Linea = leer("linea"),
                Csg = leer("csg"),
                Csp = leer("csp"),
                Sdp = leer("sdp"),
                UbicacionPacking = leer("location_packing"),
                UbicacionProductor = leer("location_productor"),
                UbicacionSdp = leer("location_sdp"),
                VariedadImprime = leer("variedad_imprime").Trim(),
                OpcionVariedad = (leer("variedad_codigo") + " " + leer("variedad_imprime")).Trim(),
                NumeroInterno = leer("numero_interno"),
            }, citrico);
        }
    }
}
