using System;
using Newtonsoft.Json;

namespace WindowsFormsApplication1.Data
{
    internal sealed class PaginaMensajesCatalogo
    {
        public int Pagina { get; set; }
        public bool Anterior { get; set; }
        public bool Siguiente { get; set; }
        [JsonProperty("sin_leer")]
        public int SinLeer { get; set; }
        public MensajeCatalogo[] Mensajes { get; set; }
    }

    internal sealed class MensajeCatalogo
    {
        public long Id { get; set; }
        public string Asunto { get; set; }
        public string Cuerpo { get; set; }
        public string Detalle { get; set; }
        public string Modulo { get; set; }
        public DateTimeOffset Fecha { get; set; }
        public bool Leido { get; set; } = true;

        public string Titulo => string.IsNullOrWhiteSpace(Asunto) ? Modulo : Asunto;
        public string Texto => Cuerpo ?? Detalle;
        public string Referencia => $"{Modulo} · {Fecha:dd/MM/yyyy HH:mm}";

        public override string ToString() => Titulo;
    }
}
