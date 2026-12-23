"""Generar con IA (antes «Crear con IA») a pantalla completa: `/publicaciones/generar-con-ia/`, módulo propio del menú
(«Generar con IA», debajo de Planificador; `scripts/agregar_menu_generar_con_ia.py`). El flujo de PostIA del diseñador. Distinto de
«Nueva pieza» del Planificador, que es el modal de carga directa.

GET: la pantalla (`?pieza=<id>` reabre en el editor una pieza hecha aquí; `?vista=posts` abre Mis posts);
`ia_imagen=<token>` devuelve la imagen pendiente solo a quien la generó o subió; `borrador_arte=<id>` devuelve el arte completo
de un borrador propio (Fancybox de Mis posts). POST (`action`): `ia_textos` (idea →
título, subtítulo, botón, precio, copy, hashtags y escena, con la clave de uso general), `ia_variantes` (imágenes sin
letras con la clave de imágenes), `ia_elemento` (propuesta de la IA para un texto del arte: título, subtítulo, botón o
precio; no aplica nada), `ia_cambiar_imagen` (cambio en la imagen elegida con la clave por defecto de imágenes: si su
modelo edita, se manda la imagen; si no, se genera una nueva con la escena y el pedido), `ia_video` / `ia_video_estado`
(cambio en el video con la clave por defecto de VIDEO, asíncrono: `whatsapp/cambio_video_ia.py`; `ia_video`, `reel_animar` y
`video_animar` aseguran antes un borrador con `funciones_borradores_ia.con_borrador` y lo devuelven en `borrador`, así el
cron `sondear_generaciones_ia.py` deja ahí el clip si la persona se fue; en una pieza reabierta va `pieza_abierta`), `arte_subir` (foto propia), `video_subir` (video propio: su primer cuadro hace de
imagen), `arte_componer` (vista previa del arte), `arte_adaptar` (el arte en el formato de una red), `video_capa` (el
arte transparente para ponerlo encima del video en el editor), `ia_horizontal` (imagen nueva 16:9 para «Mejor calidad
en horizontales»), `descargar_zip` (todas las redes y formatos marcados en un .zip con el copy de cada red; con `modo=todas`,
las de `whatsapp/crear_ia_descargas.py`: todas las redes sin marcar nada, o el video en cuatro formatos), `video_formato` (un
video en un formato; también el video de un reel), `reel_armado` (el reel ya armado de Mis posts en 4 formatos), `carrusel_zip` (diapositivas 4:5 y 1:1 en un .zip), `guardar_borrador` y
`eliminar_borrador` (borradores automáticos, `whatsapp/funciones_borradores_ia.py`; `?borrador=<id>` lo reabre) y
`enviar` (guarda la pieza en «Por aprobar» y enlaza el borrador). Permiso: `secure_module` sobre su propio módulo `/publicaciones/generar-con-ia/` (ya no cuelga del
Planificador);
crear con IA, solo el dueño o un supervisor (`crear_con_ia`). Lógica en `whatsapp/funciones_crear_ia.py`.
Carrusel y Reel (`whatsapp/crear_ia_carrusel_reel.py`): `carrusel_textos` y `reel_textos` (textos con la clave de uso
general), `tipos_imagen` (una imagen 4:5 por diapositiva o el cuadro 9:16 del reel o del video), `reel_animar` y
`video_animar` (el cuadro, hecho con IA o la foto propia, → clip con la clave de VIDEO; se pregunta con
`ia_video_estado`), `video_producto` (de 1 a 4 fotos del producto como referencias de Seedance con la cámara elegida,
`whatsapp/video_producto.py`; se pregunta con `ia_video_estado`), `costo_ia` (solo el superusuario ve el total) y `carrusel_enviar` /
`reel_enviar` (la pieza «Por aprobar» en el Planificador).
Referencias y música: `producto_subir` (de 1 a 4 fotos del producto en el paso 1; `productos` con sus tokens viaja con
`ia_textos`, `carrusel_textos`, `reel_textos` (solo la cantidad), `ia_variantes` y `tipos_imagen` para que la IA mejore
esas fotos), `musica_subir` (música propia con la declaración de derechos) y `musica_ia` (pista con IA,
`whatsapp/musica_crear_ia.py`); el token `musica` viaja con `enviar` y `reel_enviar`.
«Pauta (opcional)» (`whatsapp/pauta_publicacion.py`): `pauta_campanas` (campañas y conjuntos de la cuenta publicitaria,
solo lectura, en caché unos minutos) y `pauta_intereses` (intereses sugeridos por la IA de textos desde el copy); la
elección viaja en `pauta` con `enviar`, `carrusel_enviar` y `reel_enviar` y el anuncio se crea siempre en pausa.
"""
import json
import sys
from urllib.parse import quote, urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import render
from django.utils import timezone

