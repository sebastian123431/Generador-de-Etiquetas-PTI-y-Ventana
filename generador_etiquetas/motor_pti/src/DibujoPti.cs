using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using LabelKit_2022;
using LabelKit_PLU_2022;

namespace MotorPti
{
    // Coordenadas de frm_generador.DibujarEtiquetaPTI del generador de escritorio.
    internal static class DibujoPti
    {
        // En GRANEL o BWR (omitir_codigo_bolsa=true) se omite el bloque del PLU y la bolsa.
        private static bool IncluyeCodigoBolsaPti(string embalaje, bool omitirCodigoBolsa = false)
        {
            return !omitirCodigoBolsa
                && !string.Equals(embalaje, "GRANEL", StringComparison.OrdinalIgnoreCase)
                && !string.Equals(embalaje, "BWR", StringComparison.OrdinalIgnoreCase);
        }

        public static Bitmap DibujarEtiquetaPTI(
            string gs1, string gs1Legible, string especie, string variedad, string peso,
            string ubicacion, string csg, long? csp, string sdp, string calibre, string embalaje,
            string ggn, string gln, string fechaLote, string fechaPTI, string codigoBolsa,
            string tituloPlu, string voice, bool omitirCodigoBolsa = false, bool esGs1 = true)
        {
            // Validaciones seguras para evitar excepciones en generadores de código de barras y corte de voice code
            if (string.IsNullOrWhiteSpace(gs1))
            {
                gs1 = "010000000000000013000000100";
            }
            if (string.IsNullOrWhiteSpace(codigoBolsa))
            {
                codigoBolsa = "0000000000000";
            }
            voice = (voice ?? string.Empty).Trim();
            if (voice.Length < 4)
            {
                voice = voice.PadRight(4, '0');
            }

            const int escala = 2;
            const int dpi = 203;
            const int izquierda = 9;
            const int derecha = 623;
            const int ancho = derecha - izquierda;
            const int barrasY = 8;
            const int altoBarras = 60;
            const int tablaY = 188;
            const int sizeY = 271;
            const int panelDerecho = 480;
            const int anchoPanelDerecho = derecha - panelDerecho;
            const int fechaY = 355;
            const int altoFecha = 32;
            const int voiceY = 390;
            const int altoVoice = 65;
            const float grosorLinea = 1.5f;

            // Al duplicar los pixeles y los DPI se mantiene el formato físico de 80 x 65 mm.
            var imagen = new Bitmap(640 * escala, 520 * escala, PixelFormat.Format32bppArgb);
            imagen.SetResolution(dpi * escala, dpi * escala);

            try
            {
                using (Graphics gr = Graphics.FromImage(imagen))
                using (var fuente = new FontFamily("Arial"))
                using (var formato = StringFormat.GenericTypographic)
                {
                    gr.Clear(Color.White);
                    gr.PageUnit = GraphicsUnit.Pixel;
                    gr.ScaleTransform(escala, escala);
                    gr.InterpolationMode = InterpolationMode.NearestNeighbor;
                    gr.PixelOffsetMode = PixelOffsetMode.Half;
                    formato.FormatFlags |= StringFormatFlags.NoWrap;

                    void Texto(string texto, RectangleF caja, float tamano,
                        FontStyle estilo = FontStyle.Bold, StringAlignment alineacion = StringAlignment.Center,
                        Brush pincel = null, bool alinearAbajo = false, bool ocuparAncho = false)
                    {
                        if (string.IsNullOrWhiteSpace(texto)) return;

                        using (var trazo = new GraphicsPath())
                        {
                            trazo.AddString(texto, fuente, (int)estilo, tamano, PointF.Empty, formato);
                            RectangleF limites = trazo.GetBounds();
                            if (limites.Width == 0 || limites.Height == 0) return;

                            // Ajustar por el contorno real, incluidos acentos y descendentes.
                            float factorAncho = caja.Width / limites.Width;
                            float factorY = Math.Min(1f, caja.Height / limites.Height);
                            if (!ocuparAncho) factorY = Math.Min(factorY, factorAncho);
                            float factorX = ocuparAncho ? factorAncho : factorY;
                            float sobrante = caja.Width - limites.Width * factorX;
                            float x = caja.X;
                            if (alineacion == StringAlignment.Center) x += sobrante / 2;
                            if (alineacion == StringAlignment.Far) x += sobrante;
                            float y = caja.Y + (caja.Height - limites.Height * factorY) * (alinearAbajo ? 1f : 0.5f);

                            using (var ajuste = new Matrix(factorX, 0, 0, factorY, x - limites.X * factorX, y - limites.Y * factorY))
                                trazo.Transform(ajuste);

                            gr.SmoothingMode = SmoothingMode.AntiAlias;
                            gr.FillPath(pincel ?? Brushes.Black, trazo);
                            gr.SmoothingMode = SmoothingMode.None;
                        }
                    }

                    using (var barras = (Bitmap)new BarcodeGenerator().DrawCode128(gr, gs1, 0, 0, gs1: esGs1))
                    {
                        RectangleF areaBarras = DibujarBarrasPTI(gr, barras, new Rectangle(55, barrasY, 508, altoBarras),
                            anchoMaximo: 576, escalaModulo: escala);
                        float anchoTextoGs1 = areaBarras.Width * 0.95f;
                        float textoGs1X = areaBarras.Left + (areaBarras.Width - anchoTextoGs1) / 2;
                        Texto(gs1Legible, new RectangleF(textoGs1X, areaBarras.Bottom + 3, anchoTextoGs1, 17), 25,
                            ocuparAncho: true);
                    }

                    Texto(especie, new RectangleF(izquierda, 89, ancho, 35), 36);
                    Texto(variedad, new RectangleF(izquierda, 123, ancho, 34), 33);
                    Texto("Net weight when packed: " + peso, new RectangleF(izquierda, 155, ancho, 32),
                        27, FontStyle.Regular);

                    int[] columnas = { izquierda, 97, 460, derecha };
                    int[] filas = { tablaY, 216, 243, sizeY };
                    foreach (int x in columnas)
                        gr.FillRectangle(Brushes.Black, x - grosorLinea / 2, tablaY, grosorLinea, sizeY - tablaY);
                    foreach (int y in filas)
                        gr.FillRectangle(Brushes.Black, izquierda, y - grosorLinea / 2, ancho, grosorLinea);

                    string[] etiquetas = { "Grower", "Packing", "SdP" };
                    string[] codigos = { "CSG:" + csg, "CSP:" + csp, "SdP: " + sdp };
                    for (int fila = 0; fila < etiquetas.Length; fila++)
                    {
                        int y = filas[fila] + 1;
                        int alto = filas[fila + 1] - y - 1;
                        Texto(etiquetas[fila], new RectangleF(16, y, 77, alto), 21,
                            FontStyle.Regular, StringAlignment.Near);
                        Texto(ubicacion, new RectangleF(107, y, 346, alto), 21,
                            alineacion: StringAlignment.Near);
                        Texto(codigos[fila], new RectangleF(467, y, 151, alto), 23,
                            alineacion: StringAlignment.Near);
                    }

                    gr.FillRectangle(Brushes.Black, izquierda, sizeY, 379, 55);
                    Texto("Size:" + calibre + " / " + embalaje, new RectangleF(15, sizeY, 366, 48), 36,
                        alineacion: StringAlignment.Near, pincel: Brushes.White);
                    Texto(ggn, new RectangleF(13, 324, 290, 30), 23, FontStyle.Regular, StringAlignment.Near);
                    Texto(gln, new RectangleF(13, 352, 290, 30), 23, FontStyle.Regular, StringAlignment.Near);
                    Texto("Produce of Chile", new RectangleF(15, 379, 295, 41), 34,
                        alineacion: StringAlignment.Near);
                    Texto("TREATED WITH SULFUR", new RectangleF(13, 416, 295, 21), 17,
                        alineacion: StringAlignment.Near);
                    Texto("DIOXIDE FOR FUNGICIDE USE", new RectangleF(13, 435, 295, 20), 17,
                        alineacion: StringAlignment.Near);

                    Texto(fechaLote, new RectangleF(394, sizeY, 224, 35), 32, alineacion: StringAlignment.Far);
                    Texto("Cat 1 / US #1", new RectangleF(473, 305, 145, 27), 23,
                        alineacion: StringAlignment.Far);
                    Texto("Pack Date", new RectangleF(panelDerecho, 330, anchoPanelDerecho, 25),
                        21, FontStyle.Regular);

                    gr.FillRectangle(Brushes.Black, panelDerecho, fechaY, anchoPanelDerecho, altoFecha);
                    gr.FillRectangle(Brushes.White, panelDerecho + grosorLinea, fechaY + grosorLinea,
                        anchoPanelDerecho - 2 * grosorLinea, altoFecha - 2 * grosorLinea);
                    Texto(fechaPTI, new RectangleF(panelDerecho + 2, fechaY + 1, anchoPanelDerecho - 4, altoFecha - 2), 24);

                    if (IncluyeCodigoBolsaPti(embalaje, omitirCodigoBolsa))
                    {
                        Texto(tituloPlu, new RectangleF(302, 324, 150, 25), 22, FontStyle.Regular);
                        using (var barras = (Bitmap)new BarcodeGenerator_PLU().DrawCode128(gr, codigoBolsa, 0, 0))
                        {
                            DibujarBarrasPTI(gr, barras, new Rectangle(323, 352, 101, 79), anchoMaximo: 145);
                        }
                        Texto(codigoBolsa, new RectangleF(304, 430, 145, 26), 22, FontStyle.Regular);
                    }

                    gr.FillRectangle(Brushes.Black, panelDerecho, voiceY, anchoPanelDerecho, altoVoice);
                    Texto(voice.Substring(0, 2), new RectangleF(488, voiceY, 49, altoVoice - 7), 43,
                        pincel: Brushes.White, alinearAbajo: true);
                    Texto(voice.Substring(2, 2), new RectangleF(539, voiceY, 76, altoVoice - 7), 65,
                        pincel: Brushes.White, alinearAbajo: true);

                    gr.FillRectangle(Brushes.Black, izquierda, 458, ancho, grosorLinea);
                    Texto("EXPORTED BY FRUTICOLA Y EXPORTADORA ATACAMA LIMITADA",
                        new RectangleF(izquierda, 460, ancho, 23), 17.5f);
                    Texto("Santiago  -  Chile  -  Phone:(56-2)25696000  -  Email:atc@atacamagrapes.cl",
                        new RectangleF(izquierda, 482, ancho, 22), 16);
                }

                return imagen;
            }
            catch
            {
                imagen.Dispose();
                throw;
            }
        }

