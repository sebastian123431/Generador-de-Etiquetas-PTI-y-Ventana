using System;
using System.Globalization;
using System.Text.RegularExpressions;

namespace WindowsFormsApplication1.Data
{
    internal static class FechaAgricola
    {
        internal static DateTime? Resolver(string codigo)
        {
            if (codigo == null || !Regex.IsMatch(codigo, @"\A[0-9]{4}\z"))
                return null;

            var inicio = DatabaseManager.Instance.GetConfigValue("temporada_activa_inicio");
            if (!int.TryParse(inicio, NumberStyles.None, CultureInfo.InvariantCulture, out int temporada)
                || temporada < 2000 || temporada > 2100)
                return null;

            int periodo = int.Parse(codigo.Substring(0, 2), CultureInfo.InvariantCulture);
            if (periodo < 1 || periodo > 7)
                return null;

            int dia = int.Parse(codigo.Substring(2, 2), CultureInfo.InvariantCulture);
            int mes = periodo <= 2 ? periodo + 10 : periodo - 2;
            int anio = periodo <= 2 ? temporada : temporada + 1;
            return dia >= 1 && dia <= DateTime.DaysInMonth(anio, mes) ? new DateTime(anio, mes, dia) : (DateTime?)null;
        }
    }
}