from core.funciones import addData, log, secure_module
from crm import marcas
from crm.ia_disponible import es_admin as es_administrador_ia
from crm.ia_disponible import mensaje as mensaje_ia

from . import (angulos_producto, cambio_video_ia, consumos_crear_ia, crear_con_ia, crear_ia_carrusel_reel,
               crear_ia_descargas, edicion_video, edicion_video_cola, efecto_video_ia, funciones_borradores_ia, funciones_crear_ia,
               funciones_edicion_video, musica_crear_ia, pauta_publicacion, planificador, video_producto)
from .planificador import SinPermiso


@login_required
@secure_module
@marcas.con_marca_de_la_peticion
def crearConIAView(request):
    url = funciones_crear_ia.URL_CREAR
    if request.method == 'POST':
        from crm.equipos_marca_motor import ErrorMotor
        action = request.POST.get('action')
        ficha = consumos_crear_ia.empezar()
        try:
            if action == 'ia_textos':
                resultado = crear_con_ia.proponer_piezas(request.user, request.POST.get('idea'), request.POST.get('tipo') or '',
                                                         request.POST.get('productos'))
                from crm import funciones_correcciones
                funciones_correcciones.recordar_propuesta(request.user, resultado)
                log('Pidió los textos de un post a la IA en Crear con IA', request, 'change', obj=request.user.pk)
                return JsonResponse({'error': False, **resultado, 'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'ia_variantes':
                resultado = crear_con_ia.generar_variantes(
                    request.user, request.POST.get('escena'), request.POST.get('estilo') or '',
                    request.POST.get('posicion') or '', request.POST.get('variantes') or 2, request.POST.get('tipo') or '',
                    productos=request.POST.get('productos'))
                for imagen in resultado['imagenes']:
                    imagen['url'] = f'{url}?{urlencode({"ia_imagen": imagen["token"]})}'
                log('Generó variantes de imagen con IA en Crear con IA', request, 'change', obj=request.user.pk)
                return JsonResponse({'error': False, **resultado, 'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'ia_elemento':
                resultado = crear_con_ia.proponer_elemento(request.user, request.POST.get('campo') or '',
                                                           request.POST.get('actual'), request.POST.get('pedido'),
                                                           request.POST.get('idea'))
                log(f'Pidió a la IA un cambio en el {resultado["campo"]} del arte en Crear con IA', request, 'change',
                    obj=request.user.pk)
                return JsonResponse({'error': False, **resultado, 'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'ia_cambiar_imagen':
                pieza_ia = planificador.buscar(request.user, request.POST.get('pieza')) if request.POST.get('pieza') else None
                resultado = crear_con_ia.cambiar_imagen(
                    request.user, request.POST.get('imagen_ia') or '', request.POST.get('pedido'),
                    request.POST.get('escena'), request.POST.get('estilo') or '', request.POST.get('posicion') or '',
                    request.POST.get('tipo') or '', pieza_ia)
                resultado['imagen']['url'] = f'{url}?{urlencode({"ia_imagen": resultado["imagen"]["token"]})}'
                log(f'Pidió a la IA un cambio en la imagen del arte en Crear con IA '
                    f'({"editada" if resultado["edita"] else "imagen nueva"})', request, 'change', obj=request.user.pk)
                return JsonResponse({'error': False, **resultado, 'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'ia_video':
                pieza_ia = planificador.buscar(request.user, request.POST.get('pieza')) if request.POST.get('pieza') else None
                abierta = (planificador.buscar(request.user, request.POST.get('pieza_abierta'))
                           if request.POST.get('pieza_abierta') else None)
                if abierta is not None:
                    resultado = cambio_video_ia.pedir(request.user, request.POST.get('imagen_ia') or '',
                                                      request.POST.get('segundo'), request.POST.get('pedido'), pieza_ia,
                                                      pieza_abierta=abierta.pk, fotos=request.POST.get('fotos'),
                                                      productos=request.POST.get('productos'))
                    borrador_id = None
                else:
                    resultado, borrador_id = funciones_borradores_ia.con_borrador(
                        request.user, request.POST.get('borrador'), request.POST.get('tipo') or 'video', 'video_ia',
                        lambda borrador: cambio_video_ia.pedir(request.user, request.POST.get('imagen_ia') or '',
                                                               request.POST.get('segundo'), request.POST.get('pedido'),
                                                               pieza_ia, borrador=borrador, fotos=request.POST.get('fotos'),
                                                               productos=request.POST.get('productos')))
                log(f'Pidió a la IA un cambio en el video en Crear con IA ({resultado["segundos"]} s)', request,
                    'change', obj=request.user.pk)
                return JsonResponse({'error': False, **resultado, 'borrador': borrador_id or '',
                                     'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'ia_video_estado':
                resultado = cambio_video_ia.estado(request.user, request.POST.get('id') or '')
                if resultado.get('token'):
                    resultado['url'] = f'{url}?{urlencode({"ia_imagen": resultado["token"]})}'
                return JsonResponse({'error': resultado['estado'] == cambio_video_ia.ERROR, **resultado,
                                     'consumos': consumos_crear_ia.ids(ficha)})
            if action in ('carrusel_textos', 'reel_textos'):
                if action == 'carrusel_textos':
                    resultado = crear_ia_carrusel_reel.proponer_diapositivas(request.user, request.POST.get('idea'),
                                                                             request.POST.get('cantidad'),
                                                                             request.POST.get('productos'))
                else:
                    resultado = crear_ia_carrusel_reel.proponer_reel(request.user, request.POST.get('idea'),
                                                                     request.POST.get('productos'))
                log(f'Pidió a la IA los textos de un {"carrusel" if action == "carrusel_textos" else "reel"} en '
                    f'Generar con IA', request, 'change', obj=request.user.pk)
                ids = consumos_crear_ia.ids(ficha)
                return JsonResponse({'error': False, **resultado, 'consumos': ids,
                                     'costo': crear_ia_carrusel_reel.costo(request.user, ids)})
            if action == 'tipos_imagen':
                tipo = request.POST.get('tipo') if crear_ia_carrusel_reel.es_tipo_imagen(request.POST.get('tipo')) else 'carrusel'
                imagen = crear_ia_carrusel_reel.generar_imagen(request.user, request.POST.get('escena'),
                                                               request.POST.get('estilo') or '',
                                                               request.POST.get('posicion') or '', tipo,
                                                               request.POST.get('productos'), request.POST.get('indice'))
                imagen['url'] = f'{url}?{urlencode({"ia_imagen": imagen["token"]})}'
                log(f'{"Usó la foto de su producto" if imagen.get("tal_cual") else "Generó con IA una imagen"} para un '
                    f'{tipo} en Generar con IA', request, 'change', obj=request.user.pk)
                ids = consumos_crear_ia.ids(ficha)
                return JsonResponse({'error': False, 'imagen': imagen, 'consumos': ids,
                                     'costo': crear_ia_carrusel_reel.costo(request.user, ids)})
            if action in ('reel_animar', 'video_animar'):
                destino = 'reel' if action == 'reel_animar' else 'generar_video'
                resultado, borrador_id = funciones_borradores_ia.con_borrador(
                    request.user, request.POST.get('borrador'),
                    'reel' if action == 'reel_animar' else request.POST.get('tipo') or 'video', destino,
                    lambda borrador: crear_ia_carrusel_reel.animar_imagen(
                        request.user, request.POST.get('imagen_ia') or '', request.POST.get('movimiento'),
                        request.POST.get('segundos'), borrador=borrador, destino=destino))
                log(f'Pidió a la IA animar la imagen de un {"reel" if action == "reel_animar" else "video"} en Generar '
                    f'con IA ({resultado["segundos"]} s)', request, 'change', obj=request.user.pk)
                return JsonResponse({'error': False, **resultado, 'borrador': borrador_id or '',
                                     'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'video_producto':
                destino = 'reel' if request.POST.get('destino') == 'reel' else 'generar_video'
                resultado, borrador_id = funciones_borradores_ia.con_borrador(
                    request.user, request.POST.get('borrador'), 'reel' if destino == 'reel' else request.POST.get('tipo') or 'video',
                    destino, lambda borrador: video_producto.pedir(
                        request.user, request.POST.get('fotos'), request.POST.get('productos'), request.POST.get('camara') or '',
                        request.POST.get('segundos'), request.POST.get('proporcion') or '', request.POST.get('sonido') == '1',
                        request.POST.get('escena') or '', borrador=borrador, destino=destino,
                        referencia=request.POST.get('referencia') or '', modo=request.POST.get('modo') or '',
                        desde=request.POST.get('desde') or 0, ref_segundos=request.POST.get('ref_segundos') or 10))
                log(f'Pidió un video con su producto a la IA en Generar con IA ({resultado["segundos"]} s)', request, 'change',
                    obj=request.user.pk)
                return JsonResponse({'error': False, **resultado, 'borrador': borrador_id or '',
                                     'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'pauta_campanas':
                return JsonResponse({'error': False, 'campanas': pauta_publicacion.campanas(
                    request.user, request.POST.get('cuenta'), request.POST.get('refrescar') == '1')})
            if action == 'pauta_intereses':
                intereses = pauta_publicacion.sugerir_intereses(request.user, request.POST.get('texto'))
                log('Pidió a la IA intereses de público para la pauta en Generar con IA', request, 'change',
                    obj=request.user.pk)
                return JsonResponse({'error': False, 'intereses': intereses, 'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'costo_ia':
                return JsonResponse({'error': False, 'costo': crear_ia_carrusel_reel.costo(request.user,
                                                                                         request.POST.get('consumos'))})
            if action in ('carrusel_enviar', 'reel_enviar'):
                ahora = timezone.now()
                if action == 'carrusel_enviar':
                    guardada = crear_ia_carrusel_reel.enviar_carrusel(request.user, request.POST, ahora)
                else:
                    guardada = crear_ia_carrusel_reel.enviar_reel(request.user, request.POST, ahora)
                funciones_borradores_ia.enlazar_pieza(request.user, request.POST.get('borrador'), guardada)
                marcas.marcar_pieza(guardada, request.user)
                ya = request.POST.get('publicar_ahora') == '1' and funciones_crear_ia.publicar_ahora(request.user,
                                                                                                    guardada, ahora)
                log(f'Creó con IA el {guardada.tipo} "{guardada.titulo}" y lo '
                    f'{"aprobó para publicar ahora" if ya else "dejó por aprobar"}', request, 'add', obj=guardada.pk)
                if ya:
                    messages.success(request, funciones_crear_ia.TEXTO_PUBLICANDO_YA)
                else:
                    messages.success(request, 'Listo: tu post quedó «Por aprobar». Sale a su hora cuando el dueño o un '
                                              'supervisor lo apruebe.')
                return JsonResponse([{'error': False, 'to': f'{funciones_crear_ia.URL_PLANIFICADOR}?'
                                                            f'{urlencode({"pestana": "tablero", "estado": "revisar", "pieza": guardada.pk})}'}],
                                    safe=False)
            if action == 'ia_horizontal':
                resultado = crear_con_ia.generar_horizontal(request.user, request.POST.get('escena'),
                                                            request.POST.get('estilo') or '',
                                                            request.POST.get('posicion') or '')
                log('Generó una imagen horizontal con IA para los formatos horizontales en Crear con IA', request,
                    'change', obj=request.user.pk)
                return JsonResponse({'error': False, 'token': resultado['token'],
                                     'url': f'{url}?{urlencode({"ia_imagen": resultado["token"]})}',
                                     'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'producto_subir':
                fotos = crear_con_ia.guardar_productos(request.user, request.FILES.getlist('fotos'),
                                                       request.POST.get('tipo') or '')
                for foto in fotos:
                    foto['url'] = f'{url}?{urlencode({"ia_imagen": foto["token"]})}'
                log(f'Subió {len(fotos)} foto(s) de su producto en Generar con IA', request, 'change', obj=request.user.pk)
                return JsonResponse({'error': False, 'fotos': fotos})
            if action == 'guion_ia':
                resultado = musica_crear_ia.guion_con_ia(request.user, request.POST.get('idea'))
                log('Pidió un guion de voz en off a la IA en Generar con IA', request, 'change', obj=request.user.pk)
                return JsonResponse({'error': False, **resultado})
            if action in ('musica_subir', 'musica_ia', 'efecto_ia', 'voz_ia'):
                if action == 'voz_ia':
                    musica = musica_crear_ia.generar_voz(request.user, request.POST.get('guion'), request.POST.get('voz') or 'mujer',
                                                         request.POST.get('velocidad'))
                    log('Creó una voz en off con IA para un video en Generar con IA', request, 'change', obj=request.user.pk)
                elif action == 'efecto_ia':
                    musica = musica_crear_ia.generar_efecto(request.user, request.POST.get('descripcion'), request.POST.get('segundos'),
                                                            request.POST.get('bucle') == '1')
                    log('Creó un efecto de sonido con IA para un video en Generar con IA', request, 'change', obj=request.user.pk)
                elif action == 'musica_subir':
                    musica = musica_crear_ia.guardar_subida(request.user, request.FILES.get('musica'),
                                                            request.POST.get('derechos') == '1')
                    log(f'Subió la música "{musica["nombre"]}" para un video en Generar con IA', request, 'change',
                        obj=request.user.pk)
                else:
                    musica = musica_crear_ia.generar(request.user, request.POST.get('idea'), request.POST.get('animo'))
                    log('Creó una música con IA para un video en Generar con IA', request, 'change', obj=request.user.pk)
                ids = consumos_crear_ia.ids(ficha)
                return JsonResponse({'error': False, 'musica': musica, 'consumos': ids,
                                     'costo': crear_ia_carrusel_reel.costo(request.user, ids)})
            if action in ('arte_subir', 'video_subir'):
                if action == 'arte_subir':
                    subida = crear_con_ia.guardar_base(request.user, request.FILES.get('foto'), request.POST.get('tipo') or '')
                else:
                    subida = crear_con_ia.guardar_video(request.user, request.FILES.get('video'))
                log(f'Subió {"una foto" if action == "arte_subir" else "un video"} para el arte en Crear con IA', request,
                    'change', obj=request.user.pk)
                aviso = crear_con_ia.aviso_foto_plana(request.FILES.get('foto')) if request.POST.get('angulos') == '1' else ''
                return JsonResponse({'error': False, 'token': subida['token'], 'aviso': aviso,
                                     'url': f'{url}?{urlencode({"ia_imagen": subida["token"]})}',
                                     'video': crear_con_ia.ruta_video_de_variante(request.user, subida['token'])})
            if action == 'edicion_subir':
                fuente = edicion_video.guardar_subida(request.user, request.FILES.get('archivo'), request.POST.get('derechos') == '1')
                log('Subió un clip o una imagen para Editar video en Generar con IA', request, 'change', obj=request.user.pk)
                return JsonResponse({'error': False, **fuente})
            if action in ('edicion_cuadros', 'edicion_congelar'):
                if action == 'edicion_cuadros':
                    resultado = edicion_video.tira_de_cuadros(request.user, request.POST.get('fuente') or '')
                else:
                    resultado = edicion_video.congelar_cuadro(request.user, request.POST.get('fuente') or '',
                                                              request.POST.get('segundo'))
                log('Sacó cuadros de un clip en Editar video de Generar con IA', request, 'change', obj=request.user.pk)
                return JsonResponse({'error': False, **resultado})
            if action in ('efecto_video_pedir', 'efecto_video_estado'):
                if action == 'efecto_video_estado':
                    return JsonResponse({'error': False, **efecto_video_ia.estado(request.user, request.POST.get('id') or '',
                                                                                  request.POST.get('consumir') == '1'),
                                         'consumos': consumos_crear_ia.ids(ficha)})
                todo = request.POST.get('modo') == 'todo'
                resultado, borrador_id = funciones_borradores_ia.con_borrador(
                    request.user, request.POST.get('borrador'), 'video', 'efecto',
                    lambda borrador: (efecto_video_ia.pedir_todo(request.user, request.POST.get('token'), request.POST.get('efecto'), borrador)
                                      if todo else efecto_video_ia.pedir_escena(
                                          request.user, request.POST.get('fuente'), request.POST.get('entrada'), request.POST.get('salida'),
                                          request.POST.get('efecto'), borrador)))
                log(f'Pidió un efecto con IA para su video en Editar video ({resultado["segundos"]} s)', request, 'change', obj=request.user.pk)
                return JsonResponse({'error': False, **resultado, 'borrador': borrador_id or '', 'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'edicion_abrir':
                resultado = funciones_edicion_video.abrir(request.user, request.POST.get('pieza') or '',
                                                          request.POST.get('borrador') or '', request.POST.get('token') or '')
                log('Abrió un video para editarlo en Generar con IA', request, 'add', obj=resultado['borrador'])
                return JsonResponse({'error': False, **resultado})
            if action == 'edicion_guardar':
                resultado = funciones_edicion_video.guardar(request.user, request.POST.get('borrador') or '',
                                                            request.POST.get('edicion'))
                log('Guardó la edición de un video en Generar con IA', request, 'change', obj=resultado['borrador'])
                return JsonResponse({'error': False, **resultado})
            if action in ('edicion_armar', 'edicion_subtitulos'):
                resultado = funciones_edicion_video.pedir(request.user, 'armar' if action == 'edicion_armar' else 'subtitulos',
                                                          request.POST.get('borrador') or '', request.POST.get('edicion'))
                log('Pidió armar su video editado en Generar con IA' if action == 'edicion_armar'
                    else 'Pidió los subtítulos automáticos de su video en Generar con IA', request, 'change',
                    obj=resultado['borrador'])
                return JsonResponse({'error': False, **resultado})
            if action == 'edicion_estado':
                return JsonResponse({'error': False, **edicion_video_cola.estado(request.user, request.POST.get('id') or '')})
            if action == 'edicion_usar':
                resultado = funciones_edicion_video.usar(request.user, request.POST.get('token') or '')
                log('Usó una versión de su video editado en un post de Generar con IA', request, 'add', obj=resultado['borrador'])
                return JsonResponse({'error': False, **resultado})
            if action == 'angulos_pedir':
                resultado, borrador = funciones_borradores_ia.con_borrador(
                    request.user, request.POST.get('borrador'), 'publicacion', 'angulos',
                    lambda id_borrador: angulos_producto.pedir(
                        request.user, request.POST.get('token') or '', request.POST.get('producto') or '',
                        request.POST.get('poses') or '', id_borrador, request.POST.get('nombre') or '',
                        request.POST.get('instrucciones') or ''))
                log('Pidió vistas de su producto con IA en Generar con IA', request, 'change', obj=request.user.pk)
                return JsonResponse({'error': False, **resultado, 'borrador': borrador,
                                     'consumos': consumos_crear_ia.ids(ficha)})
            if action == 'angulos_estado':
                resultado = angulos_producto.estado(request.user, request.POST.get('id') or '')
                resultado['consumos'] = consumos_crear_ia.ids(ficha) or resultado['consumos']
                return JsonResponse({'error': False, **resultado})
            if action == 'angulos_usar':
                resultado = angulos_producto.a_post(request.user, request.POST.get('token') or '')
                log('Usó una vista de su producto en un post nuevo en Generar con IA', request, 'add',
                    obj=resultado['borrador'])
                return JsonResponse({'error': False, **resultado})
            if action == 'angulos_carrusel':
                resultado = angulos_producto.a_carrusel(request.user, request.POST.get('tokens'))
                log('Mandó las vistas de su producto a un carrusel en Generar con IA', request, 'add',
                    obj=resultado['borrador'])
                return JsonResponse({'error': False, **resultado})
            if action == 'reel_armado':
                contenido, tipo_contenido, nombre = crear_ia_descargas.armar_reel(request.user, request.POST)
                log('Descargó su reel ya armado en otros formatos desde Generar con IA', request, 'change',
                    obj=request.user.pk)
                respuesta = HttpResponse(contenido, content_type=tipo_contenido)
                respuesta['Content-Disposition'] = f'attachment; filename="{nombre}"'
                respuesta['Cache-Control'] = 'private, no-store'
                return respuesta
            if action == 'carrusel_zip':
                contenido = crear_ia_carrusel_reel.zip_de_diapositivas(request.user, request.POST)
                log('Descargó las diapositivas de su carrusel en un .zip desde Generar con IA', request, 'change',
                    obj=request.user.pk)
                respuesta = HttpResponse(contenido, content_type='application/zip')
                respuesta['Content-Disposition'] = 'attachment; filename="carrusel.zip"'
                respuesta['Cache-Control'] = 'private, no-store'
                return respuesta
            if action in ('arte_componer', 'arte_adaptar', 'video_capa', 'descargar_zip', 'video_formato'):
                pieza_arte = planificador.buscar(request.user, request.POST.get('pieza')) if request.POST.get('pieza') else None
                base = crear_con_ia.imagen_pendiente(request.user, request.POST.get('imagen_ia') or '')
                if base is None and pieza_arte is not None:
                    base = crear_con_ia.base_de_pieza(pieza_arte)
                try:
                    datos_texto = json.loads(request.POST.get('datos_arte') or '{}')
                except ValueError:
                    datos_texto = {}
                textos = crear_con_ia.textos_arte(datos_texto if isinstance(datos_texto, dict) else {})
                diseno = crear_con_ia.diseno_arte(request.POST.get('arte_diseno'))
                tipo = request.POST.get('tipo') or ''
                completo = request.POST.get('completo') == '1'
                info, tipo_contenido = {}, 'image/jpeg'
                horizontales = crear_con_ia.bases_horizontales(request.user, request.POST.get('horizontales'))
                if action == 'video_formato' or (action == 'descargar_zip' and request.POST.get('modo') == 'todas'):
                    contenido, tipo_contenido, nombre = crear_ia_descargas.armar(
                        request.user, request.POST, pieza_arte, base, textos, diseno, tipo, horizontales)
                    log('Descargó su contenido ya armado desde Generar con IA', request, 'change', obj=request.user.pk)
                    respuesta = HttpResponse(contenido, content_type=tipo_contenido)
                    respuesta['Content-Disposition'] = f'attachment; filename="{nombre}"'
                    respuesta['Cache-Control'] = 'private, no-store'
                    return respuesta
                if action == 'descargar_zip':
                    try:
                        textos_red = json.loads(request.POST.get('textos_red') or '{}')
                    except ValueError:
                        textos_red = {}
                    contenido = crear_con_ia.zip_de_artes(
                        request.user, base, textos, diseno, tipo, request.POST.get('pares'),
                        textos_red if isinstance(textos_red, dict) else {}, request.POST.get('texto') or '', horizontales)
                    log('Descargó el arte de sus redes en un .zip desde Crear con IA', request, 'change',
                        obj=request.user.pk)
                    respuesta = HttpResponse(contenido, content_type='application/zip')
                    respuesta['Content-Disposition'] = 'attachment; filename="crear-con-ia.zip"'
                    respuesta['Cache-Control'] = 'private, no-store'
                    return respuesta
                if action == 'arte_componer':
                    contenido, info = crear_con_ia.componer_arte(request.user, base, textos, diseno, tipo, vista=True,
                                                                 guias=request.POST.get('guias') == '1')
                elif action == 'arte_adaptar':
                    formato = request.POST.get('formato') or ''
                    contenido, info = crear_con_ia.adaptar_arte(request.user, horizontales.get(formato) or base, textos,
                                                                diseno, request.POST.get('red') or '', formato, tipo,
                                                                vista=not completo)
                else:
                    contenido, tipo_contenido = crear_con_ia.capa_video(request.user, base, textos, diseno,
                                                                        tipo=tipo), 'image/png'
                respuesta = HttpResponse(contenido, content_type=tipo_contenido)
                respuesta['Cache-Control'] = 'private, no-store'
                respuesta['X-Content-Type-Options'] = 'nosniff'
                respuesta['X-Arte-Quitados'] = ','.join(info.get('quitados') or [])
                respuesta['X-Arte-Sobra'] = quote(info.get('sobra') or '')
                respuesta['X-Arte-Cajas'] = quote(json.dumps(info.get('cajas') or {}))
                respuesta['X-Arte-Desborda'] = ','.join(info.get('desborda') or [])
                respuesta['X-Arte-Inseguros'] = ','.join(info.get('inseguros') or [])
                respuesta['X-Arte-Poco-Contraste'] = ','.join(info.get('poco_contraste') or [])
                if completo:
                    nombre = f'arte-{request.POST.get("red") or ""}-{request.POST.get("formato") or ""}.jpg'
                    respuesta['Content-Disposition'] = f'attachment; filename="{nombre}"'
                return respuesta
            if action == 'guardar_borrador':
                borrador = funciones_borradores_ia.guardar(request.user, request.POST.get('borrador'),
                                                           request.POST.get('datos'), request.POST.get('tokens'),
                                                           request.POST.get('elegido') or '')
                log(f'Guardó el borrador "{borrador.titulo}" en Crear con IA', request, 'change', obj=borrador.pk)
                return JsonResponse({'error': False, 'borrador': borrador.pk})
            if action == 'duplicar':
                nuevo = funciones_borradores_ia.duplicar(request.user, request.POST.get('borrador'), request.POST.get('pieza'))
                log(f'Duplicó como nuevo el post "{nuevo.titulo}" en Generar con IA', request, 'add', obj=nuevo.pk)
                return JsonResponse([{'error': False, 'to': f'{url}?{urlencode({"borrador": nuevo.pk})}'}], safe=False)
            if action == 'eliminar_borrador':
                borrador = funciones_borradores_ia.buscar(request.user, request.POST.get('borrador'))
                if borrador is None:
                    raise ValueError(funciones_borradores_ia.TEXTO_NO_ENCONTRADO)
                funciones_borradores_ia.eliminar(request.user, borrador)
                log(f'Eliminó el borrador "{borrador.titulo}" de Crear con IA', request, 'del', obj=borrador.pk)
                return JsonResponse([{'error': False, 'message': 'Borrador eliminado.'}], safe=False)
            if action == 'enviar':
                pieza = None
                if request.POST.get('pieza'):
                    pieza = planificador.buscar(request.user, request.POST.get('pieza'))
                    if pieza is None:
                        raise ValueError(planificador.NO_ENCONTRADA)
                ahora = timezone.now()
                guardada, redes = funciones_crear_ia.enviar(request.user, request.POST, pieza, ahora)
                funciones_borradores_ia.enlazar_pieza(request.user, request.POST.get('borrador'), guardada)
                marcas.marcar_pieza(guardada, request.user)
                from crm import funciones_correcciones
                funciones_correcciones.guardar_en_pieza(request.user, guardada)
                ya = request.POST.get('publicar_ahora') == '1' and funciones_crear_ia.publicar_ahora(request.user,
                                                                                                    guardada, ahora)
                log(f'{"Editó" if pieza else "Creó"} con IA la pieza "{guardada.titulo}" y la '
                    f'{"aprobó para publicar ahora" if ya else "dejó por aprobar"} ({len(redes)} redes adaptadas)',
                    request, 'change' if pieza else 'add', obj=guardada.pk)
                if ya:
                    messages.success(request, funciones_crear_ia.TEXTO_PUBLICANDO_YA)
                elif request.POST.get('publicar_ahora') == '1':
                    messages.success(request, funciones_crear_ia.TEXTO_AHORA_POR_APROBAR)
                else:
                    messages.success(request, 'Listo: tu post quedó «Por aprobar». Sale a su hora cuando el dueño o un '
                                              'supervisor lo apruebe.')
                return JsonResponse([{'error': False, 'to': f'{funciones_crear_ia.URL_PLANIFICADOR}?'
                                                            f'{urlencode({"pestana": "tablero", "estado": "revisar", "pieza": guardada.pk})}'}],
                                    safe=False)
            return JsonResponse({'error': True, 'message': 'Acción no válida.'}, status=400)
        except (crear_con_ia.ErrorIA, ErrorMotor) as ex:
            estado = 404 if action in ('arte_componer', 'arte_adaptar', 'video_capa', 'descargar_zip', 'video_formato',
                                        'carrusel_zip', 'reel_armado') else 200
            return JsonResponse({'error': True, 'message': mensaje_ia(ex, request)}, status=estado)
        except SinPermiso as ex:
            return JsonResponse({'error': True, 'message': str(ex)}, status=403)
        except ValueError as ex:
            return JsonResponse([{'error': True, 'message': str(ex)}], safe=False)
        except Exception as ex:
            from core.funciones_adicionales import salva_logs
            salva_logs(request, __file__, request.method, action, type(ex).__name__,
                       'Error on line {}'.format(sys.exc_info()[-1].tb_lineno), ex)
            return JsonResponse([{'error': True, 'message': 'No se pudo completar. Intenta de nuevo.'}], safe=False)
        finally:
            consumos_crear_ia.terminar(ficha)
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET', 'POST'])
    if request.GET.get('ia_imagen'):
        jpeg = crear_con_ia.imagen_pendiente(request.user, request.GET.get('ia_imagen'))
        if jpeg is None:
            return JsonResponse({'error': True, 'message': crear_con_ia.TEXTO_IMAGEN_VENCIDA}, status=404)
        respuesta = HttpResponse(jpeg, content_type='image/jpeg')
        respuesta['Cache-Control'] = 'private, no-store'
        respuesta['X-Content-Type-Options'] = 'nosniff'
        return respuesta
    if request.GET.get('borrador_arte'):
        propio = funciones_borradores_ia.buscar(request.user, request.GET.get('borrador_arte'))
        jpeg = funciones_borradores_ia.arte_completo(request.user, propio) if propio is not None else None
        if jpeg is None:
            return JsonResponse({'error': True, 'message': funciones_borradores_ia.TEXTO_NO_ENCONTRADO}, status=404)
        respuesta = HttpResponse(jpeg, content_type='image/jpeg')
        respuesta['Cache-Control'] = 'private, no-store'
        respuesta['X-Content-Type-Options'] = 'nosniff'
        return respuesta
    pieza = planificador.buscar(request.user, request.GET.get('pieza')) if request.GET.get('pieza') else None
    borrador = funciones_borradores_ia.buscar(request.user, request.GET.get('borrador')) if request.GET.get('borrador') else None
    data = {'titulo': 'Generar con IA', 'descripcion': 'Describe tu post, ajusta el arte y elige tus redes',
            'ruta': url, 'vista_inicial': 'posts' if request.GET.get('vista') == 'posts' else 'crear',
            'puede_crear': crear_con_ia.disponible(request.user),
            'no_disponible': crear_con_ia.motivo_no_disponible(request.user, es_administrador_ia(request.user, request)),
            'ct': crear_ia_carrusel_reel.contexto(request.user, es_administrador_ia(request.user, request)),
            'editar': funciones_edicion_video.contexto(request.user),
            'producto_video': video_producto.contexto(request.user, consumos_crear_ia.puede_ver(request.user)),
            'angulos': angulos_producto.contexto(request.user, consumos_crear_ia.puede_ver(request.user)),
            'pauta': pauta_publicacion.contexto(request.user),
            'producto': crear_con_ia.contexto_producto(request.user),
            'musica': musica_crear_ia.contexto(request.user, es_administrador_ia(request.user, request)),
            **funciones_crear_ia.contexto(request.user, es_administrador_ia(request.user, request), timezone.now(), pieza,
                                          borrador, request.GET.get('filtro') or 'todos',
                                          request.GET.get('dia') or '', request.GET.get('page') or 1,
                                          request.GET.get('marca_posts') or '', request.GET.get('q') or '')}
    addData(request, data)
    return render(request, 'whatsapp/planificador/crear_con_ia.html', data)
