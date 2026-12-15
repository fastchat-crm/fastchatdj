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

    function pedir(datos) {
        var form = new FormData();
        Object.keys(datos).forEach(function (clave) {
            if (datos[clave] !== undefined && datos[clave] !== null) { form.append(clave, datos[clave]); }
        });
        form.append('csrfmiddlewaretoken', csrf());
        return fetch(raiz.dataset.ciUrl, {method: 'POST', body: form, credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(function (respuesta) { return respuesta.json(); })
            .then(function (json) { return Array.isArray(json) ? (json[0] || {}) : json; });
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

    var BASE = panel.dataset.edBase || '';
    var MAX_ESCENAS = parseInt(panel.dataset.edMaxEscenas, 10) || 12;
    var MAX_SEGUNDOS = parseInt(panel.dataset.edMaxSegundos, 10) || 90;
    var TRANSICION = parseFloat(panel.dataset.edTransicion) || 0.5;
    var ZONA_SUP = parseFloat(panel.dataset.edZonaSup) || 13.5;
    var ZONA_INF = parseFloat(panel.dataset.edZonaInf) || 33.3;
    var COLORES = Object.assign({principal: '#1d4ed8', secundario: '#0ea5e9', acento: '#f59e0b', oscuro: '#14161A'}, leerJson(panel.dataset.edColores));
    var NOMBRES_COLOR = {principal: 'Principal', secundario: 'Secundario', acento: 'Acento', oscuro: 'Oscuro'};
    var ESPERA_SONDEO = 4000;
    var ESPERA_GUARDADO = 1500;

    var estado = {escenas: [], textos: [], subtitulos: [], musica: null, volumen: 0.3, mantener: true, elegida: -1, borrador: '',
        tarea: '', tipoTarea: '', t: 0, reproduciendo: false, versiones: [], contador: 0, relojInicio: 0, tiempoInicio: 0,
        escenaActual: -1, temporizador: 0, guardado: 0, ocupado: false};

    function $(selector, ambito) { return (ambito || panel).querySelector(selector); }
    function $$(selector, ambito) { return Array.prototype.slice.call((ambito || panel).querySelectorAll(selector)); }
    function texto(selector, valor) {
        var nodo = $(selector);
        if (nodo) { nodo.textContent = valor || ''; }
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

    function duracionEscena(escena) {
        return escena.tipo === 'imagen' ? escena.duracion : escena.salida - escena.entrada;
    }

    function solape(anterior, escena) {
        if (!anterior || escena.transicion === 'ninguna') { return 0; }
        return Math.round(Math.min(TRANSICION, duracionEscena(anterior) / 2, duracionEscena(escena) / 2) * 1000) / 1000;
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

    function urlFuente(escena) { return BASE + escena.fuente; }
    function urlMiniatura(escena) { return escena.tipo === 'imagen' ? BASE + escena.fuente : BASE + escena.fuente.replace(/\.[a-z0-9]+$/, '.jpg'); }

    function escenaDe(ficha, previa) {
        var base = {uid: uid(), fuente: ficha.fuente, tipo: ficha.tipo, entrada: 0, salida: ficha.duracion, duracion: ficha.tipo === 'imagen' ? 4 : ficha.duracion,
            clip: ficha.duracion, transicion: 'ninguna', silencio: false, audio: Boolean(ficha.audio)};
        return Object.assign(base, previa || {});
    }

    function edicionJson() {
        return JSON.stringify({
            escenas: estado.escenas.map(function (e) {
                return e.tipo === 'imagen' ? {fuente: e.fuente, duracion: e.duracion, transicion: e.transicion}
                    : {fuente: e.fuente, entrada: e.entrada, salida: e.salida, transicion: e.transicion, silencio: e.silencio};
            }),
            textos: estado.textos, subtitulos: estado.subtitulos,
            musica: estado.musica ? {token: estado.musica.token, volumen: estado.volumen} : {},
            mantener_audio: estado.mantener
        });
    }

    function marcarGuardado(mensaje) {
        var nodo = document.querySelector('[data-ci-guardado]');
        if (nodo) { nodo.textContent = mensaje; }
    }

    function programarGuardado() {
        window.clearTimeout(estado.guardado);
        if (!estado.escenas.length) { return; }
        estado.guardado = window.setTimeout(guardar, ESPERA_GUARDADO);
    }

    function guardar() {
        if (!estado.escenas.length) { return Promise.resolve(); }
        marcarGuardado('Guardando…');
        return pedir({action: 'edicion_guardar', borrador: estado.borrador, edicion: edicionJson()}).then(function (json) {
            if (json.error) { marcarGuardado(json.message || 'No se pudo guardar la edición.'); return; }
            estado.borrador = String(json.borrador);
            marcarGuardado('Edición guardada');
            if (window.history && window.history.replaceState) {
                var direccion = new URL(window.location.href);
                direccion.searchParams.set('borrador', estado.borrador);
                window.history.replaceState(null, '', direccion.pathname + direccion.search);
            }
        }).catch(function () { marcarGuardado('No se pudo guardar la edición.'); });
    }

    function cambio() {
        pintarContador();
        pintarPasara();
        programarGuardado();
    }

    function pintarContador() {
        var segundos = total();
        var nodo = $('[data-ed-contador]');
        nodo.textContent = estado.escenas.length ? '· ' + estado.escenas.length + ' escenas · ' + formatoTiempo(segundos) : '';
        nodo.classList.toggle('text-danger', segundos > MAX_SEGUNDOS + 0.01);
        var maximo = $('[data-ed-tiempo]');
        maximo.max = String(Math.max(0, redondear(segundos)));
        texto('[data-ed-reloj]', formatoTiempo(estado.t) + ' / ' + formatoTiempo(segundos));
    }

    function pintarPasara() {
        var segundos = total();
        var partes = estado.escenas.length + (estado.escenas.length === 1 ? ' escena' : ' escenas');
        if (estado.textos.length) { partes += ', ' + estado.textos.length + (estado.textos.length === 1 ? ' texto' : ' textos'); }
        if (estado.subtitulos.length) { partes += ', subtítulos'; }
        if (estado.musica) { partes += ' y música'; }
        texto('[data-ed-pasara]', estado.escenas.length ? 'Se arma un video nuevo de ' + Math.round(segundos) + ' s en 9:16 con ' + partes + '. No gasta IA. Tarda unos minutos en segundo plano y puedes seguir trabajando. Tu video original no cambia: la versión nueva queda en este borrador y tú decides si la usas.' : 'Agrega al menos una escena.');
        $('[data-ed-armar]').disabled = !estado.escenas.length || estado.ocupado || panel.hasAttribute('data-ed-sin-motor') || segundos > MAX_SEGUNDOS + 0.01;
    }

    function error(mensaje) {
        var nodo = $('[data-ed-error]');
        nodo.textContent = mensaje || '';
        nodo.hidden = !mensaje;
    }

    function pintarLinea() {
        var lista = $('[data-ed-linea]');
        lista.textContent = '';
        estado.escenas.forEach(function (escena, i) {
            var li = document.createElement('li');
            li.className = 'ed-escena' + (i === estado.elegida ? ' ed-escena-elegida' : '');
            li.tabIndex = 0;
            li.dataset.edIndice = String(i);
            li.setAttribute('aria-label', 'Escena ' + (i + 1) + ', ' + redondear(duracionEscena(escena)) + ' segundos');
            var imagen = document.createElement('img');
            imagen.className = 'ed-escena-img';
            imagen.alt = '';
            imagen.src = urlMiniatura(escena);
            var numero = document.createElement('span');
            numero.className = 'ed-escena-numero';
            numero.textContent = String(i + 1);
            var pie = document.createElement('div');
            pie.className = 'ed-escena-pie';
            var dur = document.createElement('span');
            dur.textContent = redondear(duracionEscena(escena)) + ' s';
            var tipo = document.createElement('span');
            tipo.className = 'ci-tenue';
            tipo.textContent = escena.tipo === 'imagen' ? 'Imagen' : (escena.silencio || !escena.audio ? 'Mudo' : 'Audio');
            pie.appendChild(dur);
            pie.appendChild(tipo);
            li.appendChild(imagen);
            li.appendChild(numero);
            if (i && escena.transicion !== 'ninguna') {
                var marca = document.createElement('span');
                marca.className = 'ed-escena-marca';
                marca.textContent = {fundido: 'Fundido', deslizar: 'Deslizar', zoom: 'Zoom'}[escena.transicion] || '';
                li.appendChild(marca);
            }
            li.appendChild(pie);
            lista.appendChild(li);
        });
        pintarContador();
    }

    function seleccionar(indice, saltar) {
        estado.elegida = indice;
        pintarLinea();
        pintarEscena();
        if (saltar !== false && indice >= 0) {
            irA(tiempos()[indice][0] + 0.01);
        }
    }

    function pintarEscena() {
        var escena = estado.escenas[estado.elegida];
        $('[data-ed-sin-escena]').hidden = Boolean(escena);
        $('[data-ed-escena-caja]').hidden = !escena;
        if (!escena) { return; }
        var video = escena.tipo === 'video';
        $('[data-ed-recorte-caja]').hidden = !video;
        $('[data-ed-duracion-caja]').hidden = video;
        $('[data-ed-silencio-caja]').hidden = !video || !escena.audio;
        if (video) {
            var entrada = $('[data-ed-entrada]');
            var salida = $('[data-ed-salida]');
            entrada.max = salida.max = String(escena.clip);
            entrada.value = String(escena.entrada);
            salida.value = String(escena.salida);
            texto('[data-ed-entrada-valor]', redondear(escena.entrada) + ' s');
            texto('[data-ed-salida-valor]', redondear(escena.salida) + ' s (dura ' + redondear(escena.salida - escena.entrada) + ' s)');
        } else {
            $('[data-ed-duracion]').value = String(escena.duracion);
            texto('[data-ed-duracion-valor]', redondear(escena.duracion) + ' s');
        }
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
        pintarLinea();
        pintarEscena();
        cambio();
    }

    function iniciarArrastre(evento, li, indice) {
        if (evento.pointerType === 'touch') { return; }
        var inicioX = evento.clientX;
        var arrastrando = false;
        var destino = indice;
        var tarjetas = $$('.ed-escena');
        try { li.setPointerCapture(evento.pointerId); } catch (error) { return; }
        function moverPuntero(e) {
            if (!arrastrando && Math.abs(e.clientX - inicioX) > 6) {
                arrastrando = true;
                li.classList.add('ed-escena-arrastrando');
            }
            if (!arrastrando) { return; }
            li.style.transform = 'translateX(' + (e.clientX - inicioX) + 'px)';
            var centro = li.getBoundingClientRect().left + li.offsetWidth / 2;
            destino = indice;
            tarjetas.forEach(function (otra, k) {
                if (k === indice) { return; }
                var caja = otra.getBoundingClientRect();
                var c = caja.left + caja.width / 2;
                if (k < indice && centro < c) { destino = Math.min(destino, k); }
                if (k > indice && centro > c) { destino = Math.max(destino, k); }
            });
        }
        function soltar() {
            li.removeEventListener('pointermove', moverPuntero);
            li.removeEventListener('pointerup', soltar);
            li.removeEventListener('pointercancel', soltar);
            li.style.transform = '';
            li.classList.remove('ed-escena-arrastrando');
            if (arrastrando && destino !== indice) { mover(indice, destino); } else if (!arrastrando) { seleccionar(indice); }
        }
        li.addEventListener('pointermove', moverPuntero);
        li.addEventListener('pointerup', soltar);
        li.addEventListener('pointercancel', soltar);
    }

    function agregarEscena(escena) {
        if (estado.escenas.length >= MAX_ESCENAS) {
            texto('[data-ed-estado-subida]', 'Una edición lleva hasta ' + MAX_ESCENAS + ' escenas.');
            return false;
        }
        estado.escenas.push(escena);
        if (estado.escenas.length === 1) { escena.transicion = 'ninguna'; }
        return true;
    }

    function subirArchivos(archivos) {
        var cola = Array.prototype.slice.call(archivos);
        function siguiente() {
            var archivo = cola.shift();
            if (!archivo) {
                texto('[data-ed-estado-subida]', '');
                return;
            }
            texto('[data-ed-estado-subida]', 'Subiendo ' + (archivo.name || 'archivo') + '…');
            pedir({action: 'edicion_subir', archivo: archivo}).then(function (json) {
                if (json.error) { throw new Error(json.message || ''); }
                if (!agregarEscena(escenaDe(json))) { cola.length = 0; return; }
                seleccionar(estado.escenas.length - 1, false);
                cambio();
                if (estado.escenas.length === 1) { irA(0); }
                siguiente();
            }).catch(function (fallo) {
                texto('[data-ed-estado-subida]', (fallo && fallo.message) || 'No se pudo subir ese archivo.');
                if (cola.length) { window.setTimeout(siguiente, 1500); }
            });
        }
        siguiente();
    }

    function colorDeTexto(fondo) {
        var n = parseInt(String(fondo).replace('#', ''), 16);
        var r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
        return (0.299 * r + 0.587 * g + 0.114 * b) > 150 ? '#14161A' : '#FFFFFF';
    }

    function campoNumero(etiqueta, valor, alCambiar) {
        var rotulo = document.createElement('label');
        rotulo.textContent = etiqueta;
        var campo = document.createElement('input');
        campo.type = 'number';
        campo.className = 'form-control form-control-sm';
        campo.step = '0.1';
        campo.min = '0';
        campo.value = String(valor);
        campo.addEventListener('change', function () { alCambiar(numero(campo.value, valor)); });
        rotulo.appendChild(campo);
        return rotulo;
    }

    function campoSelect(etiqueta, opciones, valor, alCambiar) {
        var rotulo = document.createElement('label');
        rotulo.textContent = etiqueta;
        var select = document.createElement('select');
        select.className = 'form-select form-select-sm';
        opciones.forEach(function (par) {
            var opcion = document.createElement('option');
            opcion.value = par[0];
            opcion.textContent = par[1];
            select.appendChild(opcion);
        });
        select.value = valor;
        select.addEventListener('change', function () { alCambiar(select.value); });
        rotulo.appendChild(select);
        return rotulo;
    }

    function borrarBoton(alPulsar) {
        var boton = document.createElement('button');
        boton.type = 'button';
        boton.className = 'btn btn-danger btn-sm';
        boton.setAttribute('aria-label', 'Quitar');
        var icono = document.createElement('i');
        icono.className = 'fa fa-trash';
        boton.appendChild(icono);
        boton.addEventListener('click', alPulsar);
        return boton;
    }

    function pintarTextos() {
        var lista = $('[data-ed-textos]');
        lista.textContent = '';
        estado.textos.forEach(function (item, i) {
            var caja = document.createElement('div');
            caja.className = 'ed-item';
            var campo = document.createElement('textarea');
            campo.className = 'form-control form-control-sm';
            campo.rows = 2;
            campo.maxLength = 120;
            campo.value = item.texto;
            campo.setAttribute('aria-label', 'Texto ' + (i + 1));
            campo.addEventListener('input', function () { item.texto = campo.value; pintarCapas(); programarGuardado(); });
            caja.appendChild(campo);
            var fila = document.createElement('div');
            fila.className = 'ed-item-fila';
            fila.appendChild(campoNumero('Desde (s)', item.inicio, function (v) { item.inicio = Math.max(0, v); pintarCapas(); programarGuardado(); }));
            fila.appendChild(campoNumero('Hasta (s)', item.fin, function (v) { item.fin = Math.max(item.inicio + 0.3, v); pintarCapas(); programarGuardado(); }));
            fila.appendChild(campoSelect('Dónde', [['arriba', 'Arriba'], ['centro', 'Centro'], ['abajo', 'Abajo']], item.posicion,
                function (v) { item.posicion = v; pintarCapas(); programarGuardado(); }));
            fila.appendChild(campoSelect('Entra', [['aparecer', 'Aparecer'], ['subir', 'Subir']], item.animacion,
                function (v) { item.animacion = v; pintarCapas(); programarGuardado(); }));
            caja.appendChild(fila);
            var colores = document.createElement('div');
            colores.className = 'ed-item-fila ed-colores';
            Object.keys(NOMBRES_COLOR).forEach(function (clave) {
                var boton = document.createElement('button');
                boton.type = 'button';
                boton.className = 'ed-color';
                boton.title = NOMBRES_COLOR[clave];
                boton.setAttribute('aria-label', 'Color ' + NOMBRES_COLOR[clave]);
                boton.setAttribute('aria-pressed', String(item.color === clave));
                boton.style.background = COLORES[clave];
                boton.addEventListener('click', function () { item.color = clave; pintarTextos(); pintarCapas(); programarGuardado(); });
                colores.appendChild(boton);
            });
            colores.appendChild(borrarBoton(function () { estado.textos.splice(i, 1); pintarTextos(); pintarCapas(); cambio(); }));
            caja.appendChild(colores);
            lista.appendChild(caja);
        });
    }

    function pintarSubtitulos() {
        var lista = $('[data-ed-subtitulos]');
        lista.textContent = '';
        estado.subtitulos.forEach(function (item, i) {
            var caja = document.createElement('div');
            caja.className = 'ed-item';
            var campo = document.createElement('textarea');
            campo.className = 'form-control form-control-sm';
            campo.rows = 2;
            campo.maxLength = 90;
            campo.value = item.texto;
            campo.setAttribute('aria-label', 'Subtítulo ' + (i + 1));
            campo.addEventListener('input', function () { item.texto = campo.value; pintarCapas(); programarGuardado(); });
            caja.appendChild(campo);
            var fila = document.createElement('div');
            fila.className = 'ed-item-fila';
            fila.appendChild(campoNumero('Desde (s)', item.inicio, function (v) { item.inicio = Math.max(0, v); pintarCapas(); programarGuardado(); }));
            fila.appendChild(campoNumero('Hasta (s)', item.fin, function (v) { item.fin = Math.max(item.inicio + 0.3, v); pintarCapas(); programarGuardado(); }));
            fila.appendChild(borrarBoton(function () { estado.subtitulos.splice(i, 1); pintarSubtitulos(); pintarCapas(); cambio(); }));
            caja.appendChild(fila);
            lista.appendChild(caja);
        });
        $('[data-ed-quitar-subtitulos]').hidden = !estado.subtitulos.length;
    }

    function capa(item, tipo) {
        var caja = document.createElement('div');
        caja.className = 'ed-capa ed-capa-' + tipo + (item.animacion === 'subir' ? ' ed-capa-subir' : '');
        var contenido = document.createElement('span');
        contenido.className = 'ed-capa-texto';
        var fondo = tipo === 'subtitulo' ? COLORES.principal : (COLORES[item.color] || COLORES.principal);
        contenido.style.background = fondo;
        contenido.style.color = colorDeTexto(fondo);
        contenido.textContent = item.texto;
        caja.appendChild(contenido);
        var posicion = tipo === 'subtitulo' ? 'abajo' : item.posicion;
        if (posicion === 'arriba') { caja.style.top = ZONA_SUP + '%'; }
        else if (posicion === 'centro') { caja.style.top = '45%'; }
        else { caja.style.bottom = ZONA_INF + '%'; }
        return caja;
    }

    function pintarCapas() {
        var contenedor = $('[data-ed-capas]');
        contenedor.textContent = '';
        estado.textos.forEach(function (item) {
            var nodo = capa(item, 'texto');
            nodo.dataset.inicio = item.inicio;
            nodo.dataset.fin = item.fin;
            contenedor.appendChild(nodo);
        });
        estado.subtitulos.forEach(function (item) {
            var nodo = capa(item, 'subtitulo');
            nodo.dataset.inicio = item.inicio;
            nodo.dataset.fin = item.fin;
            contenedor.appendChild(nodo);
        });
        actualizarCapas();
    }

    function actualizarCapas() {
        $$('.ed-capa').forEach(function (nodo) {
            var visible = estado.t >= parseFloat(nodo.dataset.inicio) && estado.t <= parseFloat(nodo.dataset.fin);
            nodo.classList.toggle('ed-capa-visible', visible);
        });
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
        var cambiada = video.dataset.fuente !== escena.fuente;
        if (cambiada) { video.src = urlFuente(escena); video.dataset.fuente = escena.fuente; }
        var objetivo = escena.entrada + local;
        if (cambiada || estado.escenaActual !== indice || Math.abs(video.currentTime - objetivo) > 0.4) {
            try { video.currentTime = objetivo; } catch (fallo) { video.addEventListener('loadedmetadata', function () { video.currentTime = objetivo; }, {once: true}); }
        }
        estado.escenaActual = indice;
        if (reproducir && video.paused) { video.play().catch(function () {}); }
        if (!reproducir && !video.paused) { video.pause(); }
    }

    function sincronizarMusica(reproducir) {
        var audio = $('[data-ed-audio]');
        if (!estado.musica || !estado.musica.url) { audio.pause(); return; }
        if (audio.dataset.fuente !== estado.musica.url) { audio.src = estado.musica.url; audio.dataset.fuente = estado.musica.url; audio.loop = true; }
        audio.volume = entre(estado.volumen, 0, 1);
        if (reproducir) {
            if (audio.paused) { try { audio.currentTime = estado.t % (audio.duration || 1e9); } catch (fallo) { return; } audio.play().catch(function () {}); }
        } else if (!audio.paused) { audio.pause(); }
    }

    function irA(t) {
        estado.t = entre(t, 0, Math.max(0, total()));
        $('[data-ed-tiempo]').value = String(estado.t);
        var donde = escenaEn(estado.t);
        if (estado.escenas.length) { mostrarEscena(donde.indice, estado.t - donde.paso[0], estado.reproduciendo); }
        pintarContador();
        actualizarCapas();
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
        var antes = estado.escenaActual;
        irA(t);
        if (estado.escenaActual !== antes) { sincronizarMusica(true); }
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
        sincronizarMusica(true);
        window.requestAnimationFrame(bucle);
    }

    function detener() {
        estado.reproduciendo = false;
        $('[data-ed-play] i').className = 'fa fa-play';
        $('[data-ed-play]').setAttribute('aria-label', 'Reproducir');
        var video = $('[data-ed-video]');
        if (!video.paused) { video.pause(); }
        sincronizarMusica(false);
    }

    function pintarMusica() {
        $('[data-ed-musica-actual]').hidden = !estado.musica;
        if (estado.musica) {
            texto('[data-ed-musica-nombre]', estado.musica.nombre || 'Tu música');
            $('[data-ed-volumen]').value = String(estado.volumen);
            texto('[data-ed-volumen-valor]', Math.round(estado.volumen * 100) + ' %');
        }
    }

    function subirMusica(archivo) {
        if (!$('[data-ed-derechos]').checked) {
            texto('[data-ed-estado-musica]', 'Marca que tienes los derechos de la música antes de subirla.');
            $('[data-ed-musica]').value = '';
            return;
        }
        texto('[data-ed-estado-musica]', 'Subiendo tu música…');
        pedir({action: 'musica_subir', musica: archivo, derechos: '1'}).then(function (json) {
            if (json.error || !json.musica) { throw new Error(json.message || ''); }
            estado.musica = {token: json.musica.token, nombre: json.musica.nombre, url: json.musica.url};
            texto('[data-ed-estado-musica]', 'Música lista.');
            pintarMusica();
            cambio();
        }).catch(function (fallo) {
            texto('[data-ed-estado-musica]', (fallo && fallo.message) || 'No se pudo subir la música.');
        });
    }

    function sondear() {
        window.clearTimeout(estado.temporizador);
        pedir({action: 'edicion_estado', id: estado.tarea}).then(function (json) {
            if (json.error) { throw new Error(json.message || ''); }
            var armando = json.tipo === 'armar';
            if (json.estado === 'pendiente' || json.estado === 'procesando') {
                texto(armando ? '[data-ed-estado-armado]' : '[data-ed-estado-subtitulos]',
                    (json.estado === 'pendiente' ? 'En cola… ' : (armando ? 'Armando tu video… ' : 'Escuchando tu video… ')) + json.transcurrido + ' s. Puedes seguir trabajando: queda en tu borrador.');
                estado.temporizador = window.setTimeout(sondear, ESPERA_SONDEO);
                return;
            }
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
                    pintarSubtitulos();
                    pintarCapas();
                    cambio();
                    texto('[data-ed-estado-subtitulos]', 'Listo: ' + nuevos.length + ' subtítulos. Corrígelos si hace falta antes de armar el video.');
                }
            }
            pintarPasara();
        }).catch(function (fallo) {
            estado.ocupado = false;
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
        texto(campo, 'Enviando a la cola…');
        pedir({action: accion, borrador: estado.borrador, edicion: edicionJson()}).then(function (json) {
            if (json.error) { throw new Error(json.message || ''); }
            estado.borrador = String(json.borrador);
            estado.tarea = json.id;
            sondear();
        }).catch(function (fallo) {
            estado.ocupado = false;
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
                transicion: e.transicion || 'ninguna', silencio: Boolean(e.silencio), clip: e.clip || e.salida || 4}));
        });
        estado.textos = (edicion.textos || []).map(function (t) { return Object.assign({animacion: 'aparecer', posicion: 'abajo', color: 'principal'}, t); });
        estado.subtitulos = edicion.subtitulos || [];
        estado.mantener = edicion.mantener_audio !== false;
        $('[data-ed-mantener]').checked = estado.mantener;
        if (edicion.musica && edicion.musica.token) {
            estado.volumen = edicion.musica.volumen;
            estado.musica = {token: edicion.musica.token, nombre: 'Tu música', url: ''};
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
        pintarLinea();
        pintarTextos();
        pintarSubtitulos();
        pintarMusica();
        pintarCapas();
        if (estado.escenas.length) { seleccionar(0, false); irA(0); }
        cambio();
        if (datos.vista === 'editar' && estado.escenas.length) { pestana('escena'); }
    }

    panel.addEventListener('click', function (evento) {
        var boton = evento.target.closest('button');
        if (!boton) { return; }
        if (boton.dataset.edPestana) { pestana(boton.dataset.edPestana); }
        else if (boton.hasAttribute('data-ed-play')) { if (estado.reproduciendo) { detener(); } else { reproducir(); } }
        else if (boton.dataset.edAccion) {
            var i = estado.elegida;
            if (i < 0) { return; }
            var accion = boton.dataset.edAccion;
            if (accion === 'izquierda') { mover(i, i - 1); }
            else if (accion === 'derecha') { mover(i, i + 1); }
            else if (accion === 'duplicar') {
                if (estado.escenas.length >= MAX_ESCENAS) { texto('[data-ed-estado-subida]', 'Una edición lleva hasta ' + MAX_ESCENAS + ' escenas.'); return; }
                estado.escenas.splice(i + 1, 0, Object.assign({}, estado.escenas[i], {uid: uid()}));
                seleccionar(i + 1, false);
                cambio();
            } else if (accion === 'quitar') {
                estado.escenas.splice(i, 1);
                if (estado.escenas.length) { estado.escenas[0].transicion = 'ninguna'; }
                seleccionar(Math.min(i, estado.escenas.length - 1), false);
                irA(estado.t);
                cambio();
            }
        } else if (boton.hasAttribute('data-ed-agregar-texto')) {
            var inicio = redondear(estado.t);
            estado.textos.push({texto: 'Tu texto', inicio: inicio, fin: redondear(Math.min(total() || inicio + 3, inicio + 3)), posicion: 'abajo', animacion: 'aparecer', color: 'principal'});
            pintarTextos();
            pintarCapas();
            cambio();
        } else if (boton.hasAttribute('data-ed-agregar-subtitulo')) {
            var desde = redondear(estado.t);
            estado.subtitulos.push({texto: 'Escribe aquí', inicio: desde, fin: redondear(Math.min(total() || desde + 2, desde + 2))});
            pintarSubtitulos();
            pintarCapas();
            cambio();
        } else if (boton.hasAttribute('data-ed-quitar-subtitulos')) {
            estado.subtitulos = [];
            pintarSubtitulos();
            pintarCapas();
            cambio();
        } else if (boton.hasAttribute('data-ed-subtitulos-auto')) { pedirTrabajo('edicion_subtitulos'); }
        else if (boton.hasAttribute('data-ed-armar')) { pedirTrabajo('edicion_armar'); }
        else if (boton.hasAttribute('data-ed-quitar-musica')) { estado.musica = null; pintarMusica(); sincronizarMusica(false); cambio(); }
    });

    panel.addEventListener('pointerdown', function (evento) {
        var li = evento.target.closest('.ed-escena');
        if (li && evento.button === 0) { iniciarArrastre(evento, li, parseInt(li.dataset.edIndice, 10)); }
    });

    panel.addEventListener('keydown', function (evento) {
        var li = evento.target.closest ? evento.target.closest('.ed-escena') : null;
        if (!li) { return; }
        var i = parseInt(li.dataset.edIndice, 10);
        if (evento.key === 'Enter' || evento.key === ' ') { evento.preventDefault(); seleccionar(i); }
        else if (evento.altKey && evento.key === 'ArrowLeft') { evento.preventDefault(); mover(i, i - 1); }
        else if (evento.altKey && evento.key === 'ArrowRight') { evento.preventDefault(); mover(i, i + 1); }
    });

    panel.addEventListener('input', function (evento) {
        var campo = evento.target;
        var escena = estado.escenas[estado.elegida];
        if (campo.matches('[data-ed-tiempo]')) { if (estado.reproduciendo) { detener(); } irA(numero(campo.value, 0)); return; }
        if (campo.matches('[data-ed-volumen]')) { estado.volumen = numero(campo.value, 0.3); pintarMusica(); sincronizarMusica(estado.reproduciendo); programarGuardado(); return; }
        if (!escena) { return; }
        if (campo.matches('[data-ed-entrada]')) {
            escena.entrada = entre(numero(campo.value, 0), 0, escena.salida - 0.5);
            pintarEscena();
            pintarLinea();
            irA(tiempos()[estado.elegida][0]);
            cambio();
        } else if (campo.matches('[data-ed-salida]')) {
            escena.salida = entre(numero(campo.value, escena.clip), escena.entrada + 0.5, escena.clip);
            pintarEscena();
            pintarLinea();
            cambio();
        } else if (campo.matches('[data-ed-duracion]')) {
            escena.duracion = entre(numero(campo.value, 4), 0.5, 15);
            pintarEscena();
            pintarLinea();
            cambio();
        }
    });

    panel.addEventListener('change', function (evento) {
        var campo = evento.target;
        var escena = estado.escenas[estado.elegida];
        if (campo.matches('[data-ed-archivo]')) { subirArchivos(campo.files); campo.value = ''; return; }
        if (campo.matches('[data-ed-musica]')) { if (campo.files && campo.files[0]) { subirMusica(campo.files[0]); } return; }
        if (campo.matches('[data-ed-mantener]')) { estado.mantener = campo.checked; cambio(); return; }
        if (campo.matches('[data-ed-ver-guias]')) { $$('[data-ed-guia]').forEach(function (g) { g.hidden = !campo.checked; }); return; }
        if (!escena) { return; }
        if (campo.matches('[data-ed-transicion-radio]')) { escena.transicion = campo.value; pintarLinea(); cambio(); }
        else if (campo.matches('[data-ed-silencio]')) { escena.silencio = campo.checked; pintarLinea(); cambio(); }
    });

    var guiaSup = $$('[data-ed-guia]')[0];
    var guiaInf = $$('[data-ed-guia]')[1];
    guiaSup.style.height = ZONA_SUP + '%';
    guiaInf.style.height = ZONA_INF + '%';
    texto('[data-ed-max-escenas-texto]', String(MAX_ESCENAS));
    texto('[data-ed-max-segundos-texto]', String(MAX_SEGUNDOS));
    pintarPasara();
    pintarLinea();
    restaurar();
})();
