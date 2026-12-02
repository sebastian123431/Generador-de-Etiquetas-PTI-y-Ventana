from uuid import uuid4

from django import forms


class MensajeAdministracionForm(forms.Form):
    publicacion = forms.UUIDField(initial=uuid4, widget=forms.HiddenInput)
    asunto = forms.CharField(
        max_length=120, widget=forms.TextInput(attrs={"class": "form-control"}),
        error_messages={"required": "Escribe un asunto."},
    )
    mensaje = forms.CharField(
        max_length=2000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 5}),
        error_messages={"required": "Escribe un mensaje."},
    )
