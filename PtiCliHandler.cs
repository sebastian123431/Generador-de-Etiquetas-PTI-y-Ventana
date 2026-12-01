using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Text;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace WindowsFormsApplication1
{
    /// <summary>
    /// Manejador de línea de comandos para renderizado desatendido (headless) de etiquetas PTI.
    /// Ejecuta DibujarEtiquetaPTI sin requerir inicialización de formularios ni base de datos local.
    /// </summary>
    public static class PtiCliHandler
    {
        public const int EXIT_SUCCESS = 0;
        public const int EXIT_ARG_ERROR = 1;
        public const int EXIT_JSON_ERROR = 2;
        public const int EXIT_RENDER_ERROR = 3;
        public const int EXIT_IO_ERROR = 4;

        public static int Execute(string[] args)
        {
            if (args == null || args.Length == 0)
            {
                return EXIT_ARG_ERROR;
            }

            string command = args[0];

            if (command.Equals("--ping", StringComparison.OrdinalIgnoreCase))
            {
                Console.WriteLine("{\"status\":\"pong\"}");
                return EXIT_SUCCESS;
            }

            if (command.Equals("--version", StringComparison.OrdinalIgnoreCase))
            {
                Console.WriteLine("{\"version\":\"1.0.0\",\"engine\":\"PTI-CSharp\"}");
                return EXIT_SUCCESS;
            }

            if (!command.Equals("--render-pti", StringComparison.OrdinalIgnoreCase))
            {
                Console.Error.WriteLine("Error: Comando desconocido '{0}'. Use --render-pti <json_input_or_file> <output_png>", command);
                return EXIT_ARG_ERROR;
            }

            if (args.Length < 3)
            {
                Console.Error.WriteLine("Error: Argumentos insuficientes. Uso: --render-pti <json_input_or_file> <output_png>");
                return EXIT_ARG_ERROR;
            }

            string jsonSource = args[1];
            string outputPngPath = args[2];

            if (string.IsNullOrWhiteSpace(jsonSource) || string.IsNullOrWhiteSpace(outputPngPath))
            {
                Console.Error.WriteLine("Error: La ruta o contenido JSON y la ruta de salida no pueden estar vacíos.");
                return EXIT_ARG_ERROR;
            }

            // 1. Obtener contenido JSON (archivo o string directo)
            string jsonContent;
            try
            {
                if (File.Exists(jsonSource))
                {
                    jsonContent = File.ReadAllText(jsonSource, Encoding.UTF8);
                }
                else if (jsonSource.TrimStart().StartsWith("{") || jsonSource.TrimStart().StartsWith("["))
                {
                    jsonContent = jsonSource;
                }
                else if (jsonSource.EndsWith(".json", StringComparison.OrdinalIgnoreCase))
                {
                    // Parece una ruta pero el archivo no existe
                    Console.Error.WriteLine("Error IO: Archivo JSON no encontrado: {0}", jsonSource);
                    return EXIT_IO_ERROR;
                }
                else
                {
                    jsonContent = jsonSource;
                }
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException)
            {
                Console.Error.WriteLine("Error IO al leer archivo JSON de entrada: {0}", ex.Message);
                return EXIT_IO_ERROR;
            }

            // 2. Parsear JSON
            JObject root;
            try
            {
                root = JObject.Parse(jsonContent);
            }
            catch (JsonException ex)
            {
                Console.Error.WriteLine("Error JSON: Falló la deserialización: {0}", ex.Message);
                return EXIT_JSON_ERROR;
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("Error inesperado al parsear JSON: {0}", ex.Message);
                return EXIT_JSON_ERROR;
            }

            // 3. Mapear parámetros a los 18 argumentos de DibujarEtiquetaPTI
            string gs1;
            string gs1Legible;
            string especie;
            string variedad;
            string peso;
            string ubicacion;
            string csg;
            long? csp;
            string sdp;
            string calibre;
            string embalaje;
            string ggn;
            string gln;
            string fechaLote;
            string fechaPTI;
            string codigoBolsa;
            string tituloPlu;
            string voice;

            try
            {
                string gtin = GetString(root, "gtin", "GTIN");
                string lote = GetString(root, "lote", "Lote");
                string linea = GetString(root, "linea", "Linea");
                string fechaAgricola = GetString(root, "fecha_agricola", "fechaAgricola", "FechaAgricola");
                string fechaYYMMDD = GetString(root, "fecha_yymmdd", "fechaYYMMDD", "FechaYYMMDD");
                string lot = GetString(root, "lot", "LOT");

                csg = GetString(root, "csg", "CSG");
                string varInterno = GetString(root, "var_interno", "varInterno", "VarInterno");
                if (string.IsNullOrEmpty(lot))
                {
                    lot = $"{csg}{varInterno}{lote}".Trim();
                }

                gs1 = GetString(root, "gs1", "GS1");
                if (string.IsNullOrEmpty(gs1) && !string.IsNullOrEmpty(gtin))
                {
                    gs1 = $"01{gtin}13{fechaYYMMDD}10{lot}";
                }

                gs1Legible = GetString(root, "gs1_legible", "gs1Legible", "Gs1Legible");
                if (string.IsNullOrEmpty(gs1Legible) && !string.IsNullOrEmpty(gtin))
                {
                    gs1Legible = $"(01){gtin}(13){fechaYYMMDD}(10){lot}";
                }

                especie = GetString(root, "especie", "Especie");
                variedad = GetString(root, "variedad", "variedad_imprime", "variedadImprime", "Variedad");
                peso = GetString(root, "peso", "Peso");
                ubicacion = GetString(root, "ubicacion", "location", "Ubicacion");
                csp = GetLong(root, "csp", "CSP");
                sdp = GetString(root, "sdp", "SDP");
                calibre = GetString(root, "calibre", "Calibre");
                embalaje = GetString(root, "embalaje", "tipo_embalaje", "tipoEmbalaje", "Embalaje");
                if (string.IsNullOrEmpty(embalaje))
                {
                    embalaje = "CLAMSHELL";
                }

                ggn = GetString(root, "ggn", "GGN");
                gln = GetString(root, "gln", "GLN");

                fechaLote = GetString(root, "fecha_lote", "fechaLote", "FechaLote");
                if (string.IsNullOrEmpty(fechaLote) && !string.IsNullOrEmpty(fechaAgricola))
                {
                    fechaLote = $"{fechaAgricola} / {lote}{linea}".Trim();
                }

                fechaPTI = GetString(root, "fecha_pti", "fechaPTI", "pack_date", "packDate", "FechaPTI");
                codigoBolsa = GetString(root, "codigo_bolsa", "codigoBolsa", "cod_bolsa", "CodigoBolsa");
                if (string.IsNullOrEmpty(codigoBolsa))
                {
                    codigoBolsa = "0000000000000";
                }

                tituloPlu = GetString(root, "titulo_plu", "tituloPlu", "TituloPlu");
                string rawPlu = GetString(root, "plu", "PLU");
                if (string.IsNullOrEmpty(tituloPlu) && !string.IsNullOrEmpty(rawPlu))
                {
                    tituloPlu = rawPlu.StartsWith("PLU", StringComparison.OrdinalIgnoreCase) ? rawPlu : "PLU # " + rawPlu;
                }

                voice = GetString(root, "voice", "voice_pick", "voicePick", "Voice");
                if (string.IsNullOrEmpty(voice))
                {
                    if (!string.IsNullOrEmpty(gtin) && !string.IsNullOrEmpty(lot))
                    {
                        try
                        {
                            voice = frm_generadorVentana.VoiceCodesinFecha.Compute(gtin, lot, null);
                        }
                        catch
                        {
                            voice = "0000";
                        }
                    }
                    else
                    {
                        voice = "0000";
                    }
                }
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("Error procesando campos JSON: {0}", ex.Message);
                return EXIT_JSON_ERROR;
            }

            // 4. Renderizar Etiqueta PTI con el motor C# GDI+
            Bitmap labelBitmap;
            try
            {
                labelBitmap = frm_generador.DibujarEtiquetaPTI(
                    gs1,
                    gs1Legible,
                    especie,
                    variedad,
                    peso,
                    ubicacion,
                    csg,
                    csp,
                    sdp,
                    calibre,
                    embalaje,
                    ggn,
                    gln,
                    fechaLote,
                    fechaPTI,
                    codigoBolsa,
                    tituloPlu,
                    voice,
                    mostrarCodigoBolsa: root["omitir_codigo_bolsa"]?.Value<bool>() != true,
                    esGs1: root["es_gs1"]?.Value<bool>() != false
                );
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("Error Render C#: Excepción en DibujarEtiquetaPTI: {0}\n{1}", ex.Message, ex.StackTrace);
                return EXIT_RENDER_ERROR;
            }

            // 5. Guardar PNG de salida
            try
            {
                using (labelBitmap)
                {
                    string directory = Path.GetDirectoryName(Path.GetFullPath(outputPngPath));
                    if (!string.IsNullOrEmpty(directory) && !Directory.Exists(directory))
                    {
                        Directory.CreateDirectory(directory);
                    }

                    // Guardar como PNG oficial
                    labelBitmap.Save(outputPngPath, ImageFormat.Png);
                }

                var successInfo = new
                {
                    status = "ok",
                    output = outputPngPath,
                    width = 1280,
                    height = 1040,
                    dpi = 406
                };
                Console.WriteLine(JsonConvert.SerializeObject(successInfo));
                return EXIT_SUCCESS;
            }
            catch (Exception ex) when (ex is IOException || ex is UnauthorizedAccessException || ex is System.Runtime.InteropServices.ExternalException)
            {
                Console.Error.WriteLine("Error IO al guardar imagen PNG de salida '{0}': {1}", outputPngPath, ex.Message);
                return EXIT_IO_ERROR;
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("Error inesperado al guardar imagen PNG: {0}", ex.Message);
                return EXIT_RENDER_ERROR;
            }
        }

        private static string GetString(JObject obj, params string[] propertyNames)
        {
            if (obj == null) return string.Empty;

            foreach (var name in propertyNames)
            {
                JToken token = obj[name];
                if (token == null)
                {
                    // Búsqueda case-insensitive
                    foreach (var prop in obj.Properties())
                    {
                        if (prop.Name.Equals(name, StringComparison.OrdinalIgnoreCase))
                        {
                            token = prop.Value;
                            break;
                        }
                    }
                }

                if (token != null && token.Type != JTokenType.Null)
                {
                    return token.ToString().Trim();
                }
            }
            return string.Empty;
        }

        private static long? GetLong(JObject obj, params string[] propertyNames)
        {
            string value = GetString(obj, propertyNames);
            if (long.TryParse(value, out long result))
            {
                return result;
            }
            return null;
        }
    }
}
