(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    var panel = raiz ? raiz.querySelector('[data-ang]') : null;
    if (!panel) { return; }

    var ESPERA_SONDEO = 4000;
    var estado = {token: '', producto: '', borrador: '', tarea: '', vistas: [], tokens: [], consumos: [], temporizador: 0, generando: false};

    function $(selector, ambito) { return (ambito || panel).querySelector(selector); }
    function $$(selector, ambito) { return Array.prototype.slice.call((ambito || panel).querySelectorAll(selector)); }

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

    function texto(selector, valor) {
        var nodo = $(selector);
        if (nodo) { nodo.textContent = valor || ''; }
    }

    function marcado(nombre) {
        var radio = $('input[name="' + nombre + '"]:checked');
        return radio ? radio : null;
    }

    function pose() {
        var giro = marcado('ang_giro');
        var altura = marcado('ang_altura');
        var distancia = marcado('ang_distancia');
        return {giro: giro ? giro.value : '', altura: altura ? altura.value : '', distancia: distancia ? distancia.value : ''};
    }

    function nombreDe(nombre) {
        var radio = marcado(nombre);
        return radio ? radio.dataset.nombre : '';
    }

    function instrucciones() {
        var campo = $('[data-ang-instrucciones]');
        return campo ? campo.value.trim() : '';
    }

    function pintarPasara(cantidad) {
        var con = Boolean(instrucciones());
        var una = (con && panel.dataset.angPasaraInstUna) || panel.dataset.angPasaraUna;
        var varias = ((con && panel.dataset.angPasaraInstVarias) || panel.dataset.angPasaraVarias || '').replace('{n}', String(cantidad || 4));
        var base = cantidad === 1 || !cantidad ? una : varias;
        var detalle = cantidad === 4 ? ' Vistas: de frente, de tres cuartos, de lado y de cerca.'
            : ' Vista: ' + nombreDe('ang_giro').toLowerCase() + ', ' + nombreDe('ang_altura').toLowerCase() + ', ' + nombreDe('ang_distancia').toLowerCase() + '.';
        var precio = con ? panel.dataset.angCostoInst : panel.dataset.angCosto;
        var costo = panel.hasAttribute('data-ang-ve-costos') && precio ? ' ' + precio : '';
        texto('[data-ang-pasara-texto]', base + detalle + costo);
        texto('[data-ang-giro-texto]', nombreDe('ang_giro'));
    }

    function error(mensaje) {
        var nodo = $('[data-ang-error]');
        nodo.textContent = mensaje || '';
        nodo.hidden = !mensaje;
    }

    function hayFoto() { return Boolean(estado.token || estado.producto); }

    function botones() {
        var apagado = !hayFoto() || estado.generando || panel.hasAttribute('data-ang-sin-motor');
        $$('[data-ang-generar], [data-ang-set]').forEach(function (boton) { boton.disabled = apagado; });
    }

    function avisoFoto(mensaje) {
        texto('[data-ang-foto-aviso-texto]', mensaje);
        $('[data-ang-foto-aviso]').hidden = !mensaje;
    }

    function subirFoto(archivo) {
        texto('[data-ang-foto-estado]', 'Subiendo tu foto…');
        var datos = {action: 'arte_subir', tipo: 'publicacion', foto: archivo, angulos: '1'};
        pedir(datos).then(function (json) {
            if (json.error || !json.token) { throw new Error(json.message || ''); }
            estado.token = json.token;
            estado.producto = '';
            $$('[data-ang-producto]').forEach(function (radio) { radio.checked = false; });
            $('[data-ang-subida-img]').src = json.url;
            $('[data-ang-subida]').hidden = false;
            texto('[data-ang-foto-estado]', 'Foto lista.');
            avisoFoto(json.aviso || '');
            botones();
        }).catch(function (fallo) {
            texto('[data-ang-foto-estado]', (fallo && fallo.message) || 'No pudimos leer esa foto. Sube un JPG, PNG o WebP de hasta 20 MB.');
        });
    }

    function tarjeta(vista) {
        var columna = document.createElement('div');
        columna.className = 'col-6';
        columna.dataset.angVista = vista.n;
        var caja = document.createElement('div');
        caja.className = 'ang-vista';
        var imagen;
        if (vista.estado === 'listo' && vista.url) {
            imagen = document.createElement('img');
            imagen.className = 'ang-vista-img';
            imagen.src = vista.url;
            imagen.alt = vista.etiqueta;
        } else {
            imagen = document.createElement('div');
            imagen.className = 'ang-vista-img ang-vista-espera';
            imagen.textContent = vista.estado === 'error' ? (vista.message || 'No se pudo generar esta vista.') : 'Generando…';
        }
        var nombre = document.createElement('span');
        nombre.className = 'ang-vista-nombre';
        nombre.textContent = vista.etiqueta;
        caja.appendChild(imagen);
        caja.appendChild(nombre);
        if (vista.estado === 'listo' && vista.url) {
            var acciones = document.createElement('div');
            acciones.className = 'ang-vista-acciones';
            var usar = document.createElement('button');
            usar.type = 'button';
            usar.className = 'btn btn-primary btn-sm';
            usar.dataset.angUsar = vista.token;
            usar.textContent = 'Usar en un post';
            var bajar = document.createElement('a');
            bajar.className = 'btn btn-light btn-sm';
            bajar.href = vista.url;
            bajar.setAttribute('download', 'vista-' + vista.n + '.jpg');
            bajar.textContent = 'Descargar';
            acciones.appendChild(usar);
            acciones.appendChild(bajar);
            caja.appendChild(acciones);
        }
        columna.appendChild(caja);
        return columna;
    }

    function pintarVistas(vistas) {
        var lista = $('[data-ang-resultados]');
        lista.textContent = '';
        vistas.forEach(function (vista) { lista.appendChild(tarjeta(vista)); });
        $('[data-ang-resultados-caja]').hidden = !vistas.length;
        $('[data-ang-vacio]').hidden = vistas.length > 0;
        var listas = vistas.filter(function (v) { return v.estado === 'listo'; });
        estado.tokens = listas.map(function (v) { return v.token; });
        $('[data-ang-acciones-set]').hidden = estado.generando || estado.tokens.length < 2;
    }

    function costo() {
        if (!panel.hasAttribute('data-ang-ve-costos') || !estado.consumos.length) { return; }
        pedir({action: 'costo_ia', consumos: JSON.stringify(estado.consumos)}).then(function (json) {
            if (!json.costo) { return; }
            var nodo = $('[data-ang-costo-total]');
            nodo.textContent = 'Costo de IA de estas vistas: ' + json.costo.texto;
            nodo.hidden = false;
        }).catch(function () {});
    }

    function anotarConsumos(json) {
        (json.consumos || []).forEach(function (id) {
            if (estado.consumos.indexOf(id) === -1) { estado.consumos.push(id); }
        });
    }

    function sondear() {
        window.clearTimeout(estado.temporizador);
        pedir({action: 'angulos_estado', id: estado.tarea}).then(function (json) {
            if (json.error) { throw new Error(json.message || ''); }
            anotarConsumos(json);
            estado.vistas = json.vistas;
            estado.generando = json.estado === 'generando';
            pintarVistas(json.vistas);
            if (estado.generando) {
                texto('[data-ang-estado]', 'La IA está armando tus vistas… ' + json.transcurrido + ' s. Puedes seguir trabajando: quedan en tu borrador.');
                estado.temporizador = window.setTimeout(sondear, ESPERA_SONDEO);
            } else {
                var hechas = json.vistas.filter(function (v) { return v.estado === 'listo'; }).length;
                texto('[data-ang-estado]', hechas ? 'Listo: ' + hechas + (hechas === 1 ? ' vista nueva.' : ' vistas nuevas.') + ' Quedaron en tu borrador de Mis posts.' : 'No se pudo generar ninguna vista.');
                costo();
            }
            botones();
        }).catch(function (fallo) {
            estado.generando = false;
            texto('[data-ang-estado]', (fallo && fallo.message) || 'No pudimos revisar tus vistas. Recarga la página para ver cómo van.');
            botones();
        });
    }

    function generar(modo) {
        error('');
        if (!hayFoto()) { error('Elige la foto de tu producto.'); return; }
        var cantidad = modo === 'set' ? 4 : 1;
        var datos = {action: 'angulos_pedir', token: estado.token, producto: estado.producto, borrador: estado.borrador,
            poses: modo === 'set' ? 'set' : JSON.stringify([pose()]), nombre: estado.nombre || '', instrucciones: instrucciones()};
        estado.generando = true;
        botones();
        texto('[data-ang-estado]', 'Pidiendo tus vistas a la IA…');
        var provisional = [];
        for (var i = 1; i <= cantidad; i += 1) { provisional.push({n: i, etiqueta: 'Vista ' + i, estado: 'generando'}); }
        pintarVistas(provisional);
        pedir(datos).then(function (json) {
            if (json.error) { throw new Error(json.message || ''); }
            if (json.borrador) { estado.borrador = String(json.borrador); }
            estado.tarea = json.id;
            anotarConsumos(json);
            pintarVistas(json.vistas.map(function (v) { return {n: v.n, etiqueta: v.etiqueta, estado: 'generando'}; }));
            sondear();
        }).catch(function (fallo) {
            estado.generando = false;
            pintarVistas([]);
            error((fallo && fallo.message) || 'No se pudo pedir las vistas. Inténtalo de nuevo.');
            texto('[data-ang-estado]', '');
            botones();
        });
    }

    function alCarrusel(boton) {
        boton.disabled = true;
        pedir({action: 'angulos_carrusel', tokens: JSON.stringify(estado.tokens)}).then(function (json) {
            if (json.error || !json.to) { throw new Error(json.message || ''); }
            window.location.href = json.to;
        }).catch(function (fallo) {
            error((fallo && fallo.message) || 'No se pudo armar el carrusel.');
            boton.disabled = false;
        });
    }

    function usar() {
        if (estado.borrador) {
            window.location.href = raiz.dataset.ciUrl + '?borrador=' + encodeURIComponent(estado.borrador);
        }
    }

    function restaurar() {
        var guardado = leerJson(raiz.dataset.ciBorrador);
        var datos = guardado.datos || {};
        var angulos = datos.angulos || {};
        if (!guardado.id || (!angulos.vistas && !(datos.angulos_tarea && datos.angulos_tarea.id))) { return; }
        estado.borrador = String(guardado.id);
        var porToken = {};
        (guardado.imagenes || []).forEach(function (imagen) { porToken[imagen.token] = imagen.url; });
        var vistas = (angulos.vistas || []).filter(function (v) { return porToken[v.token]; }).map(function (v) {
            return {n: v.n, etiqueta: v.etiqueta, estado: 'listo', token: v.token, url: porToken[v.token]};
        });
        pintarVistas(vistas);
        if (datos.angulos_tarea && datos.angulos_tarea.id) {
            estado.tarea = String(datos.angulos_tarea.id);
            estado.generando = true;
            sondear();
        }
    }

    panel.addEventListener('change', function (evento) {
        var campo = evento.target;
        if (campo.matches('[data-ang-producto]')) {
            estado.producto = campo.value;
            estado.nombre = campo.dataset.nombre || '';
            estado.token = '';
            $('[data-ang-subida]').hidden = true;
            texto('[data-ang-foto-estado]', '');
            avisoFoto('');
            botones();
        } else if (campo.matches('[data-ang-instrucciones]')) {
            pintarPasara(1);
        } else if (campo.matches('[data-ang-archivo]')) {
            if (campo.files && campo.files[0]) { subirFoto(campo.files[0]); }
        }
        pintarPasara(1);
    });

    panel.addEventListener('input', function (evento) {
        if (evento.target.matches('[data-ang-instrucciones]')) { pintarPasara(1); }
    });

    panel.addEventListener('click', function (evento) {
        var boton = evento.target.closest('button');
        if (!boton) { return; }
        if (boton.dataset.angChip) {
            var campo = $('[data-ang-instrucciones]');
            var actual = campo.value.trim();
            if (actual.toLowerCase().indexOf(boton.dataset.angChip.toLowerCase()) === -1) {
                campo.value = (actual ? actual + ', ' : '') + boton.dataset.angChip.toLowerCase();
            }
            pintarPasara(1);
            return;
        }
        if (boton.hasAttribute('data-ang-generar')) { generar('una'); }
        else if (boton.hasAttribute('data-ang-set')) { generar('set'); pintarPasara(4); }
        else if (boton.hasAttribute('data-ang-al-carrusel')) { alCarrusel(boton); }
        else if (boton.dataset.angUsar) { usar(); }
        else if (boton.hasAttribute('data-ang-quitar')) {
            estado.token = '';
            $('[data-ang-subida]').hidden = true;
            $('[data-ang-archivo]').value = '';
            botones();
        }
    });

    pintarPasara(1);
    botones();
    restaurar();
})();
