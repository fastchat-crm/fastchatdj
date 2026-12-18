(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    var panel = raiz ? raiz.querySelector('[data-ed]') : null;
    if (!raiz) { return; }

    function leerJson(texto) {
        try {
            var datos = JSON.parse(texto || '{}');
            return datos && typeof datos === 'object' ? datos : {};
        } catch (error) {
            return {};
        }
    }

    function csrf() {
        var campo = raiz.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function unico(json) { return Array.isArray(json) ? (json[0] || {}) : json; }

    function pedir(datos, alSubir, alSalir) {
        var form = new FormData();
        Object.keys(datos).forEach(function (clave) {
            if (datos[clave] !== undefined && datos[clave] !== null) { form.append(clave, datos[clave]); }
        });
        form.append('csrfmiddlewaretoken', csrf());
        if (alSubir) {
            return new Promise(function (resolver, rechazar) {
                var xhr = new XMLHttpRequest();
                xhr.open('POST', raiz.dataset.ciUrl);
                xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
                xhr.upload.addEventListener('progress', function (evento) { if (evento.lengthComputable && evento.total) { alSubir(evento.loaded / evento.total); } });
                xhr.upload.addEventListener('load', function () { alSubir(1); });
                xhr.addEventListener('load', function () {
                    if (xhr.status === 413) { rechazar(new Error('El archivo es demasiado grande para subirlo.')); return; }
                    try { resolver(unico(JSON.parse(xhr.responseText))); } catch (fallo) { rechazar(new Error('No se pudo subir el archivo. Inténtalo de nuevo.')); }
                });
                xhr.addEventListener('error', function () { rechazar(new Error('Se cortó la conexión mientras subía el archivo. Inténtalo de nuevo.')); });
                xhr.send(form);
            });
        }
        return fetch(raiz.dataset.ciUrl, {method: 'POST', body: form, credentials: 'same-origin', keepalive: alSalir === true,
            headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(function (respuesta) { return respuesta.json(); })
            .then(unico);
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest ? evento.target.closest('[data-ci-editar-video]') : null;
        if (!boton) { return; }
        evento.preventDefault();
        boton.disabled = true;
        var datos = {action: 'edicion_abrir'};
        datos[boton.dataset.ciEditarOrigen === 'borrador' ? 'borrador' : 'pieza'] = boton.dataset.ciEditarVideo;
        pedir(datos).then(function (json) {
            if (json.error || !json.url) { throw new Error(json.message || ''); }
            window.location.href = json.url;
        }).catch(function (fallo) {
            window.alert((fallo && fallo.message) || 'No se pudo abrir el video para editarlo.');
            boton.disabled = false;
        });
    });

    if (!panel) { return; }

    var K = {
        BASE: panel.dataset.edBase || '',
        MAX_ESCENAS: parseInt(panel.dataset.edMaxEscenas, 10) || 12,
        MAX_SEGUNDOS: parseInt(panel.dataset.edMaxSegundos, 10) || 90,
        TRANSICION: parseFloat(panel.dataset.edTransicion) || 0.5,
        ZONA_SUP: parseFloat(panel.dataset.edZonaSup) || 13.5,
        ZONA_INF: parseFloat(panel.dataset.edZonaInf) || 33.3,
        MARGEN_X: parseFloat(panel.dataset.edMargenX) || 8,
        TAM_TEXTO: parseFloat(panel.dataset.edTam) || 3.33,
        MAX_PISTAS: parseInt(panel.dataset.edMaxPistas, 10) || 8,
        MINIMO: 0.5,
        COLORES: Object.assign({principal: '#1d4ed8', secundario: '#0ea5e9', acento: '#f59e0b', oscuro: '#14161A'}, leerJson(panel.dataset.edColores)),
        NOMBRES_COLOR: {principal: 'Principal', secundario: 'Secundario', acento: 'Acento', oscuro: 'Oscuro'}
    };
    var ESPERA_SONDEO = 4000;
    var ESPERA_GUARDADO = 1500;
    var porGuardar = false;
    var respaldo = window.CIRespaldo || null;
    var TOPE_HISTORIAL = 60;

    var estado = {escenas: [], textos: [], subtitulos: [], audios: [], mantener: true, elegida: -1, sel: {tipo: 'escena', i: -1},
        borrador: '', tarea: '', t: 0, reproduciendo: false, versiones: [], contador: 0, relojInicio: 0, tiempoInicio: 0,
        escenaActual: -1, tiras: {}, tirasPedidas: {}, temporizador: 0, guardado: 0, ocupado: false, deshacer: [], rehacer: [], ultima: '', tPila: 0};

    var oyentes = {};
    function on(nombre, funcion) { (oyentes[nombre] = oyentes[nombre] || []).push(funcion); }
    function emitir(nombre, dato) { (oyentes[nombre] || []).forEach(function (funcion) { funcion(dato); }); }

    function $(selector, ambito) { return (ambito || panel).querySelector(selector); }
    function $$(selector, ambito) { return Array.prototype.slice.call((ambito || panel).querySelectorAll(selector)); }
    function texto(selector, valor) {
        var nodo = $(selector);
        if (nodo) { nodo.classList.remove('ed-progreso'); nodo.textContent = valor || ''; }
    }
    function nodo(etiqueta, clase, contenido) {
        var elemento = document.createElement(etiqueta);
        if (clase) { elemento.className = clase; }
        if (contenido) { elemento.textContent = contenido; }
        return elemento;
    }
    function avanceEstimado(segundos, estimado) { return Math.min(95, 100 * (1 - Math.exp(-(segundos || 0) / (estimado || 30)))); }

    function carga(donde, opciones) {
        var tarjeta = typeof donde === 'string' ? $(donde) : donde;
        var capa = nodo('div', 'ed-carga');
        capa.setAttribute('role', 'status');
        capa.setAttribute('aria-live', 'polite');
        var ventana = nodo('div', 'ed-carga-ventana');
        var icono = nodo('i', 'fa ' + (opciones.icono || 'fa-wand-magic-sparkles') + ' ed-carga-icono');
        icono.setAttribute('aria-hidden', 'true');
        var titulo = nodo('strong', 'ed-carga-titulo', opciones.titulo);
        var detalle = nodo('span', 'ed-carga-detalle', opciones.detalle || '');
        var barra = nodo('span', 'ed-carga-barra');
        var relleno = nodo('span', 'ed-carga-relleno');
        var pie = nodo('span', 'ed-carga-pie');
        barra.appendChild(relleno);
        [icono, titulo, detalle, barra, pie].forEach(function (parte) { ventana.appendChild(parte); });
        capa.appendChild(ventana);
        var inicio = Date.now();
        var desde = inicio;
        var real = opciones.real ? 0 : null;
        function pintar() {
            var segundos = Math.floor((Date.now() - inicio) / 1000);
            var porcentaje = real === null ? avanceEstimado((Date.now() - desde) / 1000, opciones.estimado) : real * 100;
            relleno.style.width = Math.max(3, porcentaje) + '%';
            pie.textContent = (real === null ? '' : Math.round(porcentaje) + ' % · ') + segundos + ' s' + (opciones.nota === false ? '' : ' · No cierres esta página');
        }
        var reloj = window.setInterval(pintar, 1000);
        pintar();
        tarjeta.classList.add('ed-con-carga');
        tarjeta.appendChild(capa);
        return {
            avance: function (fraccion) { real = entre(fraccion, 0, 1); pintar(); },
            estimar: function (estimado) { real = null; desde = Date.now(); if (estimado) { opciones.estimado = estimado; } pintar(); },
            textos: function (nuevoTitulo, nuevoDetalle) {
                if (nuevoTitulo) { titulo.textContent = nuevoTitulo; }
                if (nuevoDetalle !== undefined) { detalle.textContent = nuevoDetalle; }
            },
            cerrar: function () {
                window.clearInterval(reloj);
                if (capa.parentNode) { capa.parentNode.removeChild(capa); }
                if (!tarjeta.querySelector('.ed-carga')) { tarjeta.classList.remove('ed-con-carga'); }
            }
        };
    }

    function progreso(selector, mensaje, segundos, estimado, fraccion) {
        var linea = $(selector);
        if (!linea) { return; }
        linea.textContent = '';
        linea.classList.add('ed-progreso');
        var icono = nodo('i', 'fa fa-spinner fa-spin ed-progreso-icono');
        icono.setAttribute('aria-hidden', 'true');
        var barra = nodo('span', 'ed-progreso-barra');
        var relleno = nodo('span', 'ed-progreso-relleno');
        relleno.style.width = Math.max(3, fraccion === undefined || fraccion === null ? avanceEstimado(segundos, estimado) : fraccion * 100) + '%';
        barra.appendChild(relleno);
        linea.appendChild(icono);
        linea.appendChild(nodo('span', 'ed-progreso-texto', mensaje));
        linea.appendChild(barra);
    }

    function trabajando(nombre, activo) {
        var boton = $('[data-ed-pestana="' + nombre + '"]');
        if (boton) { boton.classList.toggle('ed-pestana-trabajando', Boolean(activo)); }
    }
    function entre(valor, minimo, maximo) { return Math.min(maximo, Math.max(minimo, valor)); }
    function redondear(valor) { return Math.round(valor * 100) / 100; }
    function numero(valor, defecto) {
        var n = parseFloat(String(valor).replace(',', '.'));
        return isFinite(n) ? n : defecto;
    }
    function uid() { estado.contador += 1; return 'e' + estado.contador; }
    function formatoTiempo(segundos) {
        var s = Math.max(0, Math.round(segundos));
        return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
    }

    function velocidadDe(escena) { return escena.tipo === 'imagen' ? 1 : (escena.velocidad || 1); }

    function duracionEscena(escena) {
        return escena.tipo === 'imagen' ? escena.duracion : (escena.salida - escena.entrada) / velocidadDe(escena);
    }

    function solape(anterior, escena) {
        if (!anterior || escena.transicion === 'ninguna') { return 0; }
        return Math.round(Math.min(K.TRANSICION, duracionEscena(anterior) / 2, duracionEscena(escena) / 2) * 1000) / 1000;
    }

    function tiempos() {
        var salida = [];
        estado.escenas.forEach(function (escena, i) {
            var inicio = i ? salida[i - 1][1] - solape(estado.escenas[i - 1], escena) : 0;
            salida.push([inicio, inicio + duracionEscena(escena)]);
        });
        return salida;
    }

    function total() {
        var pasos = tiempos();
        return pasos.length ? pasos[pasos.length - 1][1] : 0;
    }

    function urlFuente(escena) { return K.BASE + escena.fuente; }
    function urlMiniatura(escena) { return escena.tipo === 'imagen' ? K.BASE + escena.fuente : K.BASE + escena.fuente.replace(/\.[a-z0-9]+$/, '.jpg'); }

    function escenaDe(ficha, previa) {
        var base = {uid: uid(), fuente: ficha.fuente, tipo: ficha.tipo, entrada: 0, salida: ficha.duracion, duracion: ficha.tipo === 'imagen' ? 4 : ficha.duracion,
            clip: ficha.duracion, transicion: 'ninguna', silencio: false, audio: Boolean(ficha.audio), velocidad: 1, volumen: 1};
        return Object.assign(base, previa || {});
    }

    function edicionJson() {
        return JSON.stringify({
            escenas: estado.escenas.map(function (e) {
                return e.tipo === 'imagen' ? {fuente: e.fuente, duracion: e.duracion, transicion: e.transicion}
                    : {fuente: e.fuente, entrada: e.entrada, salida: e.salida, transicion: e.transicion, silencio: e.silencio,
                        velocidad: e.velocidad || 1, volumen: e.volumen === undefined ? 1 : e.volumen};
            }),
            textos: estado.textos, subtitulos: estado.subtitulos,
            audios: estado.audios.map(function (a) {
                var pista = {tipo: a.tipo, nombre: a.nombre, inicio: a.inicio, entrada: a.entrada, salida: a.salida, volumen: a.volumen,
                    fade_in: a.fade_in, fade_out: a.fade_out, repetir: a.repetir};
                if (a.token) { pista.token = a.token; } else { pista.fuente = a.fuente; }
                return pista;
            }),
            musica: {}, mantener_audio: estado.mantener
        });
    }

    function instantanea() {
        return JSON.stringify({escenas: estado.escenas, textos: estado.textos, subtitulos: estado.subtitulos, audios: estado.audios, mantener: estado.mantener});
    }

    function pintarHistorial() {
        var atras = $('[data-ed-deshacer]');
        var adelante = $('[data-ed-rehacer]');
        if (atras) { atras.disabled = !estado.deshacer.length; }
        if (adelante) { adelante.disabled = !estado.rehacer.length; }
    }

    function registrar() {
        var actual = instantanea();
        if (actual === estado.ultima) { return; }
        var ahora = Date.now();
        if (ahora - estado.tPila > 450) {
            estado.deshacer.push(estado.ultima);
            if (estado.deshacer.length > TOPE_HISTORIAL) { estado.deshacer.shift(); }
        }
        estado.tPila = ahora;
        estado.rehacer = [];
        estado.ultima = actual;
        pintarHistorial();
    }

    function aplicar(captura) {
        var datos = leerJson(captura);
        estado.escenas = datos.escenas || [];
        estado.textos = datos.textos || [];
        estado.subtitulos = datos.subtitulos || [];
        estado.audios = datos.audios || [];
        estado.mantener = datos.mantener !== false;
        $('[data-ed-mantener]').checked = estado.mantener;
        estado.elegida = Math.min(estado.elegida, estado.escenas.length - 1);
        if (estado.sel.tipo === 'escena') { estado.sel.i = estado.elegida; }
        estado.ultima = captura;
        estado.tPila = 0;
        pintarEscena();
        irA(estado.t);
        cambio(false, true);
        pintarHistorial();
    }

    function deshacer() {
        if (!estado.deshacer.length) { return; }
        estado.rehacer.push(estado.ultima);
        aplicar(estado.deshacer.pop());
    }

    function rehacer() {
        if (!estado.rehacer.length) { return; }
        estado.deshacer.push(estado.ultima);
        aplicar(estado.rehacer.pop());
    }

    function marcarGuardado(mensaje) {
        var nodo = document.querySelector('[data-ci-guardado]');
        if (nodo) { nodo.textContent = mensaje; }
    }

    function programarGuardado() {
        window.clearTimeout(estado.guardado);
        if (!estado.escenas.length) { return; }
        porGuardar = true;
        estado.guardado = window.setTimeout(guardar, ESPERA_GUARDADO);
    }

    function guardar(alSalir) {
        porGuardar = false;
        if (!estado.escenas.length || (respaldo && respaldo.ocupado())) { return Promise.resolve(); }
        var antes = estado.borrador;
        var envio = {action: 'edicion_guardar', borrador: antes, edicion: edicionJson()};
        var sello = respaldo ? respaldo.sello() : 0;
        if (respaldo) { respaldo.anotar('editar', sello, envio, ''); }
        if (alSalir === true && !antes) { return Promise.resolve(); }
        marcarGuardado('Guardando…');
        return pedir(envio, null, alSalir).then(function (json) {
            if (json.error) { porGuardar = true; marcarGuardado(json.message || 'No se pudo guardar la edición.'); return; }
            if (respaldo) { respaldo.confirmar('editar', sello, antes, String(json.borrador)); }
            estado.borrador = String(json.borrador);
            marcarGuardado('Edición guardada');
            if (window.history && window.history.replaceState) {
                var direccion = new URL(window.location.href);
                direccion.searchParams.set('borrador', estado.borrador);
                window.history.replaceState(null, '', direccion.pathname + direccion.search);
            }
        }).catch(function () { porGuardar = true; marcarGuardado('No se pudo guardar la edición.'); });
    }

    function guardarAlSalir() {
        if (!porGuardar) { return; }
        window.clearTimeout(estado.guardado);
        guardar(true);
    }

    function cambio(ligero, sinHistorial) {
        pintarContador();
        pintarPasara();
        if (!sinHistorial) { registrar(); }
        emitir(ligero ? 'ligero' : 'estructura');
        programarGuardado();
    }

    function pintarContador() {
        var segundos = total();
        var nodo = $('[data-ed-contador]');
        nodo.textContent = estado.escenas.length ? '· ' + estado.escenas.length + ' escenas · ' + formatoTiempo(segundos) : '';
        nodo.classList.toggle('text-danger', segundos > K.MAX_SEGUNDOS + 0.01);
        var maximo = $('[data-ed-tiempo]');
        maximo.max = String(Math.max(0, redondear(segundos)));
        texto('[data-ed-reloj]', formatoTiempo(estado.t) + ' / ' + formatoTiempo(segundos));
    }

    function pintarPasara() {
        var segundos = total();
        var partes = estado.escenas.length + (estado.escenas.length === 1 ? ' escena' : ' escenas');
        if (estado.textos.length) { partes += ', ' + estado.textos.length + (estado.textos.length === 1 ? ' texto' : ' textos'); }
        if (estado.subtitulos.length) { partes += ', subtítulos'; }
        if (estado.audios.length) { partes += ' y ' + estado.audios.length + (estado.audios.length === 1 ? ' pista de audio' : ' pistas de audio'); }
        texto('[data-ed-pasara]', estado.escenas.length ? 'Se arma un video nuevo de ' + Math.round(segundos) + ' s en 9:16 con ' + partes + '. No gasta IA. Tarda unos minutos en segundo plano y puedes seguir trabajando. Tu video original no cambia: la versión nueva queda en este borrador y tú decides si la usas.' : 'Agrega al menos una escena.');
        $('[data-ed-armar]').disabled = !estado.escenas.length || estado.ocupado || panel.hasAttribute('data-ed-sin-motor') || segundos > K.MAX_SEGUNDOS + 0.01;
    }

    function error(mensaje) {
        var nodo = $('[data-ed-error]');
        nodo.textContent = mensaje || '';
        nodo.hidden = !mensaje;
    }

    function elegir(tipo, indice, saltar) {
        estado.sel = {tipo: tipo, i: indice};
        if (tipo === 'escena') {
            estado.elegida = indice;
            pintarEscena();
            if (saltar !== false && indice >= 0) { irA(tiempos()[indice][0] + 0.01); }
        } else if (saltar !== false) {
            var lista = tipo === 'texto' ? estado.textos : (tipo === 'subtitulo' ? estado.subtitulos : null);
            var item = lista ? lista[indice] : estado.audios[indice];
            var inicio = item ? item.inicio : 0;
            var fin = item ? (lista ? item.fin : inicio + (item.salida - item.entrada)) : 0;
            if (item && (estado.t < inicio || estado.t > fin)) { irA(inicio + 0.01); }
        }
        emitir('seleccion');
    }

    function seleccionar(indice, saltar) { elegir('escena', indice, saltar); }

    function pintarEscena() {
        var escena = estado.escenas[estado.elegida];
        $('[data-ed-sin-escena]').hidden = Boolean(escena);
        $('[data-ed-escena-caja]').hidden = !escena;
        if (!escena) { return; }
        var video = escena.tipo === 'video';
        $('[data-ed-recorte-caja]').hidden = !video;
        $('[data-ed-duracion-caja]').hidden = video;
        $('[data-ed-velocidad-caja]').hidden = !video;
        $('[data-ed-silencio-caja]').hidden = !video || !escena.audio;
        if (video) {
            var entrada = $('[data-ed-entrada]');
            var salida = $('[data-ed-salida]');
            entrada.max = salida.max = String(escena.clip);
            entrada.value = String(escena.entrada);
            salida.value = String(escena.salida);
            texto('[data-ed-entrada-valor]', redondear(escena.entrada) + ' s');
            texto('[data-ed-salida-valor]', redondear(escena.salida) + ' s (dura ' + redondear(duracionEscena(escena)) + ' s)');
            $$('[data-ed-velocidad]').forEach(function (radio) { radio.checked = parseFloat(radio.value) === velocidadDe(escena); });
        } else {
            $('[data-ed-duracion]').value = String(escena.duracion);
            texto('[data-ed-duracion-valor]', redondear(escena.duracion) + ' s');
        }
        var volumen = escena.volumen === undefined ? 1 : escena.volumen;
        $('[data-ed-volumen-clip]').value = String(volumen);
        texto('[data-ed-volumen-clip-valor]', Math.round(volumen * 100) + ' %');
        $('[data-ed-silencio]').checked = escena.silencio;
        var primera = estado.elegida === 0;
        $$('[data-ed-transicion-radio]').forEach(function (radio) {
            radio.checked = radio.value === (primera ? 'ninguna' : escena.transicion);
            radio.disabled = primera;
        });
        $('[data-ed-transicion-nota]').hidden = !primera;
    }

    function mover(desde, hasta) {
        if (hasta < 0 || hasta >= estado.escenas.length || desde === hasta) { return; }
        var escena = estado.escenas.splice(desde, 1)[0];
        estado.escenas.splice(hasta, 0, escena);
        estado.escenas[0].transicion = 'ninguna';
        estado.elegida = hasta;
        estado.sel = {tipo: 'escena', i: hasta};
        pintarEscena();
        cambio();
    }

    function aviso(mensaje) { texto('[data-ed-estado-subida]', mensaje); }

    function agregarEscena(escena) {
        if (estado.escenas.length >= K.MAX_ESCENAS) {
            aviso('Una edición lleva hasta ' + K.MAX_ESCENAS + ' escenas.');
            return false;
        }
        estado.escenas.push(escena);
        if (estado.escenas.length === 1) { escena.transicion = 'ninguna'; }
        return true;
    }

    function subirArchivos(archivos) {
        var cola = Array.prototype.slice.call(archivos);
        var total = cola.length;
        var numero = 0;
        var ventana = null;
        function siguiente() {
            var archivo = cola.shift();
            if (!archivo) {
                if (ventana) { ventana.cerrar(); ventana = null; }
                return;
            }
            numero += 1;
            var cual = total > 1 ? ' (' + numero + ' de ' + total + ')' : '';
            if (!ventana) { ventana = carga('[data-ed-tarjeta-linea]', {titulo: 'Subiendo tu archivo', icono: 'fa-cloud-arrow-up', real: true}); }
            ventana.textos('Subiendo tu archivo' + cual, archivo.name || '');
            ventana.avance(0);
            aviso('');
            pedir({action: 'edicion_subir', archivo: archivo}, function (fraccion) {
                if (fraccion >= 1) {
                    ventana.textos('Preparando tu archivo' + cual, 'Ya subió: lo estamos revisando para ponerlo en la línea de tiempo.');
                    ventana.estimar(6);
                } else {
                    ventana.avance(fraccion);
                }
            }).then(function (json) {
                if (json.error) { throw new Error(json.message || ''); }
                if (!agregarEscena(escenaDe(json))) { cola.length = 0; siguiente(); return; }
                estado.elegida = estado.escenas.length - 1;
                estado.sel = {tipo: 'escena', i: estado.elegida};
                pintarEscena();
                cambio();
                pedirTira(json.fuente);
                if (estado.escenas.length === 1) { irA(0); }
                siguiente();
            }).catch(function (fallo) {
                aviso((fallo && fallo.message) || 'No se pudo subir ese archivo.');
                if (cola.length) { window.setTimeout(siguiente, 1500); } else if (ventana) { ventana.cerrar(); ventana = null; }
            });
        }
        siguiente();
    }

    function cortarEscena() {
        var donde = escenaEn(estado.t);
        var escena = estado.escenas[donde.indice];
        if (!escena) { aviso('Sube un clip o una imagen para poder cortar.'); return; }
        var local = estado.t - donde.paso[0];
        var duracion = duracionEscena(escena);
        if (local < K.MINIMO || duracion - local < K.MINIMO) { aviso('Pon el cabezal dentro de la escena, al menos medio segundo lejos de sus bordes.'); return; }
        if (estado.escenas.length >= K.MAX_ESCENAS) { aviso('Una edición lleva hasta ' + K.MAX_ESCENAS + ' escenas.'); return; }
        var segunda = Object.assign({}, escena, {uid: uid(), transicion: 'ninguna'});
        if (escena.tipo === 'imagen') {
            segunda.duracion = redondear(duracion - local);
            escena.duracion = redondear(local);
        } else {
            var punto = redondear(escena.entrada + local * velocidadDe(escena));
            segunda.entrada = punto;
            escena.salida = punto;
        }
        estado.escenas.splice(donde.indice + 1, 0, segunda);
        estado.elegida = donde.indice + 1;
        estado.sel = {tipo: 'escena', i: estado.elegida};
        aviso('');
        pintarEscena();
        cambio();
    }

    function cortar() {
        var sel = estado.sel;
        var t = estado.t;
        if (sel.tipo === 'texto' || sel.tipo === 'subtitulo') {
            var lista = sel.tipo === 'texto' ? estado.textos : estado.subtitulos;
            var item = lista[sel.i];
            if (item && t > item.inicio + 0.2 && t < item.fin - 0.2) {
                var copia = Object.assign({}, item, {inicio: redondear(t)});
                item.fin = redondear(t);
                lista.splice(sel.i + 1, 0, copia);
                aviso('');
                cambio();
                return;
            }
        } else if (sel.tipo === 'audio') {
            var pista = estado.audios[sel.i];
            if (pista) {
                var local = t - pista.inicio;
                var largo = pista.salida - pista.entrada;
                if (local > 0.2 && local < largo - 0.2) {
                    var otra = Object.assign({}, pista, {inicio: redondear(t), entrada: redondear(pista.entrada + local), repetir: false, fade_in: 0});
                    pista.salida = redondear(pista.entrada + local);
                    pista.repetir = false;
                    pista.fade_out = 0;
                    estado.audios.splice(sel.i + 1, 0, otra);
                    aviso('');
                    cambio();
                    return;
                }
            }
        }
        cortarEscena();
    }

    function pedirTira(fuente) {
        if (!fuente || estado.tiras[fuente] || estado.tirasPedidas[fuente] || !/\.(mp4|mov|webm)$/.test(fuente)) { return; }
        estado.tirasPedidas[fuente] = true;
        pedir({action: 'edicion_cuadros', fuente: fuente}).then(function (json) {
            if (json.error || !json.url) { return; }
            estado.tiras[fuente] = json;
            emitir('ligero');
        }).catch(function () { estado.tirasPedidas[fuente] = false; });
    }

    function pedirTiras() { estado.escenas.forEach(function (escena) { pedirTira(escena.fuente); }); }

    function congelar() {
        var donde = escenaEn(estado.t);
        var escena = estado.escenas[donde.indice];
        if (!escena || escena.tipo !== 'video') { aviso('Pon el cabezal sobre un clip para congelar su cuadro.'); return; }
        if (estado.escenas.length + 2 > K.MAX_ESCENAS) { aviso('Congelar un cuadro suma hasta dos escenas y una edición lleva ' + K.MAX_ESCENAS + '.'); return; }
        var local = estado.t - donde.paso[0];
        var segundo = redondear(escena.entrada + local * velocidadDe(escena));
        var boton = $('[data-ed-congelar]');
        boton.disabled = true;
        aviso('');
        var ventana = carga('[data-ed-tarjeta-linea]', {titulo: 'Sacando el cuadro', detalle: 'Convertimos ese momento del clip en una imagen fija.', icono: 'fa-snowflake', estimado: 4, nota: false});
        pedir({action: 'edicion_congelar', fuente: escena.fuente, segundo: segundo}).then(function (json) {
            if (json.error) { throw new Error(json.message || ''); }
            var indice = estado.escenas.indexOf(escena);
            if (indice < 0) { return; }
            var fija = escenaDe(json, {duracion: 2, transicion: 'ninguna'});
            var duracion = duracionEscena(escena);
            var piezas = [fija];
            if (local >= K.MINIMO && duracion - local >= K.MINIMO) {
                var resto = Object.assign({}, escena, {uid: uid(), transicion: 'ninguna', entrada: segundo});
                escena.salida = segundo;
                piezas.push(resto);
                indice += 1;
            } else if (local < K.MINIMO) {
                fija.transicion = escena.transicion;
                escena.transicion = 'ninguna';
                estado.escenas.splice(indice, 0, fija);
                if (indice === 0) { fija.transicion = 'ninguna'; }
                piezas = [];
            } else {
                indice += 1;
            }
            Array.prototype.splice.apply(estado.escenas, [indice, 0].concat(piezas));
            estado.elegida = estado.escenas.indexOf(fija);
            estado.sel = {tipo: 'escena', i: estado.elegida};
            aviso('Listo: el cuadro quedó como una imagen de 2 s. Ajusta su duración en la pestaña Escena.');
            pintarEscena();
            cambio();
        }).catch(function (fallo) {
            aviso((fallo && fallo.message) || 'No se pudo sacar el cuadro.');
        }).then(function () { ventana.cerrar(); boton.disabled = false; });
    }

    function quitarSeleccion() {
        var sel = estado.sel;
        if (sel.i < 0) { return; }
        if (sel.tipo === 'escena') {
            var i = sel.i;
            estado.escenas.splice(i, 1);
            if (estado.escenas.length) { estado.escenas[0].transicion = 'ninguna'; }
            estado.elegida = Math.min(i, estado.escenas.length - 1);
            estado.sel = {tipo: 'escena', i: estado.elegida};
            pintarEscena();
            irA(estado.t);
        } else {
            var lista = sel.tipo === 'texto' ? estado.textos : (sel.tipo === 'subtitulo' ? estado.subtitulos : estado.audios);
            lista.splice(sel.i, 1);
            estado.sel = {tipo: sel.tipo, i: -1};
        }
        cambio();
    }

    function escenaEn(t) {
        var pasos = tiempos();
        var indice = 0;
        pasos.forEach(function (paso, i) { if (t >= paso[0] - 0.0001) { indice = i; } });
        return {indice: indice, paso: pasos[indice]};
    }

    function mostrarEscena(indice, local, reproducir) {
        var escena = estado.escenas[indice];
        var video = $('[data-ed-video]');
        var imagen = $('[data-ed-imagen]');
        $('[data-ed-vacio]').hidden = Boolean(escena);
        if (!escena) {
            video.hidden = imagen.hidden = true;
            return;
        }
        if (escena.tipo === 'imagen') {
            video.pause();
            video.hidden = true;
            imagen.hidden = false;
            if (imagen.dataset.fuente !== escena.fuente) { imagen.src = urlFuente(escena); imagen.dataset.fuente = escena.fuente; }
            estado.escenaActual = indice;
            return;
        }
        imagen.hidden = true;
        video.hidden = false;
        video.muted = escena.silencio || !estado.mantener || !escena.audio;
        video.volume = entre(escena.volumen === undefined ? 1 : escena.volumen, 0, 1);
        video.playbackRate = velocidadDe(escena);
        var cambiada = video.dataset.fuente !== escena.fuente;
        if (cambiada) { video.src = urlFuente(escena); video.dataset.fuente = escena.fuente; }
        var objetivo = escena.entrada + local * velocidadDe(escena);
        if (cambiada || estado.escenaActual !== indice || Math.abs(video.currentTime - objetivo) > 0.4) {
            try { video.currentTime = objetivo; } catch (fallo) { video.addEventListener('loadedmetadata', function () { video.currentTime = objetivo; }, {once: true}); }
        }
        estado.escenaActual = indice;
        if (reproducir && video.paused) { video.play().catch(function () {}); }
        if (!reproducir && !video.paused) { video.pause(); }
    }

    function irA(t) {
        estado.t = entre(t, 0, Math.max(0, total()));
        $('[data-ed-tiempo]').value = String(estado.t);
        var donde = escenaEn(estado.t);
        if (estado.escenas.length) { mostrarEscena(donde.indice, estado.t - donde.paso[0], estado.reproduciendo); }
        pintarContador();
        emitir('tiempo');
    }

    function bucle() {
        if (!estado.reproduciendo) { return; }
        var transcurrido = (performance.now() - estado.relojInicio) / 1000;
        var t = estado.tiempoInicio + transcurrido;
        if (t >= total()) {
            detener();
            irA(0);
            return;
        }
        irA(t);
        window.requestAnimationFrame(bucle);
    }

    function reproducir() {
        if (!estado.escenas.length) { return; }
        if (estado.t >= total() - 0.05) { estado.t = 0; }
        estado.reproduciendo = true;
        estado.tiempoInicio = estado.t;
        estado.relojInicio = performance.now();
        $('[data-ed-play] i').className = 'fa fa-pause';
        $('[data-ed-play]').setAttribute('aria-label', 'Pausar');
        emitir('reproducir');
        window.requestAnimationFrame(bucle);
    }

    function detener() {
        estado.reproduciendo = false;
        $('[data-ed-play] i').className = 'fa fa-play';
        $('[data-ed-play]').setAttribute('aria-label', 'Reproducir');
        var video = $('[data-ed-video]');
        if (!video.paused) { video.pause(); }
        emitir('pausa');
    }

    function sondear() {
        window.clearTimeout(estado.temporizador);
        pedir({action: 'edicion_estado', id: estado.tarea}).then(function (json) {
            if (json.error) { throw new Error(json.message || ''); }
            var armando = json.tipo === 'armar';
            trabajando(armando ? 'armar' : 'subtitulos', true);
            if (json.estado === 'pendiente' || json.estado === 'procesando') {
                progreso(armando ? '[data-ed-estado-armado]' : '[data-ed-estado-subtitulos]',
                    (json.estado === 'pendiente' ? 'En cola, empieza en un momento… ' : (armando ? 'Armando tu video… ' : 'Escuchando tu video para sacar los subtítulos… ')) + json.transcurrido + ' s. Puedes seguir trabajando: el resultado queda en tu borrador.',
                    json.transcurrido, armando ? 45 : 30);
                estado.temporizador = window.setTimeout(sondear, ESPERA_SONDEO);
                return;
            }
            trabajando('armar', false);
            trabajando('subtitulos', false);
            estado.ocupado = false;
            $('[data-ed-subtitulos-auto]').disabled = false;
            if (json.estado === 'error') {
                texto(armando ? '[data-ed-estado-armado]' : '[data-ed-estado-subtitulos]', json.mensaje || 'No se pudo completar.');
                if (armando) { error(json.mensaje || ''); }
            } else if (armando) {
                texto('[data-ed-estado-armado]', 'Listo: tu video quedó en el borrador. Revísalo y, si te gusta, úsalo en un post.');
                agregarVersion({token: json.token, url: json.url, segundos: json.segundos});
            } else {
                var nuevos = json.subtitulos || [];
                if (estado.subtitulos.length && !window.confirm('Ya tienes subtítulos. ¿Reemplazarlos por los automáticos?')) {
                    texto('[data-ed-estado-subtitulos]', 'Se dejaron tus subtítulos como estaban.');
                } else {
                    estado.subtitulos = nuevos;
                    cambio();
                    texto('[data-ed-estado-subtitulos]', 'Listo: ' + nuevos.length + ' subtítulos. Corrígelos si hace falta antes de armar el video.');
                }
            }
            pintarPasara();
        }).catch(function (fallo) {
            estado.ocupado = false;
            trabajando('armar', false);
            trabajando('subtitulos', false);
            texto('[data-ed-estado-subtitulos]', '');
            texto('[data-ed-estado-armado]', (fallo && fallo.message) || 'No pudimos revisar el trabajo. Recarga la página para ver cómo va.');
            pintarPasara();
        });
    }

    function pedirTrabajo(accion) {
        error('');
        if (!estado.escenas.length) { error('Agrega al menos una escena.'); return; }
        estado.ocupado = true;
        pintarPasara();
        $('[data-ed-subtitulos-auto]').disabled = true;
        var campo = accion === 'edicion_armar' ? '[data-ed-estado-armado]' : '[data-ed-estado-subtitulos]';
        trabajando(accion === 'edicion_armar' ? 'armar' : 'subtitulos', true);
        progreso(campo, 'Enviando tu pedido…', 0, 30);
        pedir({action: accion, borrador: estado.borrador, edicion: edicionJson()}).then(function (json) {
            if (json.error) { throw new Error(json.message || ''); }
            estado.borrador = String(json.borrador);
            estado.tarea = json.id;
            sondear();
        }).catch(function (fallo) {
            estado.ocupado = false;
            trabajando('armar', false);
            trabajando('subtitulos', false);
            $('[data-ed-subtitulos-auto]').disabled = false;
            texto(campo, '');
            if (accion === 'edicion_armar') { error((fallo && fallo.message) || 'No se pudo pedir el video.'); } else { texto('[data-ed-estado-subtitulos]', (fallo && fallo.message) || 'No se pudieron pedir los subtítulos.'); }
            pintarPasara();
        });
    }

    function agregarVersion(version) {
        if (estado.versiones.some(function (v) { return v.token === version.token; })) { return; }
        estado.versiones.push(version);
        pintarVersiones();
    }

    function pintarVersiones() {
        var lista = $('[data-ed-versiones-lista]');
        lista.textContent = '';
        $('[data-ed-versiones]').hidden = !estado.versiones.length;
        estado.versiones.slice().reverse().forEach(function (version, k) {
            var columna = document.createElement('div');
            columna.className = 'col-12 col-md-6';
            var caja = document.createElement('div');
            caja.className = 'ed-version';
            var video = document.createElement('video');
            video.controls = true;
            video.preload = 'metadata';
            video.playsInline = true;
            video.src = version.url;
            var nombre = document.createElement('p');
            nombre.className = 'ci-tenue mb-2';
            nombre.textContent = 'Versión ' + (estado.versiones.length - k) + (version.segundos ? ' · ' + Math.round(version.segundos) + ' s' : '');
            var usar = document.createElement('button');
            usar.type = 'button';
            usar.className = 'btn btn-primary btn-sm';
            usar.textContent = 'Usar en un post';
            usar.addEventListener('click', function () {
                usar.disabled = true;
                pedir({action: 'edicion_usar', token: version.token}).then(function (json) {
                    if (json.error || !json.url) { throw new Error(json.message || ''); }
                    window.location.href = json.url;
                }).catch(function (fallo) {
                    error((fallo && fallo.message) || 'No se pudo usar esa versión.');
                    usar.disabled = false;
                });
            });
            var bajar = document.createElement('a');
            bajar.className = 'btn btn-light btn-sm ms-1';
            bajar.href = version.url;
            bajar.setAttribute('download', 'video-editado.mp4');
            bajar.textContent = 'Descargar';
            caja.appendChild(video);
            caja.appendChild(nombre);
            caja.appendChild(usar);
            caja.appendChild(bajar);
            columna.appendChild(caja);
            lista.appendChild(columna);
        });
    }

    function pestana(nombre) {
        $$('[data-ed-pestana]').forEach(function (boton) {
            var activa = boton.dataset.edPestana === nombre;
            boton.classList.toggle('ed-pestana-activa', activa);
            boton.setAttribute('aria-selected', String(activa));
        });
        $$('[data-ed-panel]').forEach(function (cuerpo) { cuerpo.hidden = cuerpo.dataset.edPanel !== nombre; });
    }

    function restaurar() {
        var guardado = leerJson(raiz.dataset.ciBorrador);
        var datos = guardado.datos || {};
        var edicion = datos.edicion;
        if (!guardado.id || !edicion || !Array.isArray(edicion.escenas)) { return; }
        estado.borrador = String(guardado.id);
        edicion.escenas.forEach(function (e) {
            var ficha = {fuente: e.fuente, tipo: e.tipo, duracion: e.clip || e.salida || e.duracion || 4, audio: e.audio};
            agregarEscena(escenaDe(ficha, {entrada: e.entrada || 0, salida: e.salida || ficha.duracion, duracion: e.duracion || 4,
                transicion: e.transicion || 'ninguna', silencio: Boolean(e.silencio), clip: e.clip || e.salida || 4,
                velocidad: e.velocidad || 1, volumen: e.volumen === undefined ? 1 : e.volumen}));
        });
        estado.textos = (edicion.textos || []).map(function (t) { return Object.assign({animacion: 'aparecer', posicion: 'abajo', color: 'principal'}, t); });
        estado.subtitulos = edicion.subtitulos || [];
        estado.mantener = edicion.mantener_audio !== false;
        $('[data-ed-mantener]').checked = estado.mantener;
        estado.audios = (edicion.audios || []).map(function (a) {
            return Object.assign({uid: uid(), tipo: a.token ? 'musica' : 'audio', nombre: 'Audio', inicio: 0, entrada: 0, salida: a.duracion || 30, volumen: 1,
                fade_in: 0, fade_out: 0, repetir: false, url: a.url || (a.fuente ? K.BASE + a.fuente : '')}, a);
        });
        if (edicion.musica && edicion.musica.token && !estado.audios.some(function (a) { return a.token === edicion.musica.token; })) {
            estado.audios.push({uid: uid(), token: edicion.musica.token, tipo: 'musica', nombre: 'Tu música', inicio: 0, entrada: 0, salida: 30,
                duracion: 30, volumen: edicion.musica.volumen === undefined ? 0.3 : edicion.musica.volumen, fade_in: 0, fade_out: 0, repetir: true, url: ''});
        }
        (datos.edicion_versiones || []).forEach(function (v) {
            var imagen = (guardado.imagenes || []).filter(function (i) { return i.token === v.token; })[0];
            if (imagen && imagen.video) { agregarVersion({token: v.token, url: imagen.video, segundos: v.segundos}); }
        });
        if (datos.edicion_tarea && datos.edicion_tarea.id) {
            estado.tarea = String(datos.edicion_tarea.id);
            estado.ocupado = true;
            sondear();
        }
        if (estado.escenas.length) { estado.elegida = 0; estado.sel = {tipo: 'escena', i: 0}; pintarEscena(); irA(0); }
        estado.ultima = instantanea();
        cambio(false, true);
        if (datos.vista === 'editar' && estado.escenas.length) { pestana('escena'); }
    }

    panel.addEventListener('click', function (evento) {
        var boton = evento.target.closest('button');
        if (!boton) { return; }
        if (boton.dataset.edPestana) { pestana(boton.dataset.edPestana); }
        else if (boton.hasAttribute('data-ed-play')) { if (estado.reproduciendo) { detener(); } else { reproducir(); } }
        else if (boton.hasAttribute('data-ed-cortar')) { cortar(); }
        else if (boton.hasAttribute('data-ed-congelar')) { congelar(); }
        else if (boton.hasAttribute('data-ed-deshacer')) { deshacer(); }
        else if (boton.hasAttribute('data-ed-rehacer')) { rehacer(); }
        else if (boton.dataset.edAccion) {
            var i = estado.elegida;
            if (i < 0) { return; }
            var accion = boton.dataset.edAccion;
            if (accion === 'izquierda') { mover(i, i - 1); }
            else if (accion === 'derecha') { mover(i, i + 1); }
            else if (accion === 'duplicar') {
                if (estado.escenas.length >= K.MAX_ESCENAS) { aviso('Una edición lleva hasta ' + K.MAX_ESCENAS + ' escenas.'); return; }
                estado.escenas.splice(i + 1, 0, Object.assign({}, estado.escenas[i], {uid: uid()}));
                estado.elegida = i + 1;
                estado.sel = {tipo: 'escena', i: i + 1};
                pintarEscena();
                cambio();
            } else if (accion === 'quitar') {
                estado.sel = {tipo: 'escena', i: i};
                quitarSeleccion();
            }
        } else if (boton.hasAttribute('data-ed-subtitulos-auto')) { pedirTrabajo('edicion_subtitulos'); }
        else if (boton.hasAttribute('data-ed-armar')) { pedirTrabajo('edicion_armar'); }
    });

    panel.addEventListener('input', function (evento) {
        var campo = evento.target;
        var escena = estado.escenas[estado.elegida];
        if (campo.matches('[data-ed-tiempo]')) { if (estado.reproduciendo) { detener(); } irA(numero(campo.value, 0)); return; }
        if (!escena) { return; }
        if (campo.matches('[data-ed-entrada]')) {
            escena.entrada = entre(numero(campo.value, 0), 0, escena.salida - K.MINIMO * velocidadDe(escena));
            pintarEscena();
            irA(tiempos()[estado.elegida][0]);
            cambio(true);
        } else if (campo.matches('[data-ed-salida]')) {
            escena.salida = entre(numero(campo.value, escena.clip), escena.entrada + K.MINIMO * velocidadDe(escena), escena.clip);
            pintarEscena();
            cambio(true);
        } else if (campo.matches('[data-ed-duracion]')) {
            escena.duracion = entre(numero(campo.value, 4), 0.5, 15);
            pintarEscena();
            cambio(true);
        } else if (campo.matches('[data-ed-volumen-clip]')) {
            escena.volumen = entre(numero(campo.value, 1), 0, 2);
            pintarEscena();
            irA(estado.t);
            cambio(true);
        }
    });

    panel.addEventListener('change', function (evento) {
        var campo = evento.target;
        var escena = estado.escenas[estado.elegida];
        if (campo.matches('[data-ed-archivo]')) { subirArchivos(campo.files); campo.value = ''; return; }
        if (campo.matches('[data-ed-mantener]')) { estado.mantener = campo.checked; irA(estado.t); cambio(true); return; }
        if (campo.matches('[data-ed-ver-guias]')) { $$('[data-ed-guia]').forEach(function (g) { g.hidden = !campo.checked; }); return; }
        if (!escena) { return; }
        if (campo.matches('[data-ed-transicion-radio]')) { escena.transicion = campo.value; cambio(); }
        else if (campo.matches('[data-ed-silencio]')) { escena.silencio = campo.checked; cambio(true); }
        else if (campo.matches('[data-ed-velocidad]')) {
            escena.velocidad = parseFloat(campo.value) || 1;
            pintarEscena();
            irA(estado.t);
            cambio();
        }
    });

    document.addEventListener('keydown', function (evento) {
        if (panel.closest('[hidden]') || panel.hidden) { return; }
        var blanco = evento.target;
        if (blanco && (blanco.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(blanco.tagName))) { return; }
        var tecla = String(evento.key || '').toLowerCase();
        if ((evento.ctrlKey || evento.metaKey) && tecla === 'z') { evento.preventDefault(); if (evento.shiftKey) { rehacer(); } else { deshacer(); } }
        else if ((evento.ctrlKey || evento.metaKey) && tecla === 'y') { evento.preventDefault(); rehacer(); }
        else if (!evento.ctrlKey && !evento.metaKey && !evento.altKey && tecla === 's') { evento.preventDefault(); cortar(); }
        else if (evento.key === 'Delete') { evento.preventDefault(); quitarSeleccion(); }
    });

    $$('[data-ed-guia]')[0].style.height = K.ZONA_SUP + '%';
    $$('[data-ed-guia]')[1].style.height = K.ZONA_INF + '%';
    texto('[data-ed-max-escenas-texto]', String(K.MAX_ESCENAS));
    texto('[data-ed-max-segundos-texto]', String(K.MAX_SEGUNDOS));

    window.CIEditar = {pintarEscena: pintarEscena, agregarVersion: agregarVersion, pedirTira: pedirTira, leerJson: leerJson, uid: uid, panel: panel, estado: estado, K: K, on: on, emitir: emitir, $: $, $$: $$, texto: texto, entre: entre, redondear: redondear,
        numero: numero, pedir: pedir, tiempos: tiempos, total: total, duracionEscena: duracionEscena, velocidadDe: velocidadDe, urlMiniatura: urlMiniatura,
        irA: irA, elegir: elegir, seleccionar: seleccionar, mover: mover, cambio: cambio, cortar: cortar, quitarSeleccion: quitarSeleccion,
        deshacer: deshacer, rehacer: rehacer, pestana: pestana, carga: carga, progreso: progreso, trabajando: trabajando, aviso: aviso, reproducir: reproducir, detener: detener, escenaEn: escenaEn,
        formatoTiempo: formatoTiempo, programarGuardado: programarGuardado, pintarPasara: pintarPasara};

    function arrancar() {
        if (respaldo) {
            respaldo.alSalir(guardarAlSalir);
            respaldo.verificar(function (oferta) { return oferta.pantalla === 'editar' && oferta.borrador === estado.borrador && oferta.envio.edicion === edicionJson(); });
        }
        pintarPasara();
        pintarHistorial();
        estado.ultima = instantanea();
        restaurar();
        emitir('estructura');
        pedirTiras();
    }

    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', arrancar); } else { arrancar(); }
})();
