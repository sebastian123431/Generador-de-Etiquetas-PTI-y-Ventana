using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;

namespace WindowsFormsApplication1.Data
{
	/// <summary>
	/// Utilidades de dibujo y renderizado de etiquetas con soporte para auto-ajuste (auto-shrink)
	/// de fuentes para garantizar que ningún texto sobrepase los bordes de los cuadros y celdas.
	/// </summary>
	public static class LabelDrawingHelper
	{
		/// <summary>
		/// Dibuja texto centrado horizontalmente en centerX, reduciendo el tamaño de la fuente si supera maxWidth.
		/// </summary>
		public static void DrawTextFitCentered(
			Graphics gr,
			string text,
			float centerX,
			float y,
			float maxWidth,
			float maxSize,
			float minSize,
			FontStyle style,
			Color color,
			string fontName = "arial",
			GraphicsUnit unit = GraphicsUnit.Pixel)
		{
			if (gr == null || string.IsNullOrWhiteSpace(text)) return;
			string family = string.IsNullOrWhiteSpace(fontName) ? "arial" : fontName;

			using (var brush = new SolidBrush(color))
			using (var sf = new StringFormat
			{
				Alignment = StringAlignment.Center,
				LineAlignment = StringAlignment.Near,
				Trimming = StringTrimming.EllipsisCharacter,
				FormatFlags = StringFormatFlags.NoWrap
			})
			{
				for (float size = maxSize; size >= minSize; size -= 0.5f)
				{
					using (var f = new Font(family, size, style, unit))
					{
						SizeF measured = gr.MeasureString(text, f, 10000, sf);
						if (measured.Width <= maxWidth)
						{
							gr.DrawString(text, f, brush, new PointF(centerX, y), sf);
							return;
						}
					}
				}

				// Si llegó al mínimo permitido, dibujar con minSize y trimming sin salto de línea
				using (var f = new Font(family, minSize, style, unit))
				{
					RectangleF layoutRect = new RectangleF(centerX - (maxWidth / 2f), y, maxWidth, f.Height * 1.3f);
					gr.DrawString(text, f, brush, layoutRect, sf);
				}
			}
		}

		/// <summary>
		/// Dibuja texto alineado a la izquierda (Near) en x, reduciendo el tamaño de la fuente si supera maxWidth.
		/// </summary>
		public static void DrawTextFitNear(
			Graphics gr,
			string text,
			float x,
			float y,
			float maxWidth,
			float maxSize,
			float minSize,
			FontStyle style,
			Color color,
			string fontName = "arial",
			GraphicsUnit unit = GraphicsUnit.Pixel)
		{
			if (gr == null || string.IsNullOrWhiteSpace(text)) return;
			string family = string.IsNullOrWhiteSpace(fontName) ? "arial" : fontName;

			using (var brush = new SolidBrush(color))
			using (var sf = new StringFormat
			{
				Alignment = StringAlignment.Near,
				LineAlignment = StringAlignment.Near,
				Trimming = StringTrimming.EllipsisCharacter,
				FormatFlags = StringFormatFlags.NoWrap
			})
			{
				for (float size = maxSize; size >= minSize; size -= 0.5f)
				{
					using (var f = new Font(family, size, style, unit))
					{
						SizeF measured = gr.MeasureString(text, f, 10000, sf);
						if (measured.Width <= maxWidth)
						{
							gr.DrawString(text, f, brush, new PointF(x, y), sf);
							return;
						}
					}
				}

				using (var f = new Font(family, minSize, style, unit))
				{
					RectangleF layoutRect = new RectangleF(x, y, maxWidth, f.Height * 1.3f);
					gr.DrawString(text, f, brush, layoutRect, sf);
				}
			}
		}

		/// <summary>
		/// Dibuja texto alineado a la derecha (Far) terminando en rightX, reduciendo la fuente si supera maxWidth.
		/// </summary>
		public static void DrawTextFitFar(
			Graphics gr,
			string text,
			float rightX,
			float y,
			float maxWidth,
			float maxSize,
			float minSize,
			FontStyle style,
			Color color,
			string fontName = "arial",
			GraphicsUnit unit = GraphicsUnit.Pixel)
		{
			if (gr == null || string.IsNullOrWhiteSpace(text)) return;
			string family = string.IsNullOrWhiteSpace(fontName) ? "arial" : fontName;

			using (var brush = new SolidBrush(color))
			using (var sf = new StringFormat
			{
				Alignment = StringAlignment.Far,
				LineAlignment = StringAlignment.Near,
				Trimming = StringTrimming.EllipsisCharacter,
				FormatFlags = StringFormatFlags.NoWrap
			})
			{
				for (float size = maxSize; size >= minSize; size -= 0.5f)
				{
					using (var f = new Font(family, size, style, unit))
					{
						SizeF measured = gr.MeasureString(text, f, 10000, sf);
						if (measured.Width <= maxWidth)
						{
							gr.DrawString(text, f, brush, new PointF(rightX, y), sf);
							return;
						}
					}
				}

				using (var f = new Font(family, minSize, style, unit))
				{
					RectangleF layoutRect = new RectangleF(rightX - maxWidth, y, maxWidth, f.Height * 1.3f);
					gr.DrawString(text, f, brush, layoutRect, sf);
				}
			}
		}