        private static RectangleF DibujarBarrasPTI(Graphics gr, Bitmap barras, RectangleF destino, int anchoMaximo, int escalaModulo = 1)
        {
            // El codificador deja márgenes blancos variables. La plantilla reserva sus propios márgenes.
            int y = barras.Height / 2;
            int primera = 0;
            int ultima = barras.Width - 1;
            while (primera < ultima && barras.GetPixel(primera, y).R != 0)
                primera++;
            while (ultima > primera && barras.GetPixel(ultima, y).R != 0)
                ultima--;

            int anchoBarras = ultima - primera + 1;

            // El primer trazo negro de Code 128 mide dos módulos en los juegos B y C.
            int finInicio = primera;
            while (finInicio <= ultima && barras.GetPixel(finInicio, y).R == 0)
                finInicio++;
            int pixelesPorModulo = (finInicio - primera) / 2;
            if (pixelesPorModulo > 0)
            {
                // La barra superior aprovecha los puntos enteros del PNG a 406 DPI.
                // Así un GS1 más largo no tiene que reducirse a la mitad para caber.
                int modulos = anchoBarras / pixelesPorModulo;
                int puntosPorModulo = Math.Max(1, (int)Math.Round(destino.Width * escalaModulo / modulos));
                int maximoPorModulo = anchoMaximo * escalaModulo / modulos;
                float anchoAjustado = modulos * Math.Min(puntosPorModulo, maximoPorModulo) / (float)escalaModulo;
                if (anchoAjustado > 0)
                {
                    int desplazamiento = (int)((destino.Width - anchoAjustado) * escalaModulo / 2);
                    destino.X += desplazamiento / (float)escalaModulo;
                    destino.Width = anchoAjustado;
                }
            }

            gr.DrawImage(barras, destino, new RectangleF(primera, 0, anchoBarras, barras.Height), GraphicsUnit.Pixel);
            return destino;
        }
    }
}
