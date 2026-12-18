(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    if (!raiz) { return; }

    var LLAVE = 'ci_respaldo';
    var LLAVE_OFERTAS = 'ci_respaldo_ofertas';
    var VIGENCIA = 7 * 24 * 3600 * 1000;
    var MAXIMO = 6;
    var MOSTRAR = 3;
    var NOMBRES = {ci: 'Crear post', ct: 'Carrusel o reel', editar: 'Editar video'};
    var usuario = raiz.dataset.ciUsuario || '';
    var alSalir = [];
    var verificadores = [];
    var ultimoSello = 0;
    var recuperando = false;
    var ofertas = {};

    function leer(llave) {
        try {
            var datos = JSON.parse(window.localStorage.getItem(llave) || '{}');
            return datos && typeof datos === 'object' && !Array.isArray(datos) ? datos : {};
        } catch (error) {
            return {};
        }
    }

    function porHora(datos, recientes) {
        return Object.keys(datos).sort(function (a, b) {
            return recientes ? (datos[b].hora || 0) - (datos[a].hora || 0) : (datos[a].hora || 0) - (datos[b].hora || 0);
        });
    }

    function escribir(llave, datos) {
        var ahora = Date.now();
        Object.keys(datos).forEach(function (clave) {
            if (!datos[clave] || typeof datos[clave] !== 'object' || ahora - (datos[clave].hora || 0) > VIGENCIA) { delete datos[clave]; }
        });
        porHora(datos, true).slice(MAXIMO).forEach(function (clave) { delete datos[clave]; });
        for (var intento = 0; intento < MAXIMO; intento++) {
            try {
                if (Object.keys(datos).length) {
                    window.localStorage.setItem(llave, JSON.stringify(datos));
                } else {
                    window.localStorage.removeItem(llave);
                }
                return true;
            } catch (error) {
                var viejas = porHora(datos, false);
                if (viejas.length < 2) { return false; }
                delete datos[viejas[0]];
            }
        }
        return false;
    }

    function clave(pantalla, borrador) { return usuario + '|' + pantalla + '|' + (borrador || 'nuevo'); }

    function sello() {
        ultimoSello = Math.max(Date.now(), ultimoSello + 1);
        return ultimoSello;
    }

    function anotar(pantalla, numero, envio, titulo) {
        if (!usuario || recuperando) { return; }
        var todo = leer(LLAVE);
        todo[clave(pantalla, envio.borrador)] = {usuario: usuario, pantalla: pantalla, sello: numero, hora: Date.now(),
            borrador: String(envio.borrador || ''), titulo: String(titulo || '').slice(0, 80), envio: envio};
        escribir(LLAVE, todo);
    }

    function confirmar(pantalla, numero, antes, despues) {
        if (!usuario) { return; }
        var todo = leer(LLAVE);
        [clave(pantalla, antes), clave(pantalla, despues)].forEach(function (llave) {
            if (todo[llave] && (todo[llave].sello || 0) <= numero) { delete todo[llave]; }
        });
        escribir(LLAVE, todo);
    }

    function olvidar(borrador) {
        if (!usuario || !borrador) { return; }
        [LLAVE, LLAVE_OFERTAS].forEach(function (llave) {
            var todo = leer(llave);
            Object.keys(todo).forEach(function (k) {
                if (todo[k].usuario === usuario && todo[k].borrador === String(borrador)) { delete todo[k]; }
            });
            escribir(llave, todo);
        });
        Object.keys(ofertas).forEach(function (k) {
            if (ofertas[k].borrador === String(borrador)) { quitarFila(k); }
        });
    }

    function salir() {
        if (recuperando) { return; }
        alSalir.forEach(function (funcion) {
            try {
                funcion();
            } catch (error) {
                return;
            }
        });
    }

    function tomarOfertas() {
        if (!usuario) { return {}; }
        var todo = leer(LLAVE);
        var guardadas = leer(LLAVE_OFERTAS);
        Object.keys(todo).forEach(function (k) {
            if (todo[k] && todo[k].usuario === usuario && todo[k].envio) {
                guardadas[k + '|' + todo[k].sello] = todo[k];
                delete todo[k];
            }
        });
        escribir(LLAVE, todo);
        escribir(LLAVE_OFERTAS, guardadas);
        var propias = {};
        Object.keys(guardadas).forEach(function (k) {
            if (guardadas[k].usuario === usuario) { propias[k] = guardadas[k]; }
        });
        return propias;
    }

    function servidor() {
        try {
            var datos = JSON.parse(raiz.dataset.ciBorrador || '{}');
            return datos && typeof datos === 'object' ? datos : {};
        } catch (error) {
            return {};
        }
    }

    function yaGuardada(oferta, abierto) {
        if (!abierto.id || String(abierto.id) !== oferta.borrador) { return false; }
        var datos = abierto.datos || {};
        if (oferta.envio.action === 'guardar_borrador' && Number(datos.sello_local || 0) >= oferta.sello) { return true; }
        return verificadores.some(function (funcion) {
            try {
                return Boolean(funcion(oferta));
            } catch (error) {
                return false;
            }
        });
    }

    function descartar(k) {
        var todo = leer(LLAVE_OFERTAS);
        delete todo[k];
        escribir(LLAVE_OFERTAS, todo);
    }

    function hace(hora) {
        var minutos = Math.max(0, Math.round((Date.now() - hora) / 60000));
        if (minutos < 1) { return 'hace un momento'; }
        if (minutos < 60) { return 'hace ' + minutos + ' min'; }
        var horas = Math.round(minutos / 60);
        if (horas < 24) { return 'hace ' + horas + ' h'; }
        var fecha = new Date(hora);
        return 'el ' + String(fecha.getDate()).padStart(2, '0') + '/' + String(fecha.getMonth() + 1).padStart(2, '0') + ' a las ' +
            String(fecha.getHours()).padStart(2, '0') + ':' + String(fecha.getMinutes()).padStart(2, '0');
    }

    function zona() { return raiz.querySelector('[data-ci-respaldo]'); }

    function quitarFila(k) {
        delete ofertas[k];
        var caja = zona();
        if (!caja) { return; }
        var fila = caja.querySelector('[data-ci-respaldo-fila="' + k.replace(/"/g, '') + '"]');
        if (fila) { fila.parentNode.removeChild(fila); }
        if (!caja.querySelector('[data-ci-respaldo-fila]')) { caja.hidden = true; }
    }

    function csrf() {
        var campo = raiz.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function mandar(envio, alSalirDeLaPagina) {
        var form = new FormData();
        Object.keys(envio).forEach(function (k) {
            if (envio[k] !== undefined && envio[k] !== null) { form.append(k, envio[k]); }
        });
        form.append('csrfmiddlewaretoken', csrf());
        return fetch(raiz.dataset.ciUrl, {method: 'POST', body: form, credentials: 'same-origin', keepalive: Boolean(alSalirDeLaPagina),
            headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(function (respuesta) { return respuesta.json(); }).then(function (json) {
            return Array.isArray(json) ? (json[0] || {}) : (json || {});
        });
    }

    function recuperar(k, boton, aviso) {
        var oferta = ofertas[k];
        if (!oferta) { return; }
        recuperando = true;
        boton.disabled = true;
        aviso.textContent = 'Recuperando…';
        mandar(oferta.envio).then(function (json) {
            if (json.error && oferta.envio.borrador) {
                return mandar(Object.assign({}, oferta.envio, {borrador: ''}));
            }
            return json;
        }).then(function (json) {
            if (json.error || !json.borrador) {
                recuperando = false;
                boton.disabled = false;
                aviso.textContent = json.message || 'No se pudo recuperar. Inténtalo de nuevo.';
                return;
            }
            descartar(k);
            var direccion = new URL(raiz.dataset.ciUrl, window.location.href);
            direccion.searchParams.set('borrador', String(json.borrador));
            window.location.href = direccion.pathname + direccion.search;
        }).catch(function () {
            recuperando = false;
            boton.disabled = false;
            aviso.textContent = 'No se pudo recuperar. Revisa tu conexión e inténtalo de nuevo.';
        });
    }

    function boton(clase, icono, textoBoton) {
        var nodo = document.createElement('button');
        nodo.type = 'button';
        nodo.className = 'btn btn-sm ' + clase;
        var simbolo = document.createElement('i');
        simbolo.className = 'fa ' + icono + ' me-2';
        simbolo.setAttribute('aria-hidden', 'true');
        nodo.appendChild(simbolo);
        nodo.appendChild(document.createTextNode(textoBoton));
        return nodo;
    }

    function fila(k, oferta) {
        var nodo = document.createElement('div');
        nodo.className = 'ci-respaldo';
        nodo.setAttribute('role', 'status');
        nodo.dataset.ciRespaldoFila = k.replace(/"/g, '');
        var icono = document.createElement('i');
        icono.className = 'fa fa-clock-rotate-left ci-respaldo-icono';
        icono.setAttribute('aria-hidden', 'true');
        var cuerpo = document.createElement('div');
        cuerpo.className = 'ci-respaldo-cuerpo';
        var titulo = document.createElement('p');
        titulo.className = 'ci-respaldo-titulo';
        titulo.textContent = 'Tienes cambios que quizá no se guardaron';
        var detalle = document.createElement('p');
        detalle.className = 'ci-respaldo-detalle';
        detalle.textContent = (oferta.titulo ? '«' + oferta.titulo + '» · ' : '') + (NOMBRES[oferta.pantalla] || 'Generar con IA') + ' · ' + hace(oferta.hora) +
            '. Quedaron guardados en este navegador.';
        var aviso = document.createElement('p');
        aviso.className = 'ci-respaldo-aviso';
        aviso.setAttribute('aria-live', 'polite');
        cuerpo.appendChild(titulo);
        cuerpo.appendChild(detalle);
        cuerpo.appendChild(aviso);
        var botones = document.createElement('div');
        botones.className = 'ci-respaldo-botones';
        var recuperarBoton = boton('btn-primary', 'fa-rotate-left', 'Recuperar');
        var descartarBoton = boton('btn-secondary', 'fa-xmark', 'Descartar');
        recuperarBoton.addEventListener('click', function () { recuperar(k, recuperarBoton, aviso); });
        descartarBoton.addEventListener('click', function () {
            descartar(k);
            quitarFila(k);
        });
        botones.appendChild(recuperarBoton);
        botones.appendChild(descartarBoton);
        nodo.appendChild(icono);
        nodo.appendChild(cuerpo);
        nodo.appendChild(botones);
        return nodo;
    }

    function ofrecer() {
        var caja = zona();
        var abierto = servidor();
        Object.keys(propias).forEach(function (k) {
            if (yaGuardada(propias[k], abierto)) {
                descartar(k);
            } else {
                ofertas[k] = propias[k];
            }
        });
        if (!caja) { return; }
        while (caja.firstChild) { caja.removeChild(caja.firstChild); }
        var claves = porHora(ofertas, true).slice(0, MOSTRAR);
        claves.forEach(function (k) { caja.appendChild(fila(k, ofertas[k])); });
        caja.hidden = !claves.length;
    }

    var propias = tomarOfertas();

    window.addEventListener('pagehide', salir);
    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState === 'hidden') { salir(); }
    });
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { window.setTimeout(ofrecer, 0); });
    } else {
        window.setTimeout(ofrecer, 0);
    }

    window.CIRespaldo = {
        sello: sello,
        anotar: anotar,
        confirmar: confirmar,
        olvidar: olvidar,
        alSalir: function (funcion) { if (typeof funcion === 'function') { alSalir.push(funcion); } },
        verificar: function (funcion) { if (typeof funcion === 'function') { verificadores.push(funcion); } },
        ocupado: function () { return recuperando; }
    };
})();
