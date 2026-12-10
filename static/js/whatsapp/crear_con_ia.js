(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    if (!raiz) { return; }

    var CAMPOS = ['titulo_arte', 'subtitulo', 'boton', 'precio'];
    var ESPERA = 300;
    var estado = {tipo: 'publicacion', token: '', pieza: '', video: '', imagenes: [], urls: [], adaptados: [], capaUrl: '', previaUrl: ''};
    var formatos = leerJson(raiz.dataset.ciFormatos);
    var temporizador = null;
    var temporizadorCapa = null;

    function leerJson(texto) {
        try {
            var datos = JSON.parse(texto || '{}');
            return datos && typeof datos === 'object' ? datos : {};
        } catch (error) {
            return {};
        }
    }

    function $(selector, base) { return (base || raiz).querySelector(selector); }
    function $$(selector, base) { return Array.prototype.slice.call((base || raiz).querySelectorAll(selector)); }

    function csrf() {
        var campo = $('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function formulario(datos) {
        var form = new FormData();
        Object.keys(datos).forEach(function (clave) {
            var valor = datos[clave];
            if (Array.isArray(valor)) {
                valor.forEach(function (uno) { form.append(clave, uno); });
            } else if (valor !== undefined && valor !== null) {
                form.append(clave, valor);
            }
        });
        form.append('csrfmiddlewaretoken', csrf());
        return form;
    }

    function pedir(datos) {
        return fetch(raiz.dataset.ciUrl, {method: 'POST', body: formulario(datos), credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}});
    }

    function cargando(boton, mensaje, detalle, pantalla) {
        var caja = pantalla ? document.body : (boton.closest('.ci-tarjeta, .card, section') || raiz);
        var capa = document.createElement('div');
        capa.className = 'ci-cargando' + (pantalla ? ' ci-cargando-pantalla' : '');
        capa.setAttribute('role', 'status');
        capa.setAttribute('aria-live', 'polite');
        var giro = document.createElement('span');
        giro.className = 'ci-cargando-giro';
        giro.setAttribute('aria-hidden', 'true');
        var titulo = document.createElement('p');
        titulo.className = 'ci-cargando-texto';
        titulo.textContent = mensaje;
        var ayuda = document.createElement('p');
        ayuda.className = 'ci-cargando-detalle';
        ayuda.textContent = detalle || '';
        var reloj = document.createElement('p');
        reloj.className = 'ci-cargando-reloj';
        reloj.textContent = '0 s';
        capa.appendChild(giro);
        capa.appendChild(titulo);
        capa.appendChild(ayuda);
        capa.appendChild(reloj);
        caja.classList.add('ci-con-carga');
        caja.appendChild(capa);
        var inicio = Date.now();
        var intervalo = window.setInterval(function () {
            reloj.textContent = Math.floor((Date.now() - inicio) / 1000) + ' s';
        }, 1000);
        return function () {
            window.clearInterval(intervalo);
            if (capa.parentNode) { capa.parentNode.removeChild(capa); }
            caja.classList.remove('ci-con-carga');
        };
    }

    function pedirJson(datos) {
        return pedir(datos).then(function (respuesta) { return respuesta.json(); }).then(function (json) {
            return Array.isArray(json) ? (json[0] || {}) : json;
        });
    }

    function pedirImagen(datos) {
        return pedir(datos).then(function (respuesta) {
            if (!respuesta.ok) {
                return respuesta.json().then(function (json) { throw new Error((json && json.message) || ''); });
            }
            return respuesta.blob().then(function (blob) {
                return {blob: blob, quitados: (respuesta.headers.get('X-Arte-Quitados') || '').split(',').filter(Boolean),
                    sobra: decodeURIComponent(respuesta.headers.get('X-Arte-Sobra') || '')};
            });
        });
    }

    function marcado(nombre) {
        var elegido = $('input[name="' + nombre + '"]:checked');
        return elegido ? elegido.value : '';
    }

    function marcar(nombre, valor) {
        var opcion = $('input[name="' + nombre + '"][value="' + valor + '"]');
        if (opcion && !opcion.disabled) { opcion.checked = true; }
    }

    function texto(selector, valor) {
        var nodo = $(selector);
        if (nodo) { nodo.textContent = valor || ''; }
    }

    function esVideo() { return estado.tipo === 'video'; }

    function ir(vista) {
        if (vista === 'arte' && !estado.token && !estado.pieza) {
            texto('[data-ci-estado-imagen]', 'Primero genera una imagen con IA o sube tu foto o video.');
            vista = 'crear';
        }
        $$('[data-ci-vista]').forEach(function (seccion) { seccion.hidden = seccion.dataset.ciVista !== vista; });
        $$('.ci-nav-pestanas [data-ci-ir]').forEach(function (boton) {
            var activa = boton.dataset.ciIr === vista || (vista !== 'posts' && boton.dataset.ciIr === 'crear');
            boton.classList.toggle('ci-nav-activa', activa);
            if (activa) { boton.setAttribute('aria-current', 'page'); } else { boton.removeAttribute('aria-current'); }
        });
        if (vista === 'arte') {
            espejar();
            componer();
        }
        if (vista === 'redes') {
            pintarRedes();
        }
        window.scrollTo(0, 0);
    }

    function contarPalabras() {
        var titulo = $('[data-ci-campo="titulo_arte"]');
        var n = titulo.value.trim() ? titulo.value.trim().split(/\s+/).length : 0;
        $$('[data-ci-palabras]').forEach(function (cuenta) {
            cuenta.textContent = n + ' de 6 palabras';
            cuenta.classList.toggle('text-danger', n > 6);
        });
    }

    function espejar() {
        CAMPOS.forEach(function (campo) {
            var origen = $('[data-ci-campo="' + campo + '"]');
            var espejo = $('[data-ci-espejo="' + campo + '"]');
            if (origen && espejo && document.activeElement !== espejo) { espejo.value = origen.value; }
        });
        $('[data-ci-espejo-copy]').value = $('[data-ci-copy]').value;
        $('[data-ci-espejo-hashtags]').value = $('[data-ci-hashtags]').value;
        contarPalabras();
    }

    function datosArte() {
        var arte = {};
        CAMPOS.concat(['escena']).forEach(function (campo) {
            var control = $('[data-ci-campo="' + campo + '"]');
            arte[campo] = control ? control.value.trim() : '';
        });
        arte.posicion = marcado('ci_arte_posicion') || marcado('ci_posicion');
        arte.estilo = marcado('ci_estilo');
        return arte;
    }

    function diseno() {
        var zoom = $('[data-ci-diseno="zoom"]');
        return {posicion: marcado('ci_arte_posicion'), logo: marcado('ci_arte_logo'), color: marcado('ci_arte_color'),
            letra: marcado('ci_arte_letra'), fondo: marcado('ci_arte_fondo'), zoom: zoom ? parseFloat(zoom.value) || 1 : 1};
    }

    function textoPost() {
        var partes = [$('[data-ci-copy]').value.trim(), $('[data-ci-hashtags]').value.trim()];
        return partes.filter(Boolean).join('\n\n');
    }

    function base() {
        return {imagen_ia: estado.token, pieza: estado.token ? '' : estado.pieza, tipo: estado.tipo,
            datos_arte: JSON.stringify(datosArte()), arte_diseno: JSON.stringify(diseno())};
    }

    function cambiarUrl(imagen, blob, clave) {
        if (estado[clave]) { URL.revokeObjectURL(estado[clave]); }
        estado[clave] = URL.createObjectURL(blob);
        imagen.src = estado[clave];
    }

    function avisoArte(quitados, sobra) {
        var caja = $('[data-ci-aviso-arte]');
        var partes = [];
        if (quitados.indexOf('subtitulo') !== -1) { partes.push('el subtítulo'); }
        if (quitados.indexOf('boton') !== -1) { partes.push('el botón'); }
        var mensaje = partes.length ? 'No cupo ' + partes.join(' ni ') + ' en este arte: acórtalo o déjalo en el copy.' : '';
        if (sobra) { mensaje += (mensaje ? ' ' : '') + 'Del título no cupo «' + sobra + '»: acórtalo.'; }
        caja.textContent = mensaje;
        caja.hidden = !mensaje;
    }

    function componer() {
        if ($('[data-ci-vista="arte"]').hidden || (!estado.token && !estado.pieza)) { return; }
        clearTimeout(temporizador);
        temporizador = setTimeout(function () {
            texto('[data-ci-estado-arte]', 'Actualizando el arte…');
            var datos = base();
            datos.action = 'arte_componer';
            datos.guias = $('[data-ci-guias]').checked ? '1' : '0';
            pedirImagen(datos).then(function (resultado) {
                cambiarUrl($('[data-ci-previa]'), resultado.blob, 'previaUrl');
                var miniatura = $('[data-ci-miniatura]');
                if (miniatura) { miniatura.src = estado.previaUrl; }
                avisoArte(resultado.quitados, resultado.sobra);
                texto('[data-ci-estado-arte]', '');
            }).catch(function (error) {
                texto('[data-ci-estado-arte]', (error && error.message) || 'No se pudo actualizar el arte.');
            });
            if (esVideo()) { capa(); }
        }, ESPERA);
    }

    function capa() {
        clearTimeout(temporizadorCapa);
        temporizadorCapa = setTimeout(function () {
            var datos = base();
            datos.action = 'video_capa';
            pedirImagen(datos).then(function (resultado) {
                cambiarUrl($('[data-ci-capa]'), resultado.blob, 'capaUrl');
            }).catch(function () {});
        }, ESPERA * 2);
    }

    function mostrarVideo() {
        var caja = $('[data-ci-video-caja]');
        var video = $('[data-ci-video]');
        var conVideo = esVideo() && Boolean(estado.video);
        caja.hidden = !conVideo;
        $('[data-ci-previa]').hidden = conVideo;
        if (conVideo && video.getAttribute('src') !== estado.video) {
            video.src = estado.video;
            video.play().catch(function () {});
        }
    }

    function segunTipo() {
        estado.tipo = marcado('ci_tipo') || 'publicacion';
        var video = esVideo();
        $$('[data-ci-solo-video]').forEach(function (nodo) { nodo.hidden = !video; });
        $$('[data-ci-solo-imagen]').forEach(function (nodo) { nodo.hidden = video; });
        texto('[data-ci-titulo-medio]', video ? 'Video' : 'Imagen');
        texto('[data-ci-etiqueta-medio]', video ? 'Video' : 'Imagen');
        texto('[data-ci-titulo-editor]', video ? 'Ajusta tu video' : 'Ajusta tu arte');
        var activo = $('.ci-segmento-activo[data-ci-origen]');
        if (!activo || activo.hidden) { origen(video ? 'video' : 'ia'); }
        if (estado.tipo === 'historia' || video) {
            var permitidas = (raiz.dataset.ciHistoria || '').split(' ');
            ['ci_posicion', 'ci_arte_posicion'].forEach(function (nombre) {
                if (permitidas.indexOf(marcado(nombre)) === -1) { marcar(nombre, 'arriba'); }
            });
        }
        pasara();
        mostrarVideo();
    }

    function origen(clave) {
        $$('[data-ci-origen]').forEach(function (boton) {
            var activo = boton.dataset.ciOrigen === clave;
            boton.classList.toggle('ci-segmento-activo', activo);
            boton.setAttribute('aria-selected', activo ? 'true' : 'false');
        });
        $$('[data-ci-panel-origen]').forEach(function (panel) { panel.hidden = panel.dataset.ciPanelOrigen !== clave; });
    }

    function pasara() {
        var n = $('[data-ci-variantes]').value;
        var forma = estado.tipo === 'historia' ? ' Será vertical 9:16, a pantalla completa.' : ' Será vertical 4:5, la del feed.';
        texto('[data-ci-pasara-texto]', (raiz.dataset.ciPasara || '').replace('{n}', n) + forma);
    }

    function llenarTextos(json, soloCopy) {
        if (!soloCopy) {
            CAMPOS.forEach(function (campo) {
                var control = $('[data-ci-campo="' + campo + '"]');
                if (control && typeof json[campo] === 'string') { control.value = json[campo]; }
            });
            if (json.escena) { $('[data-ci-campo="escena"]').value = json.escena; }
            if (json.posicion) {
                marcar('ci_posicion', json.posicion);
                marcar('ci_arte_posicion', json.posicion);
            }
        }
        $('[data-ci-copy]').value = json.copy || '';
        $('[data-ci-hashtags]').value = (json.hashtags || []).join(' ');
        espejar();
    }

    function generarTextos(boton) {
        var idea = $('[data-ci-idea]').value.trim();
        if (!idea) { texto('[data-ci-estado-textos]', 'Describe tu post: de qué trata, a quién va y qué quieres lograr.'); return; }
        boton.disabled = true;
        texto('[data-ci-estado-textos]', 'Escribiendo los textos…');
        var listo = cargando(boton, 'La IA está escribiendo tus textos…', 'Título, subtítulo, botón, copy y hashtags. Suele tardar entre 5 y 30 segundos.');
        pedirJson({action: 'ia_textos', idea: idea, tipo: estado.tipo}).then(function (json) {
            if (json.error) { texto('[data-ci-estado-textos]', json.message); return; }
            llenarTextos(json, false);
            texto('[data-ci-textos-nombre]', 'Volver a generar textos');
            texto('[data-ci-estado-textos]', 'Listo: revisa y ajusta los textos. Ahora la imagen.');
        }).catch(function () {
            texto('[data-ci-estado-textos]', 'No se pudieron generar los textos. Inténtalo de nuevo.');
        }).then(function () { listo(); boton.disabled = false; });
    }

    function otroCopy(boton) {
        var idea = $('[data-ci-idea]').value.trim();
        if (!idea) { texto('[data-ci-estado-copy]', 'Escribe la idea del post en «Crear post».'); return; }
        boton.disabled = true;
        texto('[data-ci-estado-copy]', 'Escribiendo otro copy…');
        var listo = cargando(boton, 'La IA está escribiendo otro copy…', 'El título y la imagen no cambian.');
        pedirJson({action: 'ia_textos', idea: idea, tipo: estado.tipo}).then(function (json) {
            if (json.error) { texto('[data-ci-estado-copy]', json.message); return; }
            llenarTextos(json, true);
            texto('[data-ci-estado-copy]', 'Listo: el título y la imagen no cambiaron.');
        }).catch(function () {
            texto('[data-ci-estado-copy]', 'No se pudo escribir otro copy.');
        }).then(function () { listo(); boton.disabled = false; });
    }

    function pintarTira() {
        var tira = $('[data-ci-tira]');
        tira.textContent = '';
        estado.imagenes.forEach(function (imagen, indice) {
            var boton = document.createElement('button');
            boton.type = 'button';
            boton.className = 'ci-variante';
            boton.dataset.ciToken = imagen.token;
            boton.setAttribute('aria-pressed', imagen.token === estado.token ? 'true' : 'false');
            boton.setAttribute('aria-label', 'Usar la variante ' + (indice + 1));
            var foto = document.createElement('img');
            foto.src = imagen.url;
            foto.alt = 'Variante ' + (indice + 1);
            boton.appendChild(foto);
            tira.appendChild(boton);
        });
    }

    function generarImagen(boton) {
        if (raiz.dataset.ciSinImagen) { texto('[data-ci-estado-imagen]', raiz.dataset.ciSinImagen); return; }
        var escena = $('[data-ci-campo="escena"]').value.trim() || $('[data-ci-idea]').value.trim();
        if (!escena) { texto('[data-ci-estado-imagen]', 'Cuenta qué debe mostrar la imagen.'); return; }
        boton.disabled = true;
        texto('[data-ci-estado-imagen]', 'Generando las imágenes. Puede tardar hasta un minuto…');
        var listo = cargando(boton, 'Generando tus imágenes con IA…', 'Puede tardar hasta un minuto. No cierres esta página.');
        pedirJson({action: 'ia_variantes', escena: escena, estilo: marcado('ci_estilo'), posicion: marcado('ci_posicion'),
            variantes: $('[data-ci-variantes]').value, tipo: estado.tipo}).then(function (json) {
            if (json.error) { texto('[data-ci-estado-imagen]', json.message); return; }
            estado.imagenes = json.imagenes || [];
            if (!estado.imagenes.length) { texto('[data-ci-estado-imagen]', 'No llegó ninguna imagen. Inténtalo de nuevo.'); return; }
            estado.token = estado.imagenes[0].token;
            marcar('ci_arte_posicion', marcado('ci_posicion'));
            texto('[data-ci-estado-imagen]', '');
            pintarTira();
            ir('arte');
        }).catch(function () {
            texto('[data-ci-estado-imagen]', 'No se pudo generar la imagen. Inténtalo de nuevo.');
        }).then(function () { listo(); boton.disabled = false; });
    }

    function subir(entrada) {
        var archivo = entrada.files && entrada.files[0];
        if (!archivo) { return; }
        var video = entrada.dataset.ciSubir === 'video';
        texto('[data-ci-estado-imagen]', video ? 'Subiendo tu video… puede tardar un poco.' : 'Subiendo tu foto…');
        texto('[data-ci-estado-arte]', video ? 'Subiendo tu video…' : 'Subiendo tu foto…');
        var datos = {action: video ? 'video_subir' : 'arte_subir', tipo: estado.tipo};
        datos[video ? 'video' : 'foto'] = archivo;
        pedirJson(datos).then(function (json) {
            entrada.value = '';
            if (json.error) {
                texto('[data-ci-estado-imagen]', json.message);
                texto('[data-ci-estado-arte]', json.message);
                return;
            }
            estado.token = json.token;
            estado.video = video ? (json.video || '') : estado.video;
            estado.imagenes = estado.imagenes.filter(function (imagen) { return !imagen.propia; });
            estado.imagenes.unshift({token: json.token, url: json.url, propia: true});
            texto('[data-ci-estado-imagen]', '');
            pintarTira();
            mostrarVideo();
            ir('arte');
        }).catch(function () {
            texto('[data-ci-estado-imagen]', 'No se pudo subir el archivo. Inténtalo de nuevo.');
        });
    }

    function tiposDeRed(caja) {
        return (caja.dataset.ciRedTipos || '').split(' ');
    }

    function redesMarcadas() {
        var redes = [];
        $$('[data-ci-cuenta]:checked').forEach(function (cuenta) {
            var caja = cuenta.closest('[data-ci-red-caja]');
            if (caja && tiposDeRed(caja).indexOf(estado.tipo) !== -1 && redes.indexOf(cuenta.dataset.ciCuenta) === -1) {
                redes.push(cuenta.dataset.ciCuenta);
            }
        });
        return redes;
    }

    function opcionesRed(red) {
        var lista = formatos[estado.tipo] || [];
        for (var i = 0; i < lista.length; i += 1) {
            if (lista[i].red === red) { return lista[i]; }
        }
        return null;
    }

    function pintarRedes() {
        var previos = estado.formatosElegidos || {};
        $$('[data-ci-red-caja]').forEach(function (caja) {
            var red = caja.dataset.ciRedCaja;
            var admite = tiposDeRed(caja).indexOf(estado.tipo) !== -1;
            var cuadro = $('.ci-red', caja);
            cuadro.classList.toggle('ci-red-apagada', !admite);
            $('[data-ci-red-no]', caja).hidden = admite;
            $$('[data-ci-cuenta]', caja).forEach(function (cuenta) { cuenta.disabled = !admite; });
            cuadro.classList.toggle('ci-red-elegida', admite && $$('[data-ci-cuenta]:checked', caja).length > 0);
            var zona = $('[data-ci-formatos-de]', caja);
            zona.textContent = '';
            if (!admite) { return; }
            var opciones = opcionesRed(red);
            if (!opciones) {
                if (esVideo()) {
                    var nota = document.createElement('span');
                    nota.className = 'ci-tenue';
                    nota.textContent = 'Video vertical 9:16 · 1080×1920';
                    zona.appendChild(nota);
                }
                return;
            }
            var elegidos = previos[red] ? [].concat(previos[red]) : null;
            opciones.formatos.forEach(function (formato) {
                var envoltura = document.createElement('div');
                envoltura.className = 'form-check';
                var casilla = document.createElement('input');
                casilla.type = 'checkbox';
                casilla.className = 'form-check-input';
                casilla.id = 'ci-formato-' + red + '-' + formato.clave;
                casilla.value = formato.clave;
                casilla.dataset.ciFormato = red;
                casilla.checked = elegidos ? elegidos.indexOf(formato.clave) !== -1 : formato.recomendado;
                var etiqueta = document.createElement('label');
                etiqueta.className = 'form-check-label';
                etiqueta.htmlFor = casilla.id;
                etiqueta.textContent = formato.nombre + ' ';
                var medida = document.createElement('span');
                medida.className = 'ci-tenue';
                medida.textContent = formato.medidas + (formato.aparte ? ' · pieza aparte' : '');
                etiqueta.appendChild(medida);
                envoltura.appendChild(casilla);
                envoltura.appendChild(etiqueta);
                zona.appendChild(envoltura);
            });
        });
        guardarFormatos();
        pintarCopys();
        extras();
    }

    function guardarFormatos() {
        var datos = {};
        $$('[data-ci-formato]:checked').forEach(function (casilla) {
            var red = casilla.dataset.ciFormato;
            datos[red] = (datos[red] || []).concat([casilla.value]);
        });
        estado.formatosElegidos = datos;
    }

    function nombreRed(red) {
        var caja = $('[data-ci-red-caja="' + red + '"] .ci-red-nombre');
        return caja ? caja.textContent.trim() : red;
    }

    function pintarCopys() {
        var redes = redesMarcadas();
        var pestanas = $('[data-ci-copy-pestanas]');
        var paneles = $('[data-ci-copy-paneles]');
        var previos = estado.textosRed || {};
        $$('[data-ci-copy-red]').forEach(function (caja) { previos[caja.dataset.ciCopyRed] = caja.value; });
        estado.textosRed = previos;
        pestanas.textContent = '';
        paneles.textContent = '';
        $('[data-ci-copy-vacio]').hidden = redes.length > 0;
        redes.forEach(function (red, indice) {
            var pestana = document.createElement('button');
            pestana.type = 'button';
            pestana.className = 'ci-pildora' + (indice === 0 ? ' ci-pildora-activa' : '');
            pestana.textContent = nombreRed(red);
            pestana.setAttribute('role', 'tab');
            pestana.setAttribute('aria-selected', indice === 0 ? 'true' : 'false');
            pestana.dataset.ciCopyPestana = red;
            pestanas.appendChild(pestana);
            var panel = document.createElement('div');
            panel.className = 'ci-copy-panel';
            panel.hidden = indice !== 0;
            panel.dataset.ciCopyPanel = red;
            var area = document.createElement('textarea');
            area.className = 'form-control';
            area.rows = 6;
            area.maxLength = 5000;
            area.id = 'ci-copy-' + red;
            area.setAttribute('aria-label', 'Copy para ' + nombreRed(red));
            area.dataset.ciCopyRed = red;
            area.value = typeof previos[red] === 'string' && previos[red] ? previos[red] : textoPost();
            var fila = document.createElement('div');
            fila.className = 'ci-fila ci-fila-apretada';
            var copiar = document.createElement('button');
            copiar.type = 'button';
            copiar.className = 'btn btn-light btn-sm';
            copiar.dataset.ciCopiar = area.id;
            copiar.textContent = 'Copiar';
            var cuenta = document.createElement('span');
            cuenta.className = 'ci-tenue';
            cuenta.dataset.ciCuentaCaracteres = '';
            cuenta.textContent = area.value.length + ' caracteres';
            fila.appendChild(copiar);
            fila.appendChild(cuenta);
            panel.appendChild(area);
            panel.appendChild(fila);
            paneles.appendChild(panel);
        });
    }

    function extras() {
        var redes = redesMarcadas();
        var tiktok = $('[data-ci-tiktok]');
        tiktok.hidden = redes.indexOf('tiktok') === -1;
        $('[data-ci-youtube]').hidden = redes.indexOf('youtube') === -1;
        var titulo = $('[data-ci-yt-titulo]');
        if (!titulo.value) { titulo.value = $('[data-ci-campo="titulo_arte"]').value; }
        if (!tiktok.hidden) { creadorTiktok(); }
    }

    function creadorTiktok() {
        var cuenta = $('[data-ci-cuenta="tiktok"]:checked');
        var lista = $('[data-ci-tiktok-privacidad]');
        if (!cuenta || lista.dataset.ciCuenta === cuenta.value) { return; }
        lista.dataset.ciCuenta = cuenta.value;
        fetch(raiz.dataset.ciPlanificador + '?tiktok_creador=' + encodeURIComponent(cuenta.value), {credentials: 'same-origin'})
            .then(function (respuesta) { return respuesta.json(); }).then(function (json) {
                var elegida = lista.dataset.ciElegida || lista.value;
                lista.textContent = '';
                var vacia = document.createElement('option');
                vacia.value = '';
                vacia.textContent = json.error ? json.message : 'Elige…';
                lista.appendChild(vacia);
                (json.privacidad || []).forEach(function (opcion) {
                    var nodo = document.createElement('option');
                    nodo.value = opcion.valor;
                    nodo.textContent = opcion.texto;
                    nodo.selected = opcion.valor === elegida;
                    lista.appendChild(nodo);
                });
                var comentarios = $('[data-ci-tiktok-comentarios]');
                comentarios.disabled = json.comentarios === false;
            }).catch(function () {});
    }

    function adaptar() {
        var grilla = $('[data-ci-adaptados]');
        var redes = redesMarcadas();
        estado.urls.forEach(function (url) { URL.revokeObjectURL(url); });
        estado.urls = [];
        estado.adaptados = [];
        grilla.textContent = '';
        if (esVideo()) {
            texto('[data-ci-estado-adaptar]', 'El video sale en 9:16 en todas las redes: la vista previa es la de tu editor.');
            return;
        }
        if (!redes.length) { texto('[data-ci-estado-adaptar]', 'Marca al menos una cuenta.'); return; }
        $('[data-ci-adaptados-caja]').hidden = false;
        texto('[data-ci-estado-adaptar]', 'Adaptando tu arte…');
        var pares = [];
        redes.forEach(function (red) {
            var opciones = opcionesRed(red);
            if (!opciones) { return; }
            var elegidos = [].concat((estado.formatosElegidos || {})[red] || []);
            var lista = opciones.formatos.filter(function (f) { return elegidos.indexOf(f.clave) !== -1; });
            (lista.length ? lista : [opciones.formatos[0]]).forEach(function (formato) { pares.push([opciones, formato]); });
        });
        Promise.all(pares.map(function (par) {
            var columna = document.createElement('div');
            columna.className = 'col-6 col-md-4 col-xl-3';
            var figura = document.createElement('figure');
            figura.className = 'ci-adaptado';
            var imagen = document.createElement('img');
            imagen.alt = par[0].nombre + ' · ' + par[1].nombre;
            var pie = document.createElement('figcaption');
            var nombre = document.createElement('strong');
            nombre.textContent = par[0].nombre + ' · ' + par[1].nombre.toLowerCase();
            var medida = document.createElement('span');
            medida.className = 'ci-tenue d-block';
            medida.textContent = par[1].medidas;
            var descargar = document.createElement('button');
            descargar.type = 'button';
            descargar.className = 'btn btn-light btn-sm mt-1';
            descargar.textContent = 'Descargar';
            descargar.dataset.ciDescargar = par[0].red;
            descargar.dataset.ciDescargarFormato = par[1].clave;
            pie.appendChild(nombre);
            pie.appendChild(medida);
            pie.appendChild(descargar);
            figura.appendChild(imagen);
            figura.appendChild(pie);
            columna.appendChild(figura);
            grilla.appendChild(columna);
            estado.adaptados.push([par[0].red, par[1].clave]);
            var datos = base();
            datos.action = 'arte_adaptar';
            datos.red = par[0].red;
            datos.formato = par[1].clave;
            return pedirImagen(datos).then(function (resultado) {
                var url = URL.createObjectURL(resultado.blob);
                estado.urls.push(url);
                imagen.src = url;
            }).catch(function (error) {
                medida.textContent = (error && error.message) || 'No se pudo adaptar.';
            });
        })).then(function () {
            texto('[data-ci-estado-adaptar]', 'Listo: así sale en cada red.');
        });
    }

    function descargar(red, formato) {
        var datos = base();
        datos.action = 'arte_adaptar';
        datos.red = red;
        datos.formato = formato;
        datos.completo = '1';
        return pedirImagen(datos).then(function (resultado) {
            var url = URL.createObjectURL(resultado.blob);
            var enlace = document.createElement('a');
            enlace.href = url;
            enlace.download = 'arte-' + red + '-' + formato + '.jpg';
            document.body.appendChild(enlace);
            enlace.click();
            enlace.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        }).catch(function () {});
    }

    function descargarTodo() {
        if (!estado.adaptados.length) { adaptar(); }
        estado.adaptados.reduce(function (cadena, par) {
            return cadena.then(function () { return descargar(par[0], par[1]); });
        }, Promise.resolve());
    }

    function textosRed() {
        var datos = {};
        $$('[data-ci-copy-red]').forEach(function (caja) { datos[caja.dataset.ciCopyRed] = caja.value; });
        return datos;
    }

    function enviar(boton) {
        var error = $('[data-ci-error]');
        error.hidden = true;
        var cuentas = $$('[data-ci-cuenta]:checked').filter(function (c) { return !c.disabled; }).map(function (c) { return c.value; });
        if (!cuentas.length) {
            error.textContent = 'Elige al menos una cuenta donde publicar.';
            error.hidden = false;
            return;
        }
        guardarFormatos();
        var datos = base();
        datos.action = 'enviar';
        datos.pieza = estado.pieza;
        datos.cuentas = cuentas;
        datos.titulo = $('[data-ci-campo="titulo_arte"]').value.trim();
        datos.texto = textoPost();
        datos.formatos_red = JSON.stringify(estado.formatosElegidos || {});
        datos.textos_red = JSON.stringify(textosRed());
        datos.programada_para = $('[data-ci-fecha]').value;
        datos.hasta = $('[data-ci-hasta]').value;
        if (!$('[data-ci-tiktok]').hidden) {
            datos.tiktok_modo = $('[data-ci-tiktok-modo]').value;
            datos.tiktok_privacidad = $('[data-ci-tiktok-privacidad]').value;
            datos.tiktok_comentarios = $('[data-ci-tiktok-comentarios]').checked ? 'on' : '';
        }
        if (!$('[data-ci-youtube]').hidden) {
            datos.yt_titulo = $('[data-ci-yt-titulo]').value;
            datos.yt_privacidad = $('[data-ci-yt-privacidad]').value;
        }
        boton.disabled = true;
        var nombre = boton.innerHTML;
        boton.textContent = esVideo() ? 'Armando tu video…' : 'Enviando…';
        var listo = cargando(boton, esVideo() ? 'Armando tu video…' : 'Enviando tu publicación…',
            'Queda en el Planificador como «Por aprobar». No cierres esta página.', true);
        pedirJson(datos).then(function (json) {
            if (json.error) {
                error.textContent = json.message || 'No se pudo enviar.';
                error.hidden = false;
                return;
            }
            window.location.href = json.to || raiz.dataset.ciPlanificador;
            return 'sale';
        }).catch(function () {
            error.textContent = 'No se pudo enviar. Inténtalo de nuevo.';
            error.hidden = false;
        }).then(function (resultado) {
            if (resultado !== 'sale') { listo(); }
            boton.disabled = false;
            boton.innerHTML = nombre;
        });
    }

    function copiar(id) {
        var area = document.getElementById(id);
        if (!area) { return; }
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(area.value).catch(function () { area.select(); });
        } else {
            area.select();
        }
    }

    function reabrir() {
        var abierta = leerJson(raiz.dataset.ciAbierta);
        if (!abierta.pieza) { return false; }
        estado.pieza = String(abierta.pieza);
        marcar('ci_tipo', abierta.tipo);
        var arte = leerJson(abierta.datos_arte);
        CAMPOS.concat(['escena']).forEach(function (campo) {
            var control = $('[data-ci-campo="' + campo + '"]');
            if (control && arte[campo]) { control.value = arte[campo]; }
        });
        var guardado = leerJson(abierta.diseno);
        ['posicion', 'logo', 'color', 'letra', 'fondo'].forEach(function (campo) {
            if (guardado[campo]) { marcar('ci_arte_' + campo, guardado[campo]); }
        });
        if (guardado.zoom) { $('[data-ci-diseno="zoom"]').value = guardado.zoom; }
        if (arte.posicion) { marcar('ci_posicion', arte.posicion); }
        $('[data-ci-copy]').value = abierta.texto || '';
        estado.formatosElegidos = leerJson(abierta.formatos_red);
        estado.video = abierta.video_url || '';
        if (abierta.hasta) { $('[data-ci-hasta]').value = abierta.hasta; }
        if (abierta.tiktok_modo) { $('[data-ci-tiktok-modo]').value = abierta.tiktok_modo; }
        $('[data-ci-tiktok-privacidad]').dataset.ciElegida = abierta.tiktok_privacidad || '';
        if (abierta.imagen) { estado.imagenes = [{token: '', url: abierta.imagen, propia: true}]; }
        segunTipo();
        ir('arte');
        return true;
    }

    function pintarMuestras() {
        $$('[data-ci-muestra]').forEach(function (muestra) { muestra.style.backgroundColor = muestra.dataset.ciMuestra; });
    }

    raiz.addEventListener('click', function (evento) {
        var boton = evento.target.closest('button, a');
        if (!boton || !raiz.contains(boton)) { return; }
        if (boton.dataset.ciIr) { ir(boton.dataset.ciIr); return; }
        if (boton.hasAttribute('data-ci-ejemplo')) {
            $('[data-ci-idea]').value = boton.textContent.trim();
            $('[data-ci-idea]').focus();
        } else if (boton.hasAttribute('data-ci-textos')) {
            generarTextos(boton);
        } else if (boton.hasAttribute('data-ci-generar')) {
            generarImagen(boton);
        } else if (boton.dataset.ciOrigen) {
            origen(boton.dataset.ciOrigen);
        } else if (boton.classList.contains('ci-variante')) {
            if (boton.dataset.ciToken) {
                estado.token = boton.dataset.ciToken;
                pintarTira();
                componer();
            }
        } else if (boton.hasAttribute('data-ci-otra')) {
            ir('crear');
            origen('ia');
            $('[data-ci-generar]').scrollIntoView({block: 'center'});
        } else if (boton.hasAttribute('data-ci-otro-copy')) {
            otroCopy(boton);
        } else if (boton.dataset.ciCopiar) {
            copiar(boton.dataset.ciCopiar);
        } else if (boton.hasAttribute('data-ci-adaptar')) {
            adaptar();
        } else if (boton.dataset.ciDescargar) {
            descargar(boton.dataset.ciDescargar, boton.dataset.ciDescargarFormato);
        } else if (boton.hasAttribute('data-ci-descargar-todo')) {
            descargarTodo();
        } else if (boton.hasAttribute('data-ci-enviar')) {
            enviar(boton);
        } else if (boton.dataset.ciCopyPestana) {
            var red = boton.dataset.ciCopyPestana;
            $$('[data-ci-copy-pestana]').forEach(function (otra) {
                otra.classList.toggle('ci-pildora-activa', otra === boton);
                otra.setAttribute('aria-selected', otra === boton ? 'true' : 'false');
            });
            $$('[data-ci-copy-panel]').forEach(function (panel) { panel.hidden = panel.dataset.ciCopyPanel !== red; });
        }
    });

    raiz.addEventListener('input', function (evento) {
        var campo = evento.target;
        if (campo.dataset.ciEspejo) {
            $('[data-ci-campo="' + campo.dataset.ciEspejo + '"]').value = campo.value;
            contarPalabras();
            componer();
        } else if (campo.hasAttribute('data-ci-espejo-copy')) {
            $('[data-ci-copy]').value = campo.value;
        } else if (campo.hasAttribute('data-ci-espejo-hashtags')) {
            $('[data-ci-hashtags]').value = campo.value;
        } else if (campo.dataset.ciCampo) {
            contarPalabras();
        } else if (campo.dataset.ciDiseno === 'zoom') {
            componer();
        } else if (campo.dataset.ciCopyRed) {
            var cuenta = campo.parentNode.querySelector('[data-ci-cuenta-caracteres]');
            if (cuenta) { cuenta.textContent = campo.value.length + ' caracteres'; }
        }
    });

    raiz.addEventListener('change', function (evento) {
        var campo = evento.target;
        if (campo.name === 'ci_tipo') {
            segunTipo();
        } else if (campo.dataset.ciSubir) {
            subir(campo);
        } else if (campo.dataset.ciDiseno || campo.hasAttribute('data-ci-guias')) {
            componer();
        } else if (campo.hasAttribute('data-ci-variantes')) {
            pasara();
        } else if (campo.dataset.ciCuenta) {
            pintarRedes();
        } else if (campo.dataset.ciFormato) {
            guardarFormatos();
        }
    });

    $$('.ci-soltar').forEach(function (zona) {
        ['dragenter', 'dragover'].forEach(function (tipo) {
            zona.addEventListener(tipo, function (evento) {
                evento.preventDefault();
                zona.classList.add('ci-soltar-activa');
            });
        });
        ['dragleave', 'drop'].forEach(function (tipo) {
            zona.addEventListener(tipo, function () { zona.classList.remove('ci-soltar-activa'); });
        });
        zona.addEventListener('drop', function (evento) {
            evento.preventDefault();
            var entrada = document.getElementById(zona.htmlFor);
            if (entrada && evento.dataTransfer && evento.dataTransfer.files.length) {
                entrada.files = evento.dataTransfer.files;
                subir(entrada);
            }
        });
    });

    var video = $('[data-ci-video]');
    video.addEventListener('timeupdate', function () {
        var hasta = parseFloat($('[data-ci-hasta]').value || '0');
        $('[data-ci-capa]').classList.toggle('ci-video-capa-oculta', hasta > 0 && video.currentTime >= hasta);
    });

    pintarMuestras();
    segunTipo();
    if (!reabrir()) {
        ir(raiz.dataset.ciVistaInicial === 'posts' ? 'posts' : 'crear');
    }
})();