		/// <summary>
		/// Dibuja texto dentro de un rectángulo delimitador (bounding box) escalando dinámicamente la fuente
		/// tanto en ancho como en alto para que quepa perfectamente.
		/// </summary>
		public static void DrawTextFitBox(
			Graphics gr,
			string text,
			RectangleF rect,
			float maxSize,
			float minSize,
			FontStyle style,
			Color color,
			StringAlignment hAlign = StringAlignment.Center,
			StringAlignment vAlign = StringAlignment.Center,
			string fontName = "arial",
			GraphicsUnit unit = GraphicsUnit.Pixel)
		{
			if (gr == null || string.IsNullOrWhiteSpace(text)) return;
			string family = string.IsNullOrWhiteSpace(fontName) ? "arial" : fontName;

			using (var brush = new SolidBrush(color))
			using (var sf = new StringFormat
			{
				Alignment = hAlign,
				LineAlignment = vAlign,
				Trimming = StringTrimming.EllipsisCharacter
			})
			{
				for (float size = maxSize; size >= minSize; size -= 0.5f)
				{
					using (var f = new Font(family, size, style, unit))
					{
						SizeF measured = gr.MeasureString(text, f, (int)rect.Width, sf);
						if (measured.Height <= rect.Height && measured.Width <= rect.Width + 2f)
						{
							gr.DrawString(text, f, brush, rect, sf);
							return;
						}
					}
				}

				using (var f = new Font(family, minSize, style, unit))
				{
					gr.DrawString(text, f, brush, rect, sf);
				}
			}
		}

		/// <summary>
		/// Divide un nombre de recibidor o entidad en 1 a 3 líneas lógicas respetando palabras.
		/// </summary>
		public static string[] SplitIntoLines(string text, int maxLines = 3)
		{
			if (string.IsNullOrWhiteSpace(text))
				return new string[0];

			if (maxLines <= 1)
				return new[] { text.Trim() };

			var clean = text.Trim().Replace('*', ' ');
			
			// Si tiene separadores explícitos por guión bajo
			if (clean.Contains("_"))
			{
				var underParts = clean.Split(new[] { '_' }, StringSplitOptions.RemoveEmptyEntries);
				if (underParts.Length <= maxLines)
					return underParts;
			}

			// Separar por espacios
			var words = clean.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
			if (words.Length <= 1)
				return new[] { clean };

			if (words.Length <= maxLines)
				return words;

			if (maxLines == 2)
			{
				int wordsPerLine = (int)Math.Ceiling(words.Length / 2.0);
				var l1 = string.Join(" ", words, 0, Math.Min(wordsPerLine, words.Length));
				int rem = words.Length - wordsPerLine;
				var l2 = string.Join(" ", words, wordsPerLine, rem);
				var result = new List<string> { l1 };
				if (!string.IsNullOrWhiteSpace(l2)) result.Add(l2);
				return result.ToArray();
			}

			if (maxLines == 3)
			{
				// Distribuir palabras equitativamente en 3 líneas
				int wordsPerLine = (int)Math.Ceiling(words.Length / 3.0);
				var l1 = string.Join(" ", words, 0, Math.Min(wordsPerLine, words.Length));
				int rem = words.Length - wordsPerLine;
				int w2 = (int)Math.Ceiling(rem / 2.0);
				var l2 = string.Join(" ", words, wordsPerLine, Math.Min(w2, rem));
				int start3 = wordsPerLine + w2;
				var l3 = start3 < words.Length ? string.Join(" ", words, start3, words.Length - start3) : "";

				var result = new List<string> { l1 };
				if (!string.IsNullOrWhiteSpace(l2)) result.Add(l2);
				if (!string.IsNullOrWhiteSpace(l3)) result.Add(l3);
				return result.ToArray();
			}

			return new[] { clean };
		}
	}
}
