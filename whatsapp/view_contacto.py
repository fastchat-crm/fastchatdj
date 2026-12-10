import json
import os
import sys
from datetime import date, datetime, timedelta
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q, Count, Prefetch
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.template.loader import get_template

from core.custom_models import FormError
from core.funciones import addData, paginador, secure_module, log, remover_caracteres_especiales_unicode, generar_nombre, leer_sesion_id, encrypt_sesion_id
from core.funciones_adicionales import convertir_archivo_a_base64
from core.funciones_excel_panda import export_query_to_excel
from core.validadores import validate_file_size_3mb
from seguridad.templatetags.templatefunctions import encrypt
from .forms import ContactoForm, MensajeWhatsAppProgramadoForm, AddContactoForm
from .models import Contacto, SesionWhatsApp, MensajeWhatsAppProgramado, EtiquetaContacto
from django.contrib import messages

from .services import get_whatsapp_service
from .permisos_sesion import contactos_visibles
from core.errores_usuario import mensaje_de_error


def _campos_para_contacto(contacto):
    """Lista [{def, valor}] de campos personalizados definidos, con el valor
    del contacto (o '' si no tiene)."""
    from .models import CampoPersonalizadoContacto, ValorCampoContacto
    defs = CampoPersonalizadoContacto.objects.filter(status=True).order_by('orden', 'nombre')
    valores = {}
    if contacto and contacto.pk:
        valores = {
            v.campo_id: v.valor
            for v in ValorCampoContacto.objects.filter(contacto=contacto, status=True)
        }
    return [{'def': d, 'valor': valores.get(d.id, '')} for d in defs]


def _origen_de(contacto):
    """Origen de campaña del contacto para la ficha (`whatsapp/origen_campana.py`); vacío si falla la lectura."""
    try:
        from .origen_campana import resumen
        return resumen(contacto)
    except Exception:
        return {'destacados': [], 'historial': [], 'total': 0}


def _guardar_campos_personalizados(request, contacto):
    """Persiste los valores de campos personalizados enviados como
    `campo_pers_<id>` en el POST."""
    from .models import CampoPersonalizadoContacto, ValorCampoContacto
    for d in CampoPersonalizadoContacto.objects.filter(status=True):
        key = f'campo_pers_{d.id}'
        if key not in request.POST:
            continue
        valor = (request.POST.get(key) or '').strip()
        vc = ValorCampoContacto.objects.filter(campo=d, contacto=contacto, status=True).first()
        if vc:
            vc.valor = valor
            vc.save()
        elif valor:
            ValorCampoContacto.objects.create(campo=d, contacto=contacto, valor=valor)


