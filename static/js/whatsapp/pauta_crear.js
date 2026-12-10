(function () {
    'use strict';
    var bloques = Array.prototype.slice.call(document.querySelectorAll('[data-pauta]'));
    if (!bloques.length) { return; }
    var raiz = document.getElementById('ci');
    var url = (raiz && raiz.dataset.ciUrl) || window.location.pathname;
    var UBICACION = {publicacion: 'el feed', carrusel: 'el feed', historia: 'las historias', reel: 'los reels'};
    var RED = {facebook: 'Facebook', instagram: 'Instagram'};
    var ICONO = {facebook: 'fab fa-facebook', instagram: 'fab fa-instagram'};
    var OBJETIVO = {interaccion: 'interacción', mensajes: 'mensajes', trafico: 'tráfico'};
    var contador = 0;
    var campanasCache = {};

    function leer(texto) {
        try { return JSON.parse(texto || '{}') || {}; } catch (e) { return {}; }
    }

    function csrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function pedir(datos) {
        var form = new FormData();
        Object.keys(datos).forEach(function (clave) { form.append(clave, datos[clave]); });
        form.append('csrfmiddlewaretoken', csrf());
        return fetch(url, {method: 'POST', body: form, credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}})
            .then(function (respuesta) { return respuesta.json(); })
            .then(function (json) { return Array.isArray(json) ? (json[0] || {}) : json; });
    }

    function tipoActual() {
        var marcado = document.querySelector('input[name="ci_tipo"]:checked');
        return marcado ? marcado.value : 'publicacion';
    }

    function dinero(valor) {
        var numero = parseFloat(String(valor || '').replace(',', '.'));
        if (isNaN(numero)) { return ''; }
        return '$' + (numero % 1 === 0 ? String(numero) : numero.toFixed(2).replace('.', ','));
    }

    function fechaCorta(iso) {
        var partes = String(iso || '').split('-');
        return partes.length === 3 ? partes[2] + '/' + partes[1] : '';
    }

    function campo(fila, nombre) { return fila.querySelector('[data-pauta-campo="' + nombre + '"]'); }

    function modo(fila) {
        var marcado = fila.querySelector('[data-pauta-modo]:checked');
        return marcado ? marcado.value : 'no';
    }

    function textoOpcion(select) {
        var opcion = select.options[select.selectedIndex];
        return opcion && opcion.value ? opcion.textContent : '';
    }

    function intereses(fila) {
        return campo(fila, 'intereses').value.split(',').map(function (t) { return t.trim(); }).filter(Boolean).slice(0, 8);
    }

    function visible(bloque) {
        var tipo = tipoActual();
        var propio = tipo === 'carrusel' || tipo === 'reel';
        return bloque.dataset.pauta === 'ct' ? propio : !propio;
    }

    function marcadas(bloque) {
        var prefijo = bloque.dataset.pauta;
        var cuentas = leer(bloque.dataset.pautaCuentas);
        return Array.prototype.slice.call(document.querySelectorAll('[data-' + prefijo + '-cuenta]:checked')).filter(function (caja) {
            var red = caja.getAttribute('data-' + prefijo + '-cuenta');
            var contenedor = caja.closest('[data-' + prefijo + '-red-caja]');
            return !caja.disabled && RED[red] && cuentas[caja.value] && !(contenedor && contenedor.hidden);
        }).map(function (caja) { return caja.value; });
    }

    function crearFila(bloque, clave, info) {
        contador += 1;
        var caja = document.createElement('div');
        caja.innerHTML = bloque.querySelector('[data-pauta-molde]').innerHTML.replace(/__N__/g, String(contador));
        var fila = caja.firstElementChild;
        fila.dataset.pautaClave = clave;
        fila.querySelector('[data-pauta-icono]').className = ICONO[info.red] || '';
        fila.querySelector('[data-pauta-nombre]').textContent = (RED[info.red] || info.red) + ' · ' + info.nombre;
        var select = campo(fila, 'cuenta');
        (info.cuentas || []).forEach(function (cuenta) {
            var opcion = document.createElement('option');
            opcion.value = cuenta.id;
            opcion.textContent = cuenta.nombre + (cuenta.valido ? '' : ' · no disponible');
            opcion.disabled = !cuenta.valido;
            select.appendChild(opcion);
        });
        var primera = (info.cuentas || []).filter(function (c) { return c.valido; })[0];
        if (primera) { select.value = String(primera.id); }
        fila.querySelector('[data-pauta-varias]').hidden = (info.cuentas || []).length < 2;
        if (info.motivo) {
            var bloqueo = fila.querySelector('[data-pauta-bloqueo]');
            bloqueo.textContent = info.motivo;
            bloqueo.hidden = false;
            fila.querySelectorAll('[data-pauta-modo]').forEach(function (radio) { radio.disabled = radio.value !== 'no'; });
        }
        fila._info = info;
        return fila;
    }

    function sincronizar() {
        bloques.forEach(function (bloque) {
            var lista = bloque.querySelector('[data-pauta-lista]');
            var claves = visible(bloque) ? marcadas(bloque) : [];
            var cuentas = leer(bloque.dataset.pautaCuentas);
            Array.prototype.slice.call(lista.querySelectorAll('[data-pauta-fila]')).forEach(function (fila) {
                if (claves.indexOf(fila.dataset.pautaClave) === -1) { fila.remove(); }
            });
            claves.forEach(function (clave) {
                if (!lista.querySelector('[data-pauta-fila][data-pauta-clave="' + clave + '"]')) {
                    lista.appendChild(crearFila(bloque, clave, cuentas[clave]));
                }
            });
            lista.querySelectorAll('[data-pauta-fila]').forEach(pintar);
            bloque.hidden = !claves.length;
        });
    }

    function pasara(fila) {
        var info = fila._info || {};
        var red = RED[info.red] || '';
        var inicio = 'Cuando salga en ' + red + ' se crea un anuncio PAUSADO con esta publicación';
        var cierre = ' Lo activas tú desde el Planificador.';
        if (modo(fila) === 'existente') {
            var campana = textoOpcion(campo(fila, 'campana'));
            var conjunto = campo(fila, 'conjunto');
            if (!campana || !conjunto.value) { return ''; }
            var datos = (fila._conjuntos || {})[conjunto.value] || {};
            return inicio + ' en la campaña «' + campana + '», conjunto «' + datos.nombre + '»' +
                (datos.presupuesto ? ', ' + dinero(datos.presupuesto) + '/día' : '') + '.' + cierre;
        }
        if (modo(fila) !== 'nueva') { return ''; }
        var pais = textoOpcion(campo(fila, 'pais'));
        var lista = intereses(fila);
        return inicio + ' en una campaña nueva de ' + OBJETIVO[campo(fila, 'objetivo').value] + ', ' +
            dinero(campo(fila, 'presupuesto').value) + '/día hasta el ' + fechaCorta(campo(fila, 'fin').value) +
            ', para personas de ' + campo(fila, 'edad_min').value + ' a ' + campo(fila, 'edad_max').value + ' años en ' + pais +
            (lista.length ? ' con interés en ' + lista.join(', ') : '') + ', en ' + (UBICACION[tipoActual()] || 'el feed') + '.' + cierre;
    }

    function pintar(fila) {
        var elegido = modo(fila);
        fila.querySelectorAll('[data-pauta-panel]').forEach(function (panel) { panel.hidden = panel.dataset.pautaPanel !== elegido; });
        fila.querySelector('.pc-red').classList.toggle('ci-red-elegida', elegido !== 'no');
        var ubicacion = fila.querySelector('[data-pauta-ubicacion]');
        ubicacion.textContent = 'Sale en ' + (UBICACION[tipoActual()] || 'el feed') + ', como tu pieza.';
        var texto = pasara(fila);
        fila.querySelector('[data-pauta-pasara-texto]').textContent = texto;
        fila.querySelector('[data-pauta-pasara]').hidden = !texto;
    }

    function llenar(select, filas, vacio) {
        select.innerHTML = '';
        var primera = document.createElement('option');
        primera.value = '';
        primera.textContent = vacio;
        select.appendChild(primera);
        filas.forEach(function (fila) {
            var opcion = document.createElement('option');
            opcion.value = fila.id;
            opcion.textContent = fila.nombre + (fila.estado && fila.estado !== 'ACTIVE' ? ' · en pausa' : '');
            select.appendChild(opcion);
        });
    }

    function pintarConjuntos(fila) {
        var campana = (fila._campanas || []).filter(function (c) { return c.id === campo(fila, 'campana').value; })[0];
        var conjuntos = campana ? campana.conjuntos : [];
        fila._conjuntos = {};
        conjuntos.forEach(function (c) { fila._conjuntos[c.id] = c; });
        llenar(campo(fila, 'conjunto'), conjuntos, campana ? (conjuntos.length ? 'Elige un conjunto' : 'Esta campaña no tiene conjuntos') : 'Elige la campaña');
    }

    function cargarCampanas(fila, refrescar) {
        var cuenta = campo(fila, 'cuenta').value;
        var estado = fila.querySelector('[data-pauta-estado]');
        if (!cuenta) { return; }
        var listo = function (campanas) {
            fila._campanas = campanas;
            llenar(campo(fila, 'campana'), campanas, campanas.length ? 'Elige una campaña' : 'No hay campañas en esta cuenta');
            pintarConjuntos(fila);
            estado.textContent = campanas.length ? '' : 'Crea una campaña nueva o una en el Administrador de anuncios.';
            pintar(fila);
        };
        if (!refrescar && campanasCache[cuenta]) { listo(campanasCache[cuenta]); return; }
        estado.textContent = 'Cargando campañas…';
        pedir({action: 'pauta_campanas', cuenta: cuenta, refrescar: refrescar ? '1' : ''}).then(function (json) {
            if (json.error) {
                estado.textContent = json.message || 'No se pudieron cargar las campañas.';
                llenar(campo(fila, 'campana'), [], 'Sin campañas');
                return;
            }
            campanasCache[cuenta] = json.campanas || [];
            listo(campanasCache[cuenta]);
        }).catch(function () { estado.textContent = 'No se pudieron cargar las campañas. Inténtalo de nuevo.'; });
    }

    function sugerir(bloque, fila, boton) {
        var copia = document.querySelector(bloque.dataset.pauta === 'ct' ? '[data-ct-copy]' : '[data-ci-copy]');
        var estado = fila.querySelector('[data-pauta-estado-ia]');
        boton.disabled = true;
        estado.textContent = 'La IA está leyendo tu copy…';
        pedir({action: 'pauta_intereses', texto: copia ? copia.value : ''}).then(function (json) {
            if (json.error) { estado.textContent = json.message || 'La IA no pudo sugerir intereses.'; return; }
            campo(fila, 'intereses').value = (json.intereses || []).join(', ');
            estado.textContent = 'Revisa y edita los intereses antes de enviar.';
            pintar(fila);
        }).catch(function () { estado.textContent = 'La IA no pudo sugerir intereses. Inténtalo de nuevo.'; })
            .then(function () { boton.disabled = false; });
    }

    function datosFila(fila) {
        var elegido = modo(fila);
        if (elegido === 'no') { return null; }
        var salida = {modo: elegido, cuenta: campo(fila, 'cuenta').value};
        if (elegido === 'existente') {
            var conjunto = (fila._conjuntos || {})[campo(fila, 'conjunto').value] || {};
            salida.campana = {id: campo(fila, 'campana').value, nombre: textoOpcion(campo(fila, 'campana'))};
            salida.conjunto = {id: conjunto.id || '', nombre: conjunto.nombre || '', presupuesto: conjunto.presupuesto || ''};
            return salida;
        }
        ['objetivo', 'presupuesto', 'fin', 'pais', 'edad_min', 'edad_max'].forEach(function (nombre) { salida[nombre] = campo(fila, nombre).value; });
        salida.intereses = intereses(fila);
        return salida;
    }

    function datos(prefijo) {
        var bloque = bloques.filter(function (b) { return b.dataset.pauta === prefijo; })[0];
        if (!bloque) { return ''; }
        var salida = {};
        bloque.querySelectorAll('[data-pauta-fila]').forEach(function (fila) {
            var una = datosFila(fila);
            if (una) { salida[fila.dataset.pautaClave] = una; }
        });
        return JSON.stringify(salida);
    }

    bloques.forEach(function (bloque) {
        bloque.addEventListener('change', function (evento) {
            var fila = evento.target.closest('[data-pauta-fila]');
            if (!fila) { return; }
            if (evento.target.matches('[data-pauta-modo]') && modo(fila) === 'existente' && !fila._campanas) { cargarCampanas(fila, false); }
            if (evento.target.matches('[data-pauta-campo="cuenta"]')) {
                fila._campanas = null;
                if (modo(fila) === 'existente') { cargarCampanas(fila, false); }
            }
            if (evento.target.matches('[data-pauta-campo="campana"]')) { pintarConjuntos(fila); }
            pintar(fila);
        });
        bloque.addEventListener('input', function (evento) {
            var fila = evento.target.closest('[data-pauta-fila]');
            if (fila) { pintar(fila); }
        });
        bloque.addEventListener('click', function (evento) {
            var fila = evento.target.closest('[data-pauta-fila]');
            var boton = evento.target.closest('button');
            if (!fila || !boton) { return; }
            if (boton.hasAttribute('data-pauta-recargar')) { cargarCampanas(fila, true); }
            if (boton.hasAttribute('data-pauta-sugerir')) { sugerir(bloque, fila, boton); }
        });
    });

    document.addEventListener('change', function (evento) {
        if (evento.target.matches('[data-ci-cuenta], [data-ct-cuenta], input[name="ci_tipo"]')) { sincronizar(); }
    });
    document.addEventListener('click', function (evento) {
        if (evento.target.closest('[data-ci-ir], [data-ct-ir]')) { window.setTimeout(sincronizar, 0); }
    });

    window.PautaCrear = {datos: datos, sincronizar: sincronizar};
    sincronizar();
})();
