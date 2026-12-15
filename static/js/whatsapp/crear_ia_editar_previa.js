(function () {
    'use strict';

    var A = window.CIEditar;
    if (!A) { return; }
    var estado = A.estado;
    var K = A.K;

    var telefono = A.$('[data-ed-telefono]');
    var capas = A.$('[data-ed-capas]');
    var caja = A.$('[data-ed-previa-caja]');
    var TAM_MIN = 1.5;
    var TAM_MAX = 8;
    var TAM_SUBTITULO = 2.6;
    var gesto = null;

    function colorDeTexto(fondo) {
        var n = parseInt(String(fondo).replace('#', ''), 16);
        var r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255;
        return (0.299 * r + 0.587 * g + 0.114 * b) > 150 ? '#14161A' : '#FFFFFF';
    }

    function tamDe(item, subtitulo) { return item.tam || (subtitulo ? TAM_SUBTITULO : K.TAM_TEXTO); }

    function libre(item) { return item.x !== undefined && item.y !== undefined; }

    function colocar(nodo, item, subtitulo) {
        var alto = telefono.clientHeight || 1;
        nodo.style.fontSize = Math.max(7, tamDe(item, subtitulo) / 100 * alto) + 'px';
        nodo.style.left = nodo.style.top = nodo.style.bottom = nodo.style.transform = '';
        if (!subtitulo && libre(item)) {
            nodo.classList.add('ed-capa-libre');
            nodo.style.left = item.x + '%';
            nodo.style.top = item.y + '%';
            var ancho = telefono.clientWidth || 1;
            var caja_ = nodo.getBoundingClientRect();
            var mitadX = caja_.width / ancho * 50;
            var mitadY = caja_.height / alto * 50;
            var x = A.entre(item.x, Math.min(50, 3 + mitadX), Math.max(50, 97 - mitadX));
            var y = A.entre(item.y, Math.min(50, K.ZONA_SUP + mitadY), Math.max(50, 100 - K.ZONA_INF - mitadY));
            nodo.style.left = x + '%';
            nodo.style.top = y + '%';
            return;
        }
        nodo.classList.remove('ed-capa-libre');
        var posicion = subtitulo ? 'abajo' : item.posicion;
        if (posicion === 'arriba') { nodo.style.top = K.ZONA_SUP + '%'; }
        else if (posicion === 'centro') { nodo.style.top = '45%'; }
        else { nodo.style.bottom = K.ZONA_INF + '%'; }
    }

    function capa(item, tipo, i) {
        var subtitulo = tipo === 'subtitulo';
        var nodo = document.createElement('div');
        nodo.className = 'ed-capa ed-capa-' + tipo + (item.animacion === 'subir' ? ' ed-capa-subir' : '');
        nodo.dataset.edCapa = tipo;
        nodo.dataset.edIndice = String(i);
        nodo.dataset.inicio = item.inicio;
        nodo.dataset.fin = item.fin;
        if (!subtitulo && libre(item)) { nodo.classList.add('ed-capa-libre'); }
        if (estado.t >= item.inicio && estado.t <= item.fin) { nodo.classList.add('ed-capa-visible'); }
        var contenido = document.createElement('span');
        contenido.className = 'ed-capa-texto';
        var fondo = subtitulo ? K.COLORES.principal : (K.COLORES[item.color] || K.COLORES.principal);
        contenido.style.background = fondo;
        contenido.style.color = colorDeTexto(fondo);
        contenido.textContent = item.texto;
        nodo.appendChild(contenido);
        if (!subtitulo) {
            var asa = document.createElement('span');
            asa.className = 'ed-asa';
            asa.dataset.edAsa = '1';
            nodo.appendChild(asa);
        }
        return nodo;
    }

    function pintarCapas() {
        capas.textContent = '';
        estado.textos.forEach(function (item, i) { capas.appendChild(capa(item, 'texto', i)); });
        estado.subtitulos.forEach(function (item, i) { capas.appendChild(capa(item, 'subtitulo', i)); });
        $capas().forEach(function (nodo) {
            var subtitulo = nodo.dataset.edCapa === 'subtitulo';
            colocar(nodo, (subtitulo ? estado.subtitulos : estado.textos)[parseInt(nodo.dataset.edIndice, 10)], subtitulo);
        });
        actualizarCapas();
    }

    function $capas() { return Array.prototype.slice.call(capas.querySelectorAll('.ed-capa')); }

    function actualizarCapas() {
        $capas().forEach(function (nodo) {
            var inicio = parseFloat(nodo.dataset.inicio);
            var fin = parseFloat(nodo.dataset.fin);
            var visible = estado.t >= inicio && estado.t <= fin;
            var elegida = nodo.dataset.edCapa === 'texto' && estado.sel.tipo === 'texto' && estado.sel.i === parseInt(nodo.dataset.edIndice, 10);
            nodo.classList.toggle('ed-capa-visible', visible);
            nodo.classList.toggle('ed-capa-elegida', elegida);
            nodo.classList.toggle('ed-capa-fuera', elegida && !visible);
        });
    }

    function convertirALibre(item) {
        if (libre(item)) { return; }
        var nodo = capas.querySelector('[data-ed-capa="texto"][data-ed-indice="' + estado.textos.indexOf(item) + '"]');
        var rect = telefono.getBoundingClientRect();
        if (!nodo) { item.x = 50; item.y = 50; return; }
        var caja_ = nodo.getBoundingClientRect();
        item.x = A.redondear(A.entre(((caja_.left + caja_.width / 2) - rect.left) / rect.width * 100, K.MARGEN_X, 100 - K.MARGEN_X));
        item.y = A.redondear(A.entre(((caja_.top + caja_.height / 2) - rect.top) / rect.height * 100, K.ZONA_SUP, 100 - K.ZONA_INF));
        item.tam = item.tam || A.redondear(K.TAM_TEXTO);
    }

    function alBajar(evento) {
        var asa = evento.target.closest('[data-ed-asa]');
        var nodo = evento.target.closest('[data-ed-capa="texto"]');
        if (!nodo || nodo.isContentEditable || (evento.pointerType === 'mouse' && evento.button !== 0)) { return; }
        var i = parseInt(nodo.dataset.edIndice, 10);
        var item = estado.textos[i];
        if (!item) { return; }
        evento.preventDefault();
        A.elegir('texto', i, false);
        A.pestana('textos');
        convertirALibre(item);
        var rect = telefono.getBoundingClientRect();
        var caja_ = nodo.getBoundingClientRect();
        var cx = caja_.left + caja_.width / 2;
        var cy = caja_.top + caja_.height / 2;
        gesto = {modo: asa ? 'tamano' : 'mover', i: i, x0: evento.clientX, y0: evento.clientY, ox: item.x, oy: item.y, tam0: tamDe(item, false),
            dist0: Math.max(10, Math.hypot(evento.clientX - cx, evento.clientY - cy)), cx: cx, cy: cy, rect: rect, movido: false};
        try { telefono.setPointerCapture(evento.pointerId); } catch (fallo) { gesto = null; return; }
        telefono.classList.add('ed-telefono-editando');
        actualizarCapas();
    }

    function alMover(evento) {
        if (!gesto) { return; }
        var item = estado.textos[gesto.i];
        if (!item) { return; }
        if (!gesto.movido && Math.hypot(evento.clientX - gesto.x0, evento.clientY - gesto.y0) < 3) { return; }
        gesto.movido = true;
        if (gesto.modo === 'mover') {
            item.x = A.redondear(A.entre(gesto.ox + (evento.clientX - gesto.x0) / gesto.rect.width * 100, K.MARGEN_X, 100 - K.MARGEN_X));
            item.y = A.redondear(A.entre(gesto.oy + (evento.clientY - gesto.y0) / gesto.rect.height * 100, K.ZONA_SUP, 100 - K.ZONA_INF));
        } else {
            var dist = Math.hypot(evento.clientX - gesto.cx, evento.clientY - gesto.cy);
            item.tam = A.redondear(A.entre(gesto.tam0 * dist / gesto.dist0, TAM_MIN, TAM_MAX));
        }
        var nodo = capas.querySelector('[data-ed-capa="texto"][data-ed-indice="' + gesto.i + '"]');
        if (nodo) { colocar(nodo, item, false); }
    }

    function alSoltar() {
        if (!gesto) { return; }
        var hecho = gesto;
        gesto = null;
        telefono.classList.remove('ed-telefono-editando');
        if (hecho.movido) { A.cambio(true); pintarCampos(); }
    }

    function editarEnSitio(nodo) {
        var i = parseInt(nodo.dataset.edIndice, 10);
        var item = estado.textos[i];
        var contenido = nodo.querySelector('.ed-capa-texto');
        if (!item || !contenido) { return; }
        var original = item.texto;
        nodo.classList.add('ed-capa-editando');
        contenido.contentEditable = 'true';
        contenido.focus();
        var rango = document.createRange();
        rango.selectNodeContents(contenido);
        var seleccion = window.getSelection();
        seleccion.removeAllRanges();
        seleccion.addRange(rango);
        function terminar(guardar) {
            contenido.removeEventListener('blur', alPerder);
            contenido.removeEventListener('keydown', alTeclear);
            contenido.contentEditable = 'false';
            nodo.classList.remove('ed-capa-editando');
            var nuevo = guardar ? contenido.textContent.replace(/\s+/g, ' ').trim().slice(0, 120) : original;
            if (nuevo && nuevo !== original) { item.texto = nuevo; A.cambio(); } else { contenido.textContent = original; }
        }
        function alPerder() { terminar(true); }
        function alTeclear(e) {
            if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); contenido.blur(); }
            else if (e.key === 'Escape') { e.preventDefault(); contenido.removeEventListener('blur', alPerder); terminar(false); }
        }
        contenido.addEventListener('blur', alPerder);
        contenido.addEventListener('keydown', alTeclear);
    }

    function campoNumero(etiqueta, valor, alCambiar) {
        var rotulo = document.createElement('label');
        rotulo.textContent = etiqueta;
        var campo = document.createElement('input');
        campo.type = 'number';
        campo.className = 'form-control form-control-sm';
        campo.step = '0.1';
        campo.min = '0';
        campo.value = String(A.redondear(valor));
        campo.addEventListener('change', function () { alCambiar(A.numero(campo.value, valor)); });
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

    function suave() { A.cambio(true); }

    function pintarTextos() {
        var lista = A.$('[data-ed-textos]');
        lista.textContent = '';
        estado.textos.forEach(function (item, i) {
            var caja_ = document.createElement('div');
            caja_.className = 'ed-item' + (estado.sel.tipo === 'texto' && estado.sel.i === i ? ' ed-item-elegido' : '');
            caja_.dataset.edItem = 'texto';
            caja_.dataset.edIndice = String(i);
            var campo = document.createElement('textarea');
            campo.className = 'form-control form-control-sm';
            campo.rows = 2;
            campo.maxLength = 120;
            campo.value = item.texto;
            campo.setAttribute('aria-label', 'Texto ' + (i + 1));
            campo.addEventListener('input', function () { item.texto = campo.value; suave(); });
            campo.addEventListener('focus', function () { if (estado.sel.tipo !== 'texto' || estado.sel.i !== i) { A.elegir('texto', i, true); } });
            caja_.appendChild(campo);
            var fila = document.createElement('div');
            fila.className = 'ed-item-fila';
            fila.appendChild(campoNumero('Desde (s)', item.inicio, function (v) { item.inicio = Math.max(0, Math.min(v, item.fin - 0.3)); suave(); }));
            fila.appendChild(campoNumero('Hasta (s)', item.fin, function (v) { item.fin = Math.max(item.inicio + 0.3, Math.min(v, A.total() || v)); suave(); }));
            fila.appendChild(campoSelect('Dónde', [['arriba', 'Arriba'], ['centro', 'Centro'], ['abajo', 'Abajo']], item.posicion,
                function (v) { item.posicion = v; delete item.x; delete item.y; suave(); }));
            fila.appendChild(campoSelect('Entra', [['aparecer', 'Aparecer'], ['subir', 'Subir']], item.animacion, function (v) { item.animacion = v; suave(); }));
            caja_.appendChild(fila);
            var tamano = document.createElement('label');
            tamano.className = 'ed-item-tamano';
            tamano.textContent = 'Tamaño';
            var deslizador = document.createElement('input');
            deslizador.type = 'range';
            deslizador.className = 'form-range';
            deslizador.min = String(TAM_MIN);
            deslizador.max = String(TAM_MAX);
            deslizador.step = '0.05';
            deslizador.value = String(tamDe(item, false));
            deslizador.addEventListener('input', function () { item.tam = A.redondear(A.numero(deslizador.value, K.TAM_TEXTO)); suave(); });
            tamano.appendChild(deslizador);
            caja_.appendChild(tamano);
            var colores = document.createElement('div');
            colores.className = 'ed-item-fila ed-colores';
            Object.keys(K.NOMBRES_COLOR).forEach(function (clave) {
                var boton = document.createElement('button');
                boton.type = 'button';
                boton.className = 'ed-color';
                boton.title = K.NOMBRES_COLOR[clave];
                boton.setAttribute('aria-label', 'Color ' + K.NOMBRES_COLOR[clave]);
                boton.setAttribute('aria-pressed', String(item.color === clave));
                boton.style.background = K.COLORES[clave];
                boton.addEventListener('click', function () { item.color = clave; A.cambio(); });
                colores.appendChild(boton);
            });
            colores.appendChild(borrarBoton(function () { estado.sel = {tipo: 'texto', i: -1}; estado.textos.splice(i, 1); A.cambio(); }));
            caja_.appendChild(colores);
            lista.appendChild(caja_);
        });
    }

    function pintarSubtitulos() {
        var lista = A.$('[data-ed-subtitulos]');
        lista.textContent = '';
        estado.subtitulos.forEach(function (item, i) {
            var caja_ = document.createElement('div');
            caja_.className = 'ed-item' + (estado.sel.tipo === 'subtitulo' && estado.sel.i === i ? ' ed-item-elegido' : '');
            caja_.dataset.edItem = 'subtitulo';
            caja_.dataset.edIndice = String(i);
            var campo = document.createElement('textarea');
            campo.className = 'form-control form-control-sm';
            campo.rows = 2;
            campo.maxLength = 90;
            campo.value = item.texto;
            campo.setAttribute('aria-label', 'Subtítulo ' + (i + 1));
            campo.addEventListener('input', function () { item.texto = campo.value; suave(); });
            campo.addEventListener('focus', function () { if (estado.sel.tipo !== 'subtitulo' || estado.sel.i !== i) { A.elegir('subtitulo', i, true); } });
            caja_.appendChild(campo);
            var fila = document.createElement('div');
            fila.className = 'ed-item-fila';
            fila.appendChild(campoNumero('Desde (s)', item.inicio, function (v) { item.inicio = Math.max(0, Math.min(v, item.fin - 0.3)); suave(); }));
            fila.appendChild(campoNumero('Hasta (s)', item.fin, function (v) { item.fin = Math.max(item.inicio + 0.3, Math.min(v, A.total() || v)); suave(); }));
            fila.appendChild(borrarBoton(function () { estado.sel = {tipo: 'subtitulo', i: -1}; estado.subtitulos.splice(i, 1); A.cambio(); }));
            caja_.appendChild(fila);
            lista.appendChild(caja_);
        });
        A.$('[data-ed-quitar-subtitulos]').hidden = !estado.subtitulos.length;
    }

    function pintarCampos() {
        A.$$('[data-ed-item]').forEach(function (nodo) {
            var item = nodo.dataset.edItem === 'texto' ? estado.textos[parseInt(nodo.dataset.edIndice, 10)] : null;
            if (!item) { return; }
            var rango = nodo.querySelector('input[type=range]');
            if (rango) { rango.value = String(tamDe(item, false)); }
            var selector = nodo.querySelector('select');
            if (selector && libre(item)) { selector.value = item.posicion; }
        });
    }

    function marcarElegido() {
        A.$$('[data-ed-item]').forEach(function (nodo) {
            nodo.classList.toggle('ed-item-elegido', estado.sel.tipo === nodo.dataset.edItem && estado.sel.i === parseInt(nodo.dataset.edIndice, 10));
        });
        actualizarCapas();
    }

    function inicioNuevo(lista, duracion) {
        var total = A.total();
        var inicio = A.redondear(estado.t);
        var repetido = lista.some(function (item) { return Math.abs(item.inicio - inicio) < 0.06; });
        if (repetido) {
            inicio = A.redondear(lista.reduce(function (mayor, item) { return Math.max(mayor, item.fin); }, inicio));
        }
        if (total && inicio > total - 1) { inicio = A.redondear(Math.max(0, total - Math.min(duracion, total))); }
        var fin = A.redondear(Math.min(total || inicio + duracion, inicio + duracion));
        return [inicio, fin];
    }

    function agregarTexto() {
        var tiempos = inicioNuevo(estado.textos, 3);
        var ocupados = estado.textos.filter(function (item) { return item.inicio < tiempos[1] && item.fin > tiempos[0]; }).length;
        var y = 100 - K.ZONA_INF - 7 - ocupados * 9;
        if (y < K.ZONA_SUP + 4) { y = K.ZONA_SUP + 4 + (ocupados % 3) * 9; }
        estado.textos.push({texto: 'Tu texto', inicio: tiempos[0], fin: tiempos[1], posicion: 'abajo', animacion: 'aparecer', color: 'principal',
            x: 50, y: A.redondear(y), tam: A.redondear(K.TAM_TEXTO)});
        estado.sel = {tipo: 'texto', i: estado.textos.length - 1};
        A.cambio();
        if (estado.t < tiempos[0] || estado.t > tiempos[1]) { A.irA(tiempos[0] + 0.01); }
    }

    function agregarSubtitulo() {
        var tiempos = inicioNuevo(estado.subtitulos, 2);
        estado.subtitulos.push({texto: 'Escribe aquí', inicio: tiempos[0], fin: tiempos[1]});
        estado.sel = {tipo: 'subtitulo', i: estado.subtitulos.length - 1};
        A.cambio();
    }

    function ampliar(boton) {
        var grande = caja.classList.toggle('ed-previa-grande');
        boton.setAttribute('aria-pressed', String(grande));
        boton.querySelector('span').textContent = grande ? 'Reducir' : 'Ampliar';
        window.requestAnimationFrame(pintarCapas);
    }

    function pantallaCompleta() {
        var activa = document.fullscreenElement || document.webkitFullscreenElement;
        if (activa) {
            (document.exitFullscreen || document.webkitExitFullscreen).call(document);
            return;
        }
        var pedir = caja.requestFullscreen || caja.webkitRequestFullscreen;
        if (!pedir) { ampliar(A.$('[data-ed-ampliar]')); return; }
        try {
            var promesa = pedir.call(caja);
            if (promesa && promesa.catch) { promesa.catch(function () { ampliar(A.$('[data-ed-ampliar]')); }); }
        } catch (fallo) { ampliar(A.$('[data-ed-ampliar]')); }
    }

    telefono.addEventListener('pointerdown', alBajar);
    telefono.addEventListener('pointermove', alMover);
    telefono.addEventListener('pointerup', alSoltar);
    telefono.addEventListener('pointercancel', alSoltar);
    telefono.addEventListener('dblclick', function (evento) {
        var bajo = document.elementFromPoint(evento.clientX, evento.clientY);
        var nodo = bajo && bajo.closest ? bajo.closest('[data-ed-capa="texto"]') : null;
        if (nodo) { evento.preventDefault(); editarEnSitio(nodo); }
    });
    telefono.addEventListener('keydown', function (evento) {
        if (evento.target.closest('.ed-capa-editando')) { evento.stopPropagation(); }
    }, true);

    A.panel.addEventListener('click', function (evento) {
        var boton = evento.target.closest('button');
        if (!boton) { return; }
        if (boton.hasAttribute('data-ed-agregar-texto')) { agregarTexto(); }
        else if (boton.hasAttribute('data-ed-agregar-subtitulo')) { agregarSubtitulo(); }
        else if (boton.hasAttribute('data-ed-quitar-subtitulos')) { estado.subtitulos = []; estado.sel = {tipo: 'subtitulo', i: -1}; A.cambio(); }
        else if (boton.hasAttribute('data-ed-ampliar')) { ampliar(boton); }
        else if (boton.hasAttribute('data-ed-pantalla')) { pantallaCompleta(); }
    });

    A.on('estructura', function () { pintarTextos(); pintarSubtitulos(); pintarCapas(); });
    A.on('ligero', pintarCapas);
    A.on('tiempo', actualizarCapas);
    A.on('seleccion', marcarElegido);
    document.addEventListener('fullscreenchange', function () { window.requestAnimationFrame(pintarCapas); });
    if (window.ResizeObserver) { new ResizeObserver(function () { window.requestAnimationFrame(function () { if (!gesto) { pintarCapas(); } }); }).observe(telefono); }
})();