@login_required
@secure_module
def contactoView(request, canal_fijo=None):
    from .view_conversaciones import BRANDING_INBOX_CANAL, PROVEEDORES_WHATSAPP
    branding = BRANDING_INBOX_CANAL.get(canal_fijo, BRANDING_INBOX_CANAL[None])
    data = {'titulo': f"Contactos {branding['nombre']}" if canal_fijo else 'Contacto',
            'modulo': branding['nombre'] if canal_fijo else 'Whatsapp',
            'ruta': request.path,
            'canal_fijo': canal_fijo or '',
            'canal_branding': branding,
            'fecha': str(date.today())
            }
    model = Contacto
    Formulario = ContactoForm
    # Aislamiento por canal: cada red ve solo los contactos de sus sesiones.
    # Sin canal_fijo (módulo WhatsApp) se excluyen las sesiones sociales.
    if canal_fijo:
        filtro_proveedor_sesion = Q(proveedor=canal_fijo)
        filtro_proveedor_contacto = Q(sesion__proveedor=canal_fijo)
    else:
        filtro_proveedor_sesion = Q(proveedor__in=PROVEEDORES_WHATSAPP)
        filtro_proveedor_contacto = Q(sesion__proveedor__in=PROVEEDORES_WHATSAPP)
    # Toda acción por pk busca en el mismo alcance que el listado: un pk de otro cliente responde igual que uno inexistente.
    contactos_del_usuario = contactos_visibles(request.user).filter(filtro_proveedor_contacto)
    programados_del_usuario = MensajeWhatsAppProgramado.objects.filter(contacto__in=contactos_del_usuario)

    if request.method == 'POST':
        res_json = []
        action = request.POST['action']
        try:
            with transaction.atomic():
                if action == 'add':
                    form = AddContactoForm(request.POST, request=request)
                    if form.is_valid():
                        sesion = form.cleaned_data['sesion']
                        numero_telefono = ''.join(c for c in form.cleaned_data['numero_telefono'] if c.isdigit())
                        if len(numero_telefono) > 12 or len(numero_telefono) < 9:
                            raise ValueError("El número de teléfono debe tener entre 9 y 12 dígitos.")
                        if Contacto.objects.filter(sesion=sesion, contacto_numero=numero_telefono).exists():
                            raise ValueError("Ya existe un contacto con este número en la sesión seleccionada.")
                        form.instance.from_number = f'{numero_telefono}@s.whatsapp.net'
                        form.instance.contacto_numero = numero_telefono
                        if 'contacto_foto' in request.FILES:
                            file = request.FILES['contacto_foto']
                            nombredocumento = remover_caracteres_especiales_unicode(file.name)
                            file.name = generar_nombre(nombredocumento, file.name)
                            imagen_base64 = convertir_archivo_a_base64(file)
                            form.instance.contacto_foto = imagen_base64
                        form.save()
                        _guardar_campos_personalizados(request, form.instance)
                        log(f"Registro un contacto {form.instance.__str__()}", request, "add", obj=form.instance.id)
                        messages.success(request, f"Contacto {form.instance.contacto_nombre} registrado correctamente")
                        res_json.append({'error': False, "reload": True})
                    else:
                        raise FormError(form)

                elif action == 'importar':
                    import pandas as pd
                    sesion = SesionWhatsApp.objects.filter(
                        pk=request.POST.get('sesion'), status=True, usuario=request.user,
                    ).first()
                    if not sesion:
                        raise ValueError("Select a valid session.")
                    archivo = request.FILES.get('archivo')
                    if not archivo:
                        raise ValueError("No file provided.")
                    ext = (archivo.name or '').rsplit('.', 1)[-1].lower() if '.' in (archivo.name or '') else ''
                    if ext not in ('xlsx', 'xls', 'csv'):
                        raise ValueError("Allowed file types: xlsx, xls, csv.")
                    validate_file_size_3mb(archivo)
                    df = pd.read_csv(archivo, dtype=str) if ext == 'csv' else pd.read_excel(archivo, dtype=str)
                    df.columns = [str(c).strip().lower() for c in df.columns]
                    if 'numero' not in df.columns:
                        raise ValueError("Missing required column: numero.")

                    etiqueta_default = (request.POST.get('etiqueta') or '').strip()
                    cache_etiquetas = {}

                    def _get_etiqueta(nombre_tag):
                        nombre_tag = (nombre_tag or '').strip()
                        if not nombre_tag:
                            return None
                        clave = nombre_tag.lower()
                        if clave in cache_etiquetas:
                            return cache_etiquetas[clave]
                        et = EtiquetaContacto.objects.filter(
                            usuario_creacion=request.user, nombre__iexact=nombre_tag,
                        ).first()
                        if not et:
                            et = EtiquetaContacto(nombre=nombre_tag)
                            et.save(request)
                        cache_etiquetas[clave] = et
                        return et

                    def _val(v):
                        return '' if (v is None or str(v).strip().lower() == 'nan') else str(v).strip()

                    creados = omitidos = fallidos = 0
                    errores = []
                    for idx, row in df.iterrows():
                        fila = int(idx) + 2
                        try:
                            with transaction.atomic():
                                numero = ''.join(c for c in str(row.get('numero') or '') if c.isdigit())
                                if not (9 <= len(numero) <= 12):
                                    fallidos += 1
                                    errores.append({'fila': fila, 'motivo': 'Invalid phone number.'})
                                    continue
                                if Contacto.objects.filter(sesion=sesion, contacto_numero=numero).exists():
                                    omitidos += 1
                                    continue
                                contacto = Contacto(
                                    sesion=sesion,
                                    contacto_numero=numero,
                                    from_number=f'{numero}@s.whatsapp.net',
                                    numero_telefono=numero,
                                    contacto_nombre=_val(row.get('nombre')),
                                    canal='whatsapp',
                                    estado='activo',
                                )
                                contacto.save(request)
                                tags = []
                                if etiqueta_default:
                                    tags.append(etiqueta_default)
                                tags += [t for t in _val(row.get('etiquetas')).split(',') if t.strip()]
                                for t in tags:
                                    et = _get_etiqueta(t)
                                    if et:
                                        contacto.etiquetas.add(et)
                                creados += 1
                        except Exception as ex:
                            fallidos += 1
                            errores.append({'fila': fila, 'motivo': str(ex)})
                    log(f"Importó contactos a sesión {sesion.id}: {creados} creados, {omitidos} omitidos, {fallidos} fallidos",
                        request, "add", obj=sesion.id)
                    return JsonResponse({
                        'error': False,
                        'creados': creados,
                        'omitidos': omitidos,
                        'fallidos': fallidos,
                        'errores': errores[:50],
                    })

                elif action == 'change':
                    filtro = contactos_del_usuario.get(pk=int(encrypt(request.POST['pk'])))
                    form = Formulario(request.POST, instance=filtro, request=request)
                    if form.is_valid() and filtro:
                        if 'contacto_foto' in request.FILES:
                            file = request.FILES['contacto_foto']
                            nombredocumento = remover_caracteres_especiales_unicode(file.name)
                            file.name = generar_nombre(nombredocumento, file.name)
                            imagen_base64 = convertir_archivo_a_base64(file)
                            form.instance.contacto_foto = imagen_base64
                        form.save()
                        _guardar_campos_personalizados(request, form.instance)
                        log(f"Edito un contacto  {form.instance.__str__()}", request, "change", obj=form.instance.id)
                        res_json.append({'error': False, "reload": True})
                    else:
                        raise FormError(form)

                elif action == 'delete':
                    filtro = contactos_del_usuario.get(pk=int(request.POST['id']))
                    filtro.status = False
                    filtro.save(request)
                    log(f"Elimino un contacto {filtro.__str__()}", request, "del", obj=filtro.id)
                    messages.success(request, f"Registro Eliminado")
                    res_json={"error":False}
                elif action == 'addMensajeProgramado':
                    filtro = contactos_del_usuario.get(pk=int(encrypt(request.POST['pk'])))
                    if not filtro.sesion.es_baileys:
                        raise ValueError("Los mensajes programados solo estan disponibles para sesiones Baileys. Las sesiones Meta requieren plantillas pre-aprobadas.")
                    form = MensajeWhatsAppProgramadoForm(request.POST, request.FILES, request=request)
                    if not form.is_valid():
                        raise FormError(form)

                    fecha, hora = form.cleaned_data['fecha'], form.cleaned_data['hora']
                    ahora = datetime.now()
                    hora_minima = (ahora + timedelta(minutes=10)).time()
                    if fecha < ahora.date():
                        raise ValueError("La fecha seleccionada no puede ser anterior al día de hoy.")

                    if fecha == ahora.date() and hora < hora_minima:
                        raise ValueError( f"⏰ La hora programada debe ser al menos 10 minutos después de la hora actual ({hora_minima.strftime('%H:%M')}).")

                    form.instance.contacto = filtro
                    if 'archivo' in request.FILES:
                        file = request.FILES['archivo']
                        nombredocumento, _ = os.path.splitext(remover_caracteres_especiales_unicode(file.name))
                        file.name = generar_nombre(nombredocumento, file.name)
                        form.instance.archivo = file
                    form.save()
                    log(f"Agrego un mensaje programado para el contacto {filtro.__str__()}", request, "add", obj=form.instance.id)
                    res_json.append({'error': False, "reload": True})
                    messages.success(request, f"Mensaje agregado correctamente")
                elif action == 'changeMensajeProgramado':
                    filtro = programados_del_usuario.get(pk=int(encrypt(request.POST['pk'])))
                    if not filtro.contacto.sesion.es_baileys:
                        raise ValueError("Los mensajes programados solo estan disponibles para sesiones Baileys.")
                    form = MensajeWhatsAppProgramadoForm(request.POST, request.FILES, request=request, instance=filtro)
                    if not form.is_valid():
                        raise FormError(form)

                    fecha, hora = form.cleaned_data['fecha'], form.cleaned_data['hora']
                    ahora = datetime.now()
                    hora_minima = (ahora + timedelta(minutes=10)).time()
                    if fecha != filtro.fecha or hora != filtro.hora:
                        if fecha < ahora.date():
                            raise ValueError("La fecha seleccionada no puede ser anterior al día de hoy.")

                        if fecha == ahora.date() and hora < hora_minima:
                            raise ValueError( f"⏰ La hora programada debe ser al menos 10 minutos después de la hora actual ({hora_minima.strftime('%H:%M')}).")

                    if 'archivo' in request.FILES:
                        file = request.FILES['archivo']
                        nombredocumento, _ = os.path.splitext(remover_caracteres_especiales_unicode(file.name))
                        file.name = generar_nombre(nombredocumento, file.name)
                        form.instance.archivo = file
                    form.save()
                    log(f"Edito un mensaje programado para el contacto {filtro.__str__()}", request, "change", obj=form.instance.id)
                    res_json.append({'error': False, "reload": True})
                    messages.success(request, f"Mensaje editado correctamente")
                elif action  == 'sendMensajeProgramado':
                    mensaje = programados_del_usuario.get(pk=int(request.POST['id']))
                    if not mensaje:
                        raise ValueError("Mensaje programado no encontrado.")
                    if not mensaje.contacto.sesion.es_baileys:
                        raise ValueError("Los mensajes programados solo estan disponibles para sesiones Baileys.")
                    if not mensaje.contacto.sesion.activo:
                        raise ValueError("La sesión está pausada: no se envían mensajes. Reactívala desde el tablero de Sesiones.")
                    if not mensaje.enviado:
                        sesion_id = mensaje.sesion.session_id
                        from_number = mensaje.from_number
                        archivo = mensaje.archivo
                        texto = mensaje.mensaje
                        whatsapp_service = get_whatsapp_service(mensaje.contacto.sesion)
                        response = whatsapp_service.send_text_message(sesion_id, from_number, texto,simularEscritura=True)
                        if not response.get('success', False):
                            raise ValueError(f"Error al enviar mensaje programado: {mensaje.__str__()}")
                        if archivo:
                            filename = archivo.name.split('/')[1] if '/' in archivo.name else archivo.name
                            response_archivo = whatsapp_service.send_media_message(sesion_id, from_number,
                                                                                   caption=texto,
                                                                                   file_content=archivo.read(),
                                                                                   filename=filename)
                            if not response_archivo.get('success', False):
                                raise ValueError(f"Error al enviar archivo del mensaje programado: {mensaje.__str__()}")
                        mensaje.enviado = True
                        mensaje.fecha_envio = datetime.now()
                        mensaje.enviado_por = request.user
                        mensaje.save(request)
                        log(f"Mensaje programado enviado: {mensaje.__str__()}", request, "sendMensajeProgramado", obj=mensaje.id)
                        messages.success(request, f"Mensaje enviado correctamente")
                    res_json.append({'error': False, "reload": True})
                elif action == 'deleteMensajeProgramado':
                    mensaje = programados_del_usuario.get(pk=int(request.POST['id']))
                    if not mensaje:
                        raise ValueError("Mensaje programado no encontrado.")
                    mensaje.status = False
                    mensaje.save(request)
                    log(f"Elimino un mensaje programado {mensaje.__str__()}", request, "deleteMensajeProgramado", obj=mensaje.id)
                    messages.success(request, f"Mensaje programado eliminado correctamente")
                    res_json = {"error": False}


        except ValueError as ex:
            res_json.append({'error': True, "message": mensaje_de_error(request, ex)})
        except FormError as ex:
            res_json.append(ex.dict_error)
        except Exception as ex:
            res_json.append({'error': True, "message": mensaje_de_error(request, ex)})
        return JsonResponse(res_json, safe=False)

    elif request.method == 'GET':
        addData(request, data)
        if 'action' in request.GET:
            data["action"] = action = request.GET['action']
            if action == 'add':
                try:
                    data["form"] = form = AddContactoForm()
                    form.fields['sesion'].queryset = SesionWhatsApp.objects.filter(filtro_proveedor_sesion, status=True, usuario=request.user).distinct()
                    form.fields['numero_telefono'].initial = '593'
                    data["campos_personalizados"] = _campos_para_contacto(None)
                    template = get_template("whatsapp/contacto/form.html")
                    return JsonResponse({"result": True, 'data': template.render(data)})
                except Exception as ex:
                    return JsonResponse({"result": False, 'message': mensaje_de_error(request, ex)})

            elif action == 'change':
                try:
                    pk = int(request.GET['id'])
                    filtro = contactos_del_usuario.get(pk=pk)
                    data["filtro"] = filtro
                    data["pk"] = pk
                    data["form"] = Formulario(instance=filtro)
                    data["campos_personalizados"] = _campos_para_contacto(filtro)
                    data["origen"] = _origen_de(filtro)
                    template = get_template("whatsapp/contacto/form.html")
                    return JsonResponse({"result": True, 'data': template.render(data)})
                except Exception as ex:
                    return JsonResponse({"result": False, 'message': mensaje_de_error(request, ex)})

            elif action == 'ver':
                pk = int(request.GET['id'])
                filtro = contactos_del_usuario.get(pk=pk)
                data["pk"] = pk
                data["form"] = Formulario(instance=filtro, ver=True)
                data["origen"] = _origen_de(filtro)
                return render(request, 'whatsapp/contacto/form.html', data)

            elif action == 'mensajes_programados':
                try:
                    contacto = contactos_del_usuario.get(pk=int(request.GET['id']))
                    if not contacto.sesion.es_baileys:
                        messages.error(request, "Los mensajes programados solo estan disponibles para sesiones Baileys. Las sesiones Meta requieren plantillas pre-aprobadas.")
                        return redirect(request.path)
                    filtros, url_vars = Q(contacto=contacto, status=True), f'&action={action}&id={contacto.id}'
                    listado = MensajeWhatsAppProgramado.objects.filter(filtros).order_by('fecha')
                    data.update({
                        'titulo': f'Mensajes programados para {contacto.contacto_nombre}',
                        'listado': listado,
                        'contacto': contacto,
                        'url_vars': url_vars,
                    })
                    paginador(request, listado, 20, data, url_vars)
                    return render(request, 'whatsapp/contacto/listado_programados.html', data)
                except Exception as ex:
                    messages.error(request, mensaje_de_error(request, ex, "No pudimos cargar los mensajes programados. Inténtalo de nuevo en unos minutos."))
                    return redirect(request.path)
            elif action == 'addMensajeProgramado':
                try:
                    pk = int(request.GET['id'])
                    filtro = contactos_del_usuario.get(pk=pk)
                    if not filtro.sesion.es_baileys:
                        messages.error(request, "Los mensajes programados solo estan disponibles para sesiones Baileys.")
                        return redirect(request.path)
                    data["filtro"] = filtro
                    data["pk"] = pk
                    data["form"] = form = MensajeWhatsAppProgramadoForm()
                    form.fields['fecha'].initial = datetime.now().date()
                    form.fields['hora'].initial  = (datetime.now() + timedelta(minutes=11)).replace(second=0, microsecond=0).time()
                    template = get_template("whatsapp/contacto/form_mensaje_programado.html")
                    return JsonResponse({"result": True, 'data': template.render(data)})
                except Exception as ex:
                    return JsonResponse({"result": False, 'message': mensaje_de_error(request, ex)})
            elif action == 'changeMensajeProgramado':
                try:
                    pk = int(request.GET['id'])
                    filtro = programados_del_usuario.get(pk=pk)
                    data["filtro"] = filtro
                    data["pk"] = pk
                    data["form"] = form = MensajeWhatsAppProgramadoForm(instance=filtro)
                    template = get_template("whatsapp/contacto/form_mensaje_programado.html")
                    return JsonResponse({"result": True, 'data': template.render(data)})
                except Exception as ex:
                    return JsonResponse({"result": False, 'message': mensaje_de_error(request, ex)})

        from django.db.models import Count as DbCount
        from .permisos_sesion import sesiones_con_historial, sesiones_visibles
        # Mismo criterio de visibilidad que el inbox de conversaciones: dueño
        # O miembro del equipo (PerfilSesionWhatsApp). Con el filtro anterior
        # (sesion__usuario=request.user, solo dueño) las sesiones donde el
        # usuario participa sin ser dueño mostraban conversaciones pero CERO
        # contactos — típico en canales sociales conectados por otro usuario.
        ses_visibles = sesiones_visibles(request.user)
        # Excluimos contactos cuya sesión esté soft-deleted (sesion.status=False).
        # Sin esto, un contacto que vivía en 2 sesiones aparecía como "duplicado"
        # incluso después de borrar lógicamente una de las sesiones.
        ses_historial = sesiones_con_historial(request.user)
        criterio, filtros, url_vars = request.GET.get('criterio', '').strip(), Q(status=True, sesion__status=True, sesion__in=ses_historial) & filtro_proveedor_contacto, ''
        id = request.GET.get('id', '')
        solo_duplicados = request.GET.get('solo_duplicados', '')
        mis_sesiones = SesionWhatsApp.objects.filter(filtro_proveedor_sesion, status=True, id__in=ses_historial).distinct()
        sesion_id = leer_sesion_id(request)
        sesion_id = str(sesion_id) if sesion_id else ''

        # Números que aparecen en más de una sesión ACTIVA del usuario.
        # Filtramos sesion__status=True para no contar sesiones soft-deleted.
        numeros_duplicados = set(
            model.objects.filter(filtro_proveedor_contacto, status=True, sesion__status=True, sesion__in=ses_visibles)
            .values('contacto_numero')
            .annotate(_n=DbCount('sesion', distinct=True))
            .filter(_n__gt=1)
            .values_list('contacto_numero', flat=True)
        )
        # Dict {numero: [nombre_sesion, ...]} para mostrar en qué sesiones duplica.
        # Mismo filtro: solo sesiones activas.
        dup_sesiones = {}
        if numeros_duplicados:
            for row in (
                model.objects.filter(filtro_proveedor_contacto, status=True, sesion__status=True, sesion__in=ses_visibles, contacto_numero__in=numeros_duplicados)
                .values('contacto_numero', 'sesion__nombre', 'sesion__numero')
                .order_by('contacto_numero', 'sesion__nombre')
            ):
                num = row['contacto_numero']
                label = row['sesion__nombre'] or row['sesion__numero'] or num
                dup_sesiones.setdefault(num, []).append(label)

        if criterio:
            filtros = filtros & (Q(contacto_nombre__icontains=criterio) | Q(contacto_numero__icontains=criterio))
            data["criterio"] = criterio
            url_vars += '&criterio=' + criterio
        if id:
            filtros = filtros & (Q(id=id))
            data["id"] = id
            url_vars += '&id=' + id
        if sesion_id:
            filtros = filtros & (Q(sesion_id=sesion_id))
            data["sesion_id"] = int(sesion_id)
            url_vars += '&sesion_id=' + sesion_id
        if solo_duplicados:
            filtros = filtros & Q(contacto_numero__in=numeros_duplicados)
            url_vars += '&solo_duplicados=1'
            data["solo_duplicados"] = True

        # Optimización del listado: el template itera 20 contactos y por cada
        # uno acceder a `l.sesion.*` y `l.get_mensajes_programados.count`
        # disparaba 3-4 queries extra → 60-80 queries por página. Con
        # select_related + annotate las llevamos a 1 sola query agregada.
        listado = (
            model.objects
            .filter(filtros)
            .select_related(
                'sesion',
                'sesion__config_meta',
                'sesion__config_baileys',
            )
            .annotate(
                msj_prog_count=Count(
                    'mensajes_programados',
                    filter=Q(mensajes_programados__status=True,
                             mensajes_programados__enviado=False),
                    distinct=True,
                ),
            )
        )
        data["mis_sesiones"] = mis_sesiones
        data["numeros_duplicados"] = numeros_duplicados
        data["total_duplicados"] = len(numeros_duplicados)
        data["dup_sesiones_json"] = json.dumps(dup_sesiones, ensure_ascii=False)
        data["list_count"] = listado.count()
        data["url_vars"] = url_vars
        paginador(request, listado.order_by('contacto_nombre'), 21, data, url_vars)
        if 'export_to_excel' in request.GET:
            query = listado.values(
                'contacto_nombre',
                'contacto_numero',
                'from_number',
                'fecha_ultimo_mensaje',
                'estado',
            ).query
            response = export_query_to_excel(str(query), [], f'reporte_contactos{str(datetime.now().date())}')
            return response
        return render(request, 'whatsapp/contacto/listado.html', data)
