using System;
using System.Windows.Forms;

namespace WindowsFormsApplication1.Data
{
    internal static class SeleccionCatalogo
    {
        internal static void Recargar(bool conservar, ComboBox control, Action cargar)
        {
            object anterior = conservar ? control.SelectedValue : null;
            cargar();
            if (anterior != null && control.DataSource != null)
                control.SelectedValue = anterior;
        }
    }

    public class Item
    {
        public string Name { get; set; }
        public int Value { get; set; }

        // =========================================================
        // Compatibilidad
        // ---------------------------------------------------------
        // En el proyecto existen pantallas que esperan propiedades
        // "Dato" e "Id" (DisplayMember/ValueMember), mientras que
        // otros formularios usan "Name"/"Value".
        // Estas propiedades son alias para no romper código existente.
        // =========================================================
        public string Dato
        {
            get => Name;
            set => Name = value;
        }

        public int Id
        {
            get => Value;
            set => Value = value;
        }

        public Item(string name, int value)
        {
            Name = name;
            Value = value;
        }

        // Constructor vacío para binding/serialización si se requiere
        public Item() { }

        public override string ToString()
        {
            return Name;
        }
    }

    public sealed class VariedadImprimeItem : Item
    {
        public string Codigo { get; }
        public string Opcion => (Codigo + " " + Dato).Trim();

        public VariedadImprimeItem(string dato, int id, string codigo) : base(dato, id)
        {
            Codigo = codigo;
        }
    }

}
