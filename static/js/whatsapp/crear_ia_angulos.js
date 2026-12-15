(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    var panel = raiz ? raiz.querySelector('[data-ang]') : null;
    if (!panel) { return; }

    var ESPERA_SONDEO = 4000;
    var SEGUNDOS_ESTIMADOS = 35;
    var estado = {token: '', producto: '', borrador: '', tarea: '', vistas: [], tokens: [], consumos: [], temporizador: 0, generando: false, transcurrido: 0};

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

    var GIROS_TEXTO = {0: 'de frente', 45: 'de tres cuartos por la derecha', 90: 'de lado derecho',
        135: 'de atrás por la derecha (tres cuartos)', 180: 'por detrás', 225: 'de atrás por la izquierda (tres cuartos)',
        270: 'de lado izquierdo', 315: 'de tres cuartos por la izquierda'};
    var IMAN_GRADOS = 6;
    var camara = {h: 45, v: 20, z: 5};

    function entre(valor, minimo, maximo) { return Math.min(maximo, Math.max(minimo, valor)); }

    function distanciaCircular(a, b) {
        var d = Math.abs(a - b) % 360;
        return Math.min(d, 360 - d);
    }

    function cercano(lista, valor, circular) {
        var mejor = lista[0];
        lista.forEach(function (item) {
            var d = circular ? distanciaCircular(item.valor, valor) : Math.abs(item.valor - valor);
            var dm = circular ? distanciaCircular(mejor.valor, valor) : Math.abs(mejor.valor - valor);
            if (d < dm) { mejor = item; }
        });
        return mejor;
    }

    function opcionesDe(selector) {
        return $$(selector).map(function (nodo) {
            var valor = nodo.dataset.valor !== undefined ? nodo.dataset.valor : nodo.dataset.angMarca;
            return {valor: parseFloat(valor), clave: nodo.dataset.clave};
        });
    }

    function pose() {
        var giro = cercano(opcionesDe('[data-ang-marca]'), camara.h, true);
        var altura = cercano(opcionesDe('[data-ang-atajo="altura"]'), camara.v, false);
        var distancia = cercano(opcionesDe('[data-ang-atajo="distancia"]'), camara.z, false);
        return {horizontal: camara.h, vertical: camara.v, zoom: camara.z, giro: giro.clave, altura: altura.clave,
            distancia: distancia.clave};
    }

    function igualALaFoto() {
        return distanciaCircular(camara.h, 0) <= 20 && Math.abs(camara.v) <= 10 && camara.z >= 4 && camara.z <= 6;
    }

    function textoGiro() {
        var grados = [0, 45, 90, 135, 180, 225, 270, 315];
        var cerca = grados.reduce(function (mejor, g) {
            return distanciaCircular(g, camara.h) < distanciaCircular(mejor, camara.h) ? g : mejor;
        }, 0);
        return GIROS_TEXTO[cerca];
    }

    function textoAltura() {
        if (camara.v < -10) { return 'desde abajo'; }
        if (camara.v <= 10) { return 'a la altura de los ojos'; }
        if (camara.v <= 45) { return 'un poco desde arriba'; }
        if (camara.v <= 75) { return 'desde arriba'; }
        return 'desde arriba, en vista cenital';
    }

    function textoDistancia() {
        if (camara.z >= 7) { return 'plano de detalle'; }
        if (camara.z >= 4) { return 'plano medio'; }
        return 'plano completo';
    }

    function descripcion() {
        return textoGiro() + ', ' + textoAltura() + ', ' + textoDistancia();
    }

    function pintarCamara() {
        var orbita = $('[data-ang-orbita]');
        var rad = camara.h * Math.PI / 180;
        var marca = $('[data-ang-camara]');
        marca.style.left = (50 + 50 * Math.sin(rad)) + '%';
        marca.style.top = (50 - 50 * Math.cos(rad)) + '%';
        orbita.setAttribute('aria-valuenow', String(camara.h));
        orbita.setAttribute('aria-valuetext', descripcion());
        var lado = camara.h > 180 ? camara.h - 360 : camara.h;
        var tarjeta = $('[data-ang-tarjeta]');
        tarjeta.style.setProperty('--ang-y', (-lado) + 'deg');
        tarjeta.style.setProperty('--ang-x', (camara.v * 0.7) + 'deg');
        tarjeta.style.setProperty('--ang-s', String(0.7 + camara.z * 0.06));
        tarjeta.classList.toggle('ang-tarjeta3d-atras', Math.abs(lado) > 90);
        $('[data-ang-altura]').value = camara.v;
        $('[data-ang-distancia]').value = camara.z;
        texto('[data-ang-altura-valor]', camara.v + '°');
        texto('[data-ang-distancia-valor]', String(camara.z));
        texto('[data-ang-giro-texto]', camara.h + '° · ' + textoGiro());
        $$('[data-ang-atajo]').forEach(function (boton) {
            var valor = parseFloat(boton.dataset.valor);
            var actual = boton.dataset.angAtajo === 'altura' ? camara.v : camara.z;
            boton.setAttribute('aria-pressed', String(valor === actual));
        });
        $('[data-ang-misma-vista]').hidden = !igualALaFoto();
        pintarPasara(1);
        botones();
    }

    function ponerGiro(grados) {
        camara.h = ((Math.round(grados) % 360) + 360) % 360;
        pintarCamara();
    }

    function gradosDelPuntero(evento) {
        var caja = $('[data-ang-orbita]').getBoundingClientRect();
        var dx = evento.clientX - (caja.left + caja.width / 2);
        var dy = evento.clientY - (caja.top + caja.height / 2);
        var grados = (Math.atan2(dx, -dy) * 180 / Math.PI + 360) % 360;
        var iman = cercano(opcionesDe('[data-ang-marca]'), grados, true);
        return distanciaCircular(iman.valor, grados) <= IMAN_GRADOS ? iman.valor : grados;
    }

    function fotoVistaPrevia(url) {
        var imagen = $('[data-ang-tarjeta-img]');
        imagen.hidden = !url;
        if (url) { imagen.src = url; }
        $('[data-ang-tarjeta-icono]').hidden = Boolean(url);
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
        var detalle = cantidad === 4 ? ' Vistas: de frente desde un poco arriba, de tres cuartos, de lado y de cerca.'
            : ' Vista: ' + descripcion() + ' (giro ' + camara.h + '°, altura ' + camara.v + '°, zoom ' + camara.z + ').';
        var precio = con ? panel.dataset.angCostoInst : panel.dataset.angCosto;
        var costo = panel.hasAttribute('data-ang-ve-costos') && precio ? ' ' + precio : '';
        texto('[data-ang-pasara-texto]', base + detalle + costo);
    }

    function error(mensaje) {
        var nodo = $('[data-ang-error]');
        nodo.textContent = mensaje || '';
        nodo.hidden = !mensaje;
    }

    function hayFoto() { return Boolean(estado.token || estado.producto); }

    function botones() {
        var apagado = !hayFoto() || estado.generando || panel.hasAttribute('data-ang-sin-motor');
        $$('[data-ang-generar]').forEach(function (boton) { boton.disabled = apagado || igualALaFoto(); });
        $$('[data-ang-set]').forEach(function (boton) { boton.disabled = apagado; });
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
            fotoVistaPrevia(json.url);
            $('[data-ang-subida]').hidden = false;
            texto('[data-ang-foto-estado]', 'Foto lista.');
            avisoFoto(json.aviso || '');
            botones();
        }).catch(function (fallo) {
            texto('[data-ang-foto-estado]', (fallo && fallo.message) || 'No pudimos leer esa foto. Sube un JPG, PNG o WebP de hasta 20 MB.');
        });
    }

    function avance(segundos) {
        return Math.min(95, Math.round(100 * (1 - Math.exp(-(segundos || 0) / SEGUNDOS_ESTIMADOS))));
    }

    function espera() {
        var caja = document.createElement('div');
        caja.className = 'ang-vista-img ang-vista-espera ang-vista-generando';
        caja.setAttribute('role', 'status');
        var icono = document.createElement('i');
        icono.className = 'fa fa-wand-magic-sparkles ang-generando-icono';
        icono.setAttribute('aria-hidden', 'true');
        var letrero = document.createElement('span');
        letrero.className = 'ang-generando-texto';
        letrero.textContent = estado.transcurrido ? 'Generando… ' + estado.transcurrido + ' s' : 'Generando…';
        var barra = document.createElement('span');
        barra.className = 'ang-generando-barra';
        var relleno = document.createElement('span');
        relleno.className = 'ang-generando-relleno';
        relleno.style.width = Math.max(4, avance(estado.transcurrido)) + '%';
        barra.appendChild(relleno);
        caja.appendChild(icono);
        caja.appendChild(letrero);
        caja.appendChild(barra);
        return caja;
    }

    function ampliar(clave) {
        if (typeof Fancybox === 'undefined') { return; }
        var listas = estado.vistas.filter(function (v) { return v.estado === 'listo' && v.url; });
        var indice = listas.findIndex(function (v) { return (v.token || v.url) === clave; });
        Fancybox.show(listas.map(function (v) { return {src: v.url, type: 'image', caption: v.etiqueta}; }),
            {mainClass: 'cia-fancybox', startIndex: Math.max(0, indice)});
    }

    function tarjeta(vista) {
        var columna = document.createElement('div');
        columna.className = 'col-6';
        columna.dataset.angVista = vista.n;
        var caja = document.createElement('div');
        caja.className = 'ang-vista';
        var imagen;
        if (vista.estado === 'listo' && vista.url) {
            imagen = document.createElement('button');
            imagen.type = 'button';
            imagen.className = 'ang-vista-ampliar';
            imagen.dataset.angAmpliar = vista.token || vista.url;
            imagen.setAttribute('aria-label', 'Ver en grande: ' + vista.etiqueta);
            imagen.title = 'Ver en grande';
            var foto = document.createElement('img');
            foto.className = 'ang-vista-img';
            foto.src = vista.url;
            foto.alt = vista.etiqueta;
            var lupa = document.createElement('i');
            lupa.className = 'fa fa-up-right-and-down-left-from-center ang-vista-lupa';
            lupa.setAttribute('aria-hidden', 'true');
            imagen.appendChild(foto);
            imagen.appendChild(lupa);
        } else if (vista.estado === 'error') {
            imagen = document.createElement('div');
            imagen.className = 'ang-vista-img ang-vista-espera';
            imagen.textContent = vista.message || 'No se pudo generar esta vista.';
        } else {
            imagen = espera();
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
        estado.vistas = vistas;
        lista.textContent = '';
        vistas.forEach(function (vista) { lista.appendChild(tarjeta(vista)); });
        $('[data-ang-resultados-caja]').hidden = !vistas.length;
        $('[data-ang-vacio]').hidden = vistas.length > 0;
        var listas = vistas.filter(function (v) { return v.estado === 'listo'; });
        estado.tokens = listas.map(function (v) { return v.token; });
        $('[data-ang-acciones-set]').hidden = estado.generando || estado.tokens.length < 2;
        $('[data-ang-video-caja]').hidden = estado.generando || !estado.tokens.length;
        document.dispatchEvent(new CustomEvent('ci-vistas-angulos'));
    }

    function costo() {
        if (!panel.hasAttribute('data-ang-ve-costos') || !estado.consumos.length) { return; }
        pedir({action: 'costo_ia', consumos: JSON.stringify(estado.consumos)}).then(function (json) {
            if (!json.costo || !(json.costo.total > 0)) { return; }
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
            estado.generando = json.estado === 'generando';
            estado.transcurrido = parseInt(json.transcurrido, 10) || 0;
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
        if (modo !== 'set' && igualALaFoto()) { error('Es casi la misma vista de tu foto: mueve la cámara para ver el producto desde otro lado.'); return; }
        var cantidad = modo === 'set' ? 4 : 1;
        var datos = {action: 'angulos_pedir', token: estado.token, producto: estado.producto, borrador: estado.borrador,
            poses: modo === 'set' ? 'set' : JSON.stringify([pose()]), nombre: estado.nombre || '', instrucciones: instrucciones()};
        estado.generando = true;
        estado.transcurrido = 0;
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

    function usar(boton) {
        boton.disabled = true;
        pedir({action: 'angulos_usar', token: boton.dataset.angUsar}).then(function (json) {
            if (json.error || !json.to) { throw new Error(json.message || ''); }
            window.location.href = json.to;
        }).catch(function (fallo) {
            error((fallo && fallo.message) || 'No se pudo abrir el post con esta vista.');
            boton.disabled = false;
        });
    }

    function vistasListas() {
        return (estado.vistas || []).filter(function (v) { return v.estado === 'listo' && v.url; }).map(function (v) { return {token: v.token, url: v.url}; });
    }

    window.CIVistasAngulos = vistasListas;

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
            fotoVistaPrevia(campo.dataset.url || '');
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
        else if (boton.hasAttribute('data-ang-video')) { if (window.CIVideoProducto) { window.CIVideoProducto.abrirConVistas(vistasListas()); } }
        else if (boton.dataset.angUsar) { usar(boton); }
        else if (boton.hasAttribute('data-ang-quitar')) {
            estado.token = '';
            $('[data-ang-subida]').hidden = true;
            $('[data-ang-archivo]').value = '';
            fotoVistaPrevia('');
            botones();
        }
    });

    var orbita = $('[data-ang-orbita]');
    var arrastrando = false;
    orbita.addEventListener('pointerdown', function (evento) {
        arrastrando = true;
        orbita.setPointerCapture(evento.pointerId);
        orbita.focus();
        ponerGiro(gradosDelPuntero(evento));
        evento.preventDefault();
    });
    orbita.addEventListener('pointermove', function (evento) {
        if (arrastrando) { ponerGiro(gradosDelPuntero(evento)); }
    });
    ['pointerup', 'pointercancel'].forEach(function (nombre) {
        orbita.addEventListener(nombre, function () { arrastrando = false; });
    });
    orbita.addEventListener('keydown', function (evento) {
        var paso = {ArrowRight: 15, ArrowUp: 15, ArrowLeft: -15, ArrowDown: -15}[evento.key];
        if (paso) {
            ponerGiro(camara.h + paso);
            evento.preventDefault();
        }
    });
    $$('[data-ang-marca]').forEach(function (marca) {
        marca.addEventListener('click', function (evento) {
            evento.stopPropagation();
            ponerGiro(parseFloat(marca.dataset.angMarca));
        });
    });
    $('[data-ang-altura]').addEventListener('input', function (evento) {
        camara.v = entre(parseInt(evento.target.value, 10) || 0, -30, 90);
        pintarCamara();
    });
    $('[data-ang-distancia]').addEventListener('input', function (evento) {
        camara.z = entre(parseInt(evento.target.value, 10) || 0, 0, 10);
        pintarCamara();
    });
    $$('[data-ang-atajo]').forEach(function (boton) {
        boton.addEventListener('click', function () {
            if (boton.dataset.angAtajo === 'altura') { camara.v = parseFloat(boton.dataset.valor); } else { camara.z = parseFloat(boton.dataset.valor); }
            pintarCamara();
        });
    });

    panel.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-ang-ampliar]');
        if (boton) { ampliar(boton.dataset.angAmpliar); }
    });

    pintarCamara();
    restaurar();
})();
