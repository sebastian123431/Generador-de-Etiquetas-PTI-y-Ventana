using System;
using System.Drawing;
using System.Windows.Forms;

namespace WindowsFormsApplication1
{
    internal static class MarcaAplicacion
    {
        public static Icon Icono { get; } = CargarIcono(SystemInformation.IconSize);

        private static readonly Lazy<Bitmap> logo = new Lazy<Bitmap>(() =>
        {
            using (var icono = CargarIcono(new Size(128, 128)))
            {
                return icono.ToBitmap();
            }
        });

        public static Image Logo => logo.Value;

        private static Icon CargarIcono(Size tamano)
        {
            using (var recurso = typeof(MarcaAplicacion).Assembly.GetManifestResourceStream(
                "WindowsFormsApplication1.logo-pti.ico"))
            {
                return new Icon(recurso, tamano);
            }
        }
    }
}
