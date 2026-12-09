(function () {
    'use strict';

    if (window.fcHistorialPublicaciones) return;
    window.fcHistorialPublicaciones = true;

    var CADA_ACTIVA = 5000;
    var CADA_BUSCAR = 2000;
    var CADA_REVISAR = 600000;
    var RECORDAR_CERRADAS = 172800000;
    var CLAVE_CERRADAS = 'fcHistorialCerradas:';
    var GENERAL = 'No se pudo consultar el historial. Vuelve a intentarlo.';
    var FALTAN_FECHAS = 'Elige la fecha desde y la fecha hasta.';
    var AL_REVES = 'La fecha desde no puede ser posterior a la fecha hasta.';
    var estados = {};
    var ENFOCABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

    function token() {
        var campo = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (campo && campo.value) return campo.value;
        var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : '';
    }

    function avisar(texto, bien) {
        if (bien && typeof mensajeSuccess === 'function') return mensajeSuccess(texto);
        if (!bien && typeof mensajeWarning === 'function') return mensajeWarning(texto);
    }

    function parte(bloque, nombre) {
        return bloque.querySelector('[data-hist-' + nombre + ']');
    }

    function mostrar(nodo, si) {
        if (nodo) nodo.hidden = !si;
    }

    function pedir(url, opciones) {
        return fetch(url, Object.assign({credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}}, opciones || {}))
            .then(function (r) {
                var tipo = r.headers.get('content-type') || '';
                if (tipo.indexOf('application/json') === -1) throw new Error(GENERAL);
                return r.json();
            });
    }

    function visible(nodo) {
        return !!nodo && document.body.contains(nodo) && nodo.getClientRects().length > 0;
    }

    function enfocar(nodo) {
        if (!nodo) return false;
        if (!nodo.matches(ENFOCABLE) && !nodo.hasAttribute('tabindex')) nodo.setAttribute('tabindex', '-1');
        nodo.focus();
        return document.activeElement === nodo;
    }

    function modal() {
        var caja = document.querySelector('[data-hist-modal]');
        if (!caja) return null;
        if (caja.parentNode !== document.body) document.body.appendChild(caja);
        if (!caja._histListo) {
            caja._histListo = true;
            caja.addEventListener('shown.bs.modal', function () {
                enfocar(caja.querySelector('.hist-atajo-activo') || parte(caja, 'desde'));
            });
            caja.addEventListener('hidden.bs.modal', function () {
                caja._histTurno = (caja._histTurno || 0) + 1;
                var bloque = caja._histBloque;
                if (visible(caja._histOrigen)) enfocar(caja._histOrigen);
                else if (bloque && visible(parte(bloque, 'texto'))) enfocar(parte(bloque, 'texto'));
            });
        }
        return caja;
    }

    function pintarPasos(bloque, pasos) {
        var lista = parte(bloque, 'pasos');
        lista.textContent = '';
        (pasos || []).forEach(function (paso) {
            var li = document.createElement('li');
            li.textContent = paso;
            lista.appendChild(li);
        });
    }

    function fechasElegidas(bloque) {
        return {desde: parte(bloque, 'desde').value, hasta: parte(bloque, 'hasta').value};
    }

    function pintarError(bloque, texto) {
        var nodo = parte(bloque, 'error');
        nodo.textContent = texto || '';
        mostrar(nodo, !!texto);
        parte(bloque, 'desde').classList.toggle('is-invalid', !!texto);
        parte(bloque, 'hasta').classList.toggle('is-invalid', !!texto);
        parte(bloque, 'lanzar').disabled = !!texto;
    }

    function marcarAtajo(bloque) {
        var elegidas = fechasElegidas(bloque);
        Array.prototype.slice.call(bloque.querySelectorAll('[data-hist-atajo]')).forEach(function (boton) {
            var activo = boton.getAttribute('data-desde') === elegidas.desde && boton.getAttribute('data-hasta') === elegidas.hasta;
            boton.classList.toggle('hist-atajo-activo', activo);
            boton.setAttribute('aria-pressed', activo ? 'true' : 'false');
        });
    }

    function revisarFechas(bloque) {
        marcarAtajo(bloque);
        var elegidas = fechasElegidas(bloque);
        var turno = (bloque._histTurno || 0) + 1;
        bloque._histTurno = turno;
        if (!elegidas.desde || !elegidas.hasta || elegidas.desde > elegidas.hasta) {
            pintarPasos(bloque, []);
            pintarError(bloque, elegidas.desde && elegidas.hasta ? AL_REVES : FALTAN_FECHAS);
            return;
        }
        var consulta = new URLSearchParams();
        consulta.append('desde', elegidas.desde);
        consulta.append('hasta', elegidas.hasta);
        pedir(bloque._histBloque.getAttribute('data-historial-url') + '?' + consulta.toString()).then(function (datos) {
            if (turno !== bloque._histTurno || !datos.fechas) return;
            pintarError(bloque, datos.fechas.error);
            pintarPasos(bloque, datos.fechas.que_pasara);
        }).catch(function () {
            if (turno === bloque._histTurno) pintarError(bloque, GENERAL);
        });
    }

    function prepararFechas(bloque, fechas) {
        var contenedor = parte(bloque, 'atajos');
        contenedor.textContent = '';
        fechas = fechas || {};
        (fechas.atajos || []).forEach(function (atajo) {
            var boton = document.createElement('button');
            boton.type = 'button';
            boton.className = 'btn btn-secondary btn-sm hist-atajo';
            boton.setAttribute('data-hist-atajo', '');
            boton.setAttribute('data-desde', atajo.desde);
            boton.setAttribute('data-hasta', atajo.hasta);
            boton.setAttribute('aria-pressed', 'false');
            boton.textContent = atajo.texto;
            contenedor.appendChild(boton);
        });
        ['desde', 'hasta'].forEach(function (nombre) {
            var campo = parte(bloque, nombre);
            campo.min = fechas.minimo || '';
            campo.max = fechas.hoy || '';
            campo.value = fechas[nombre] || '';
        });
        pintarError(bloque, fechas.error);
        pintarPasos(bloque, fechas.que_pasara);
        marcarAtajo(bloque);
    }

    function abrir(bloque, origen) {
        var caja = modal();
        if (!caja || typeof bootstrap === 'undefined') {
            avisar(GENERAL, false);
            return;
        }
        var datos = estados[bloque.getAttribute('data-historial-cuenta')] || {};
        caja._histBloque = bloque;
        caja._histOrigen = origen;
        caja._histTurno = (caja._histTurno || 0) + 1;
        parte(caja, 'modal-titulo').textContent = datos.cuenta ? 'Traer historial · ' + datos.cuenta : 'Traer historial';
        prepararFechas(caja, datos.fechas);
        bootstrap.Modal.getOrCreateInstance(caja).show();
    }

    function cerrarModal(caja) {
        var instancia = bootstrap.Modal.getInstance(caja);
        if (instancia) instancia.hide();
    }

    function lanzar(caja, boton) {
        var bloque = caja._histBloque;
        if (!bloque || boton.disabled) return;
        var elegidas = fechasElegidas(caja);
        if (!elegidas.desde || !elegidas.hasta) {
            pintarError(caja, FALTAN_FECHAS);
            return;
        }
        var cuerpo = new URLSearchParams();
        cuerpo.append('csrfmiddlewaretoken', token());
        cuerpo.append('desde', elegidas.desde);
        cuerpo.append('hasta', elegidas.hasta);
        boton.disabled = true;
        boton.setAttribute('aria-busy', 'true');
        pedir(bloque.getAttribute('data-historial-url') + 'traer/', {
            method: 'POST',
            headers: {'X-CSRFToken': token(), 'X-Requested-With': 'XMLHttpRequest'},
            body: cuerpo
        }).then(function (respuesta) {
            if (respuesta.error && !respuesta.fechas) {
                pintarError(caja, respuesta.message || GENERAL);
                return;
            }
            if (respuesta.fechas) pintar(bloque, respuesta);
            cerrarModal(caja);
            avisar(respuesta.message || GENERAL, !respuesta.error);
            consultar(bloque);
        }).catch(function () {
            avisar(GENERAL, false);
        }).then(function () {
            boton.disabled = !parte(caja, 'error').hidden;
            boton.removeAttribute('aria-busy');
        });
    }

    function pintar(bloque, datos) {
        var id = bloque.getAttribute('data-historial-cuenta');
        var previa = estados[id];
        estados[id] = datos;
        var imp = datos.importacion;
        var texto = parte(bloque, 'texto');
        var barra = parte(bloque, 'barra');
        var relleno = parte(bloque, 'relleno');
        var nota = parte(bloque, 'nota');
        nota.className = 'hist-nota mb-0';
        barra.classList.remove('hist-indeterminada', 'hist-pausa', 'hist-lista');
        if (!datos.importable) {
            texto.textContent = 'Esta cuenta no tiene publicaciones que traer.';
            mostrar(barra, false);
            mostrar(nota, false);
        } else if (!imp) {
            texto.textContent = 'Todavía no se trajo el historial de esta cuenta.';
            mostrar(barra, false);
            nota.textContent = datos.puede_lanzar ? 'Guarda sus publicaciones para consultarlas cuando quieras.' : 'El dueño de la cuenta puede traerlo.';
            mostrar(nota, true);
        } else {
            texto.textContent = imp.texto;
            mostrar(barra, true);
            if (imp.porcentaje === null || imp.porcentaje === undefined) {
                barra.classList.add('hist-indeterminada');
                relleno.style.width = '';
                barra.removeAttribute('aria-valuenow');
            } else {
                relleno.style.width = imp.porcentaje + '%';
                barra.setAttribute('aria-valuenow', imp.porcentaje);
            }
            if (imp.estado === 'pausa_cupo') {
                barra.classList.add('hist-pausa');
                nota.classList.add('hist-nota-pausa');
            } else if (imp.estado === 'error') {
                nota.classList.add('hist-nota-error');
                mostrar(barra, false);
            } else if (imp.estado === 'terminado') {
                barra.classList.add('hist-lista');
                nota.classList.add('hist-nota-lista');
            }
            nota.textContent = imp.nota + (imp.estado === 'terminado' && imp.terminada ? ' (' + imp.terminada + ')' : '');
            mostrar(nota, true);
            if (previa && previa.importacion && previa.importacion.id === imp.id && previa.importacion.activa && !imp.activa) {
                avisar(imp.estado === 'terminado' ? 'El historial quedó guardado: ' + imp.texto + '.' : imp.nota, imp.estado === 'terminado');
            }
        }
        mostrar(parte(bloque, 'acciones'), datos.puede_lanzar && !(imp && imp.activa));
        return imp && imp.activa;
    }

    function consultar(bloque) {
        if (!document.body.contains(bloque)) return;
        pedir(bloque.getAttribute('data-historial-url')).then(function (datos) {
            if (datos.error) throw new Error(datos.message || GENERAL);
            if (pintar(bloque, datos)) {
                clearTimeout(bloque._histEspera);
                bloque._histEspera = setTimeout(function () { consultar(bloque); }, CADA_ACTIVA);
            }
        }).catch(function () {
            parte(bloque, 'texto').textContent = GENERAL;
        });
    }

    function leerCerradas(bloque) {
        var leidas = null;
        var guardadas = {};
        try {
            leidas = JSON.parse(window.localStorage.getItem(CLAVE_CERRADAS + (bloque.getAttribute('data-hist-usuario') || '')) || '{}');
        } catch (e) {
            leidas = null;
        }
        if (leidas && typeof leidas === 'object' && !Array.isArray(leidas)) {
            Object.keys(leidas).forEach(function (id) {
                if (typeof leidas[id] === 'number' && isFinite(leidas[id])) guardadas[id] = leidas[id];
            });
        }
        return Object.assign(guardadas, bloque._histCerradas || {});
    }

    function guardarCerradas(bloque, ids) {
        var cerradas = leerCerradas(bloque);
        var ahora = Date.now();
        Object.keys(cerradas).forEach(function (id) {
            if (!(ahora - cerradas[id] < RECORDAR_CERRADAS)) delete cerradas[id];
        });
        ids.forEach(function (id) { cerradas[id] = ahora; });
        bloque._histCerradas = cerradas;
        try {
            window.localStorage.setItem(CLAVE_CERRADAS + (bloque.getAttribute('data-hist-usuario') || ''), JSON.stringify(cerradas));
        } catch (e) {
            return;
        }
    }

    function filaResumen(imp) {
        var fila = document.createElement('div');
        fila.className = 'hist-resumen-fila';
        var cabeza = document.createElement('div');
        cabeza.className = 'hist-resumen-fila-cabeza';
        var texto = document.createElement('p');
        texto.className = 'hist-texto mb-0';
        texto.textContent = imp.texto;
        cabeza.appendChild(texto);
        if (imp.cerrable) {
            var cerrar = document.createElement('button');
            var etiqueta = imp.cuenta ? 'Cerrar historial de ' + imp.cuenta : 'Cerrar este historial';
            var icono = document.createElement('i');
            icono.className = 'fa fa-xmark';
            icono.setAttribute('aria-hidden', 'true');
            cerrar.type = 'button';
            cerrar.className = 'btn btn-secondary hist-cerrar';
            cerrar.setAttribute('aria-label', etiqueta);
            cerrar.title = etiqueta;
            cerrar.setAttribute('data-hist-cerrar', String(imp.id));
            cerrar.appendChild(icono);
            cabeza.appendChild(cerrar);
        }
        var barra = document.createElement('div');
        barra.className = 'progress hist-barra';
        barra.setAttribute('role', 'progressbar');
        barra.setAttribute('aria-label', 'Avance del historial');
        var relleno = document.createElement('div');
        relleno.className = 'progress-bar';
        if (imp.porcentaje === null || imp.porcentaje === undefined) {
            barra.classList.add('hist-indeterminada');
        } else {
            relleno.style.width = imp.porcentaje + '%';
            barra.setAttribute('aria-valuenow', imp.porcentaje);
        }
        if (imp.estado === 'pausa_cupo') barra.classList.add('hist-pausa');
        if (imp.estado === 'terminado') barra.classList.add('hist-lista');
        barra.appendChild(relleno);
        var nota = document.createElement('p');
        nota.className = 'hist-nota mb-0' + (imp.estado === 'pausa_cupo' ? ' hist-nota-pausa' : imp.estado === 'error' ? ' hist-nota-error' : imp.estado === 'terminado' ? ' hist-nota-lista' : '');
        nota.textContent = imp.nota;
        fila.appendChild(cabeza);
        if (imp.estado !== 'error') fila.appendChild(barra);
        fila.appendChild(nota);
        return fila;
    }

    function enfocarDespues(bloque) {
        var nodo = bloque.nextElementSibling;
        while (nodo) {
            if (visible(nodo)) {
                var dentro = nodo.matches(ENFOCABLE) ? nodo : nodo.querySelector(ENFOCABLE);
                if (enfocar(visible(dentro) ? dentro : nodo)) return;
            }
            nodo = nodo.nextElementSibling;
        }
        enfocar(bloque.parentElement);
    }

    function pintarResumen(bloque) {
        var lista = bloque.querySelector('[data-hist-lista]');
        var cerradas = leerCerradas(bloque);
        var visibles = (bloque._histImportaciones || []).filter(function (imp) {
            return !imp.cerrable || !cerradas[String(imp.id)];
        });
        var firma = JSON.stringify(visibles.map(function (imp) {
            return [imp.id, imp.texto, imp.nota, imp.porcentaje, imp.estado, imp.cerrable, imp.cuenta];
        }));
        if (firma !== bloque._histFirma) {
            var activo = document.activeElement;
            var enfocado = activo && lista.contains(activo) ? activo.getAttribute('data-hist-cerrar') : null;
            lista.textContent = '';
            visibles.forEach(function (imp) { lista.appendChild(filaResumen(imp)); });
            bloque._histFirma = firma;
            if (enfocado) enfocar(lista.querySelector('[data-hist-cerrar="' + enfocado + '"]'));
        }
        bloque._histVisibles = visibles;
        bloque.querySelector('[data-hist-cerrar-todo]').hidden = !visibles.length || !visibles.every(function (imp) { return imp.cerrable; });
        bloque.hidden = !visibles.length;
        return visibles.length;
    }

    function resumir(bloque) {
        if (!document.body.contains(bloque)) return;
        pedir(bloque.getAttribute('data-historial-resumen')).then(function (datos) {
            var importaciones = (datos && datos.importaciones) || [];
            var previas = bloque._histActivas || {};
            var activas = {};
            importaciones.forEach(function (imp) {
                if (imp.activa) activas[imp.id] = true;
                else if (previas[imp.id]) avisar(imp.estado === 'terminado' ? 'El historial quedó guardado: ' + imp.texto + '.' : imp.nota, imp.estado === 'terminado');
            });
            bloque._histActivas = activas;
            bloque._histImportaciones = importaciones;
            var quedan = pintarResumen(bloque);
            clearTimeout(bloque._histEspera);
            if (Object.keys(activas).length) {
                bloque._histEspera = setTimeout(function () { resumir(bloque); }, CADA_ACTIVA);
            } else if (quedan) {
                bloque._histEspera = setTimeout(function () { resumir(bloque); }, CADA_REVISAR);
            }
        }).catch(function () {
            bloque.hidden = true;
        });
    }

    function preparar() {
        Array.prototype.slice.call(document.querySelectorAll('[data-historial-resumen]:not([data-hist-listo])')).forEach(function (bloque) {
            bloque.setAttribute('data-hist-listo', '1');
            resumir(bloque);
        });
        Array.prototype.slice.call(document.querySelectorAll('[data-historial-cuenta]:not([data-hist-listo])')).forEach(function (bloque) {
            bloque.setAttribute('data-hist-listo', '1');
            consultar(bloque);
        });
    }

    document.addEventListener('click', function (e) {
        var boton = e.target.closest('[data-hist-cerrar], [data-hist-cerrar-todo]');
        var bloque = boton && boton.closest('[data-historial-resumen]');
        if (!bloque) return;
        var ids = boton.hasAttribute('data-hist-cerrar-todo')
            ? (bloque._histVisibles || []).filter(function (imp) { return imp.cerrable; }).map(function (imp) { return String(imp.id); })
            : [boton.getAttribute('data-hist-cerrar')];
        var posicion = Math.max(0, (bloque._histVisibles || []).map(function (imp) { return String(imp.id); }).indexOf(ids[0]));
        guardarCerradas(bloque, ids);
        if (!pintarResumen(bloque)) {
            enfocarDespues(bloque);
            return;
        }
        var botones = bloque.querySelectorAll('[data-hist-cerrar]');
        var todo = bloque.querySelector('[data-hist-cerrar-todo]');
        if (!enfocar(botones[Math.min(posicion, botones.length - 1)]) && !(visible(todo) && enfocar(todo))) {
            enfocar(bloque.querySelector('.hist-resumen-titulo'));
        }
    });

    document.addEventListener('click', function (e) {
        var abrirBoton = e.target.closest('[data-hist-abrir]');
        var bloque = abrirBoton && abrirBoton.closest('[data-historial-cuenta]');
        if (bloque) abrir(bloque, abrirBoton);
    });

    document.addEventListener('click', function (e) {
        var caja = e.target.closest('[data-hist-modal]');
        if (!caja) return;
        var atajo = e.target.closest('[data-hist-atajo]');
        var boton = e.target.closest('[data-hist-lanzar]');
        if (atajo) {
            parte(caja, 'desde').value = atajo.getAttribute('data-desde');
            parte(caja, 'hasta').value = atajo.getAttribute('data-hasta');
            revisarFechas(caja);
        } else if (boton) {
            lanzar(caja, boton);
        }
    });

    document.addEventListener('change', function (e) {
        if (!e.target.matches('[data-hist-desde], [data-hist-hasta]')) return;
        var caja = e.target.closest('[data-hist-modal]');
        if (caja && caja._histBloque) revisarFechas(caja);
    });

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', preparar);
    else preparar();
    setInterval(preparar, CADA_BUSCAR);
})();
