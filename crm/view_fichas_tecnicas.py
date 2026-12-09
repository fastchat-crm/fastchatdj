"""Fichas técnicas por red y tipo de pieza para el administrador: `/crm/equipos-marca/fichas/` (dentro de Equipos de
marca, con su mismo permiso). Lista las fichas y edita una (`?ficha=<id>`); POST `guardar` con CSRF. Solo superusuario
o administrador de la plataforma: valen para todas las marcas (decisión del dueño del 2026-12-05). Reglas en
`whatsapp/fichas_tecnicas.py`; diseño en staging_diseno/propuestas/orquestador_contenido.md.
"""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseNotAllowed, HttpResponseRedirect, JsonResponse
from django.shortcuts import render

from core.funciones import addData, log, secure_module
from seguridad.perfiles import es_administrador_plataforma
from whatsapp import fichas_tecnicas
from whatsapp.models import FichaTecnica

URL = '/crm/equipos-marca/fichas/'
SOLO_ADMIN = 'Esta pantalla es solo para el administrador de la plataforma.'


class FichaForm(forms.ModelForm):
    class Meta:
        model = FichaTecnica
        fields = ('ancho', 'alto', 'ancho_minimo', 'proporcion_min', 'proporcion_max', 'peso_max_mb', 'formatos',
                  'limite_texto', 'limite_hashtags', 'publica_texto', 'enlaces_funcionan', 'imagenes_min',
                  'imagenes_max', 'duracion_min', 'duracion_max', 'buenas_practicas')
        widgets = {'buenas_practicas': forms.Textarea(attrs={'rows': 4, 'maxlength': 1500})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs.setdefault('class', 'form-check-input' if isinstance(campo.widget, forms.CheckboxInput)
                                          else 'form-control')

    def clean(self):
        datos = super().clean()
        if datos.get('proporcion_min') and datos.get('proporcion_max') and datos['proporcion_min'] > datos['proporcion_max']:
            self.add_error('proporcion_max', 'Debe ser mayor o igual que la mínima.')
        if datos.get('imagenes_min') is not None and datos.get('imagenes_max') is not None \
                and datos['imagenes_min'] > datos['imagenes_max']:
            self.add_error('imagenes_max', 'Debe ser mayor o igual que el mínimo.')
        if datos.get('duracion_min') and datos.get('duracion_max') and datos['duracion_min'] > datos['duracion_max']:
            self.add_error('duracion_max', 'Debe ser mayor o igual que la mínima.')
        if len(datos.get('buenas_practicas') or '') > 1500:
            self.add_error('buenas_practicas', 'Hasta 1.500 caracteres.')
        return datos


def _fichas(request):
    if not es_administrador_plataforma(request.user):
        return JsonResponse({'error': True, 'message': SOLO_ADMIN}, status=403)
    if request.method not in ('GET', 'POST'):
        return HttpResponseNotAllowed(['GET', 'POST'])
    fichas = list(FichaTecnica.objects.filter(status=True).order_by('red', 'tipo'))
    elegida = None
    pedida = request.POST.get('ficha') or request.GET.get('ficha')
    if pedida and str(pedida).isdigit():
        elegida = next((f for f in fichas if f.pk == int(pedida)), None)
    form = None
    if elegida is not None:
        form = FichaForm(request.POST or None, instance=elegida)
        if request.method == 'POST' and request.POST.get('action') == 'guardar':
            if form.is_valid():
                ficha = form.save(commit=False)
                ficha.save(request=request)
                fichas_tecnicas.olvidar()
                log(f'Editó la ficha técnica {ficha}', request, 'change', obj=ficha.pk)
                messages.success(request, f'Ficha de {ficha} guardada. La revisión y la IA ya usan los valores nuevos.')
                return HttpResponseRedirect(f'{URL}?ficha={ficha.pk}')
            messages.error(request, 'Revisa los campos marcados.')
    elif request.method == 'POST':
        messages.error(request, 'Elige una ficha para editarla.')
        return HttpResponseRedirect(URL)
    data = {'titulo': 'Fichas técnicas', 'ruta': request.path,
            'descripcion': 'Medidas y límites por red y tipo de pieza que usan la IA y la revisión',
            'fichas': fichas, 'elegida': elegida, 'form': form}
    addData(request, data)
    return render(request, 'crm/equipos_marca/fichas.html', data)


fichas_view = login_required(secure_module(_fichas))
