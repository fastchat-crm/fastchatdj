(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    if (!raiz) { return; }

    var CAMPOS = ['titulo_arte', 'subtitulo', 'boton', 'precio'];
    var CON_PLACA = ['titulo', 'subtitulo', 'precio'];
    var ESPERA = 300;
    var ZOOM_PARA_MOVER = 1.15;
    var estado = {tipo: 'publicacion', token: '', pieza: '', video: '', imagenes: [], urls: [], adaptados: [], capaUrl: '', previaUrl: '',
        cajas: {}, libre: null, deshacer: [], elegido: '', encuadre: null, destinoColor: 'color', pocoContraste: [],
        horizontales: {}, horizontalDe: '', horizontalFallo: '', borrador: '', vista: 'crear', restaurando: false, videoIA: null, consumos: []};
    var ELEMENTOS = ['titulo', 'subtitulo', 'boton', 'precio', 'logo'];
    var NOMBRES = {titulo: 'Título', subtitulo: 'Subtítulo', boton: 'Botón', precio: 'Precio', logo: 'Logo'};
    var TEXTOS_ALINEABLES = ['titulo', 'subtitulo', 'logo'];
    var CON_COLOR = ['titulo', 'subtitulo', 'boton', 'precio'];
    var CAMPO_DE = {titulo: 'titulo_arte', subtitulo: 'subtitulo', boton: 'boton', precio: 'precio'};
    var ia = {modo: '', elemento: '', campo: '', propuesta: '', video: null};
    var ESPERA_SONDEO = 8000;
    var temporizadorSondeo = null;
    var MINIMO = 0.03;
    var MAX_DESHACER = 30;
    var arrastre = null;
    var formatos = leerJson(raiz.dataset.ciFormatos);
    var temporizador = null;
    var temporizadorCapa = null;
    var temporizadorBorrador = null;
    var ESPERA_BORRADOR = 1500;
    var ESPERA_ADAPTAR = 600;
    var adaptacion = {corriendo: false, pendiente: false, temporizador: null};
    var DEFECTO = leerJson(raiz.dataset.ciLibreDefecto);
    var CON_NEGRITA = ['titulo', 'subtitulo'];
    var NOMBRES_ALINEAR = {left: 'Alineado a la izquierda', center: 'Centrado', right: 'Alineado a la derecha'};
    var ICONOS_CAPA = {titulo: 'fa-heading', subtitulo: 'fa-align-left', boton: 'fa-hand-pointer', precio: 'fa-tag',
        logo: 'fa-copyright', foto: 'fa-image'};
    var ANCHO_ARTE = 1080;
    var MARGEN_SEGURO = 0.065;
    var IMAN = 6;
    var PULSACION_LARGA = 500;
    var menu = {clave: '', tactil: false, desde: 0};
    var edicionTexto = null;
    var punteroTactil = false;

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
        var caja = pantalla ? document.body : (boton.closest('[data-ci-carga], .ci-tarjeta, .card, section') || raiz);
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

    function anotarConsumos(json) {
        (json && Array.isArray(json.consumos) ? json.consumos : []).forEach(function (id) {
            if (estado.consumos.indexOf(id) === -1) { estado.consumos.push(id); }
        });
    }

    function pedirJson(datos) {
        return pedir(datos).then(function (respuesta) { return respuesta.json(); }).then(function (json) {
            var primero = Array.isArray(json) ? (json[0] || {}) : json;
            anotarConsumos(primero);
            return primero;
        });
    }

    function pedirImagen(datos) {
        return pedir(datos).then(function (respuesta) {
            if (!respuesta.ok) {
                return respuesta.json().then(function (json) { throw new Error((json && json.message) || ''); });
            }
            return respuesta.blob().then(function (blob) {
                return {blob: blob, quitados: lista(respuesta.headers.get('X-Arte-Quitados')),
                    sobra: decodeURIComponent(respuesta.headers.get('X-Arte-Sobra') || ''),
                    cajas: leerJson(decodeURIComponent(respuesta.headers.get('X-Arte-Cajas') || '')),
                    desborda: lista(respuesta.headers.get('X-Arte-Desborda')),
                    inseguros: lista(respuesta.headers.get('X-Arte-Inseguros')),
                    pocoContraste: lista(respuesta.headers.get('X-Arte-Poco-Contraste'))};
            });
        });
    }

    function lista(valor) {
        return (valor || '').split(',').filter(Boolean);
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
        if (vista !== 'posts') {
            estado.vista = vista;
            programarGuardado();
        }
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
            programarAdaptar();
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
        var datos = {posicion: marcado('ci_arte_posicion'), logo: marcado('ci_arte_logo'), color: marcado('ci_arte_color'),
            letra: marcado('ci_arte_letra'), fondo: marcado('ci_arte_fondo'), zoom: zoom ? parseFloat(zoom.value) || 1 : 1};
        if (estado.libre) { datos.libre = estado.libre; }
        if (estado.encuadre) { datos.encuadre = estado.encuadre; }
        return datos;
    }

    function textoPost() {
        var partes = [$('[data-ci-copy]').value.trim(), $('[data-ci-hashtags]').value.trim()];
        return partes.filter(Boolean).join('\n\n');
    }

    function base() {
        return {imagen_ia: estado.token, pieza: estado.token ? '' : estado.pieza, tipo: estado.tipo,
            datos_arte: JSON.stringify(datosArte()), arte_diseno: JSON.stringify(diseno()),
            horizontales: calidadActiva() ? JSON.stringify(estado.horizontales) : ''};
    }

    function calidadActiva() {
        var casilla = $('[data-ci-calidad]');
        return Boolean(casilla && casilla.checked && !casilla.disabled && !esVideo());
    }

    function esFormatoHorizontal(formato) {
        var partes = String(formato.medidas || '').split('×');
        return partes.length === 2 && parseInt(partes[0], 10) / parseInt(partes[1], 10) >= 1.3;
    }

    function paresElegidos() {
        var pares = [];
        redesMarcadas().forEach(function (red) {
            var opciones = opcionesRed(red);
            if (!opciones) { return; }
            var elegidos = [].concat((estado.formatosElegidos || {})[red] || []);
            var lista = opciones.formatos.filter(function (f) { return elegidos.indexOf(f.clave) !== -1; });
            (lista.length ? lista : [opciones.formatos[0]]).forEach(function (formato) { pares.push([opciones, formato]); });
        });
        return pares;
    }

    function pasaraCalidad() {
        var caja = $('[data-ci-pasara-calidad]');
        if (!caja) { return; }
        var horizontales = paresElegidos().filter(function (par) { return esFormatoHorizontal(par[1]); });
        var nueva = calidadActiva() && horizontales.length && estado.horizontalDe !== claveHorizontal();
        caja.hidden = !calidadActiva();
        if (!calidadActiva()) { return; }
        if (!horizontales.length) {
            texto('[data-ci-pasara-calidad-texto]', 'Ninguno de los formatos elegidos es horizontal: no se genera nada.');
        } else if (!nueva) {
            texto('[data-ci-pasara-calidad-texto]', 'Ya tienes la imagen horizontal de este arte: no se genera otra.');
        } else {
            texto('[data-ci-pasara-calidad-texto]', 'se generará 1 imagen nueva con IA en horizontal (16:9) para ' +
                horizontales.length + (horizontales.length === 1 ? ' formato' : ' formatos') +
                ', con la misma escena, estilo y posición. Cuenta para el tope de IA del mes.');
        }
    }

    function claveHorizontal() {
        return [estado.token || estado.pieza, $('[data-ci-campo="escena"]').value.trim(), marcado('ci_estilo'),
            marcado('ci_arte_posicion')].join('|');
    }

    function prepararHorizontal(pares) {
        var horizontales = pares.filter(function (par) { return esFormatoHorizontal(par[1]); });
        estado.horizontalFallo = '';
        if (!calidadActiva() || !horizontales.length) { return Promise.resolve(); }
        if (estado.horizontalDe === claveHorizontal() && Object.keys(estado.horizontales).length) {
            horizontales.forEach(function (par) {
                if (!estado.horizontales[par[1].clave]) { estado.horizontales[par[1].clave] = estado.horizontales._token; }
            });
            return Promise.resolve();
        }
        var escena = $('[data-ci-campo="escena"]').value.trim() || $('[data-ci-idea]').value.trim();
        var listo = cargando($('[data-ci-adaptar]'), 'Creando la imagen horizontal con IA…',
            'Para los formatos horizontales, con la misma escena. Puede tardar hasta un minuto.', true);
        return pedirJson({action: 'ia_horizontal', escena: escena, estilo: marcado('ci_estilo'),
            posicion: marcado('ci_arte_posicion')}).then(function (json) {
            if (json.error || !json.token) { throw new Error(json.message || ''); }
            estado.horizontales = {_token: json.token};
            horizontales.forEach(function (par) { estado.horizontales[par[1].clave] = json.token; });
            estado.horizontalDe = claveHorizontal();
            guardarYa();
        }).catch(function (error) {
            estado.horizontales = {};
            estado.horizontalDe = '';
            estado.horizontalFallo = (error && error.message) || 'No se pudo crear la imagen horizontal.';
        }).then(function () { listo(); });
    }

    function cambiarUrl(imagen, blob, clave) {
        if (estado[clave]) { URL.revokeObjectURL(estado[clave]); }
        estado[clave] = URL.createObjectURL(blob);
        imagen.src = estado[clave];
    }

    function nombresDe(claves) {
        return claves.map(function (clave) { return (NOMBRES[clave] || clave).toLowerCase(); }).join(' y ');
    }

    function avisoArte(quitados, sobra, desborda, inseguros) {
        var caja = $('[data-ci-aviso-arte]');
        var partes = [];
        if (quitados.indexOf('subtitulo') !== -1) { partes.push('el subtítulo'); }
        if (quitados.indexOf('boton') !== -1) { partes.push('el botón'); }
        var mensaje = partes.length ? 'No cupo ' + partes.join(' ni ') + ' en este arte: acórtalo o déjalo en el copy.' : '';
        if (sobra) { mensaje += (mensaje ? ' ' : '') + 'Del título no cupo «' + sobra + '»: acórtalo.'; }
        if (desborda && desborda.length) {
            mensaje += (mensaje ? ' ' : '') + 'No entra todo el texto de ' + nombresDe(desborda) + ' en su caja: agrándala o acorta el texto.';
        }
        if (inseguros && inseguros.length) {
            mensaje += (mensaje ? ' ' : '') + 'Ojo: ' + nombresDe(inseguros) + ' queda donde la red pone sus botones y puede taparse (actívalo en «Mostrar márgenes y zonas seguras»).';
        }
        caja.textContent = mensaje;
        caja.hidden = !mensaje;
    }

    function componer() {
        programarGuardado();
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
                estado.pocoContraste = resultado.pocoContraste || [];
                recibirCajas(resultado.cajas);
                avisoArte(resultado.quitados, resultado.sobra, resultado.desborda, resultado.inseguros);
                texto('[data-ci-estado-arte]', '');
            }).catch(function (error) {
                texto('[data-ci-estado-arte]', (error && error.message) || 'No se pudo actualizar el arte.');
            });
            if (esVideo()) { capa(); }
        }, ESPERA);
    }

    function copiaCaja(caja, clave) {
        var copia = {x: Number(caja.x) || 0, y: Number(caja.y) || 0, w: Number(caja.w) || MINIMO, h: Number(caja.h) || MINIMO,
            alinear: caja.alinear || (clave === 'logo' ? 'right' : 'left'), oculto: caja.oculto === true};
        if (caja.color) { copia.color = caja.color; }
        if (caja.fondo) { copia.fondo = caja.fondo; }
        if (caja.placa) { copia.placa = caja.placa; }
        if (typeof caja.negrita === 'boolean') { copia.negrita = caja.negrita; }
        if (typeof caja.orden === 'number') { copia.orden = caja.orden; }
        return copia;
    }

    function foto() {
        var zoom = $('[data-ci-diseno="zoom"]');
        return JSON.stringify({libre: estado.libre, encuadre: estado.encuadre, zoom: zoom ? zoom.value : '1'});
    }

    function redondear(valor) {
        return Math.round(valor * 10000) / 10000;
    }

    function acotar(caja) {
        caja.w = Math.min(Math.max(caja.w, MINIMO), 1);
        caja.h = Math.min(Math.max(caja.h, MINIMO), 1);
        caja.x = Math.min(Math.max(caja.x, 0), 1 - caja.w);
        caja.y = Math.min(Math.max(caja.y, 0), 1 - caja.h);
        ['x', 'y', 'w', 'h'].forEach(function (lado) { caja[lado] = redondear(caja[lado]); });
        return caja;
    }

    function recibirCajas(cajas) {
        estado.cajas = cajas && typeof cajas === 'object' ? cajas : {};
        if (!estado.libre) {
            estado.cajasAuto = {};
            Object.keys(estado.cajas).forEach(function (clave) { estado.cajasAuto[clave] = copiaCaja(estado.cajas[clave], clave); });
        }
        if (estado.libre) {
            Object.keys(estado.cajas).forEach(function (clave) {
                if (!estado.libre[clave]) { estado.libre[clave] = copiaCaja(estado.cajas[clave], clave); }
            });
        }
        if (estado.elegido && estado.elegido !== 'foto' && !cajaDe(estado.elegido)) { estado.elegido = ''; }
        pintarCajas();
    }

    function cajaDe(clave) {
        if (estado.libre && estado.libre[clave]) { return estado.libre[clave]; }
        return estado.cajas[clave] || null;
    }

    function presentes() {
        return ELEMENTOS.filter(function (clave) { return Boolean(estado.cajas[clave] || (estado.libre && estado.libre[clave])); });
    }

    function ordenDe(clave) {
        var caja = cajaDe(clave);
        return caja && typeof caja.orden === 'number' ? caja.orden : ELEMENTOS.indexOf(clave);
    }

    function porOrden() {
        return presentes().sort(function (a, b) {
            return (ordenDe(a) - ordenDe(b)) || (ELEMENTOS.indexOf(a) - ELEMENTOS.indexOf(b));
        });
    }

    function esNegrita(clave, caja) {
        return caja && typeof caja.negrita === 'boolean' ? caja.negrita : clave === 'titulo';
    }

    function conMedio() {
        return Boolean(estado.token || estado.pieza) && !(esVideo() && !estado.video);
    }

    function formatoLienzo() {
        var medida = $('label[for="ci-tipo-' + estado.tipo + '"] .ci-tipo-medida');
        var proporcion = medida ? medida.textContent.split('·')[0].trim() : '';
        return proporcion ? 'Formato ' + proporcion : '';
    }

    function medioVisible() {
        var video = $('[data-ci-video-caja]');
        if (video && !video.hidden) { return video; }
        var previa = $('[data-ci-previa]');
        return previa && previa.getAttribute('src') && !previa.hidden ? previa : null;
    }

    function ubicar(nodo, caja) {
        nodo.style.left = (caja.x * 100) + '%';
        nodo.style.top = (caja.y * 100) + '%';
        nodo.style.width = (caja.w * 100) + '%';
        nodo.style.height = (caja.h * 100) + '%';
    }

    function pintarCajas() {
        var capaEdicion = $('[data-ci-edicion]');
        var medio = medioVisible();
        var claves = porOrden();
        if (!capaEdicion || arrastre) { return; }
        if (!medio || !medio.offsetWidth || !claves.length) {
            capaEdicion.hidden = true;
            pintarBarra();
            return;
        }
        var conFoco = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.ciElemento : '';
        capaEdicion.hidden = false;
        capaEdicion.style.left = medio.offsetLeft + 'px';
        capaEdicion.style.top = medio.offsetTop + 'px';
        capaEdicion.style.width = medio.offsetWidth + 'px';
        capaEdicion.style.height = medio.offsetHeight + 'px';
        capaEdicion.textContent = '';
        claves.forEach(function (clave) {
            var caja = cajaDe(clave);
            var nodo = document.createElement('div');
            nodo.className = 'ci-caja' + (CAMPO_DE[clave] ? ' ci-caja-texto' : '') + (caja.oculto ? ' ci-caja-oculta' : '') +
                (clave === estado.elegido ? ' ci-caja-elegida' : '');
            nodo.dataset.ciElemento = clave;
            nodo.tabIndex = 0;
            nodo.setAttribute('role', 'button');
            nodo.setAttribute('aria-pressed', clave === estado.elegido ? 'true' : 'false');
            nodo.setAttribute('aria-label', NOMBRES[clave] + (caja.oculto ? ' (oculto)' : '') + ': arrastra para moverlo, flechas para afinar, Supr para ocultarlo y clic derecho o Mayús+F10 para más opciones');
            var nombre = document.createElement('span');
            nombre.className = 'ci-caja-nombre';
            nombre.textContent = NOMBRES[clave] + (caja.oculto ? ' · oculto' : '');
            nodo.appendChild(nombre);
            ['nw', 'ne', 'sw', 'se'].forEach(function (esquina) {
                var asa = document.createElement('span');
                asa.className = 'ci-asa ci-asa-' + esquina;
                asa.dataset.ciAsa = esquina;
                asa.setAttribute('aria-hidden', 'true');
                nodo.appendChild(asa);
            });
            ubicar(nodo, caja);
            capaEdicion.appendChild(nodo);
            if (conFoco === clave) { nodo.focus({preventScroll: true}); }
        });
        pintarBarra();
    }

    function pintarBarra() {
        var elegido = estado.elegido === 'foto' ? (conMedio() ? 'foto' : '') : (estado.elegido && cajaDe(estado.elegido) ? estado.elegido : '');
        var caja = elegido && elegido !== 'foto' ? cajaDe(elegido) : null;
        var esTexto = Boolean(CAMPO_DE[elegido]);
        var nombre = formatoLienzo() || 'Arte';
        if (elegido === 'foto') {
            nombre = esVideo() ? 'Video' : 'Foto';
        } else if (caja) {
            nombre = NOMBRES[elegido] + (caja.oculto ? ' · oculto' : '');
        }
        var chip = $('[data-ci-barra-nombre]');
        chip.textContent = nombre;
        chip.title = elegido === 'foto' && !esVideo() ? 'Arrastra la foto para reencuadrarla' : elegido ? '' : 'Toca un texto, el logo o la foto para editarlo';
        chip.classList.toggle('ci-barra-nombre-elemento', Boolean(caja));
        $('[data-ci-barra-lienzo]').hidden = Boolean(elegido);
        $$('[data-ci-espejo-radio]').forEach(function (lista) {
            var valor = marcado(lista.dataset.ciEspejoRadio);
            if (valor) { lista.value = valor; }
        });
        $('[data-ci-barra-elemento]').hidden = !caja;
        var negrita = $('[data-ci-accion="negrita"]');
        negrita.hidden = CON_NEGRITA.indexOf(elegido) === -1;
        negrita.setAttribute('aria-pressed', caja && esNegrita(elegido, caja) ? 'true' : 'false');
        $('[data-ci-barra-alinear]').hidden = TEXTOS_ALINEABLES.indexOf(elegido) === -1;
        var alineacion = (caja && caja.alinear) || 'left';
        var cicloAlinear = $('[data-ci-accion="alinear-ciclo"]');
        cicloAlinear.firstElementChild.className = 'fa fa-align-' + alineacion;
        cicloAlinear.title = NOMBRES_ALINEAR[alineacion] + ' · clic para cambiar';
        cicloAlinear.setAttribute('aria-label', NOMBRES_ALINEAR[alineacion] + ', clic para cambiar');
        var ocultar = $('[data-ci-accion="ocultar"]');
        ocultar.setAttribute('aria-label', caja && caja.oculto ? 'Mostrar' : 'Ocultar');
        ocultar.title = caja && caja.oculto ? 'Mostrar' : 'Ocultar (Supr)';
        ocultar.firstElementChild.className = 'fa ' + (caja && caja.oculto ? 'fa-eye' : 'fa-eye-slash');
        $('[data-ci-barra-ocultar]').hidden = !caja;
        var conColor = CON_COLOR.indexOf(elegido) !== -1;
        $('[data-ci-barra-color]').hidden = !conColor;
        $('[data-ci-barra-destino]').hidden = elegido !== 'boton';
        var campo = elegido === 'boton' ? estado.destinoColor : 'color';
        $$('[data-ci-accion="destino"]').forEach(function (boton) {
            boton.setAttribute('aria-pressed', boton.dataset.ciValor === estado.destinoColor ? 'true' : 'false');
        });
        $$('[data-ci-accion="color"]').forEach(function (boton) {
            boton.setAttribute('aria-pressed', ((caja && caja[campo]) || '') === boton.dataset.ciValor ? 'true' : 'false');
        });
        var pocoContraste = conColor && estado.pocoContraste.indexOf(elegido) !== -1;
        $('[data-ci-barra-aviso]').hidden = !pocoContraste;
        pintarColorActual(caja ? caja[campo] || '' : '', pocoContraste);
        if (!conColor) { cerrarColor(); }
        $('[data-ci-barra-placa]').hidden = CON_PLACA.indexOf(elegido) === -1;
        $('[data-ci-barra-placa-elegir]').value = (caja && caja.placa) || '';
        $('[data-ci-barra-foto]').hidden = elegido !== 'foto';
        $('[data-ci-ia-abrir="texto"]').hidden = !esTexto;
        $('[data-ci-ia-abrir="imagen"]').hidden = !(elegido === 'foto' && !esVideo());
        $('[data-ci-ia-abrir="video"]').hidden = !(elegido === 'foto' && esVideo());
        $('[data-ci-barra-ia]').hidden = !(esTexto || elegido === 'foto');
        $('[data-ci-accion="deshacer"]').disabled = !estado.deshacer.length;
        $('[data-ci-accion="opciones"]').hidden = !elegido;
        $('[data-ci-accion="automatico"]').hidden = !estado.libre || Boolean(elegido);
        $('[data-ci-accion="centrar"]').hidden = !estado.encuadre;
        pintarCapas();
        pintarMenu();
    }

    function pintarColorActual(valor, aviso) {
        var actual = $('[data-ci-color-actual]');
        var muestra = valor ? $('[data-ci-accion="color"][data-ci-valor="' + valor + '"]') : null;
        actual.style.backgroundColor = muestra ? muestra.dataset.ciMuestra : '';
        actual.textContent = muestra ? '' : 'A';
        actual.classList.toggle('ci-color-auto', !muestra);
        var boton = $('[data-ci-color-abrir]');
        boton.classList.toggle('ci-color-boton-aviso', Boolean(aviso));
        boton.title = aviso ? 'Color · se lee poco sobre lo que tiene debajo' : 'Color';
    }

    function abrirColor(x, y) {
        var pop = $('[data-ci-color-pop]');
        if (CON_COLOR.indexOf(estado.elegido) === -1) { return; }
        pop.hidden = false;
        pop.style.left = Math.max(8, Math.min(x, window.innerWidth - pop.offsetWidth - 8)) + 'px';
        pop.style.top = Math.max(8, Math.min(y, window.innerHeight - pop.offsetHeight - 8)) + 'px';
        $('[data-ci-color-abrir]').setAttribute('aria-expanded', 'true');
        var elegida = $('[data-ci-accion="color"][aria-pressed="true"]', pop) || $('[data-ci-accion="color"]', pop);
        if (elegida) { elegida.focus({preventScroll: true}); }
    }

    function cerrarColor() {
        var pop = $('[data-ci-color-pop]');
        if (!pop || pop.hidden) { return; }
        pop.hidden = true;
        $('[data-ci-color-abrir]').setAttribute('aria-expanded', 'false');
    }

    function pintarMenu() {
        var nodoMenu = $('[data-ci-menu]');
        if (!nodoMenu || nodoMenu.hidden) { return; }
        var clave = menu.clave;
        var caja = clave === 'foto' ? null : cajaDe(clave);
        var lista = porOrden();
        var visibles = {editar: Boolean(CAMPO_DE[clave]), ia: Boolean(CAMPO_DE[clave]) || clave === 'foto', subir: clave === 'foto',
            reencuadrar: clave === 'foto' && !esVideo(), frente: Boolean(caja), atras: Boolean(caja), ocultar: Boolean(caja),
            restablecer: caja ? true : clave === 'foto' && !esVideo(), color: CON_COLOR.indexOf(clave) !== -1, deshacer: true,
            ampliar: clave === 'foto' && Boolean(window.CrearIAAmpliar)};
        $$('[data-ci-menu-accion]', nodoMenu).forEach(function (item) {
            var accion = item.dataset.ciMenuAccion;
            item.hidden = !visibles[accion];
            item.disabled = (accion === 'deshacer' && !estado.deshacer.length) ||
                ((accion === 'frente' || accion === 'atras') && lista.length < 2) ||
                (accion === 'frente' && lista[lista.length - 1] === clave) || (accion === 'atras' && lista[0] === clave);
        });
        var filas = {tamano: Boolean(caja), alinear: TEXTOS_ALINEABLES.indexOf(clave) !== -1, placa: CON_PLACA.indexOf(clave) !== -1};
        $$('[data-ci-menu-fila]', nodoMenu).forEach(function (fila) { fila.hidden = !filas[fila.dataset.ciMenuFila]; });
        $('[data-ci-menu-linea]').hidden = !caja;
        var negrita = $('[data-ci-menu-editor="negrita"]', nodoMenu);
        negrita.hidden = CON_NEGRITA.indexOf(clave) === -1;
        negrita.setAttribute('aria-checked', caja && esNegrita(clave, caja) ? 'true' : 'false');
        $$('[data-ci-menu-editor="alinear"]', nodoMenu).forEach(function (boton) {
            boton.setAttribute('aria-checked', caja && caja.alinear === boton.dataset.ciValor ? 'true' : 'false');
        });
        $('[data-ci-menu-placa]').value = (caja && caja.placa) || '';
        texto('[data-ci-menu-ocultar]', caja && caja.oculto ? 'Mostrar' : 'Ocultar');
        texto('[data-ci-menu-subir]', esVideo() ? 'Cambiar video' : 'Subir otra foto');
        texto('[data-ci-menu-ia]', clave === 'foto' ? (esVideo() ? 'Cambiar video con IA…' : 'Cambiar foto con IA…') : 'Cambiar con IA…');
    }

    function filaCapa(lista, clave) {
        var caja = clave === 'foto' ? null : cajaDe(clave);
        var fila = document.createElement('li');
        fila.className = 'ci-capa' + (clave === estado.elegido ? ' ci-capa-elegida' : '') + (caja && caja.oculto ? ' ci-capa-oculta' : '');
        var elegirCapa = document.createElement('button');
        elegirCapa.type = 'button';
        elegirCapa.className = 'ci-capa-nombre';
        elegirCapa.dataset.ciCapa = clave;
        elegirCapa.setAttribute('aria-pressed', clave === estado.elegido ? 'true' : 'false');
        var icono = document.createElement('i');
        icono.className = 'fa ' + (clave === 'foto' && esVideo() ? 'fa-video' : ICONOS_CAPA[clave]);
        icono.setAttribute('aria-hidden', 'true');
        var nombre = document.createElement('span');
        nombre.textContent = clave === 'foto' ? (esVideo() ? 'Video' : 'Foto') : NOMBRES[clave];
        var detalle = document.createElement('span');
        detalle.className = 'ci-capa-detalle';
        var control = CAMPO_DE[clave] ? $('[data-ci-campo="' + CAMPO_DE[clave] + '"]') : null;
        detalle.textContent = control ? control.value : (clave === 'foto' ? 'Fondo' : '');
        elegirCapa.appendChild(icono);
        elegirCapa.appendChild(nombre);
        elegirCapa.appendChild(detalle);
        fila.appendChild(elegirCapa);
        if (caja) {
            var ojo = document.createElement('button');
            ojo.type = 'button';
            ojo.className = 'btn btn-light btn-sm ci-capa-ojo';
            ojo.dataset.ciCapaVer = clave;
            ojo.setAttribute('aria-label', (caja.oculto ? 'Mostrar ' : 'Ocultar ') + NOMBRES[clave]);
            ojo.title = caja.oculto ? 'Mostrar' : 'Ocultar';
            var ojoIcono = document.createElement('i');
            ojoIcono.className = 'fa ' + (caja.oculto ? 'fa-eye-slash' : 'fa-eye');
            ojoIcono.setAttribute('aria-hidden', 'true');
            ojo.appendChild(ojoIcono);
            fila.appendChild(ojo);
        }
        lista.appendChild(fila);
    }

    function pintarCapas() {
        var panel = $('[data-ci-capas]');
        var lista = $('[data-ci-capas-lista]');
        if (!panel || panel.hidden || !lista) { return; }
        lista.textContent = '';
        porOrden().reverse().forEach(function (clave) { filaCapa(lista, clave); });
        if (conMedio()) { filaCapa(lista, 'foto'); }
    }

    function elegir(clave) {
        estado.elegido = clave || '';
        if (ia.modo === 'texto' && ia.elemento !== estado.elegido) { cerrarIA(); }
        if ((ia.modo === 'imagen' || ia.modo === 'video') && estado.elegido && estado.elegido !== 'foto') { cerrarIA(); }
        $$('.ci-caja').forEach(function (nodo) {
            var activa = nodo.dataset.ciElemento === estado.elegido;
            nodo.classList.toggle('ci-caja-elegida', activa);
            nodo.setAttribute('aria-pressed', activa ? 'true' : 'false');
        });
        pintarBarra();
    }

    function guardarDeshacer(antes) {
        estado.deshacer.push(antes === undefined ? foto() : antes);
        if (estado.deshacer.length > MAX_DESHACER) { estado.deshacer.shift(); }
    }

    function entrarLibre() {
        if (estado.libre) { return; }
        estado.libre = {};
        Object.keys(estado.cajas).forEach(function (clave) { estado.libre[clave] = copiaCaja(estado.cajas[clave], clave); });
    }

    function cambiar(clave, ajuste) {
        if (!clave || !cajaDe(clave)) { return; }
        guardarDeshacer();
        entrarLibre();
        if (!estado.libre[clave]) { estado.libre[clave] = copiaCaja(cajaDe(clave), clave); }
        ajuste(estado.libre[clave]);
        acotar(estado.libre[clave]);
        pintarCajas();
        componer();
    }

    function escalar(caja, factor) {
        var cx = caja.x + caja.w / 2;
        var cy = caja.y + caja.h / 2;
        caja.w *= factor;
        caja.h *= factor;
        caja.x = cx - caja.w / 2;
        caja.y = cy - caja.h / 2;
    }

    var ESQUINAS_LOGO = {sup_izq: [0, 0], sup_der: [1, 0], inf_izq: [0, 1], inf_centro: [0.5, 1], inf_der: [1, 1]};

    function logoEnEsquina(valor) {
        if (!estado.libre || !estado.libre.logo) { return; }
        var caja = estado.libre.logo;
        if (valor === 'ninguno') { return; }
        var esquina = ESQUINAS_LOGO[valor];
        if (!esquina) { return; }
        var margen = 0.065;
        caja.x = esquina[0] === 0.5 ? (1 - caja.w) / 2 : esquina[0] ? 1 - margen - caja.w : margen;
        caja.y = esquina[1] ? 1 - margen - caja.h : margen;
        caja.alinear = esquina[0] === 0.5 ? 'center' : esquina[0] ? 'right' : 'left';
        caja.oculto = false;
        acotar(caja);
    }

    function fotoIA() {
        var campos = {};
        CAMPOS.forEach(function (campo) { campos[campo] = $('[data-ci-campo="' + campo + '"]').value; });
        return JSON.stringify({libre: estado.libre, encuadre: estado.encuadre, campos: campos, token: estado.token,
            video: estado.video || ''});
    }

    function restaurarIA(previo) {
        if (previo.campos && typeof previo.campos === 'object') {
            CAMPOS.forEach(function (campo) {
                if (typeof previo.campos[campo] === 'string') { $('[data-ci-campo="' + campo + '"]').value = previo.campos[campo]; }
            });
            espejar();
        }
        if (previo.token && previo.token !== estado.token) {
            estado.token = previo.token;
            pintarTira();
        }
        if (typeof previo.video === 'string' && previo.video !== (estado.video || '')) {
            estado.video = previo.video;
            mostrarVideo();
        }
        if (previo.campos || previo.token) { programarGuardado(); }
    }

    function cerrarIA() {
        ia.modo = '';
        ia.propuesta = '';
        ia.video = null;
        $('[data-ci-ia-panel]').hidden = true;
    }

    function mostrarPanel(modo) {
        texto('[data-ci-ia-titulo]', modo === 'texto' ? 'Pedir a la IA · ' + NOMBRES[estado.elegido]
            : modo === 'video' ? 'Pedir a la IA un cambio en el video' : 'Pedir a la IA un cambio en la imagen');
        $$('[data-ci-ia-chips]').forEach(function (grupo) { grupo.hidden = grupo.dataset.ciIaChips !== modo; });
        $$('[data-ci-ia-pasara]').forEach(function (nota) { nota.hidden = nota.dataset.ciIaPasara !== modo; });
        $('[data-ci-ia-pedido]').placeholder = modo === 'texto' ? 'Ej.: hazlo más corto y directo'
            : modo === 'video' ? 'Ej.: más movimiento de cámara' : 'Ej.: que sea de noche';
        $('[data-ci-ia-panel]').hidden = false;
    }

    function ocultarPropuesta() {
        $('[data-ci-ia-propuesta]').hidden = true;
        var previa = $('[data-ci-ia-video]');
        previa.hidden = true;
        previa.removeAttribute('src');
    }

    function abrirIA(modo) {
        var campo = CAMPO_DE[estado.elegido];
        if (modo === 'texto' && !campo) { return; }
        ia.modo = modo;
        ia.elemento = estado.elegido;
        ia.campo = campo || '';
        ia.propuesta = '';
        ia.video = null;
        ocultarPropuesta();
        mostrarPanel(modo);
        $('[data-ci-ia-pedido]').value = '';
        texto('[data-ci-ia-estado]', modo === 'video' && estado.videoIA ? 'Ya se está generando un cambio en tu video…' : '');
        $('[data-ci-ia-pedido]').focus();
    }

    function pedirIA(boton) {
        var pedido = $('[data-ci-ia-pedido]').value.trim();
        if (!pedido) { texto('[data-ci-ia-estado]', 'Escribe qué quieres cambiar o elige un ejemplo.'); return; }
        if (ia.modo === 'imagen') { cambiarImagenIA(boton, pedido); return; }
        if (ia.modo === 'video') { pedirVideoIA(boton, pedido); return; }
        var campo = ia.campo;
        boton.disabled = true;
        $('[data-ci-ia-propuesta]').hidden = true;
        texto('[data-ci-ia-estado]', 'La IA está escribiendo una propuesta…');
        pedirJson({action: 'ia_elemento', campo: campo, actual: $('[data-ci-campo="' + campo + '"]').value, pedido: pedido,
            idea: $('[data-ci-idea]').value}).then(function (json) {
            if (json.error) { texto('[data-ci-ia-estado]', json.message); return; }
            if (ia.modo !== 'texto' || ia.campo !== campo) { return; }
            ia.propuesta = json.propuesta || '';
            texto('[data-ci-ia-texto]', ia.propuesta);
            $('[data-ci-ia-propuesta]').hidden = !ia.propuesta;
            texto('[data-ci-ia-estado]', '');
        }).catch(function () {
            texto('[data-ci-ia-estado]', 'No se pudo pedir el cambio. Inténtalo de nuevo.');
        }).then(function () { boton.disabled = false; });
    }

    function pedirVideoIA(boton, pedido) {
        if (estado.videoIA) { texto('[data-ci-ia-estado]', 'Ya se está generando un cambio en tu video: espera a que termine.'); return; }
        var reproductor = $('[data-ci-video]');
        boton.disabled = true;
        ocultarPropuesta();
        texto('[data-ci-ia-estado]', 'Pidiendo el clip…');
        pedirJson({action: 'ia_video', imagen_ia: estado.token, pieza: estado.token ? '' : estado.pieza, pedido: pedido,
            segundo: reproductor && reproductor.currentTime ? reproductor.currentTime.toFixed(2) : '0'}).then(function (json) {
            if (json.error) { texto('[data-ci-ia-estado]', json.message); return; }
            estado.videoIA = {id: json.id, segundos: json.segundos || 0};
            guardarYa();
            texto('[data-ci-ia-estado]', 'Generando tu clip de ' + (json.segundos || '') + ' s con IA. Tarda unos minutos: puedes seguir trabajando.');
            programarSondeo(ESPERA_SONDEO);
        }).catch(function () {
            texto('[data-ci-ia-estado]', 'No se pudo pedir el cambio. Inténtalo de nuevo.');
        }).then(function () { boton.disabled = false; });
    }

    function programarSondeo(espera) {
        clearTimeout(temporizadorSondeo);
        temporizadorSondeo = setTimeout(sondearVideo, espera);
    }

    function minutos(segundos) {
        var total = Math.max(0, parseInt(segundos, 10) || 0);
        return Math.floor(total / 60) + ':' + String(total % 60).padStart(2, '0');
    }

    function sondearVideo() {
        if (!estado.videoIA) { return; }
        var pedido = estado.videoIA;
        pedirJson({action: 'ia_video_estado', id: pedido.id}).then(function (json) {
            if (!estado.videoIA || estado.videoIA.id !== pedido.id) { return; }
            if (json.estado === 'generando') {
                if (ia.modo === 'video') { texto('[data-ci-ia-estado]', 'Generando tu clip con IA… ' + minutos(json.transcurrido)); }
                programarSondeo(ESPERA_SONDEO);
                return;
            }
            estado.videoIA = null;
            if (json.estado !== 'listo' || !json.token) {
                if (ia.modo !== 'video') { abrirIA('video'); }
                texto('[data-ci-ia-estado]', json.message || 'No se pudo generar el video.');
                guardarYa();
                return;
            }
            estado.imagenes.push({token: json.token, url: json.url, video: json.video || '', propia: true});
            pintarTira();
            if (ia.modo !== 'video') { abrirIA('video'); }
            ia.video = {token: json.token, video: json.video || ''};
            texto('[data-ci-ia-texto]', 'Tu clip nuevo está listo. Tu video no cambió: pulsa «Usar» para ponerlo.');
            var previa = $('[data-ci-ia-video]');
            previa.src = json.video || '';
            previa.hidden = !json.video;
            $('[data-ci-ia-propuesta]').hidden = false;
            texto('[data-ci-ia-estado]', '');
            guardarYa();
        }).catch(function () {
            programarSondeo(ESPERA_SONDEO * 2);
        });
    }

    function descartarPropuesta() {
        if (ia.video) {
            var token = ia.video.token;
            estado.imagenes = estado.imagenes.filter(function (imagen) { return imagen.token !== token; });
            pintarTira();
            guardarYa();
        }
        ia.propuesta = '';
        ia.video = null;
        ocultarPropuesta();
        texto('[data-ci-ia-estado]', 'Descartado: no cambió nada.');
    }

    function usarPropuesta() {
        if (ia.modo === 'video' && ia.video) {
            guardarDeshacer(fotoIA());
            estado.token = ia.video.token;
            estado.video = ia.video.video;
            ia.video = null;
            ocultarPropuesta();
            pintarTira();
            mostrarVideo();
            componer();
            guardarYa();
            texto('[data-ci-ia-estado]', 'Listo: tu video ahora es el clip nuevo. «Deshacer» vuelve al anterior.');
            pintarBarra();
            return;
        }
        if (ia.modo !== 'texto' || !ia.propuesta) { return; }
        guardarDeshacer(fotoIA());
        $('[data-ci-campo="' + ia.campo + '"]').value = ia.propuesta;
        espejar();
        componer();
        guardarYa();
        ia.propuesta = '';
        $('[data-ci-ia-propuesta]').hidden = true;
        texto('[data-ci-ia-estado]', 'Listo: se aplicó. «Deshacer» lo revierte.');
        pintarBarra();
    }

    function cambiarImagenIA(boton, pedido) {
        var escena = ($('[data-ci-campo="escena"]').value || '').trim() || $('[data-ci-idea]').value.trim();
        boton.disabled = true;
        texto('[data-ci-ia-estado]', '');
        var listo = cargando(boton, 'La IA está cambiando tu imagen…', 'Puede tardar hasta un minuto. No cierres esta página.');
        pedirJson({action: 'ia_cambiar_imagen', imagen_ia: estado.token, pieza: estado.token ? '' : estado.pieza, pedido: pedido, escena: escena,
            estilo: marcado('ci_estilo'), posicion: marcado('ci_arte_posicion') || marcado('ci_posicion'),
            tipo: estado.tipo}).then(function (json) {
            if (json.error) { texto('[data-ci-ia-estado]', json.message); return; }
            if (!json.imagen || !json.imagen.token) { texto('[data-ci-ia-estado]', 'No llegó ninguna imagen. Inténtalo de nuevo.'); return; }
            guardarDeshacer(fotoIA());
            estado.imagenes.push({token: json.imagen.token, url: json.imagen.url});
            estado.token = json.imagen.token;
            pintarTira();
            componer();
            guardarYa();
            texto('[data-ci-ia-estado]', 'Listo: la imagen nueva quedó elegida y está en la tira. «Deshacer» vuelve a la anterior.');
            pintarBarra();
        }).catch(function () {
            texto('[data-ci-ia-estado]', 'No se pudo cambiar la imagen. Inténtalo de nuevo.');
        }).then(function () { listo(); boton.disabled = false; });
    }

    function accionEditor(boton) {
        var accion = boton.dataset.ciAccion;
        if (accion === 'deshacer') {
            if (!estado.deshacer.length) { return; }
            var previo = leerJsonNulo(estado.deshacer.pop()) || {};
            estado.libre = previo.libre && typeof previo.libre === 'object' ? previo.libre : null;
            estado.encuadre = previo.encuadre && typeof previo.encuadre === 'object' ? previo.encuadre : null;
            if (previo.zoom && $('[data-ci-diseno="zoom"]')) { $('[data-ci-diseno="zoom"]').value = previo.zoom; }
            restaurarIA(previo);
            pintarCajas();
            componer();
        } else if (accion === 'centrar') {
            guardarDeshacer();
            estado.encuadre = null;
            pintarBarra();
            componer();
        } else if (accion === 'destino') {
            estado.destinoColor = boton.dataset.ciValor === 'fondo' ? 'fondo' : 'color';
            pintarBarra();
        } else if (accion === 'color') {
            var destino = estado.elegido === 'boton' ? estado.destinoColor : 'color';
            cambiar(estado.elegido, function (caja) {
                if (boton.dataset.ciValor) { caja[destino] = boton.dataset.ciValor; } else { delete caja[destino]; }
            });
        } else if (accion === 'placa') {
            cambiar(estado.elegido, function (caja) {
                if (boton.dataset.ciValor) { caja.placa = boton.dataset.ciValor; } else { delete caja.placa; }
            });
        } else if (accion === 'automatico') {
            guardarDeshacer();
            estado.libre = null;
            pintarCajas();
            componer();
        } else if (accion === 'mas' || accion === 'menos') {
            cambiar(estado.elegido, function (caja) { escalar(caja, accion === 'mas' ? 1.1 : 0.9); });
        } else if (accion === 'alinear') {
            cambiar(estado.elegido, function (caja) { caja.alinear = boton.dataset.ciValor; });
        } else if (accion === 'alinear-ciclo') {
            cambiar(estado.elegido, function (caja) {
                var orden = ['left', 'center', 'right'];
                caja.alinear = orden[(orden.indexOf(caja.alinear) + 1) % orden.length];
            });
        } else if (accion === 'ocultar') {
            cambiar(estado.elegido, function (caja) { caja.oculto = !caja.oculto; });
        } else if (accion === 'negrita') {
            var clave = estado.elegido;
            cambiar(clave, function (caja) { caja.negrita = !esNegrita(clave, caja); });
        } else if (accion === 'reencuadrar') {
            reencuadrar();
        } else if (accion === 'acercar') {
            acercarFoto(parseFloat(boton.dataset.ciValor) || 0);
        } else if (accion === 'opciones') {
            var caja = boton.getBoundingClientRect();
            abrirMenu(estado.elegido, caja.left, caja.bottom + 4, false);
        }
    }

    function moverCapa(clave, alFrente) {
        var lista = porOrden();
        if (lista.indexOf(clave) === -1) { return; }
        guardarDeshacer();
        entrarLibre();
        lista.splice(lista.indexOf(clave), 1);
        if (alFrente) { lista.push(clave); } else { lista.unshift(clave); }
        lista.forEach(function (otra, indice) {
            if (!estado.libre[otra]) { estado.libre[otra] = copiaCaja(cajaDe(otra), otra); }
            estado.libre[otra].orden = indice;
        });
        pintarCajas();
        componer();
    }

    function restablecer(clave) {
        if (clave === 'foto') {
            guardarDeshacer();
            estado.encuadre = null;
            var zoom = $('[data-ci-diseno="zoom"]');
            if (zoom) { zoom.value = 1; }
            pintarBarra();
            componer();
            return;
        }
        var base = (estado.cajasAuto && estado.cajasAuto[clave]) || DEFECTO[clave];
        if (!base) { return; }
        cambiar(clave, function (caja) {
            ['x', 'y', 'w', 'h'].forEach(function (lado) {
                if (typeof base[lado] === 'number') { caja[lado] = base[lado]; }
            });
            if (base.alinear) { caja.alinear = base.alinear; }
            caja.oculto = false;
        });
    }

    function reencuadrar() {
        var zoom = $('[data-ci-diseno="zoom"]');
        elegir('foto');
        if (zoom && (parseFloat(zoom.value) || 1) < ZOOM_PARA_MOVER) {
            guardarDeshacer();
            zoom.value = ZOOM_PARA_MOVER;
            componer();
        }
        texto('[data-ci-barra-nombre]', 'Arrastra la foto para elegir qué parte se ve');
    }

    function acercarFoto(paso) {
        var zoom = $('[data-ci-diseno="zoom"]');
        if (!zoom || !paso) { return; }
        var actual = parseFloat(zoom.value) || 1;
        var nuevo = Math.round(Math.min(Math.max(actual + paso * 0.1, 1), 2.5) * 100) / 100;
        if (nuevo === actual) { return; }
        guardarDeshacer();
        zoom.value = nuevo;
        pintarBarra();
        componer();
    }

    function abrirMenu(clave, x, y, tactil) {
        if (!clave || (clave === 'foto' ? !conMedio() : !cajaDe(clave))) { return; }
        terminarTexto(true);
        if (clave !== estado.elegido) { elegir(clave); }
        var nodoMenu = $('[data-ci-menu]');
        cerrarColor();
        menu.clave = clave;
        menu.tactil = Boolean(tactil);
        menu.desde = Date.now();
        menu.x = x;
        menu.y = y;
        nodoMenu.hidden = false;
        pintarMenu();
        var izquierda = Math.min(x + 2, window.innerWidth - nodoMenu.offsetWidth - 8);
        var arriba = Math.min(y + 2, window.innerHeight - nodoMenu.offsetHeight - 8);
        nodoMenu.style.left = Math.max(8, izquierda) + 'px';
        nodoMenu.style.top = Math.max(8, arriba) + 'px';
        var primero = itemsMenu()[0];
        if (primero) { primero.focus({preventScroll: true}); }
    }

    function itemsMenu() {
        return $$('[data-ci-menu-accion], [data-ci-menu-editor], [data-ci-menu-placa]', $('[data-ci-menu]')).filter(function (item) {
            return !item.disabled && item.offsetParent !== null;
        });
    }

    function cerrarMenu(devolverFoco) {
        var nodoMenu = $('[data-ci-menu]');
        if (!nodoMenu || nodoMenu.hidden) { return; }
        nodoMenu.hidden = true;
        if (devolverFoco) {
            var nodo = $('.ci-caja[data-ci-elemento="' + menu.clave + '"]');
            if (nodo) { nodo.focus({preventScroll: true}); }
        }
    }

    function accionMenu(accion) {
        if (menu.tactil && Date.now() - menu.desde < 350) { return; }
        var clave = menu.clave;
        cerrarMenu(['editar', 'ia', 'subir', 'color'].indexOf(accion) === -1);
        if (accion === 'color') {
            abrirColor(menu.x, menu.y);
        } else if (accion === 'deshacer') {
            accionEditor($('[data-ci-accion="deshacer"]'));
        } else if (accion === 'editar') {
            editarTexto(clave);
        } else if (accion === 'ia') {
            abrirIA(clave === 'foto' ? (esVideo() ? 'video' : 'imagen') : 'texto');
        } else if (accion === 'subir') {
            var entrada = $(esVideo() ? '#ci-video' : '#ci-foto');
            if (entrada) { entrada.click(); }
        } else if (accion === 'reencuadrar') {
            reencuadrar();
        } else if (accion === 'frente' || accion === 'atras') {
            moverCapa(clave, accion === 'frente');
        } else if (accion === 'ocultar') {
            cambiar(clave, function (caja) { caja.oculto = !caja.oculto; });
        } else if (accion === 'restablecer') {
            restablecer(clave);
        } else if (accion === 'ampliar' && window.CrearIAAmpliar) {
            window.CrearIAAmpliar.arte();
        }
    }

    function editarTexto(clave) {
        var campo = CAMPO_DE[clave];
        var caja = cajaDe(clave);
        var capaEdicion = $('[data-ci-edicion]');
        var espejo = campo ? $('[data-ci-espejo="' + campo + '"]') : null;
        if (!espejo || !caja || capaEdicion.hidden) { return; }
        terminarTexto(true);
        if (clave !== estado.elegido) { elegir(clave); }
        var editor = $('[data-ci-texto-lienzo]');
        var entrada = $('[data-ci-texto-lienzo-campo]');
        var ancho = capaEdicion.offsetWidth;
        editor.style.left = Math.max(0, capaEdicion.offsetLeft + Math.min(caja.x * ancho, ancho - 180)) + 'px';
        editor.style.top = (capaEdicion.offsetTop + caja.y * capaEdicion.offsetHeight) + 'px';
        editor.style.width = Math.min(Math.max(caja.w * ancho, 180), ancho) + 'px';
        entrada.maxLength = espejo.maxLength > 0 ? espejo.maxLength : 120;
        entrada.value = espejo.value;
        entrada.setAttribute('aria-label', 'Texto de ' + NOMBRES[clave]);
        edicionTexto = {clave: clave, campo: campo, original: espejo.value};
        editor.hidden = false;
        entrada.focus({preventScroll: true});
        entrada.setSelectionRange(entrada.value.length, entrada.value.length);
    }

    function terminarTexto(guardar) {
        if (!edicionTexto) { return; }
        var datos = edicionTexto;
        edicionTexto = null;
        var entrada = $('[data-ci-texto-lienzo-campo]');
        $('[data-ci-texto-lienzo]').hidden = true;
        if (guardar && entrada.value !== datos.original) {
            guardarDeshacer(fotoIA());
            var espejo = $('[data-ci-espejo="' + datos.campo + '"]');
            espejo.value = entrada.value;
            espejo.dispatchEvent(new Event('input', {bubbles: true}));
        }
        var nodo = $('.ci-caja[data-ci-elemento="' + datos.clave + '"]');
        if (nodo && document.activeElement === entrada) { nodo.focus({preventScroll: true}); }
    }

    function aplicarEscala(escala) {
        var lienzo = $('[data-ci-lienzo]');
        var ajustar = !(parseFloat(escala) > 0);
        estado.escalaVista = ajustar ? 'ajustar' : escala;
        lienzo.classList.toggle('ci-lienzo-ampliado', !ajustar);
        var ancho = ajustar ? '' : Math.round(ANCHO_ARTE * parseFloat(escala)) + 'px';
        $('[data-ci-previa]').style.width = ancho;
        $('[data-ci-video-caja]').style.width = ancho;
        $$('[data-ci-escala]').forEach(function (boton) {
            boton.setAttribute('aria-pressed', boton.dataset.ciEscala === estado.escalaVista ? 'true' : 'false');
        });
        terminarTexto(true);
        pintarCajas();
    }

    function imantarEje(inicio, lado, umbral, margen) {
        var lineas = [['centro', 0.5], ['inicio', 0], ['inicio', margen], ['fin', 1], ['fin', 1 - margen]];
        var mejor = null;
        lineas.forEach(function (linea) {
            var punto = linea[0] === 'centro' ? inicio + lado / 2 : linea[0] === 'inicio' ? inicio : inicio + lado;
            var distancia = Math.abs(punto - linea[1]);
            if (distancia <= umbral && (!mejor || distancia < mejor.distancia)) {
                mejor = {distancia: distancia, linea: linea[1], tipo: linea[0] === 'centro' ? 'centro' : (linea[1] === 0 || linea[1] === 1) ? 'borde' : 'margen',
                    inicio: linea[0] === 'centro' ? linea[1] - lado / 2 : linea[0] === 'inicio' ? linea[1] : linea[1] - lado};
            }
        });
        return mejor;
    }

    function imantar(caja, ancho, alto) {
        var menor = Math.min(ancho, alto);
        var guias = [];
        var enX = imantarEje(caja.x, caja.w, IMAN / ancho, MARGEN_SEGURO * menor / ancho);
        var enY = imantarEje(caja.y, caja.h, IMAN / alto, MARGEN_SEGURO * menor / alto);
        if (enX) {
            caja.x = enX.inicio;
            guias.push({eje: 'v', linea: enX.linea, tipo: enX.tipo});
        }
        if (enY) {
            caja.y = enY.inicio;
            guias.push({eje: 'h', linea: enY.linea, tipo: enY.tipo});
        }
        return guias;
    }

    function pintarGuias(guias) {
        var capaEdicion = $('[data-ci-edicion]');
        $$('.ci-guia', capaEdicion).forEach(function (guia) { guia.parentNode.removeChild(guia); });
        (guias || []).forEach(function (datos) {
            var guia = document.createElement('span');
            guia.className = 'ci-guia ci-guia-' + datos.eje + ' ci-guia-' + datos.tipo;
            guia.setAttribute('aria-hidden', 'true');
            guia.style[datos.eje === 'v' ? 'left' : 'top'] = (datos.linea * 100) + '%';
            capaEdicion.appendChild(guia);
        });
    }

    function cancelarArrastre() {
        if (!arrastre) { return; }
        clearTimeout(arrastre.pulsacion);
        if (arrastre.fondo) {
            var previa = $('[data-ci-previa]');
            previa.style.transform = '';
            previa.style.clipPath = '';
            $('[data-ci-edicion]').classList.remove('ci-edicion-moviendo');
        }
        var nodo = arrastre.nodo;
        var inicial = arrastre.inicial;
        arrastre = null;
        pintarGuias([]);
        if (nodo && inicial) { ubicar(nodo, inicial); }
    }

    function programarPulsacion(evento, clave) {
        if (!arrastre || evento.pointerType === 'mouse') { return; }
        arrastre.tactil = true;
        arrastre.pulsacion = setTimeout(function () {
            if (!arrastre || arrastre.movido) { return; }
            var x = arrastre.x0;
            var y = arrastre.y0;
            cancelarArrastre();
            abrirMenu(clave, x, y, true);
        }, PULSACION_LARGA);
    }

    function teclado(evento) {
        if ($('[data-ci-vista="arte"]').hidden) { return; }
        var nodoMenu = $('[data-ci-menu]');
        if (!nodoMenu.hidden) {
            var items = itemsMenu();
            var actual = items.indexOf(document.activeElement);
            if (evento.key === 'Escape') {
                evento.preventDefault();
                cerrarMenu(true);
            } else if ((evento.key === 'ArrowDown' || evento.key === 'ArrowUp') && evento.target.tagName !== 'SELECT') {
                evento.preventDefault();
                var siguiente = items[(actual + (evento.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length] || items[0];
                if (siguiente) { siguiente.focus(); }
            } else if (evento.key === 'Tab') {
                cerrarMenu(false);
            }
            return;
        }
        var pop = $('[data-ci-color-pop]');
        if (!pop.hidden && evento.key === 'Escape') {
            evento.preventDefault();
            cerrarColor();
            $('[data-ci-color-abrir]').focus({preventScroll: true});
            return;
        }
        var objetivo = evento.target;
        if (objetivo && (objetivo.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(objetivo.tagName))) { return; }
        if (objetivo !== document.body && !raiz.contains(objetivo)) { return; }
        var enCaja = objetivo.closest ? objetivo.closest('.ci-caja') : null;
        var clave = enCaja ? enCaja.dataset.ciElemento : estado.elegido;
        if ((evento.ctrlKey || evento.metaKey) && !evento.shiftKey && (evento.key === 'z' || evento.key === 'Z')) {
            evento.preventDefault();
            accionEditor($('[data-ci-accion="deshacer"]'));
            return;
        }
        if (evento.key === 'Escape') {
            if (estado.elegido) { elegir(''); }
            return;
        }
        if (enCaja && (evento.key === 'ContextMenu' || (evento.shiftKey && evento.key === 'F10'))) {
            evento.preventDefault();
            var rect = enCaja.getBoundingClientRect();
            abrirMenu(clave, rect.left, rect.bottom, false);
            return;
        }
        if (enCaja && (evento.key === 'Enter' || evento.key === ' ')) {
            evento.preventDefault();
            if (evento.key === 'Enter' && clave === estado.elegido && CAMPO_DE[clave]) { editarTexto(clave); } else { elegir(clave); }
            return;
        }
        if (!clave || clave === 'foto' || !cajaDe(clave)) { return; }
        var capaEdicion = $('[data-ci-edicion]');
        var px = evento.shiftKey ? 10 : 1;
        var flechas = {ArrowLeft: [-px, 0], ArrowRight: [px, 0], ArrowUp: [0, -px], ArrowDown: [0, px]};
        if (flechas[evento.key]) {
            evento.preventDefault();
            if (clave !== estado.elegido) { elegir(clave); }
            var ancho = capaEdicion.clientWidth || 540;
            var alto = capaEdicion.clientHeight || 675;
            cambiar(clave, function (caja) {
                caja.x += flechas[evento.key][0] / ancho;
                caja.y += flechas[evento.key][1] / alto;
            });
        } else if (evento.key === 'Delete' || evento.key === 'Backspace') {
            evento.preventDefault();
            if (clave !== estado.elegido) { elegir(clave); }
            cambiar(clave, function (caja) { caja.oculto = true; });
        }
    }

    function leerJsonNulo(texto) {
        try {
            var datos = JSON.parse(texto || 'null');
            return datos && typeof datos === 'object' ? datos : null;
        } catch (error) {
            return null;
        }
    }

    function empezarFondo(evento) {
        var capaEdicion = $('[data-ci-edicion]');
        if (estado.elegido !== 'foto') { elegir('foto'); }
        if (esVideo()) {
            arrastre = {nada: true, x0: evento.clientX, y0: evento.clientY, movido: false};
            return;
        }
        evento.preventDefault();
        if (capaEdicion.setPointerCapture) { capaEdicion.setPointerCapture(evento.pointerId); }
        capaEdicion.classList.add('ci-edicion-moviendo');
        arrastre = {fondo: true, x0: evento.clientX, y0: evento.clientY, ancho: capaEdicion.clientWidth || 1,
            alto: capaEdicion.clientHeight || 1, inicial: estado.encuadre || {x: 0, y: 0}, antes: foto(), movido: false, actual: null};
    }

    function moverFondo(evento) {
        var px = evento.clientX - arrastre.x0;
        var py = evento.clientY - arrastre.y0;
        if (!arrastre.movido && Math.abs(px) + Math.abs(py) < (arrastre.tactil ? 8 : 3)) { return; }
        clearTimeout(arrastre.pulsacion);
        if (!arrastre.movido) {
            var zoom = $('[data-ci-diseno="zoom"]');
            if (zoom && (parseFloat(zoom.value) || 1) < ZOOM_PARA_MOVER) {
                zoom.value = ZOOM_PARA_MOVER;
                arrastre.acerco = true;
                texto('[data-ci-barra-nombre]', 'Acercamos un poco la foto para que puedas moverla');
            }
        }
        arrastre.movido = true;
        var limite = function (valor) { return Math.round(Math.min(Math.max(valor, -0.5), 0.5) * 10000) / 10000; };
        arrastre.actual = {x: limite(arrastre.inicial.x - px / arrastre.ancho), y: limite(arrastre.inicial.y - py / arrastre.alto)};
        var previa = $('[data-ci-previa]');
        previa.style.transform = 'translate(' + px + 'px, ' + py + 'px)';
        previa.style.clipPath = 'inset(' + Math.max(0, -py) + 'px ' + Math.max(0, px) + 'px ' + Math.max(0, py) + 'px ' + Math.max(0, -px) + 'px)';
    }

    function soltarFondo(hecho) {
        var previa = $('[data-ci-previa]');
        previa.style.transform = '';
        previa.style.clipPath = '';
        $('[data-ci-edicion]').classList.remove('ci-edicion-moviendo');
        if (!hecho.movido || !hecho.actual) { pintarBarra(); return; }
        guardarDeshacer(hecho.antes);
        estado.encuadre = hecho.actual.x || hecho.actual.y ? hecho.actual : null;
        pintarBarra();
        if (hecho.acerco) { texto('[data-ci-barra-nombre]', 'Acercamos un poco la foto para que puedas moverla'); }
        componer();
    }

    function empezarArrastre(evento) {
        if (evento.button !== undefined && evento.button !== 0) { return; }
        punteroTactil = evento.pointerType !== 'mouse';
        cerrarMenu(false);
        var nodo = evento.target.closest('.ci-caja');
        if (!nodo) {
            empezarFondo(evento);
            programarPulsacion(evento, 'foto');
            return;
        }
        var clave = nodo.dataset.ciElemento;
        var asa = evento.target.closest('[data-ci-asa]');
        var capaEdicion = $('[data-ci-edicion]');
        elegir(clave);
        evento.preventDefault();
        nodo.focus({preventScroll: true});
        if (nodo.setPointerCapture) { nodo.setPointerCapture(evento.pointerId); }
        arrastre = {clave: clave, nodo: nodo, asa: asa ? asa.dataset.ciAsa : '', x0: evento.clientX, y0: evento.clientY,
            ancho: capaEdicion.clientWidth || 1, alto: capaEdicion.clientHeight || 1, inicial: copiaCaja(cajaDe(clave), clave),
            antes: foto(), movido: false, actual: null};
        programarPulsacion(evento, clave);
    }

    function seguirArrastre(evento) {
        if (!arrastre) { return; }
        var umbral = arrastre.tactil ? 8 : 3;
        if (arrastre.nada) {
            if (Math.abs(evento.clientX - arrastre.x0) + Math.abs(evento.clientY - arrastre.y0) >= umbral) {
                clearTimeout(arrastre.pulsacion);
                arrastre.movido = true;
            }
            return;
        }
        if (arrastre.fondo) { moverFondo(evento); return; }
        var dx = (evento.clientX - arrastre.x0) / arrastre.ancho;
        var dy = (evento.clientY - arrastre.y0) / arrastre.alto;
        if (!arrastre.movido && Math.abs(evento.clientX - arrastre.x0) + Math.abs(evento.clientY - arrastre.y0) < umbral) { return; }
        clearTimeout(arrastre.pulsacion);
        arrastre.movido = true;
        var ini = arrastre.inicial;
        var caja = copiaCaja(ini, arrastre.clave);
        var asa = arrastre.asa;
        if (!asa) {
            caja.x = ini.x + dx;
            caja.y = ini.y + dy;
        } else {
            if (asa.indexOf('e') !== -1) { caja.w = ini.w + dx; }
            if (asa.indexOf('w') !== -1) { caja.w = ini.w - dx; caja.x = ini.x + Math.min(dx, ini.w - MINIMO); }
            if (asa.indexOf('s') !== -1) { caja.h = ini.h + dy; }
            if (asa.indexOf('n') !== -1) { caja.h = ini.h - dy; caja.y = ini.y + Math.min(dy, ini.h - MINIMO); }
        }
        arrastre.actual = acotar(caja);
        if (!asa) {
            var guias = imantar(arrastre.actual, arrastre.ancho, arrastre.alto);
            acotar(arrastre.actual);
            pintarGuias(guias);
        }
        ubicar(arrastre.nodo, arrastre.actual);
    }

    function terminarArrastre() {
        if (!arrastre) { return; }
        var hecho = arrastre;
        arrastre = null;
        clearTimeout(hecho.pulsacion);
        pintarGuias([]);
        if (hecho.nada) { return; }
        if (hecho.fondo) { soltarFondo(hecho); return; }
        if (!hecho.movido || !hecho.actual) { return; }
        guardarDeshacer(hecho.antes);
        entrarLibre();
        estado.libre[hecho.clave] = hecho.actual;
        pintarCajas();
        componer();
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
            guardarYa();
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
            guardarYa();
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
            guardarYa();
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
            guardarYa();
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
            var propios = opciones.formatos.filter(function (formato) { return !formato.aparte; });
            var apartes = opciones.formatos.filter(function (formato) { return formato.aparte; });
            var elegido = propios.filter(function (formato) { return elegidos && elegidos.indexOf(formato.clave) !== -1; })[0] || propios[0];
            if (propios.length) {
                var titulo = document.createElement('span');
                titulo.className = 'ci-red-formato-titulo';
                titulo.textContent = esHistoria() ? 'Historia' : (red === 'instagram' || red === 'facebook' ? 'Publicación en el feed' : 'Publicación');
                zona.appendChild(titulo);
            }
            propios.forEach(function (formato) {
                zona.appendChild(opcionFormato(red, formato, 'radio', formato === elegido));
            });
            apartes.forEach(function (formato) {
                var casilla = opcionFormato(red, formato, 'checkbox', Boolean(elegidos && elegidos.indexOf(formato.clave) !== -1));
                $('label', casilla).textContent = 'También como ' + formato.nombre.split(' ')[0].toLowerCase() + ' ';
                var aparte = document.createElement('span');
                aparte.className = 'ci-tenue';
                aparte.textContent = formato.medidas + ' · pieza aparte';
                $('label', casilla).appendChild(aparte);
                zona.appendChild(casilla);
            });
            var otros = propios.filter(function (formato) { return formato !== elegido; });
            if (otros.length && !esVideo()) {
                var descarga = document.createElement('div');
                descarga.className = 'ci-red-descarga';
                var rotulo = document.createElement('span');
                rotulo.className = 'ci-tenue';
                rotulo.textContent = 'Solo para descargar:';
                descarga.appendChild(rotulo);
                otros.forEach(function (formato) {
                    var boton = document.createElement('button');
                    boton.type = 'button';
                    boton.className = 'btn btn-light btn-sm';
                    boton.dataset.ciDescargar = red;
                    boton.dataset.ciDescargarFormato = formato.clave;
                    boton.textContent = formato.nombre;
                    descarga.appendChild(boton);
                });
                zona.appendChild(descarga);
            }
        });
        guardarFormatos();
        $$('[data-ci-red-caja]').forEach(function (caja) { asegurarCuenta(caja.dataset.ciRedCaja); });
        pintarCopys();
        extras();
        pintarResumen();
    }

    function esHistoria() {
        return estado.tipo === 'historia';
    }

    function opcionFormato(red, formato, clase, marcada) {
        var envoltura = document.createElement('div');
        envoltura.className = 'form-check';
        var casilla = document.createElement('input');
        casilla.type = clase;
        casilla.className = 'form-check-input';
        casilla.id = 'ci-formato-' + red + '-' + formato.clave;
        casilla.value = formato.clave;
        casilla.dataset.ciFormato = red;
        if (clase === 'radio') { casilla.name = 'ci_feed_' + red; }
        casilla.checked = marcada;
        var etiqueta = document.createElement('label');
        etiqueta.className = 'form-check-label';
        etiqueta.htmlFor = casilla.id;
        etiqueta.textContent = formato.nombre + ' ';
        var medida = document.createElement('span');
        medida.className = 'ci-tenue';
        medida.textContent = formato.medidas;
        etiqueta.appendChild(medida);
        envoltura.appendChild(casilla);
        envoltura.appendChild(etiqueta);
        return envoltura;
    }

    function formatosParaEnviar() {
        var redes = redesMarcadas();
        var tocados = estado.formatosTocados || {};
        var salida = {};
        Object.keys(estado.formatosElegidos || {}).forEach(function (red) {
            if (redes.indexOf(red) !== -1 || tocados[red]) { salida[red] = estado.formatosElegidos[red]; }
        });
        return salida;
    }

    function redSinCuenta() {
        var redes = redesMarcadas();
        var formatos = formatosParaEnviar();
        return Object.keys(formatos).filter(function (red) { return formatos[red].length && redes.indexOf(red) === -1; })[0] || '';
    }

    function aprueba() {
        var cuentas = $$('[data-ci-cuenta]:checked').filter(function (cuenta) { return !cuenta.disabled; });
        return cuentas.length > 0 && cuentas.every(function (cuenta) { return cuenta.hasAttribute('data-ci-aprueba'); });
    }

    function lineaResumen(red) {
        var nombre = nombreRed(red);
        if (esVideo()) {
            if (red === 'instagram') { return nombre + ': sale como reel (se ve en el feed y en Reels)'; }
            if (red === 'facebook') { return nombre + ': reel si dura de 3 a 90 s; si no, video del feed'; }
            return nombre + ': 1 video';
        }
        if (esHistoria()) { return nombre + ': 1 historia (24 h)'; }
        var opciones = opcionesRed(red);
        if (!opciones) { return nombre + ': 1 publicación'; }
        var elegidos = [].concat((estado.formatosElegidos || {})[red] || []);
        var propios = opciones.formatos.filter(function (f) { return !f.aparte; });
        var propio = propios.filter(function (f) { return elegidos.indexOf(f.clave) !== -1; })[0] || propios[0];
        var proporcion = propio ? propio.nombre.replace(/^[^0-9]*/, '') : '';
        var texto;
        if (propio && propio.clave === 'tiktok') {
            texto = nombre + ': 1 foto vertical';
        } else {
            texto = nombre + ': 1 publicación ' + proporcion + (red === 'instagram' || red === 'facebook' ? ' en el feed' : '');
        }
        opciones.formatos.forEach(function (f) {
            if (f.aparte && elegidos.indexOf(f.clave) !== -1) { texto += ' + 1 historia (24 h)'; }
        });
        return texto;
    }

    function pintarResumen() {
        var caja = $('[data-ci-resumen]');
        if (!caja) { return; }
        var redes = redesMarcadas();
        caja.hidden = !redes.length;
        if (!redes.length) { return; }
        var lista = $('[data-ci-resumen-lista]');
        lista.textContent = '';
        redes.forEach(function (red) {
            var item = document.createElement('li');
            item.textContent = lineaResumen(red);
            lista.appendChild(item);
        });
        var ahora = $('[data-ci-ahora]');
        var cuando;
        if (ahora && ahora.checked) {
            cuando = aprueba() ? 'Como puedes aprobar, queda aprobado y se publica ahora mismo.'
                : 'Queda «Por aprobar»: saldrá apenas el dueño o un supervisor lo apruebe.';
        } else {
            cuando = aprueba() ? 'Queda «Por aprobar» a la hora elegida; puedes aprobarlo desde el Planificador.'
                : 'Queda «Por aprobar» a la hora elegida, hasta que el dueño o un supervisor lo apruebe.';
        }
        texto('[data-ci-resumen-texto]', cuando);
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
        var pares = paresElegidos();
        pares.forEach(function (par) { estado.adaptados.push([par[0].red, par[1].clave]); });
        return prepararHorizontal(pares).then(function () {
            pasaraCalidad();
            return pintarAdaptados(grilla, pares);
        });
    }

    function programarAdaptar() {
        window.clearTimeout(adaptacion.temporizador);
        adaptacion.temporizador = window.setTimeout(correrAdaptar, ESPERA_ADAPTAR);
    }

    function correrAdaptar() {
        if (adaptacion.corriendo) {
            adaptacion.pendiente = true;
            return;
        }
        if (esVideo() || !redesMarcadas().length) {
            adaptar();
            return;
        }
        adaptacion.corriendo = true;
        var caja = $('[data-ci-adaptados-caja]');
        caja.hidden = false;
        var listo = cargando(caja, 'Adaptando tu arte a cada red…', 'Así se verá en cada formato que marcaste.');
        Promise.resolve(adaptar()).catch(function () {}).then(function () {
            listo();
            adaptacion.corriendo = false;
            if (adaptacion.pendiente) {
                adaptacion.pendiente = false;
                correrAdaptar();
            }
        });
    }

    function cuentasDe(caja) {
        return $$('[data-ci-cuenta]', caja).filter(function (cuenta) { return !cuenta.disabled; });
    }

    function asegurarCuenta(red, marcarSola) {
        var caja = $('[data-ci-red-caja="' + red + '"]');
        if (!caja) { return; }
        var cuentas = cuentasDe(caja);
        var marcadas = cuentas.filter(function (cuenta) { return cuenta.checked; });
        var formatos = $$('[data-ci-formato]:checked', caja);
        if (marcarSola && formatos.length && !marcadas.length && cuentas.length === 1) {
            cuentas[0].checked = true;
            marcadas = cuentas;
        }
        var aviso = $('[data-ci-red-elige]', caja);
        if (aviso) { aviso.hidden = !(formatos.length && !marcadas.length && cuentas.length > 1); }
    }

    function pintarAdaptados(grilla, pares) {
        return Promise.all(pares.map(function (par) {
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
            if (calidadActiva() && esFormatoHorizontal(par[1])) {
                var nota = document.createElement('span');
                nota.className = 'ci-adaptado-nota d-block' + (estado.horizontales[par[1].clave] ? '' : ' ci-adaptado-nota-fallo');
                nota.textContent = estado.horizontales[par[1].clave] ? 'Imagen nueva con IA en horizontal'
                    : (estado.horizontalFallo || 'No se pudo crear la imagen horizontal') + ' Se adaptó tu arte.';
                pie.insertBefore(nota, descargar);
            }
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

    function descargarTodo(boton) {
        var listo;
        var antes = estado.adaptados.length ? Promise.resolve() : (adaptar() || Promise.resolve());
        antes.then(function () {
            if (!estado.adaptados.length) { return; }
            listo = cargando(boton, 'Armando tu .zip…', 'Todas las redes y formatos a tamaño completo, con el copy de cada red.', true);
            var datos = base();
            datos.action = 'descargar_zip';
            datos.pares = JSON.stringify(estado.adaptados);
            datos.textos_red = JSON.stringify(textosRed());
            datos.texto = textoPost();
            return pedir(datos).then(function (respuesta) {
                if (!respuesta.ok) {
                    return respuesta.json().then(function (json) { throw new Error((json && json.message) || ''); });
                }
                return respuesta.blob();
            }).then(function (blob) {
                var url = URL.createObjectURL(blob);
                var enlace = document.createElement('a');
                enlace.href = url;
                enlace.download = 'crear-con-ia.zip';
                document.body.appendChild(enlace);
                enlace.click();
                enlace.remove();
                setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
                texto('[data-ci-estado-adaptar]', 'Listo: descargaste todo en un .zip.');
            }).catch(function (error) {
                texto('[data-ci-estado-adaptar]', (error && error.message) || 'No se pudo armar el .zip. Inténtalo de nuevo.');
            });
        }).then(function () { if (listo) { listo(); } });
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
        var falta = redSinCuenta();
        if (falta) {
            error.textContent = 'Marca la cuenta de ' + nombreRed(falta) + ' o quita sus formatos.';
            error.hidden = false;
            return;
        }
        var datos = base();
        datos.action = 'enviar';
        datos.pieza = estado.pieza;
        datos.borrador = estado.borrador;
        datos.consumos = JSON.stringify(estado.consumos);
        datos.cuentas = cuentas;
        datos.titulo = $('[data-ci-campo="titulo_arte"]').value.trim();
        datos.texto = textoPost();
        datos.idea = $('[data-ci-idea]').value;
        datos.copy = $('[data-ci-copy]').value;
        datos.hashtags = $('[data-ci-hashtags]').value;
        datos.formatos_red = JSON.stringify(formatosParaEnviar());
        datos.textos_red = JSON.stringify(textosRed());
        var ahora = $('[data-ci-ahora]');
        datos.publicar_ahora = ahora && ahora.checked ? '1' : '';
        datos.programada_para = $('[data-ci-fecha]').value;
        datos.hasta = $('[data-ci-hasta]').value;
        if (window.PautaCrear) { datos.pauta = window.PautaCrear.datos('ci'); }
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

    function tokensBorrador() {
        var tokens = [];
        estado.imagenes.forEach(function (imagen) {
            if (imagen.token && tokens.indexOf(imagen.token) === -1) { tokens.push(imagen.token); }
        });
        if (estado.token && tokens.indexOf(estado.token) === -1) { tokens.push(estado.token); }
        Object.keys(estado.horizontales || {}).forEach(function (clave) {
            var token = estado.horizontales[clave];
            if (typeof token === 'string' && token && tokens.indexOf(token) === -1) { tokens.push(token); }
        });
        return tokens;
    }

    function instantanea() {
        var campos = {};
        CAMPOS.concat(['escena']).forEach(function (campo) {
            var control = $('[data-ci-campo="' + campo + '"]');
            campos[campo] = control ? control.value : '';
        });
        var copias = estado.textosRed || {};
        $$('[data-ci-copy-red]').forEach(function (caja) { copias[caja.dataset.ciCopyRed] = caja.value; });
        var calidad = $('[data-ci-calidad]');
        return {tipo: estado.tipo, vista: estado.vista, idea: $('[data-ci-idea]').value, campos: campos,
            posicion: marcado('ci_posicion'), estilo: marcado('ci_estilo'), variantes: $('[data-ci-variantes]').value,
            copy: $('[data-ci-copy]').value, hashtags: $('[data-ci-hashtags]').value, diseno: diseno(),
            cuentas: $$('[data-ci-cuenta]:checked').map(function (c) { return c.value; }),
            formatos: estado.formatosElegidos || {}, textos_red: copias, fecha: $('[data-ci-fecha]').value,
            hasta: $('[data-ci-hasta]').value, calidad: Boolean(calidad && calidad.checked),
            horizontales: estado.horizontales || {}, horizontal_de: estado.horizontalDe, video_ia: estado.videoIA || null,
            consumos: estado.consumos.slice(),
            imagenes: estado.imagenes.filter(function (imagen) { return imagen.token; }).map(function (imagen) {
                return {token: imagen.token, propia: Boolean(imagen.propia)};
            })};
    }

    function hayAlgo() {
        return Boolean($('[data-ci-idea]').value.trim() || $('[data-ci-campo="titulo_arte"]').value.trim() ||
            estado.imagenes.length || $('[data-ci-copy]').value.trim());
    }

    function guardarBorrador() {
        if (estado.pieza || estado.restaurando || estado.tipo === 'carrusel' || estado.tipo === 'reel' || !hayAlgo()) { return; }
        texto('[data-ci-guardado]', 'Guardando…');
        pedirJson({action: 'guardar_borrador', borrador: estado.borrador, datos: JSON.stringify(instantanea()),
            tokens: JSON.stringify(tokensBorrador()), elegido: estado.token}).then(function (json) {
            if (json.error || !json.borrador) {
                texto('[data-ci-guardado]', json.message || 'No se pudo guardar el borrador.');
                return;
            }
            estado.borrador = String(json.borrador);
            if (window.history && window.history.replaceState) {
                var direccion = new URL(window.location.href);
                direccion.searchParams.delete('vista');
                direccion.searchParams.delete('filtro');
                direccion.searchParams.set('borrador', estado.borrador);
                window.history.replaceState(null, '', direccion.pathname + direccion.search);
            }
            var ahora = new Date();
            texto('[data-ci-guardado]', 'Borrador guardado ' + String(ahora.getHours()).padStart(2, '0') + ':' +
                String(ahora.getMinutes()).padStart(2, '0'));
        }).catch(function () {
            texto('[data-ci-guardado]', 'No se pudo guardar el borrador.');
        });
    }

    function programarGuardado() {
        if (estado.pieza || estado.restaurando) { return; }
        clearTimeout(temporizadorBorrador);
        temporizadorBorrador = setTimeout(guardarBorrador, ESPERA_BORRADOR);
    }

    function guardarYa() {
        clearTimeout(temporizadorBorrador);
        guardarBorrador();
    }

    function restaurarBorrador() {
        var guardado = leerJson(raiz.dataset.ciBorrador);
        if (!guardado.id) { return false; }
        var datos = guardado.datos || {};
        if (datos.tipo === 'carrusel' || datos.tipo === 'reel') { return false; }
        estado.restaurando = true;
        estado.borrador = String(guardado.id);
        estado.consumos = Array.isArray(datos.consumos) ? datos.consumos.slice() : [];
        if (datos.tipo) { marcar('ci_tipo', datos.tipo); }
        segunTipo();
        $('[data-ci-idea]').value = datos.idea || '';
        var campos = datos.campos || {};
        CAMPOS.concat(['escena']).forEach(function (campo) {
            var control = $('[data-ci-campo="' + campo + '"]');
            if (control && typeof campos[campo] === 'string') { control.value = campos[campo]; }
        });
        if (datos.posicion) { marcar('ci_posicion', datos.posicion); }
        if (datos.estilo) { marcar('ci_estilo', datos.estilo); }
        if (datos.variantes) { $('[data-ci-variantes]').value = datos.variantes; }
        $('[data-ci-copy]').value = datos.copy || '';
        $('[data-ci-hashtags]').value = datos.hashtags || '';
        var guardadoDiseno = datos.diseno || {};
        ['posicion', 'logo', 'color', 'letra', 'fondo'].forEach(function (campo) {
            if (guardadoDiseno[campo]) { marcar('ci_arte_' + campo, guardadoDiseno[campo]); }
        });
        if (guardadoDiseno.zoom) { $('[data-ci-diseno="zoom"]').value = guardadoDiseno.zoom; }
        estado.libre = guardadoDiseno.libre && typeof guardadoDiseno.libre === 'object' ? guardadoDiseno.libre : null;
        estado.encuadre = guardadoDiseno.encuadre && typeof guardadoDiseno.encuadre === 'object' ? guardadoDiseno.encuadre : null;
        var cuentas = (datos.cuentas || []).map(String);
        $$('[data-ci-cuenta]').forEach(function (cuenta) { cuenta.checked = cuentas.indexOf(cuenta.value) !== -1; });
        estado.formatosElegidos = datos.formatos || {};
        estado.textosRed = datos.textos_red || {};
        if (datos.fecha) { $('[data-ci-fecha]').value = datos.fecha; }
        if (datos.hasta) { $('[data-ci-hasta]').value = datos.hasta; }
        var calidad = $('[data-ci-calidad]');
        if (calidad) { calidad.checked = Boolean(datos.calidad); }
        var disponibles = {};
        var propias = {};
        (datos.imagenes || []).forEach(function (imagen) { if (imagen && imagen.propia) { propias[imagen.token] = true; } });
        var horizontalesGuardadas = Object.keys(datos.horizontales || {}).map(function (clave) { return datos.horizontales[clave]; });
        (guardado.imagenes || []).forEach(function (imagen) { disponibles[imagen.token] = imagen; });
        estado.imagenes = (guardado.imagenes || []).filter(function (imagen) {
            return horizontalesGuardadas.indexOf(imagen.token) === -1 || (datos.imagenes || []).some(function (otra) { return otra && otra.token === imagen.token; });
        }).map(function (imagen) {
            return {token: imagen.token, url: imagen.url, video: imagen.video || '', propia: Boolean(imagen.propia || propias[imagen.token])};
        });
        estado.token = disponibles[datos.elegido] ? datos.elegido : (estado.imagenes[0] ? estado.imagenes[0].token : '');
        estado.video = estado.token && disponibles[estado.token] ? disponibles[estado.token].video || '' : '';
        estado.horizontales = {};
        Object.keys(datos.horizontales || {}).forEach(function (clave) {
            if (disponibles[datos.horizontales[clave]]) { estado.horizontales[clave] = datos.horizontales[clave]; }
        });
        estado.horizontalDe = Object.keys(estado.horizontales).length ? datos.horizontal_de || '' : '';
        estado.videoIA = datos.video_ia && datos.video_ia.id ? {id: String(datos.video_ia.id), segundos: datos.video_ia.segundos || 0} : null;
        if (estado.videoIA) { programarSondeo(1000); }
        pintarTira();
        mostrarVideo();
        espejar();
        pasara();
        var vista = datos.vista === 'arte' || datos.vista === 'redes' ? datos.vista : 'crear';
        if (vista !== 'crear' && !estado.token) { vista = 'crear'; }
        ir(vista);
        estado.restaurando = false;
        texto('[data-ci-guardado]', 'Borrador recuperado');
        return true;
    }

    function duplicar(boton) {
        boton.disabled = true;
        var datos = {action: 'duplicar'};
        if (boton.dataset.ciDuplicarBorrador) { datos.borrador = boton.dataset.ciDuplicarBorrador; }
        if (boton.dataset.ciDuplicarPieza) { datos.pieza = boton.dataset.ciDuplicarPieza; }
        pedirJson(datos).then(function (json) {
            if (json.error || !json.to) { window.alert(json.message || 'No se pudo duplicar.'); boton.disabled = false; return; }
            window.location.href = json.to;
        }).catch(function () {
            window.alert('No se pudo duplicar el post.');
            boton.disabled = false;
        });
    }

    function eliminarBorrador(boton) {
        if (!window.confirm('¿Eliminar este borrador? Se borran sus imágenes y no se puede deshacer.')) { return; }
        boton.disabled = true;
        pedirJson({action: 'eliminar_borrador', borrador: boton.dataset.ciEliminarBorrador}).then(function (json) {
            if (json.error) { window.alert(json.message || 'No se pudo eliminar.'); boton.disabled = false; return; }
            var tarjeta = $('[data-ci-borrador-tarjeta="' + boton.dataset.ciEliminarBorrador + '"]');
            if (tarjeta) { tarjeta.parentNode.removeChild(tarjeta); }
            if (String(boton.dataset.ciEliminarBorrador) === estado.borrador) { estado.borrador = ''; }
        }).catch(function () {
            window.alert('No se pudo eliminar el borrador.');
            boton.disabled = false;
        });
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
        if (guardado.libre && typeof guardado.libre === 'object') { estado.libre = guardado.libre; }
        if (guardado.encuadre && typeof guardado.encuadre === 'object') { estado.encuadre = guardado.encuadre; }
        if (arte.posicion) { marcar('ci_posicion', arte.posicion); }
        $('[data-ci-idea]').value = abierta.idea || '';
        $('[data-ci-copy]').value = abierta.copy || (abierta.hashtags ? '' : abierta.texto || '');
        $('[data-ci-hashtags]').value = abierta.hashtags || '';
        estado.textosRed = abierta.textos_red && typeof abierta.textos_red === 'object' ? abierta.textos_red : {};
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
        if (boton.dataset.ciMenuAccion) { accionMenu(boton.dataset.ciMenuAccion); return; }
        if (boton.dataset.ciMenuEditor) {
            if (menu.tactil && Date.now() - menu.desde < 350) { return; }
            accionEditor({dataset: {ciAccion: boton.dataset.ciMenuEditor, ciValor: boton.dataset.ciValor || ''}});
            return;
        }
        if (boton.hasAttribute('data-ci-color-abrir')) {
            if ($('[data-ci-color-pop]').hidden) {
                var rectColor = boton.getBoundingClientRect();
                abrirColor(rectColor.left, rectColor.bottom + 6);
            } else {
                cerrarColor();
            }
            return;
        }
        if (boton.dataset.ciCapa) {
            elegir(boton.dataset.ciCapa === estado.elegido ? '' : boton.dataset.ciCapa);
            return;
        }
        if (boton.dataset.ciCapaVer) {
            cambiar(boton.dataset.ciCapaVer, function (caja) { caja.oculto = !caja.oculto; });
            return;
        }
        if (boton.dataset.ciEscala) { aplicarEscala(boton.dataset.ciEscala); return; }
        if (boton.hasAttribute('data-ci-capas-abrir')) {
            var panelCapas = $('[data-ci-capas]');
            panelCapas.hidden = !panelCapas.hidden;
            boton.setAttribute('aria-expanded', panelCapas.hidden ? 'false' : 'true');
            pintarCapas();
            return;
        }
        if (boton.dataset.ciAccion) { accionEditor(boton); return; }
        if (boton.dataset.ciIaAbrir) { abrirIA(boton.dataset.ciIaAbrir); return; }
        if (boton.hasAttribute('data-ci-ia-cerrar')) { cerrarIA(); return; }
        if (boton.hasAttribute('data-ci-ia-chip')) {
            $('[data-ci-ia-pedido]').value = boton.textContent.trim();
            pedirIA($('[data-ci-ia-pedir]'));
            return;
        }
        if (boton.hasAttribute('data-ci-ia-pedir')) { pedirIA(boton); return; }
        if (boton.hasAttribute('data-ci-ia-usar')) { usarPropuesta(); return; }
        if (boton.hasAttribute('data-ci-ia-descartar')) { descartarPropuesta(); return; }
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
                var elegida = estado.imagenes.filter(function (imagen) { return imagen.token === estado.token; })[0];
                if (esVideo() && elegida && elegida.video) {
                    estado.video = elegida.video;
                    mostrarVideo();
                }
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
            correrAdaptar();
        } else if (boton.dataset.ciDescargar) {
            descargar(boton.dataset.ciDescargar, boton.dataset.ciDescargarFormato);
        } else if (boton.hasAttribute('data-ci-descargar-todo')) {
            descargarTodo(boton);
        } else if (boton.hasAttribute('data-ci-enviar')) {
            enviar(boton);
        } else if (boton.dataset.ciEliminarBorrador) {
            eliminarBorrador(boton);
        } else if (boton.dataset.ciDuplicarBorrador || boton.dataset.ciDuplicarPieza) {
            duplicar(boton);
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
        if (campo.dataset.ciEspejoRadio) {
            var radio = $('input[name="' + campo.dataset.ciEspejoRadio + '"][value="' + campo.value + '"]');
            if (radio && !radio.checked && !radio.disabled) {
                radio.checked = true;
                radio.dispatchEvent(new Event('change', {bubbles: true}));
            }
            return;
        }
        if (campo.hasAttribute('data-ci-menu-placa')) {
            var placaMenu = campo.value;
            var claveMenu = menu.clave;
            cerrarMenu(true);
            cambiar(claveMenu, function (caja) {
                if (placaMenu) { caja.placa = placaMenu; } else { delete caja.placa; }
            });
            return;
        }
        if (campo.hasAttribute('data-ci-barra-placa-elegir')) {
            var valorPlaca = campo.value;
            cambiar(estado.elegido, function (caja) {
                if (valorPlaca) { caja.placa = valorPlaca; } else { delete caja.placa; }
            });
            return;
        }
        if (campo.name === 'ci_tipo') {
            segunTipo();
        } else if (campo.dataset.ciSubir) {
            subir(campo);
        } else if (campo.dataset.ciDiseno || campo.hasAttribute('data-ci-guias')) {
            if (campo.name === 'ci_arte_posicion' && estado.libre) {
                guardarDeshacer();
                estado.libre = null;
            } else if (campo.name === 'ci_arte_logo' && estado.libre && estado.libre.logo) {
                guardarDeshacer();
                logoEnEsquina(campo.value);
                pintarCajas();
            }
            componer();
        } else if (campo.hasAttribute('data-ci-variantes')) {
            pasara();
        } else if (campo.dataset.ciCuenta) {
            pintarRedes();
            pasaraCalidad();
            programarAdaptar();
        } else if (campo.dataset.ciFormato) {
            estado.formatosTocados = estado.formatosTocados || {};
            estado.formatosTocados[campo.dataset.ciFormato] = true;
            guardarFormatos();
            var antes = redesMarcadas().length;
            asegurarCuenta(campo.dataset.ciFormato, true);
            if (redesMarcadas().length !== antes) {
                pintarRedes();
            }
            pasaraCalidad();
            pintarResumen();
            programarAdaptar();
        } else if (campo.hasAttribute('data-ci-ahora')) {
            $('[data-ci-fecha]').disabled = campo.checked;
            pintarResumen();
        } else if (campo.hasAttribute('data-ci-calidad')) {
            pasaraCalidad();
            programarAdaptar();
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

    var capaEdicion = $('[data-ci-edicion]');
    capaEdicion.addEventListener('pointerdown', empezarArrastre);
    capaEdicion.addEventListener('pointermove', seguirArrastre);
    capaEdicion.addEventListener('pointerup', terminarArrastre);
    capaEdicion.addEventListener('pointercancel', terminarArrastre);
    $('[data-ci-lienzo]').addEventListener('contextmenu', function (evento) {
        evento.preventDefault();
        if (evento.target.closest('[data-ci-texto-lienzo]')) { return; }
        var tactil = punteroTactil || Boolean(arrastre && arrastre.tactil);
        if (arrastre) { cancelarArrastre(); }
        var nodo = evento.target.closest('.ci-caja');
        abrirMenu(nodo ? nodo.dataset.ciElemento : 'foto', evento.clientX, evento.clientY, tactil);
    });
    capaEdicion.addEventListener('dblclick', function (evento) {
        var nodo = evento.target.closest('.ci-caja');
        if (nodo && CAMPO_DE[nodo.dataset.ciElemento]) { editarTexto(nodo.dataset.ciElemento); }
    });
    document.addEventListener('keydown', teclado);
    document.addEventListener('pointerdown', function (evento) {
        var nodoMenu = $('[data-ci-menu]');
        if (!nodoMenu.hidden && !nodoMenu.contains(evento.target)) { cerrarMenu(false); }
        var pop = $('[data-ci-color-pop]');
        if (!pop.hidden && !pop.contains(evento.target) && !evento.target.closest('[data-ci-color-abrir]')) { cerrarColor(); }
    }, true);
    window.addEventListener('resize', function () { cerrarMenu(false); terminarTexto(true); });
    window.addEventListener('scroll', function () { cerrarMenu(false); cerrarColor(); }, {passive: true});
    $('.ci-editor-centro').addEventListener('pointerdown', function (evento) {
        if (evento.target === evento.currentTarget || evento.target === $('[data-ci-lienzo]')) { elegir(''); }
    });
    var entradaTexto = $('[data-ci-texto-lienzo-campo]');
    entradaTexto.addEventListener('keydown', function (evento) {
        if (evento.key === 'Enter') {
            evento.preventDefault();
            terminarTexto(true);
        } else if (evento.key === 'Escape') {
            evento.preventDefault();
            terminarTexto(false);
        }
    });
    entradaTexto.addEventListener('blur', function () { terminarTexto(true); });
    capaEdicion.addEventListener('focusin', function (evento) {
        var nodo = evento.target.closest('.ci-caja');
        if (nodo && nodo.dataset.ciElemento !== estado.elegido) { elegir(nodo.dataset.ciElemento); }
    });
    $('[data-ci-previa]').addEventListener('load', pintarCajas);
    window.addEventListener('resize', pintarCajas);

    var video = $('[data-ci-video]');
    video.addEventListener('loadedmetadata', pintarCajas);
    video.addEventListener('timeupdate', function () {
        var hasta = parseFloat($('[data-ci-hasta]').value || '0');
        $('[data-ci-capa]').classList.toggle('ci-video-capa-oculta', hasta > 0 && video.currentTime >= hasta);
    });

    $('[data-ci-ia-pedido]').addEventListener('keydown', function (evento) {
        if (evento.key === 'Enter') {
            evento.preventDefault();
            pedirIA($('[data-ci-ia-pedir]'));
        } else if (evento.key === 'Escape') {
            cerrarIA();
        }
    });

    raiz.addEventListener('input', programarGuardado);
    raiz.addEventListener('change', programarGuardado);

    pintarMuestras();
    segunTipo();
    if (!reabrir() && !restaurarBorrador()) {
        ir(raiz.dataset.ciVistaInicial === 'posts' ? 'posts' : 'crear');
    }
})();
