using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using WindowsFormsApplication1.Data;

namespace MotorPti
{
    internal sealed class DatosVentana
    {
        public string Recibidor { get; set; }
        public string Calibre { get; set; }
        public string CantidadCajas { get; set; }
        public string TipoEmbalaje { get; set; }
        public string FechaAgricola { get; set; }
        public string Lote { get; set; }
        public string Linea { get; set; }
        public string Csg { get; set; }
        public string Csp { get; set; }
        public string Sdp { get; set; }
        public string UbicacionPacking { get; set; }
        public string UbicacionProductor { get; set; }
        public string UbicacionSdp { get; set; }
        public string VariedadImprime { get; set; }
        public string OpcionVariedad { get; set; }
        public string NumeroInterno { get; set; }
    }

    internal static class DibujoVentana
    {
        // Rutinas DibujaEtiquetaCOMPLETA de Ventana Uva y Ventana Cítrico, sin los controles WinForms.
        public static Bitmap Dibujar(DatosVentana datos, bool citrico)
        {
            var etiqueta = new Bitmap(1600, 800, PixelFormat.Format32bppArgb);
            try
            {
                using (var dibujo = Graphics.FromImage(etiqueta))
                {
                    dibujo.Clear(Color.White);
                    dibujo.SmoothingMode = SmoothingMode.AntiAlias;
                    if (citrico)
                        DibujarCitrico(dibujo, datos);
                    else
                        DibujarUva(dibujo, datos);

                    Centrar(dibujo, datos.Calibre, 190, 110, 350, 120, 20);
                    LabelDrawingHelper.DrawTextFitCentered(dibujo, datos.CantidadCajas, 190, 450, 350, 160, 24,
                        FontStyle.Regular, Color.Black, "Impact", GraphicsUnit.Point);
                    DibujarRecibidor(dibujo, datos.Recibidor);
                    Centrar(dibujo, "CSG " + datos.Csg, 831, 260, 180, 22, 12);
                    AlinearIzquierda(dibujo, "DATE: " + datos.FechaAgricola, 380, 95, 520, 34, 20);
                    AlinearIzquierda(dibujo, "LOTE: " + datos.Lote + (citrico ? "" : datos.Linea), 380, 145, 520, 34, 20);
                }
                return etiqueta;
            }
            catch
            {
                etiqueta.Dispose();
                throw;
            }
        }

        private static void DibujarUva(Graphics dibujo, DatosVentana datos)
        {
            bool tieneSdp = !string.IsNullOrWhiteSpace(datos.Sdp);
            DibujarLineasOrigen(dibujo, 201, tieneSdp);
            if (tieneSdp)
            {
                Centrar(dibujo, datos.UbicacionSdp, 563, 315, 335, 17, 10);
                Centrar(dibujo, "SdP " + datos.Sdp, 831, 310, 180, 22, 11);
            }

            var rectangulo = new RectangleF(1060, 40, 440, 230);
            LabelDrawingHelper.DrawTextFitBox(dibujo, datos.VariedadImprime, rectangulo, 80, 20, FontStyle.Bold,
                Color.Black, StringAlignment.Center, StringAlignment.Center, "arial", GraphicsUnit.Point);
            if (datos.VariedadImprime.IndexOf("Unknown Variety", StringComparison.OrdinalIgnoreCase) < 0
                && (datos.OpcionVariedad == "06 Black Seedless" || datos.OpcionVariedad == "10 T Seedless"
                    || datos.OpcionVariedad == "00 Green Seedless" || datos.OpcionVariedad == "00 Red Seedless"))
            {
                Centrar(dibujo, "''Unknown Variety''", 1280, 290, 440, 30, 18);
            }

            Centrar(dibujo, "CSP " + datos.Csp, 831, 210, 180, 22, 12);
            Centrar(dibujo, datos.UbicacionPacking, 563, 215, 335, 17, 10);
            Centrar(dibujo, datos.UbicacionProductor, 563, 265, 335, 17, 10);
            AlinearIzquierda(dibujo, "INNER PACK: ", 380, 45, 300, 34, 20);
            AlinearIzquierda(dibujo, datos.TipoEmbalaje, 685, 36, 370, 44, 18);
        }

