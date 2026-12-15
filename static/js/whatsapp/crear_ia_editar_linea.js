(function () {
    'use strict';

    var A = window.CIEditar;
    if (!A) { return; }
    var estado = A.estado;
    var K = A.K;

    var ALTO_REGLA = 28;
    var ALTO_VIDEO = 60;
    var ALTO_FILA = 32;
    var BORDE = 9;
    var UMBRAL_IMAN = 7;
    var PASOS = [0.5, 1, 2, 5, 10, 15, 30, 60, 120];

    var scroll = A.$('[data-ed-tl-scroll]');
    var contenido = A.$('[data-ed-tl-contenido]');
    var etiquetas = A.$('[data-ed-tl-etiquetas]');
    var deslizador = A.$('[data-ed-zoom]');
    var zoom = 1;
    var cabezal = null;
    var gesto = null;

    function pps() {
        var ancho = Math.max(240, scroll.clientWidth - 28);
        return ancho / Math.max(A.total(), 6) * zoom;
    }

    function anchoTotal() { return Math.max(scroll.clientWidth, A.total() * pps() + 48); }

    function elemento(clase, tag) {
        var nodo = document.createElement(tag || 'div');
        nodo.className = clase;
        return nodo;
    }

    function fila(etiqueta, alto, clase) {
        var rotulo = elemento('ed-tl-etiqueta');
        rotulo.style.height = alto + 'px';
        rotulo.textContent = etiqueta;
        etiquetas.appendChild(rotulo);
        var pista = elemento('ed-pista ' + (clase || ''));
        pista.style.height = alto + 'px';
        contenido.appendChild(pista);
        return pista;
    }

    function bloque(pista, datos) {
        var escala = datos.escala;
        var nodo = elemento('ed-bl ed-bl-' + datos.clase + (datos.elegido ? ' ed-bl-elegido' : ''));
        nodo.style.left = datos.inicio * escala + 'px';
        nodo.style.width = Math.max(6, (datos.fin - datos.inicio) * escala) + 'px';
        nodo.dataset.tlBloque = datos.tipo;
        nodo.dataset.tlIndice = String(datos.i);
        nodo.tabIndex = 0;
        nodo.setAttribute('role', 'button');
        nodo.setAttribute('aria-label', datos.etiqueta);
        nodo.setAttribute('aria-pressed', String(Boolean(datos.elegido)));
        if (datos.fondo) {
            nodo.style.backgroundImage = 'url("' + datos.fondo + '")';
            if (datos.tira) {
                var ancho = Math.max(6, (datos.fin - datos.inicio) * escala) * datos.tira.clip / Math.max(0.1, datos.tira.salida - datos.tira.entrada);
                nodo.style.backgroundRepeat = 'no-repeat';
                nodo.style.backgroundSize = ancho + 'px 100%';
                nodo.style.backgroundPosition = (-datos.tira.entrada / datos.tira.clip * ancho) + 'px center';
            }
        }
        var rotulo = elemento('ed-bl-rotulo', 'span');
        rotulo.textContent = datos.rotulo;
        nodo.appendChild(rotulo);
        if (datos.marca) {
            var marca = elemento('ed-bl-marca', 'span');
            marca.textContent = datos.marca;
            nodo.appendChild(marca);
        }
        ['izq', 'der'].forEach(function (lado) {
            var borde = elemento('ed-bl-borde ed-bl-borde-' + lado, 'span');
            borde.dataset.tlBorde = lado;
            nodo.appendChild(borde);
        });
        pista.appendChild(nodo);
        return nodo;
    }

    function regla(escala) {
        var nodo = elemento('ed-regla');
        nodo.dataset.tlRegla = '1';
        var paso = PASOS[PASOS.length - 1];
        for (var k = 0; k < PASOS.length; k += 1) { if (PASOS[k] * escala >= 58) { paso = PASOS[k]; break; } }
        var maximo = anchoTotal() / escala;
        var menor = paso / 5;
        if (menor * escala >= 9) {
            for (var m = 0; m <= maximo; m += menor) {
                var tic = elemento('ed-tic');
                tic.style.left = m * escala + 'px';
                nodo.appendChild(tic);
            }
        }
        for (var s = 0; s <= maximo; s += paso) {
            var marca = elemento('ed-marca');
            marca.style.left = s * escala + 'px';
            var rotulo = elemento('ed-marca-texto', 'span');
            rotulo.textContent = A.formatoTiempo(s);
            marca.appendChild(rotulo);
            nodo.appendChild(marca);
        }
        contenido.appendChild(nodo);
    }

    function sinFondo(nodo, clase) {
        var vacio = elemento('ed-pista-vacia', 'span');
        vacio.textContent = clase;
        nodo.appendChild(vacio);
    }

    function pintar() {
        var escala = pps();
        contenido.textContent = '';
        etiquetas.textContent = '';
        contenido.style.width = anchoTotal() + 'px';
        var espacio = elemento('ed-tl-etiqueta ed-tl-etiqueta-regla');
        espacio.style.height = ALTO_REGLA + 'px';
        etiquetas.appendChild(espacio);
        regla(escala);
        var pasos = A.tiempos();
        var pistaVideo = fila('Video', ALTO_VIDEO, 'ed-pista-video');
        if (!estado.escenas.length) { sinFondo(pistaVideo, 'Agrega un clip o una imagen para empezar'); }
        estado.escenas.forEach(function (escena, i) {
            var velocidad = A.velocidadDe(escena);
            var marca = '';
            if (velocidad !== 1) { marca = String(velocidad).replace('.', ',') + 'x'; }
            else if (escena.tipo === 'video' && (escena.silencio || !escena.audio)) { marca = 'Mudo'; }
            var tira = escena.tipo === 'video' ? estado.tiras[escena.fuente] : null;
            bloque(pistaVideo, {tipo: 'escena', i: i, clase: escena.tipo === 'imagen' ? 'imagen' : 'video', escala: escala, inicio: pasos[i][0], fin: pasos[i][1],
                elegido: estado.sel.tipo === 'escena' && estado.sel.i === i, fondo: tira ? tira.url : A.urlMiniatura(escena), marca: marca,
                tira: tira ? {clip: escena.clip, entrada: escena.entrada, salida: escena.salida} : null,
                rotulo: (i + 1) + ' · ' + A.redondear(A.duracionEscena(escena)) + ' s',
                etiqueta: 'Escena ' + (i + 1) + ', ' + A.redondear(A.duracionEscena(escena)) + ' segundos'});
            if (i && escena.transicion !== 'ninguna') {
                var union = elemento('ed-union', 'span');
                union.style.left = pasos[i][0] * escala + 'px';
                union.style.width = Math.max(6, (pasos[i - 1][1] - pasos[i][0]) * escala) + 'px';
                union.title = {fundido: 'Fundido', deslizar: 'Deslizar', zoom: 'Zoom'}[escena.transicion] || '';
                pistaVideo.appendChild(union);
            }
        });
        var pistaTextos = fila('Textos', ALTO_FILA, 'ed-pista-texto');
        if (!estado.textos.length) { sinFondo(pistaTextos, 'Sin textos'); }
        estado.textos.forEach(function (item, i) {
            bloque(pistaTextos, {tipo: 'texto', i: i, clase: 'texto', escala: escala, inicio: item.inicio, fin: item.fin, rotulo: item.texto,
                elegido: estado.sel.tipo === 'texto' && estado.sel.i === i, etiqueta: 'Texto: ' + item.texto});
        });
        var pistaSubs = fila('Subtítulos', ALTO_FILA, 'ed-pista-subtitulo');
        if (!estado.subtitulos.length) { sinFondo(pistaSubs, 'Sin subtítulos'); }
        estado.subtitulos.forEach(function (item, i) {
            bloque(pistaSubs, {tipo: 'subtitulo', i: i, clase: 'subtitulo', escala: escala, inicio: item.inicio, fin: item.fin, rotulo: item.texto,
                elegido: estado.sel.tipo === 'subtitulo' && estado.sel.i === i, etiqueta: 'Subtítulo: ' + item.texto});
        });
        if (!estado.audios.length) { sinFondo(fila('Audio', ALTO_FILA, 'ed-pista-audio'), 'Sin audio: sube el tuyo o crea música con IA'); }
        estado.audios.forEach(function (pista, i) {
            var largo = pista.repetir ? Math.max(0.2, A.total() - pista.inicio) : pista.salida - pista.entrada;
            var fila_ = fila({musica: 'Música', voz: 'Voz', efecto: 'Efecto'}[pista.tipo] || 'Audio', ALTO_FILA, 'ed-pista-audio');
            bloque(fila_, {tipo: 'audio', i: i, clase: 'audio-' + (pista.tipo || 'audio'), escala: escala, inicio: pista.inicio, fin: pista.inicio + largo,
                rotulo: pista.nombre || 'Audio', marca: pista.repetir ? 'Bucle' : '', elegido: estado.sel.tipo === 'audio' && estado.sel.i === i,
                etiqueta: 'Audio: ' + (pista.nombre || '')});
        });
        cabezal = elemento('ed-cabezal');
        cabezal.dataset.tlCabezal = '1';
        var mango = elemento('ed-cabezal-mango', 'span');
        cabezal.appendChild(mango);
        contenido.appendChild(cabezal);
        mover();
        var maximo = contenido.querySelectorAll('.ed-pista').length;
        cabezal.style.height = (ALTO_REGLA + ALTO_VIDEO + ALTO_FILA * (maximo - 1)) + 'px';
        deslizador.value = String(zoom);
    }

    function mover() {
        if (!cabezal) { return; }
        cabezal.style.left = estado.t * pps() + 'px';
    }

    function seguir() {
        if (!estado.reproduciendo) { return; }
        var x = estado.t * pps();
        if (x > scroll.scrollLeft + scroll.clientWidth - 30 || x < scroll.scrollLeft) { scroll.scrollLeft = Math.max(0, x - 60); }
    }

    function tiempoDe(evento) {
        var caja = contenido.getBoundingClientRect();
        return A.entre((evento.clientX - caja.left) / pps(), 0, A.total());
    }

    function imantar(t, excepto) {
        var candidatos = [0, estado.t].concat(A.tiempos().reduce(function (lista, paso) { return lista.concat(paso); }, []));
        var umbral = UMBRAL_IMAN / pps();
        var mejor = t;
        var distancia = umbral;
        candidatos.forEach(function (c) {
            if (excepto !== undefined && Math.abs(c - excepto) < 0.001) { return; }
            if (Math.abs(c - t) < distancia) { distancia = Math.abs(c - t); mejor = c; }
        });
        return mejor;
    }

    function datosDe(tipo, i) {
        if (tipo === 'texto') { return estado.textos[i]; }
        if (tipo === 'subtitulo') { return estado.subtitulos[i]; }
        if (tipo === 'audio') { return estado.audios[i]; }
        return estado.escenas[i];
    }

    function barrer(evento) {
        if (estado.reproduciendo) { A.detener(); }
        A.irA(tiempoDe(evento));
    }

    function alBajar(evento) {
        if (evento.pointerType === 'mouse' && evento.button !== 0) { return; }
        var borde = evento.target.closest('[data-tl-borde]');
        var nodo = evento.target.closest('[data-tl-bloque]');
        var tipo = nodo ? nodo.dataset.tlBloque : '';
        var i = nodo ? parseInt(nodo.dataset.tlIndice, 10) : -1;
        if (nodo) {
            if (estado.sel.tipo !== tipo || estado.sel.i !== i) {
                A.elegir(tipo, i, false);
                A.pestana({escena: 'escena', texto: 'textos', subtitulo: 'subtitulos', audio: 'audio'}[tipo]);
                pintar();
                nodo = contenido.querySelector('[data-tl-bloque="' + tipo + '"][data-tl-indice="' + i + '"]');
            }
            var item = datosDe(tipo, i);
            gesto = {modo: borde ? 'recortar' : 'mover', lado: borde ? borde.dataset.tlBorde : '', tipo: tipo, i: i, x0: evento.clientX,
                copia: JSON.parse(JSON.stringify(item)), nodo: nodo, movido: false, inicio0: tipo === 'escena' ? A.tiempos()[i][0] : 0};
        } else {
            gesto = {modo: 'barrer'};
            barrer(evento);
        }
        try { scroll.setPointerCapture(evento.pointerId); } catch (fallo) { gesto = null; }
    }

    function recortar(dt) {
        var o = gesto.copia;
        var item = datosDe(gesto.tipo, gesto.i);
        var izq = gesto.lado === 'izq';
        if (gesto.tipo === 'escena') {
            if (item.tipo === 'imagen') {
                item.duracion = A.redondear(A.entre(izq ? o.duracion - dt : o.duracion + dt, K.MINIMO, 15));
            } else {
                var v = A.velocidadDe(item);
                if (izq) { item.entrada = A.redondear(A.entre(o.entrada + dt * v, 0, o.salida - K.MINIMO * v)); }
                else { item.salida = A.redondear(A.entre(o.salida + dt * v, o.entrada + K.MINIMO * v, o.clip)); }
            }
            A.elegir('escena', gesto.i, false);
        } else if (gesto.tipo === 'audio') {
            if (izq) {
                var entrada = A.entre(o.entrada + dt, 0, o.salida - 0.2);
                item.entrada = A.redondear(entrada);
                item.inicio = A.redondear(Math.max(0, o.inicio + (entrada - o.entrada)));
            } else {
                var fin = imantar(o.inicio + (o.repetir ? A.total() - o.inicio : o.salida - o.entrada) + dt);
                item.repetir = false;
                item.salida = A.redondear(A.entre(o.entrada + (fin - o.inicio), o.entrada + 0.2, o.duracion || o.salida));
            }
        } else {
            if (izq) { item.inicio = A.redondear(A.entre(imantar(o.inicio + dt), 0, o.fin - 0.3)); }
            else { item.fin = A.redondear(A.entre(imantar(o.fin + dt), o.inicio + 0.3, A.total())); }
        }
        A.cambio(true);
        pintar();
    }

    function moverBloque(dt) {
        var o = gesto.copia;
        if (gesto.tipo === 'escena') {
            gesto.nodo.style.transform = 'translateX(' + dt * pps() + 'px)';
            gesto.nodo.classList.add('ed-bl-arrastrando');
            var centro = (gesto.inicio0 + A.duracionEscena(o) / 2) + dt;
            var pasos = A.tiempos();
            var destino = gesto.i;
            pasos.forEach(function (paso, k) {
                var c = (paso[0] + paso[1]) / 2;
                if (k < gesto.i && centro < c) { destino = Math.min(destino, k); }
                if (k > gesto.i && centro > c) { destino = Math.max(destino, k); }
            });
            gesto.destino = destino;
            return;
        }
        var item = datosDe(gesto.tipo, gesto.i);
        if (gesto.tipo === 'audio') {
            var inicio = imantar(o.inicio + dt);
            item.inicio = A.redondear(A.entre(inicio, 0, K.MAX_SEGUNDOS));
        } else {
            var largo = o.fin - o.inicio;
            var inicioNuevo = imantar(o.inicio + dt);
            if (Math.abs(inicioNuevo - (o.inicio + dt)) < 0.0001) { inicioNuevo = imantar(o.fin + dt) - largo; }
            inicioNuevo = A.entre(inicioNuevo, 0, Math.max(0, A.total() - largo));
            item.inicio = A.redondear(inicioNuevo);
            item.fin = A.redondear(inicioNuevo + largo);
        }
        A.cambio(true);
        pintar();
    }

    function alMover(evento) {
        if (!gesto) { return; }
        if (gesto.modo === 'barrer') { barrer(evento); return; }
        var dx = evento.clientX - gesto.x0;
        if (!gesto.movido && Math.abs(dx) < 4) { return; }
        gesto.movido = true;
        var dt = dx / pps();
        if (gesto.modo === 'recortar') { recortar(dt); } else { moverBloque(dt); }
    }

    function alSoltar() {
        if (!gesto) { return; }
        var actual = gesto;
        gesto = null;
        if (actual.modo === 'mover' && actual.tipo === 'escena' && actual.movido && actual.destino !== undefined && actual.destino !== actual.i) {
            A.mover(actual.i, actual.destino);
            return;
        }
        if (actual.tipo === 'escena' && actual.movido) { pintar(); }
        if (actual.modo !== 'barrer' && !actual.movido) {
            A.elegir(actual.tipo, actual.i, true);
            pintar();
        }
    }

    function acercar(valor) {
        var antes = estado.t * pps() - scroll.scrollLeft;
        zoom = A.entre(valor, 1, 12);
        pintar();
        scroll.scrollLeft = Math.max(0, estado.t * pps() - antes);
    }

    contenido.addEventListener('pointerdown', alBajar);
    scroll.addEventListener('pointermove', alMover);
    scroll.addEventListener('pointerup', alSoltar);
    scroll.addEventListener('pointercancel', function () { gesto = null; pintar(); });
    scroll.addEventListener('wheel', function (evento) {
        if (!evento.ctrlKey) { return; }
        evento.preventDefault();
        acercar(zoom * (evento.deltaY < 0 ? 1.15 : 0.87));
    }, {passive: false});
    A.panel.addEventListener('input', function (evento) {
        if (evento.target.matches('[data-ed-zoom]')) { acercar(A.numero(evento.target.value, 1)); }
    });
    A.panel.addEventListener('click', function (evento) {
        var boton = evento.target.closest('button');
        if (!boton) { return; }
        if (boton.hasAttribute('data-ed-zoom-mas')) { acercar(zoom * 1.4); }
        else if (boton.hasAttribute('data-ed-zoom-menos')) { acercar(zoom / 1.4); }
    });

    scroll.addEventListener('keydown', function (evento) {
        var nodo = evento.target.closest ? evento.target.closest('[data-tl-bloque]') : null;
        if (nodo && (evento.key === 'Enter' || evento.key === ' ')) {
            evento.preventDefault();
            var tipo = nodo.dataset.tlBloque;
            A.elegir(tipo, parseInt(nodo.dataset.tlIndice, 10), true);
            A.pestana({escena: 'escena', texto: 'textos', subtitulo: 'subtitulos', audio: 'audio'}[tipo]);
            pintar();
            return;
        }
        if (nodo && nodo.dataset.tlBloque === 'escena' && evento.altKey && (evento.key === 'ArrowLeft' || evento.key === 'ArrowRight')) {
            evento.preventDefault();
            var i = parseInt(nodo.dataset.tlIndice, 10);
            A.mover(i, i + (evento.key === 'ArrowLeft' ? -1 : 1));
            var otro = contenido.querySelector('[data-tl-bloque="escena"][data-tl-indice="' + estado.elegida + '"]');
            if (otro) { otro.focus(); }
            return;
        }
        if (!evento.altKey && !evento.ctrlKey && (evento.key === 'ArrowLeft' || evento.key === 'ArrowRight')) {
            evento.preventDefault();
            if (estado.reproduciendo) { A.detener(); }
            A.irA(estado.t + (evento.key === 'ArrowLeft' ? -1 : 1) * (evento.shiftKey ? 1 : 0.1));
        }
    });

    A.on('estructura', pintar);
    A.on('ligero', pintar);
    A.on('seleccion', pintar);
    A.on('tiempo', function () { mover(); seguir(); });
    if (window.ResizeObserver) { new ResizeObserver(function () { if (!gesto) { pintar(); } }).observe(scroll); }
})();
