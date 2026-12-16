(function () {
    'use strict';

    var A = window.CIEditar;
    if (!A) { return; }
    var estado = A.estado;
    var panel = A.panel;
    var MAXIMO = parseInt(panel.dataset.edFxMax, 10) || 20;
    var MAXIMO_TODO = parseInt(panel.dataset.edFxMaxTodo, 10) || 90;
    var PRECIO = parseFloat(panel.dataset.edFxPrecio);
    var SIN_MOTOR = panel.hasAttribute('data-ed-fx-sin-motor');
    var ESPERA = 4000;
    var tarea = {id: '', modo: '', temporizador: 0};

    function ocupado() { return Boolean(tarea.id); }

    function escenaElegida() {
        var escena = estado.escenas[estado.elegida];
        return escena && escena.tipo === 'video' ? escena : null;
    }

    function segundosEscena(escena) { return escena ? Math.ceil(escena.salida - escena.entrada - 0.001) : 0; }

    function costo(segundos) {
        if (!panel.hasAttribute('data-ed-fx-precio') || !(PRECIO > 0)) { return ''; }
        return ' Costo estimado ≈ $' + (PRECIO * segundos).toFixed(2).replace('.', ',') + (panel.hasAttribute('data-ed-fx-por-confirmar') ? ' (precio por confirmar).' : '.');
    }

    function texto(segundos, nombre, donde, original, partes, todo) {
        var detalle = partes > 1 ? ', en ' + partes + ' partes de hasta ' + MAXIMO + ' s (de a dos a la vez, y se unen al final)' : '';
        return (panel.dataset.edFxPlantilla || '').split('{efecto}').join(nombre).split('{segundos}').join(String(segundos))
            .split('{donde}').join(donde).split('{original}').join(original).split('{partes}').join(detalle).split('{volver}').join(!todo ? 'y puedes volver a él con «Deshacer»' : 'y sigue entre tus versiones') + costo(segundos);
    }

    function elegido() { var radio = A.$('[data-ed-fx-opcion]:checked'); return radio; }

    function error(mensaje) {
        var nodo = A.$('[data-ed-fx-error]');
        nodo.textContent = mensaje || '';
        nodo.hidden = !mensaje;
    }

    function pintar() {
        var escena = escenaElegida();
        var abrir = A.$('[data-ed-fx-abrir]');
        if (abrir) { abrir.disabled = SIN_MOTOR || !escena; }
        var caja = A.$('[data-ed-fx-caja]');
        if (!escena && caja) { caja.hidden = true; }
        var radio = elegido();
        var segundos = segundosEscena(escena);
        var nota = A.$('[data-ed-fx-pasara]');
        if (nota) { nota.textContent = radio && escena ? texto(segundos, radio.dataset.nombre, 'a la escena elegida', 'clip', 1) : 'Elige un efecto para ver qué pasará.'; }
        var aplicar = A.$('[data-ed-fx-aplicar]');
        if (aplicar) { aplicar.disabled = SIN_MOTOR || !radio || !escena || ocupado() || segundos < 1 || segundos > MAXIMO; }
        pintarTodo();
    }

    function version() { return estado.versiones[estado.versiones.length - 1] || null; }

    function pintarTodo() {
        var boton = A.$('[data-ed-fx-todo-aplicar]');
        if (!boton) { return; }
        var ultima = version();
        var select = A.$('[data-ed-fx-todo-efecto]');
        var opcion = select.options[select.selectedIndex];
        var segundos = ultima ? Math.ceil(ultima.segundos || 0) : 0;
        boton.disabled = SIN_MOTOR || !ultima || ocupado() || segundos < 1 || segundos > MAXIMO_TODO;
        A.$('[data-ed-fx-todo-texto]').textContent = ultima
            ? (segundos > MAXIMO_TODO ? 'Tu video dura ' + segundos + ' s y el efecto admite hasta ' + MAXIMO_TODO + ' s: recórtalo y vuelve a armarlo.'
                : texto(segundos, opcion ? opcion.dataset.nombre : '', 'a todo el video armado', 'video armado', Math.ceil(segundos / MAXIMO), true))
            : 'Primero arma el video: el efecto se aplica a la versión armada.';
    }

    function estadoEscena(mensaje) { A.texto('[data-ed-fx-estado]', mensaje); }
    function estadoTodo(mensaje) { A.texto('[data-ed-fx-estado-todo]', mensaje); }

    function aplicarEscena(json) {
        var origen = json.origen || {};
        var ficha = json.ficha;
        if (!ficha) { return false; }
        var cerca = function (a, b) { return Math.abs((a || 0) - (b || 0)) < 0.06; };
        var indice = -1;
        estado.escenas.forEach(function (e, i) {
            if (indice < 0 && e.fuente === origen.fuente && cerca(e.entrada, origen.entrada) && cerca(e.salida, origen.salida)) { indice = i; }
        });
        if (indice < 0) { indice = estado.escenas.findIndex(function (e) { return e.fuente === origen.fuente; }); }
        if (indice < 0) { return false; }
        var escena = estado.escenas[indice];
        escena.fuente = ficha.fuente;
        escena.entrada = 0;
        escena.salida = ficha.duracion;
        escena.clip = ficha.duracion;
        escena.audio = Boolean(ficha.audio);
        estado.elegida = indice;
        estado.sel = {tipo: 'escena', i: indice};
        A.pintarEscena();
        A.cambio();
        A.irA(estado.t);
        A.pedirTira(ficha.fuente);
        return true;
    }

    function terminar() {
        window.clearTimeout(tarea.temporizador);
        A.trabajando('armar', false);
        A.trabajando('escena', false);
        tarea.id = '';
        pintar();
    }

    function sondear() {
        window.clearTimeout(tarea.temporizador);
        A.pedir({action: 'efecto_video_estado', id: tarea.id}).then(function (json) {
            if (json.error && !json.estado) { throw new Error(json.message || ''); }
            var mensaje = tarea.modo === 'todo' ? estadoTodo : estadoEscena;
            if (json.estado === 'generando') {
                A.trabajando(tarea.modo === 'todo' ? 'armar' : 'escena', true);
                A.progreso(tarea.modo === 'todo' ? '[data-ed-fx-estado-todo]' : '[data-ed-fx-estado]',
                    'La IA está aplicando el efecto' + (json.partes > 1 ? ' (' + json.listas + ' de ' + json.partes + ' partes listas)' : '') + '… ' + json.transcurrido + ' s. Puedes seguir trabajando: el resultado queda en tu borrador.',
                    json.transcurrido, 90, json.partes > 1 ? Math.max(json.listas / json.partes, Math.min(0.95, (1 - Math.exp(-(json.transcurrido || 0) / 90)) / json.partes + json.listas / json.partes)) : null);
                tarea.temporizador = window.setTimeout(sondear, ESPERA);
                return;
            }
            var modo = json.modo;
            var id = tarea.id;
            terminar();
            if (json.estado === 'error') {
                mensaje(json.message || 'No se pudo aplicar el efecto.');
                A.pedir({action: 'efecto_video_estado', id: id, consumir: '1'});
                return;
            }
            if (modo === 'todo') {
                A.agregarVersion({token: json.token, url: json.url, segundos: json.segundos});
                pintar();
                mensaje('Listo: el efecto quedó como una versión nueva en la pestaña Armar.');
                return;
            }
            if (aplicarEscena(json)) {
                mensaje('Listo: la escena usa el clip con efecto. Tu clip original sigue guardado: Deshacer (Ctrl+Z) vuelve a él.');
            } else {
                mensaje('El efecto terminó, pero esa escena ya no está en la línea de tiempo.');
            }
            A.pedir({action: 'efecto_video_estado', id: id, consumir: '1'});
        }).catch(function (fallo) {
            terminar();
            (tarea.modo === 'todo' ? estadoTodo : estadoEscena)((fallo && fallo.message) || 'No pudimos revisar el efecto. Recarga la página para ver cómo va.');
        });
    }

    function pedir(datos, modo, mensaje) {
        if (ocupado()) { return; }
        error('');
        A.progreso(modo === 'todo' ? '[data-ed-fx-estado-todo]' : '[data-ed-fx-estado]', 'Enviando tu pedido a la IA…', 0, 30);
        tarea.modo = modo;
        tarea.id = 'pidiendo';
        pintar();
        A.pedir(Object.assign({action: 'efecto_video_pedir', borrador: estado.borrador, modo: modo}, datos)).then(function (json) {
            if (json.error || !json.id) { throw new Error(json.message || ''); }
            if (json.borrador) { estado.borrador = String(json.borrador); }
            tarea.id = json.id;
            sondear();
        }).catch(function (fallo) {
            tarea.id = '';
            mensaje('');
            error((fallo && fallo.message) || 'No se pudo pedir el efecto. Inténtalo de nuevo.');
            if (modo === 'todo') { estadoTodo((fallo && fallo.message) || 'No se pudo pedir el efecto. Inténtalo de nuevo.'); }
            pintar();
        });
    }

    panel.addEventListener('click', function (evento) {
        var boton = evento.target.closest('button');
        if (!boton) { return; }
        if (boton.dataset.edPestana) { window.setTimeout(pintar, 0); }
        if (boton.hasAttribute('data-ed-fx-abrir')) {
            var caja = A.$('[data-ed-fx-caja]');
            caja.hidden = !caja.hidden;
            boton.setAttribute('aria-expanded', String(!caja.hidden));
            pintar();
        } else if (boton.hasAttribute('data-ed-fx-aplicar')) {
            var escena = escenaElegida();
            var radio = elegido();
            if (!escena || !radio) { return; }
            pedir({fuente: escena.fuente, entrada: escena.entrada, salida: escena.salida, efecto: radio.value}, 'escena', estadoEscena);
        } else if (boton.hasAttribute('data-ed-fx-todo-aplicar')) {
            var ultima = version();
            if (!ultima) { return; }
            pedir({token: ultima.token, efecto: A.$('[data-ed-fx-todo-efecto]').value}, 'todo', estadoTodo);
        }
    });

    panel.addEventListener('change', function (evento) {
        if (evento.target.matches('[data-ed-fx-opcion], [data-ed-fx-todo-efecto]')) { pintar(); }
    });

    A.on('seleccion', pintar);
    A.on('estructura', pintar);
    A.on('ligero', pintar);

    var guardado = A.leerJson(document.getElementById('ci').dataset.ciBorrador);
    var pendiente = guardado.datos && guardado.datos.efecto_tarea;
    if (pendiente && pendiente.id) {
        tarea.id = String(pendiente.id);
        tarea.modo = 'escena';
        estadoEscena('Retomando tu efecto con IA…');
        sondear();
    }
    pintar();
})();