        private static void DibujarCitrico(Graphics dibujo, DatosVentana datos)
        {
            string ubicacion = string.IsNullOrWhiteSpace(datos.UbicacionProductor) ? "ELQUI, COQUIMBO" : datos.UbicacionProductor;
            // La cuadrícula original de Cítrico se dibuja en píxeles enteros.
            dibujo.SmoothingMode = SmoothingMode.None;
            DibujarLineasOrigen(dibujo, 211, true);
            dibujo.SmoothingMode = SmoothingMode.AntiAlias;
            using (var formato = new StringFormat { Alignment = StringAlignment.Center })
            using (var fuenteCabecera = new Font("arial", 22, FontStyle.Regular))
            {
                dibujo.DrawString("Province and Township", fuenteCabecera, Brushes.Black, new Point(570, 215), formato);
                dibujo.DrawString("Code", fuenteCabecera, Brushes.Black, new Point(830, 215), formato);
                if (!string.IsNullOrWhiteSpace(datos.NumeroInterno))
                {
                    using (var fuenteNumero = new Font("arial", 160, FontStyle.Bold))
                        dibujo.DrawString(datos.NumeroInterno, fuenteNumero, Brushes.Black, new Point(1400, 120), formato);
                }
            }

            Centrar(dibujo, "CSP " + datos.Csp, 831, 310, 180, 22, 12);
            Centrar(dibujo, ubicacion, 563, 265, 335, 17, 10);
            Centrar(dibujo, ubicacion, 563, 315, 335, 17, 10);
            AlinearIzquierda(dibujo, "INNER PACK: " + datos.TipoEmbalaje, 380, 45, 650, 34, 18);
        }

        private static void DibujarLineasOrigen(Graphics dibujo, int inicio, bool terceraFila)
        {
            dibujo.FillRectangle(Brushes.Black, 391, inicio, 537, 2);
            dibujo.FillRectangle(Brushes.Black, 391, 251, 537, 2);
            dibujo.FillRectangle(Brushes.Black, 391, 301, 537, 2);
            if (terceraFila)
                dibujo.FillRectangle(Brushes.Black, 391, 351, 537, 2);

            foreach (int columna in new[] { 391, 736, 926 })
            {
                int fin = inicio == 211 ? 353 : 303;
                dibujo.FillRectangle(Brushes.Black, columna, inicio, 2, fin - inicio);
                if (inicio == 201 && terceraFila)
                    dibujo.FillRectangle(Brushes.Black, columna, 304, 2, 49);
            }
        }

        private static void DibujarRecibidor(Graphics dibujo, string recibidor)
        {
            string[] lineas = LabelDrawingHelper.SplitIntoLines(recibidor, maxLines: 3);
            switch (lineas.Length)
            {
                case 1:
                    Centrar(dibujo, lineas[0], 670, 550, 480, 60, 20);
                    break;
                case 2:
                    Centrar(dibujo, lineas[0], 670, 480, 480, 54, 18);
                    Centrar(dibujo, lineas[1], 670, 580, 480, 54, 18);
                    break;
                case 3:
                    Centrar(dibujo, lineas[0], 670, 450, 480, 48, 16);
                    Centrar(dibujo, lineas[1], 670, 550, 480, 48, 16);
                    Centrar(dibujo, lineas[2], 670, 650, 480, 48, 16);
                    break;
            }
        }

        private static void Centrar(Graphics dibujo, string texto, float x, float y, float ancho, float maximo, float minimo)
        {
            LabelDrawingHelper.DrawTextFitCentered(dibujo, texto, x, y, ancho, maximo, minimo,
                FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
        }

        private static void AlinearIzquierda(Graphics dibujo, string texto, float x, float y, float ancho, float maximo, float minimo)
        {
            LabelDrawingHelper.DrawTextFitNear(dibujo, texto, x, y, ancho, maximo, minimo,
                FontStyle.Bold, Color.Black, "arial", GraphicsUnit.Point);
        }
    }
}
