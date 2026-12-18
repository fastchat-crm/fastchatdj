(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    var caja = raiz ? raiz.querySelector('[data-ct]') : null;
    if (!caja) { return; }

    var TIPOS = ['carrusel', 'reel'];
    var NOMBRE_RED = {instagram: 'Instagram', facebook: 'Facebook', tiktok: 'TikTok', linkedin: 'LinkedIn', youtube: 'YouTube'};
    var NOTA_REDES = {
        carrusel: 'El carrusel sale en Instagram, Facebook y TikTok (como publicación de fotos). LinkedIn y YouTube no reciben carruseles.',
        reel: 'El reel sale en Instagram y Facebook. Para TikTok, LinkedIn y YouTube usa el tipo «Video».'
    };
    var redesTipo = leerJson(caja.dataset.ctRedes);
    var MINIMO = parseInt(caja.dataset.ctMinimo, 10) || 2;
    var MAXIMO = parseInt(caja.dataset.ctMaximo, 10) || 10;
    var FOTOS_MINIMO = parseInt(caja.dataset.ctFotosMinimo, 10) || 3;
    var FOTOS_MAXIMO = parseInt(caja.dataset.ctFotosMaximo, 10) || 5;
    var precioImagen = parseFloat((caja.dataset.ctPrecioImagen || '').replace(',', '.')) || 0;
    var precioSegundo = parseFloat((caja.dataset.ctPrecioSegundo || '').replace(',', '.')) || 0;
    var veCostos = caja.hasAttribute('data-ct-ve-costos');
    var ESPERA_BORRADOR = 1500;
    var ESPERA_PREVIA = 350;
    var ESPERA_SONDEO = 8000;
    var estado = {
        tipo: '', paso: 'crear', borrador: '', consumos: [], restaurando: false,
        carrusel: {diapositivas: [], elegida: 0, cola: [], componiendo: false, cargada: null},
        reel: {modo: 'video', video: '', videoUrl: '', cuadro: '', cuadroUrl: '', cuadroPropio: false, fotos: [], tarea: null, capaUrl: ''}
    };
    var temporizadorBorrador = null;
    var porGuardar = false;
    var respaldo = window.CIRespaldo || null;
    var temporizadorPrevia = null;
    var temporizadorCapa = null;
    var temporizadorSondeo = null;
    var CAMPO_DIAPOSITIVA = {titulo: 'titulo', subtitulo: 'texto', boton: 'boton', precio: 'precio'};
    var editor = null;

    function leerJson(texto) {
        try {
            var datos = JSON.parse(texto || '{}');
            return datos && typeof datos === 'object' ? datos : {};
        } catch (error) {
            return {};
        }
    }

    function $(selector) { return caja.querySelector(selector); }
    function $$(selector) { return Array.prototype.slice.call(caja.querySelectorAll(selector)); }

    function texto(selector, valor) {
        var nodo = typeof selector === 'string' ? $(selector) : selector;
        if (nodo) { nodo.textContent = valor || ''; }
    }

    function dinero(valor) {
        var cifra = valor > 0 && valor < 0.01 ? valor.toFixed(3) : valor.toFixed(2);
        return '$' + cifra.replace('.', ',');
    }

    function costoEstimado(valor) {
        return veCostos && valor > 0 ? ' Costo estimado: ≈' + dinero(valor) + '.' : '';
    }

    function csrf() {
        var campo = raiz.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function formulario(datos) {
        var form = new FormData();
        Object.keys(datos).forEach(function (clave) {
            var valor = datos[clave];
            if (Array.isArray(valor)) {
                valor.forEach(function (uno) { form.append(clave, uno); });
            } else if (valor !== undefined && valor !== null) {
                form.append(clave, valor);
            }
        });
        form.append('csrfmiddlewaretoken', csrf());
        return form;
    }

    function pedir(datos, alSalir) {
        return fetch(raiz.dataset.ciUrl, {method: 'POST', body: formulario(datos), credentials: 'same-origin', keepalive: alSalir === true,
            headers: {'X-Requested-With': 'XMLHttpRequest'}});
    }

    function producto(clave) {
        return window.CIReferencias ? window.CIReferencias.producto(clave) : {tokens: [], urls: [], modo: 'mejorar', cantidad: 0};
    }

    function avisoProducto(clave, valor) {
        if (window.CIReferencias && valor) { window.CIReferencias.avisoProducto(clave, valor); }
    }

    function pedirJson(datos, alSalir) {
        return pedir(datos, alSalir).then(function (respuesta) { return respuesta.json(); }).then(function (json) {
            var primero = Array.isArray(json) ? (json[0] || {}) : (json || {});
            var nuevos = Array.isArray(primero.consumos) ? primero.consumos : [];
            nuevos.forEach(function (id) {
                if (estado.consumos.indexOf(id) === -1) { estado.consumos.push(id); }
            });
            if (nuevos.length) { actualizarCosto(); }
            return primero;
        });
    }

    function lista(valor) {
        return (valor || '').split(',').filter(Boolean);
    }

    function pedirImagen(datos) {
        return pedir(datos).then(function (respuesta) {
            if (!respuesta.ok) {
                return respuesta.json().catch(function () { return {}; }).then(function (json) {
                    var error = new Error((json && json.message) || '');
                    error.vencida = respuesta.status === 404;
                    throw error;
                });
            }
            return respuesta.blob().then(function (blob) {
                return {blob: blob, quitados: lista(respuesta.headers.get('X-Arte-Quitados')),
                    sobra: decodeURIComponent(respuesta.headers.get('X-Arte-Sobra') || ''),
                    cajas: leerJson(decodeURIComponent(respuesta.headers.get('X-Arte-Cajas') || '')),
                    desborda: lista(respuesta.headers.get('X-Arte-Desborda')),
                    inseguros: lista(respuesta.headers.get('X-Arte-Inseguros')),
                    pocoContraste: lista(respuesta.headers.get('X-Arte-Poco-Contraste'))};
            });
        });
    }

    function cargando(boton, mensaje, detalle, pantalla) {
        var contenedor = pantalla ? document.body : (boton.closest('.ci-tarjeta, .card') || caja);
        var capa = document.createElement('div');
        capa.className = 'ci-cargando' + (pantalla ? ' ci-cargando-pantalla' : '');
        capa.setAttribute('role', 'status');
        capa.setAttribute('aria-live', 'polite');
        var giro = document.createElement('span');
        giro.className = 'ci-cargando-giro';
        giro.setAttribute('aria-hidden', 'true');
        var titulo = document.createElement('p');
        titulo.className = 'ci-cargando-texto';
        titulo.textContent = mensaje;
        var ayuda = document.createElement('p');
        ayuda.className = 'ci-cargando-detalle';
        ayuda.textContent = detalle || '';
        var reloj = document.createElement('p');
        reloj.className = 'ci-cargando-reloj';
        reloj.textContent = '0 s';
        capa.appendChild(giro);
        capa.appendChild(titulo);
        capa.appendChild(ayuda);
        capa.appendChild(reloj);
        contenedor.classList.add('ci-con-carga');
        contenedor.appendChild(capa);
        var inicio = Date.now();
        var intervalo = window.setInterval(function () {
            reloj.textContent = Math.floor((Date.now() - inicio) / 1000) + ' s';
        }, 1000);
        return {
            texto: function (valor) { titulo.textContent = valor; },
            cerrar: function () {
                window.clearInterval(intervalo);
                if (capa.parentNode) { capa.parentNode.removeChild(capa); }
                contenedor.classList.remove('ci-con-carga');
            }
        };
    }

    function actualizarCosto() {
        if (!veCostos || !estado.consumos.length) { return; }
        pedirJson({action: 'costo_ia', consumos: JSON.stringify(estado.consumos)}).then(function (json) {
            if (!json.costo) { return; }
            texto('[data-ct-costo-total]', json.costo.texto);
            $('[data-ct-costo]').hidden = false;
        }).catch(function () {});
    }

    function tipoMarcado() {
        var radio = raiz.querySelector('input[name="ci_tipo"]:checked');
        return radio ? radio.value : '';
    }

    function filaBase() {
        var idea = raiz.querySelector('[data-ci-idea]');
        return idea ? idea.closest('.row.g-3') : null;
    }

    function segunTipo() {
        var tipo = tipoMarcado();
        var propio = TIPOS.indexOf(tipo) !== -1;
        var fila = filaBase();
        if (fila) { fila.hidden = propio; }
        caja.hidden = !propio;
        if (!propio) {
            estado.tipo = '';
            return;
        }
        if (estado.tipo !== tipo) {
            estado.tipo = tipo;
            irPaso('crear', true);
        }
        $$('[data-ct-panel]').forEach(function (panel) { panel.hidden = panel.dataset.ctPanel !== tipo; });
        texto('[data-ct-nombre-crear]', tipo === 'carrusel' ? 'Arma tu carrusel' : 'Arma tu reel');
        texto('[data-ct-volver]', tipo === 'carrusel' ? 'Volver a mis diapositivas' : 'Volver a mi reel');
        pintarCarrusel();
        pintarReel();
        pintarRedes();
    }

    function irPaso(paso, sinValidar) {
        if (paso === 'publicar' && !sinValidar) {
            var falta = estado.tipo === 'carrusel' ? faltaCarrusel() : faltaReel();
            texto(estado.tipo === 'carrusel' ? '[data-ct-c-falta]' : '[data-ct-r-falta]', falta);
            if (falta) { return; }
        }
        estado.paso = paso;
        $$('[data-ct-paso]').forEach(function (bloque) { bloque.hidden = bloque.dataset.ctPaso !== paso; });
        $$('[data-ct-paso-ind]').forEach(function (item) {
            var activo = item.dataset.ctPasoInd === paso;
            item.classList.toggle('ct-paso-activo', activo);
            if (activo) { item.setAttribute('aria-current', 'step'); } else { item.removeAttribute('aria-current'); }
        });
        if (paso === 'publicar') {
            pintarRedes();
            pintarMiniaturas();
            pintarResumen();
            caja.scrollIntoView({behavior: 'smooth', block: 'start'});
        }
    }

    function diseno(prefijo) {
        var datos = {};
        $$('[data-ct-' + prefijo + '-diseno]').forEach(function (control) {
            datos[control.dataset['ct' + (prefijo === 'c' ? 'C' : 'R') + 'Diseno']] = control.value;
        });
        return datos;
    }

    function ponerDiseno(prefijo, datos) {
        Object.keys(datos || {}).forEach(function (clave) {
            var control = $('[data-ct-' + prefijo + '-diseno="' + clave + '"]');
            if (control && datos[clave]) { control.value = datos[clave]; }
        });
    }

    function disenoPropio(crudo) {
        crudo = crudo && typeof crudo === 'object' ? crudo : {};
        var zoom = parseFloat(crudo.zoom);
        return {libre: crudo.libre && typeof crudo.libre === 'object' ? crudo.libre : null,
            encuadre: crudo.encuadre && typeof crudo.encuadre === 'object' ? crudo.encuadre : null,
            zoom: zoom >= 1 && zoom <= 2.5 ? zoom : 1};
    }

    function nuevaDiapositiva(datos) {
        datos = datos || {};
        return {token: datos.token || '', url: datos.url || '', titulo: datos.titulo || '', texto: datos.texto || '',
            boton: datos.boton || '', precio: datos.precio || '', escena: datos.escena || '', previa: '', firma: '',
            diseno: disenoPropio(datos.diseno), deshacer: [], respuesta: null, cajasAuto: {}};
    }

    function sincronizar() {
        var diapositiva = estado.carrusel.cargada;
        if (!diapositiva || !editor) { return; }
        var datos = editor.datos();
        diapositiva.diseno.libre = datos.libre || null;
        diapositiva.diseno.encuadre = datos.encuadre || null;
        diapositiva.cajasAuto = datos.cajasAuto || {};
    }

    function propioDe(diapositiva) {
        if (diapositiva === estado.carrusel.cargada) { sincronizar(); }
        var propio = {};
        if (diapositiva.diseno.libre) { propio.libre = diapositiva.diseno.libre; }
        if (diapositiva.diseno.encuadre) { propio.encuadre = diapositiva.diseno.encuadre; }
        if (diapositiva.diseno.zoom && diapositiva.diseno.zoom !== 1) { propio.zoom = diapositiva.diseno.zoom; }
        return propio;
    }

    function disenoDe(diapositiva) {
        return Object.assign({}, diseno('c'), propioDe(diapositiva));
    }

    function cargarEnEditor(diapositiva) {
        if (!editor || estado.carrusel.cargada === diapositiva) { return; }
        sincronizar();
        var anterior = estado.carrusel.diapositivas.indexOf(estado.carrusel.cargada);
        estado.carrusel.cargada = diapositiva;
        if (anterior !== -1) { encolarPrevia([anterior]); }
        if (!diapositiva) { return; }
        editor.cargar({libre: diapositiva.diseno.libre, encuadre: diapositiva.diseno.encuadre, deshacer: diapositiva.deshacer,
            cajasAuto: diapositiva.cajasAuto, respuesta: diapositiva.respuesta});
    }

    function cambiarTodas(cambio, menos) {
        sincronizar();
        estado.carrusel.diapositivas.forEach(function (diapositiva) {
            if (diapositiva === menos) { return; }
            var propio = diapositiva.diseno;
            var antes = window.CrearIAEditor.instantanea(propio.libre, propio.encuadre, propio.zoom);
            if (cambio(propio) === false) { return; }
            diapositiva.deshacer.push(antes);
            if (diapositiva.deshacer.length > window.CrearIAEditor.MAX_DESHACER) { diapositiva.deshacer.shift(); }
        });
        var cargada = estado.carrusel.cargada;
        estado.carrusel.cargada = null;
        cargarEnEditor(cargada);
    }

    function aplicarATodas() {
        var origen = estado.carrusel.cargada;
        var total = estado.carrusel.diapositivas.length;
        if (!origen || total < 2) { return; }
        sincronizar();
        var libre = origen.diseno.libre;
        cambiarTodas(function (propio) { propio.libre = window.CrearIAEditor.copiaLibre(libre); return true; }, origen);
        todasLasPrevias();
        guardarYa();
        texto('[data-ct-c-estado-aplicar]', 'Listo: ' + (total - 1) + (total === 2 ? ' diapositiva tomó' : ' diapositivas tomaron') +
            ' este diseño. «Deshacer» en cada una lo revierte.');
    }

    function elegida() {
        return estado.carrusel.diapositivas[estado.carrusel.elegida] || null;
    }

    function faltaCarrusel() {
        var lista = estado.carrusel.diapositivas;
        if (lista.length < MINIMO) { return 'Un carrusel lleva al menos ' + MINIMO + ' diapositivas.'; }
        if (lista.length > MAXIMO) { return 'Un carrusel lleva hasta ' + MAXIMO + ' diapositivas.'; }
        var sinImagen = lista.map(function (d, i) { return d.token ? 0 : i + 1; }).filter(Boolean);
        if (sinImagen.length) {
            return 'Falta la imagen de la diapositiva ' + sinImagen.join(', ') + ': genérala con IA o sube tu foto.';
        }
        return '';
    }

    function pintarCarrusel() {
        var lista = estado.carrusel.diapositivas;
        if (estado.carrusel.elegida >= lista.length) { estado.carrusel.elegida = Math.max(0, lista.length - 1); }
        var tira = $('[data-ct-c-tira]');
        tira.textContent = '';
        lista.forEach(function (diapositiva, indice) {
            var boton = document.createElement('button');
            boton.type = 'button';
            boton.className = 'ct-miniatura' + (indice === estado.carrusel.elegida ? ' ct-miniatura-activa' : '');
            boton.dataset.ctCElegir = String(indice);
            boton.setAttribute('aria-pressed', indice === estado.carrusel.elegida ? 'true' : 'false');
            boton.setAttribute('aria-label', 'Diapositiva ' + (indice + 1) + (diapositiva.titulo ? ': ' + diapositiva.titulo : ''));
            var fuente = diapositiva.previa || diapositiva.url;
            if (fuente) {
                var imagen = document.createElement('img');
                imagen.src = fuente;
                imagen.alt = '';
                boton.appendChild(imagen);
            } else {
                var vacia = document.createElement('span');
                vacia.className = 'ct-miniatura-vacia';
                vacia.textContent = diapositiva.titulo || 'Sin imagen';
                boton.appendChild(vacia);
            }
            var numero = document.createElement('span');
            numero.className = 'ct-miniatura-num';
            numero.textContent = String(indice + 1);
            boton.appendChild(numero);
            tira.appendChild(boton);
        });
        if (lista.length < MAXIMO) {
            var agregar = document.createElement('button');
            agregar.type = 'button';
            agregar.className = 'ct-miniatura ct-miniatura-agregar';
            agregar.dataset.ctCAgregar = '1';
            agregar.setAttribute('aria-label', 'Agregar una diapositiva');
            agregar.innerHTML = '<i class="fa fa-plus" aria-hidden="true"></i><span>Agregar</span>';
            tira.appendChild(agregar);
        }
        tira.hidden = !lista.length;
        $('[data-ct-c-vacio]').hidden = lista.length > 0;
        $('[data-ct-c-editor]').hidden = !lista.length;
        texto('[data-ct-c-cuenta]', lista.length ? '· ' + lista.length + ' de ' + MAXIMO : '');
        var faltan = lista.filter(function (d) { return !d.token; }).length;
        var todas = $('[data-ct-c-todas]');
        todas.hidden = !faltan;
        texto('[data-ct-c-todas-texto]', faltan === lista.length ? 'Generar las ' + faltan + ' imágenes'
            : 'Generar las ' + faltan + ' imágenes que faltan');
        if (faltan === 1) { texto('[data-ct-c-todas-texto]', 'Generar la imagen que falta'); }
        $('[data-ct-c-pasara-todas]').hidden = !faltan;
        texto('[data-ct-c-pasara-todas-texto]', 'se generará' + (faltan === 1 ? ' 1 imagen' : 'n ' + faltan + ' imágenes') +
            ' con IA, una por diapositiva y sin letras: el título, el texto y el logo se ponen encima con tu marca. Cuenta para el tope de IA del mes.' +
            costoEstimado(precioImagen * faltan));
        texto('[data-ct-c-falta]', '');
        pintarEditor();
    }

    function pintarEditor() {
        var diapositiva = elegida();
        if (!diapositiva) { return; }
        var total = estado.carrusel.diapositivas.length;
        texto('[data-ct-c-numero]', 'Diapositiva ' + (estado.carrusel.elegida + 1) + ' de ' + total);
        $$('[data-ct-c-campo]').forEach(function (campo) {
            if (document.activeElement !== campo) { campo.value = diapositiva[campo.dataset.ctCCampo] || ''; }
        });
        cargarEnEditor(diapositiva);
        var previa = $('[data-ct-c-previa]');
        var fuente = diapositiva.previa || diapositiva.url;
        previa.hidden = !fuente;
        if (fuente && previa.getAttribute('src') !== fuente) { previa.src = fuente; }
        $('[data-ct-c-sin-imagen]').hidden = Boolean(fuente);
        if (editor) { editor.pintar(); }
        $('[data-ct-c-aplicar]').disabled = total < 2;
        texto('[data-ct-c-generar-texto]', diapositiva.token ? 'Otra imagen con IA' : 'Generar imagen con IA');
        texto('[data-ct-c-pasara-una-texto]', (diapositiva.token ? 'se generará 1 imagen nueva con IA para esta diapositiva y reemplaza la actual.'
            : 'se generará 1 imagen con IA para esta diapositiva.') + ' Cuenta para el tope de IA del mes.' + costoEstimado(precioImagen));
        $('[data-ct-c-mover="-1"]').disabled = estado.carrusel.elegida === 0;
        $('[data-ct-c-mover="1"]').disabled = estado.carrusel.elegida >= total - 1;
        $('[data-ct-c-quitar]').disabled = total <= 1;
    }

    function firmaDe(diapositiva) {
        return JSON.stringify([diapositiva.token, diapositiva.titulo, diapositiva.texto, diapositiva.boton,
            diapositiva.precio, disenoDe(diapositiva)]);
    }

    function encolarPrevia(indices) {
        indices.forEach(function (indice) {
            if (estado.carrusel.cola.indexOf(indice) === -1) { estado.carrusel.cola.push(indice); }
        });
        siguientePrevia();
    }

    function siguientePrevia() {
        if (estado.carrusel.componiendo || !estado.carrusel.cola.length) { return; }
        var indice = estado.carrusel.cola.shift();
        var diapositiva = estado.carrusel.diapositivas[indice];
        if (!diapositiva || !diapositiva.token) { siguientePrevia(); return; }
        var firma = firmaDe(diapositiva);
        if (firma === diapositiva.firma && diapositiva.previa) { siguientePrevia(); return; }
        estado.carrusel.componiendo = true;
        pedirImagen({action: 'arte_componer', imagen_ia: diapositiva.token, tipo: 'publicacion',
            datos_arte: JSON.stringify({titulo_arte: diapositiva.titulo, subtitulo: diapositiva.texto,
                boton: diapositiva.boton, precio: diapositiva.precio}),
            arte_diseno: JSON.stringify(disenoDe(diapositiva))}).then(function (resultado) {
            if (diapositiva.previa) { URL.revokeObjectURL(diapositiva.previa); }
            diapositiva.previa = URL.createObjectURL(resultado.blob);
            diapositiva.firma = firma;
            delete resultado.blob;
            diapositiva.respuesta = resultado;
            if (diapositiva === estado.carrusel.cargada && editor) { editor.recibir(resultado); }
        }).catch(function (error) {
            if (error.vencida) {
                diapositiva.token = '';
                diapositiva.url = '';
                texto('[data-ct-c-estado-una]', 'La imagen de la diapositiva ' + (indice + 1) + ' ya no está disponible: vuelve a generarla o sube tu foto.');
            }
        }).then(function () {
            estado.carrusel.componiendo = false;
            pintarCarrusel();
            siguientePrevia();
        });
    }

    function programarPrevia() {
        var diapositiva = elegida();
        clearTimeout(temporizadorPrevia);
        temporizadorPrevia = setTimeout(function () {
            encolarPrevia([estado.carrusel.diapositivas.indexOf(diapositiva)]);
        }, ESPERA_PREVIA);
    }

    function todasLasPrevias() {
        encolarPrevia(estado.carrusel.diapositivas.map(function (d, i) { return i; }));
    }

    function proponer(boton) {
        var idea = $('[data-ct-c-idea]').value.trim();
        if (!idea) {
            texto('[data-ct-c-estado]', 'Describe tu carrusel: de qué trata, a quién va y qué quieres lograr.');
            $('[data-ct-c-idea]').focus();
            return;
        }
        var anteriores = estado.carrusel.diapositivas;
        if (anteriores.some(function (d) { return d.titulo || d.token; }) &&
            !window.confirm('¿Reemplazar los textos de tus diapositivas por los nuevos? Las imágenes que ya tienes se quedan en el mismo orden.')) {
            return;
        }
        boton.disabled = true;
        texto('[data-ct-c-estado]', '');
        var carga = cargando(boton, 'Escribiendo tus diapositivas…', 'La IA arma el título y el texto de cada una.');
        pedirJson({action: 'carrusel_textos', idea: idea, cantidad: $('[data-ct-c-cantidad]').value,
            productos: producto('ct-c').cantidad}).then(function (json) {
            if (json.error) {
                texto('[data-ct-c-estado]', json.message || 'No se pudieron proponer las diapositivas.');
                return;
            }
            estado.carrusel.diapositivas = (json.diapositivas || []).map(function (datos, indice) {
                var previa = anteriores[indice] || {};
                return nuevaDiapositiva({token: previa.token, url: previa.url, titulo: datos.titulo, texto: datos.texto,
                    escena: datos.escena, boton: indice === json.diapositivas.length - 1 ? json.boton : '', diseno: previa.diseno});
            });
            estado.carrusel.elegida = 0;
            if (json.copy) { $('[data-ct-copy]').value = json.copy; }
            if (json.hashtags && json.hashtags.length) { $('[data-ct-hashtags]').value = json.hashtags.join(' '); }
            texto('[data-ct-c-estado]', 'Listo: revisa cada diapositiva y genera sus imágenes.');
            pintarCarrusel();
            todasLasPrevias();
            guardarYa();
        }).catch(function () {
            texto('[data-ct-c-estado]', 'No se pudieron proponer las diapositivas. Inténtalo de nuevo.');
        }).then(function () {
            carga.cerrar();
            boton.disabled = false;
        });
    }

    function escenaDe(diapositiva) {
        if (diapositiva.escena.trim()) { return diapositiva.escena.trim(); }
        return [$('[data-ct-c-idea]').value.trim(), diapositiva.titulo, diapositiva.texto].filter(Boolean).join('. ');
    }

    function generarImagen(diapositiva) {
        var prod = producto('ct-c');
        var indice = estado.carrusel.diapositivas.indexOf(diapositiva);
        if (prod.tokens.length && prod.modo === 'tal_cual' && indice >= 0 && indice < prod.tokens.length) {
            diapositiva.token = prod.tokens[indice];
            diapositiva.url = prod.urls[indice];
            diapositiva.firma = '';
            return Promise.resolve(diapositiva);
        }
        var mejorar = prod.tokens.length && prod.modo === 'mejorar';
        return pedirJson({action: 'tipos_imagen', tipo: 'carrusel', escena: escenaDe(diapositiva),
            estilo: $('[data-ct-c-estilo]').value, posicion: diseno('c').posicion,
            productos: mejorar ? JSON.stringify(prod.tokens) : '', indice: Math.max(indice, 0)}).then(function (json) {
            if (json.error || !json.imagen) { throw new Error(json.message || 'No se pudo generar la imagen.'); }
            if (json.imagen.tal_cual) { avisoProducto('ct-c', json.imagen.aviso); }
            diapositiva.token = json.imagen.token;
            diapositiva.url = json.imagen.url;
            diapositiva.firma = '';
            return diapositiva;
        });
    }

    function generarUna(boton) {
        var diapositiva = elegida();
        if (!diapositiva) { return; }
        if (!escenaDe(diapositiva)) {
            texto('[data-ct-c-estado-una]', 'Cuenta qué debe mostrar la imagen.');
            return;
        }
        boton.disabled = true;
        texto('[data-ct-c-estado-una]', '');
        var numero = estado.carrusel.elegida + 1;
        var carga = cargando(boton, 'Generando la imagen de la diapositiva ' + numero + '…', 'Sin letras: tu texto y tu logo se ponen encima.');
        generarImagen(diapositiva).then(function () {
            pintarCarrusel();
            encolarPrevia([estado.carrusel.diapositivas.indexOf(diapositiva)]);
            guardarYa();
        }).catch(function (error) {
            texto('[data-ct-c-estado-una]', error.message || 'No se pudo generar la imagen.');
        }).then(function () {
            carga.cerrar();
            boton.disabled = false;
        });
    }

    function generarTodas(boton) {
        var pendientes = estado.carrusel.diapositivas.filter(function (d) { return !d.token; });
        if (!pendientes.length) { return; }
        boton.disabled = true;
        var carga = cargando(boton, 'Generando la imagen 1 de ' + pendientes.length + '…',
            'Una imagen por diapositiva, sin letras. No cierres esta página.', true);
        var hechas = 0;
        var cadena = Promise.resolve();
        pendientes.forEach(function (diapositiva, indice) {
            cadena = cadena.then(function () {
                carga.texto('Generando la imagen ' + (indice + 1) + ' de ' + pendientes.length + '…');
                return generarImagen(diapositiva).then(function () {
                    hechas += 1;
                    pintarCarrusel();
                    encolarPrevia([estado.carrusel.diapositivas.indexOf(diapositiva)]);
                    guardarYa();
                });
            });
        });
        cadena.then(function () {
            texto('[data-ct-c-estado]', 'Listo: ' + hechas + (hechas === 1 ? ' imagen generada.' : ' imágenes generadas.'));
        }).catch(function (error) {
            texto('[data-ct-c-estado-una]', (error.message || 'No se pudo generar la imagen.') +
                (hechas ? ' Se generaron ' + hechas + ' de ' + pendientes.length + '.' : ''));
        }).then(function () {
            carga.cerrar();
            boton.disabled = false;
            pintarCarrusel();
        });
    }

    function subirFoto(entrada) {
        var diapositiva = elegida();
        var archivo = entrada.files && entrada.files[0];
        if (!diapositiva || !archivo) { return; }
        var carga = cargando(entrada, 'Subiendo tu foto…', '');
        pedirJson({action: 'arte_subir', tipo: 'publicacion', foto: archivo}).then(function (json) {
            if (json.error || !json.token) {
                texto('[data-ct-c-estado-una]', json.message || 'No se pudo subir la foto.');
                return;
            }
            diapositiva.token = json.token;
            diapositiva.url = json.url;
            diapositiva.firma = '';
            pintarCarrusel();
            encolarPrevia([estado.carrusel.diapositivas.indexOf(diapositiva)]);
            guardarYa();
        }).catch(function () {
            texto('[data-ct-c-estado-una]', 'No se pudo subir la foto.');
        }).then(function () {
            carga.cerrar();
            entrada.value = '';
        });
    }

    function moverDiapositiva(paso) {
        var lista = estado.carrusel.diapositivas;
        var desde = estado.carrusel.elegida;
        var hasta = desde + paso;
        if (hasta < 0 || hasta >= lista.length) { return; }
        var movida = lista.splice(desde, 1)[0];
        lista.splice(hasta, 0, movida);
        estado.carrusel.elegida = hasta;
        pintarCarrusel();
        programarGuardado();
    }

    function quitarDiapositiva() {
        var lista = estado.carrusel.diapositivas;
        if (lista.length <= 1) { return; }
        var quitada = lista.splice(estado.carrusel.elegida, 1)[0];
        if (quitada && quitada.previa) { URL.revokeObjectURL(quitada.previa); }
        estado.carrusel.elegida = Math.min(estado.carrusel.elegida, lista.length - 1);
        pintarCarrusel();
        guardarYa();
    }

    function agregarDiapositiva() {
        var lista = estado.carrusel.diapositivas;
        if (lista.length >= MAXIMO) { return; }
        var posicion = lista.length ? estado.carrusel.elegida + 1 : 0;
        lista.splice(posicion, 0, nuevaDiapositiva());
        estado.carrusel.elegida = posicion;
        pintarCarrusel();
        $('[data-ct-c-campo="titulo"]').focus();
        programarGuardado();
    }

    function aMano() {
        if (!estado.carrusel.diapositivas.length) {
            for (var i = 0; i < MINIMO; i += 1) { estado.carrusel.diapositivas.push(nuevaDiapositiva()); }
            estado.carrusel.elegida = 0;
        }
        pintarCarrusel();
        $('[data-ct-c-campo="titulo"]').focus();
    }

    function faltaReel() {
        var reel = estado.reel;
        if (reel.modo === 'fotos') {
            if (reel.fotos.length < FOTOS_MINIMO || reel.fotos.length > FOTOS_MAXIMO) {
                return 'Sube de ' + FOTOS_MINIMO + ' a ' + FOTOS_MAXIMO + ' fotos para armar el reel.';
            }
            var gancho = $('[data-ct-r-campo="gancho"]').value.trim();
            var frases = ['frase_1', 'frase_2', 'frase_3'].filter(function (campo) {
                return $('[data-ct-r-campo="' + campo + '"]').value.trim();
            });
            if (!gancho || frases.length < 2 || !$('[data-ct-r-campo="cierre"]').value.trim()) {
                return 'Escribe el gancho, al menos 2 frases y el cierre.';
            }
            return '';
        }
        if (reel.tarea) { return 'Espera a que termine tu clip con IA.'; }
        if (!reel.video) { return 'Sube tu video vertical o genéralo con IA.'; }
        return '';
    }

    function modoReel(modo) {
        estado.reel.modo = modo;
        $$('[data-ct-r-modo]').forEach(function (boton) {
            var activo = boton.dataset.ctRModo === modo;
            boton.classList.toggle('ci-segmento-activo', activo);
            boton.setAttribute('aria-selected', activo ? 'true' : 'false');
        });
        $$('[data-ct-r-panel]').forEach(function (panel) { panel.hidden = panel.dataset.ctRPanel !== modo; });
        pintarReel();
    }

    function datosArteReel() {
        var datos = {};
        ['titulo_arte', 'subtitulo', 'boton'].forEach(function (campo) {
            datos[campo] = $('[data-ct-r-campo="' + campo + '"]').value;
        });
        datos.escena = $('[data-ct-r-campo="escena"]').value;
        datos.posicion = diseno('r').posicion;
        return datos;
    }

    function baseReel() {
        return estado.reel.video || estado.reel.cuadro;
    }

    function primerReel() {
        var radio = $('input[name="ct_r_primer"]:checked');
        return radio && radio.value === 'mia' ? 'mia' : 'ia';
    }

    function pintarReel() {
        var reel = estado.reel;
        var fotos = reel.modo === 'fotos';
        var reproductor = $('[data-ct-r-reproductor]');
        var cuadro = $('[data-ct-r-cuadro]');
        var conVideo = !fotos && Boolean(reel.videoUrl);
        var fuenteCuadro = fotos ? (reel.fotos[0] && reel.fotos[0].url) : (!conVideo && reel.cuadroUrl);
        reproductor.hidden = !conVideo;
        if (conVideo && reproductor.getAttribute('src') !== reel.videoUrl) {
            reproductor.src = reel.videoUrl;
            reproductor.play().catch(function () {});
        }
        if (!conVideo && !reproductor.paused) { reproductor.pause(); }
        cuadro.hidden = !fuenteCuadro;
        if (fuenteCuadro && cuadro.getAttribute('src') !== fuenteCuadro) { cuadro.src = fuenteCuadro; }
        var capa = $('[data-ct-r-capa]');
        capa.hidden = fotos || !reel.capaUrl || !baseReel();
        $('[data-ct-r-sin-video]').hidden = conVideo || Boolean(fuenteCuadro);
        texto('[data-ct-r-sin-video]', fotos ? 'Sube tus fotos' : 'Sube tu video o genéralo con IA');
        $('[data-ct-r-diseno-caja]').hidden = fotos;
        $('[data-ct-r-arte]').hidden = fotos;
        $('[data-ct-r-nota-fotos]').hidden = !fotos;
        var segundos = parseInt($('[data-ct-r-segundos]').value, 10) || 5;
        var mia = primerReel() === 'mia';
        $$('[data-ct-r-solo-ia]').forEach(function (nodo) { nodo.hidden = mia; });
        $('[data-ct-r-mia]').hidden = !mia;
        var sonido = window.CIReferencias ? window.CIReferencias.sonido('ct-r') : {conMusica: false, ia: false, costo: 0};
        texto('[data-ct-r-pasara-ia]', (mia ? 'no se genera ninguna imagen: tu foto se recorta al centro a 9:16 y la IA de video la anima en un clip de ' + segundos + ' s'
            : 'se generará 1 imagen vertical 9:16 con IA y luego un clip de video de ' + segundos + ' s a partir de ella') +
            (sonido.conMusica ? ', con música: el clip sale de la IA sin sonido y al enviar se le pone la música que elijas abajo' +
                (sonido.ia ? ' (1 pista de 30 s creada con IA)' : '') : ', sin sonido') +
            ' (tarda unos minutos y puedes seguir trabajando). Cuenta para el tope de IA del mes.' +
            costoEstimado((mia ? 0 : precioImagen) + precioSegundo * segundos + sonido.costo));
        $('[data-ct-r-animar]').hidden = mia || !reel.cuadro || Boolean(reel.tarea);
        texto('[data-ct-r-generar-texto]', mia ? 'Animar mi imagen con IA' : (reel.cuadro && !reel.cuadroPropio ? 'Generar otro video con IA' : 'Generar video con IA'));
        $('[data-ct-r-generar]').disabled = Boolean(reel.tarea) || caja.hasAttribute('data-ct-sin-video') ||
            (!mia && caja.hasAttribute('data-ct-sin-imagen'));
        $('[data-ct-r-progreso]').hidden = !reel.tarea;
        pintarFotos();
        texto('[data-ct-r-falta]', '');
    }

    function pintarFotos() {
        var lista = $('[data-ct-r-fotos-lista]');
        lista.textContent = '';
        estado.reel.fotos.forEach(function (foto, indice) {
            var item = document.createElement('li');
            item.className = 'ct-foto';
            var imagen = document.createElement('img');
            imagen.src = foto.url;
            imagen.alt = 'Foto ' + (indice + 1);
            var quitar = document.createElement('button');
            quitar.type = 'button';
            quitar.className = 'btn btn-danger btn-sm ct-foto-quitar';
            quitar.dataset.ctRQuitarFoto = String(indice);
            quitar.setAttribute('aria-label', 'Quitar la foto ' + (indice + 1));
            quitar.innerHTML = '<i class="fa fa-xmark" aria-hidden="true"></i>';
            var numero = document.createElement('span');
            numero.className = 'ct-miniatura-num';
            numero.textContent = String(indice + 1);
            item.appendChild(imagen);
            item.appendChild(numero);
            item.appendChild(quitar);
            lista.appendChild(item);
        });
        lista.hidden = !estado.reel.fotos.length;
    }

    function capa() {
        clearTimeout(temporizadorCapa);
        temporizadorCapa = setTimeout(function () {
            var token = baseReel();
            if (!token || estado.reel.modo === 'fotos') { pintarReel(); return; }
            pedirImagen({action: 'video_capa', imagen_ia: token, tipo: 'video', datos_arte: JSON.stringify(datosArteReel()),
                arte_diseno: JSON.stringify(diseno('r'))}).then(function (resultado) {
                if (estado.reel.capaUrl) { URL.revokeObjectURL(estado.reel.capaUrl); }
                estado.reel.capaUrl = URL.createObjectURL(resultado.blob);
                $('[data-ct-r-capa]').src = estado.reel.capaUrl;
            }).catch(function (error) {
                if (error.vencida) {
                    estado.reel.video = estado.reel.videoUrl = estado.reel.cuadro = estado.reel.cuadroUrl = '';
                    texto('[data-ct-r-estado]', 'Tu video ya no está disponible: vuelve a subirlo o a generarlo.');
                }
            }).then(pintarReel);
        }, ESPERA_PREVIA);
    }

    function textosReel(boton) {
        var idea = $('[data-ct-r-idea]').value.trim();
        if (!idea) {
            texto('[data-ct-r-estado-textos]', 'Describe tu reel: de qué trata, a quién va y qué quieres lograr.');
            $('[data-ct-r-idea]').focus();
            return;
        }
        boton.disabled = true;
        var carga = cargando(boton, 'Escribiendo los textos de tu reel…', '');
        pedirJson({action: 'reel_textos', idea: idea, productos: producto('ct-r').cantidad}).then(function (json) {
            if (json.error) {
                texto('[data-ct-r-estado-textos]', json.message || 'No se pudieron generar los textos.');
                return;
            }
            ['titulo_arte', 'subtitulo', 'boton', 'escena', 'movimiento', 'gancho', 'cierre'].forEach(function (campo) {
                var control = $('[data-ct-r-campo="' + campo + '"]');
                if (control && typeof json[campo] === 'string') { control.value = json[campo]; }
            });
            (json.frases || []).forEach(function (frase, indice) {
                var control = $('[data-ct-r-campo="frase_' + (indice + 1) + '"]');
                if (control) { control.value = frase; }
            });
            if (json.copy) { $('[data-ct-copy]').value = json.copy; }
            if (json.hashtags && json.hashtags.length) { $('[data-ct-hashtags]').value = json.hashtags.join(' '); }
            texto('[data-ct-r-estado-textos]', 'Listo: revisa los textos y arma tu video.');
            capa();
            guardarYa();
        }).catch(function () {
            texto('[data-ct-r-estado-textos]', 'No se pudieron generar los textos. Inténtalo de nuevo.');
        }).then(function () {
            carga.cerrar();
            boton.disabled = false;
        });
    }

    function subirVideo(entrada) {
        var archivo = entrada.files && entrada.files[0];
        if (!archivo) { return; }
        var carga = cargando(entrada, 'Subiendo tu video…', 'Tomamos su primer cuadro para poner el título y el logo.');
        pedirJson({action: 'video_subir', tipo: 'video', video: archivo}).then(function (json) {
            if (json.error || !json.token) {
                texto('[data-ct-r-estado]', json.message || 'No se pudo subir el video.');
                return;
            }
            estado.reel.video = json.token;
            estado.reel.videoUrl = json.video || '';
            texto('[data-ct-r-estado]', 'Listo: tu video está en la vista previa.');
            capa();
            guardarYa();
        }).catch(function () {
            texto('[data-ct-r-estado]', 'No se pudo subir el video.');
        }).then(function () {
            carga.cerrar();
            entrada.value = '';
            pintarReel();
        });
    }

    function minutos(segundos) {
        segundos = Math.max(0, parseInt(segundos, 10) || 0);
        return segundos < 60 ? segundos + ' s' : Math.floor(segundos / 60) + ' min ' + (segundos % 60) + ' s';
    }

    function sondear() {
        clearTimeout(temporizadorSondeo);
        var tarea = estado.reel.tarea;
        if (!tarea) { return; }
        pedirJson({action: 'ia_video_estado', id: tarea.id}).then(function (json) {
            if (json.estado === 'generando') {
                texto('[data-ct-r-progreso-texto]', 'Generando tu clip de ' + (json.segundos || tarea.segundos) +
                    ' s con IA… ' + minutos(json.transcurrido) + '. Puedes seguir escribiendo.');
                temporizadorSondeo = setTimeout(sondear, ESPERA_SONDEO);
                return;
            }
            estado.reel.tarea = null;
            if (json.estado === 'listo' && json.token) {
                estado.reel.video = json.token;
                estado.reel.videoUrl = json.video || '';
                texto('[data-ct-r-estado]', 'Listo: tu clip con IA está en la vista previa.');
                capa();
            } else {
                texto('[data-ct-r-estado]', json.message || 'No se pudo generar el video.');
            }
            pintarReel();
            guardarYa();
        }).catch(function () {
            temporizadorSondeo = setTimeout(sondear, ESPERA_SONDEO * 2);
        });
    }

    function animar(boton) {
        if (!estado.reel.cuadro) { return Promise.resolve(); }
        return pedirJson({action: 'reel_animar', imagen_ia: estado.reel.cuadro, borrador: estado.borrador,
            movimiento: $('[data-ct-r-campo="movimiento"]').value, segundos: $('[data-ct-r-segundos]').value}).then(function (json) {
            if (json.error || !json.id) {
                texto('[data-ct-r-estado]', json.message || 'No se pudo pedir el video.');
                return;
            }
            estado.reel.tarea = {id: String(json.id), segundos: json.segundos};
            if (json.borrador) { estado.borrador = String(json.borrador); }
            texto('[data-ct-r-progreso-texto]', 'Generando tu clip de ' + json.segundos + ' s con IA… Tarda unos minutos.');
            pintarReel();
            guardarYa();
            temporizadorSondeo = setTimeout(sondear, ESPERA_SONDEO);
        }).catch(function () {
            texto('[data-ct-r-estado]', 'No se pudo pedir el video. Inténtalo de nuevo.');
        }).then(function () { if (boton) { boton.disabled = false; } });
    }

    function generarReel(boton) {
        var prod = producto('ct-r');
        if (primerReel() !== 'mia' && prod.tokens.length && prod.modo === 'tal_cual') {
            estado.reel.cuadro = prod.tokens[0];
            estado.reel.cuadroUrl = prod.urls[0];
            estado.reel.cuadroPropio = true;
            estado.reel.video = estado.reel.videoUrl = '';
            capa();
            boton.disabled = true;
            texto('[data-ct-r-estado]', '');
            var animando = cargando(boton, 'Pidiendo el clip de video…', 'La IA de video anima la foto de tu producto.', true);
            animar(null).then(function () {
                animando.cerrar();
                boton.disabled = false;
                pintarReel();
            });
            return;
        }
        if (primerReel() === 'mia') {
            if (!estado.reel.cuadro || !estado.reel.cuadroPropio) {
                texto('[data-ct-r-estado]', 'Sube la foto que la IA va a animar.');
                return;
            }
            boton.disabled = true;
            texto('[data-ct-r-estado]', '');
            var pidiendo = cargando(boton, 'Pidiendo el clip de video…', 'La IA de video anima tu foto.', true);
            animar(null).then(function () {
                pidiendo.cerrar();
                boton.disabled = false;
                pintarReel();
            });
            return;
        }
        var escena = $('[data-ct-r-campo="escena"]').value.trim() || $('[data-ct-r-idea]').value.trim();
        if (!escena && !prod.tokens.length) {
            texto('[data-ct-r-estado]', 'Cuenta qué debe mostrar el video.');
            $('[data-ct-r-campo="escena"]').focus();
            return;
        }
        boton.disabled = true;
        texto('[data-ct-r-estado]', '');
        var carga = cargando(boton, prod.tokens.length ? 'La IA está mejorando la foto de tu producto…' : 'Generando la imagen 9:16 de tu reel…',
            'Después la IA de video la anima.', true);
        pedirJson({action: 'tipos_imagen', tipo: 'reel', escena: escena, estilo: $('[data-ct-r-estilo]').value,
            posicion: diseno('r').posicion, productos: prod.tokens.length ? JSON.stringify(prod.tokens) : ''}).then(function (json) {
            if (json.error || !json.imagen) { throw new Error(json.message || 'No se pudo generar la imagen.'); }
            if (json.imagen.tal_cual) { avisoProducto('ct-r', json.imagen.aviso); }
            estado.reel.cuadro = json.imagen.token;
            estado.reel.cuadroUrl = json.imagen.url;
            estado.reel.cuadroPropio = !!json.imagen.tal_cual;
            estado.reel.video = estado.reel.videoUrl = '';
            capa();
            carga.texto('Pidiendo el clip de video…');
            return animar(null);
        }).catch(function (error) {
            texto('[data-ct-r-estado]', error.message || 'No se pudo generar el video.');
        }).then(function () {
            carga.cerrar();
            boton.disabled = false;
            pintarReel();
        });
    }

    function subirCuadroReel(entrada) {
        var archivo = entrada.files && entrada.files[0];
        if (!archivo) { return; }
        var carga = cargando(entrada, 'Subiendo tu foto…', 'Será el primer cuadro de tu reel.');
        pedirJson({action: 'arte_subir', tipo: 'video', foto: archivo}).then(function (json) {
            if (json.error || !json.token) {
                texto('[data-ct-r-estado]', json.message || 'No se pudo subir la foto.');
                return;
            }
            estado.reel.cuadro = json.token;
            estado.reel.cuadroUrl = json.url;
            estado.reel.cuadroPropio = true;
            estado.reel.video = estado.reel.videoUrl = '';
            texto('[data-ct-r-estado]', 'Listo: pulsa «Animar mi imagen con IA».');
            capa();
            guardarYa();
        }).catch(function () {
            texto('[data-ct-r-estado]', 'No se pudo subir la foto. Inténtalo de nuevo.');
        }).then(function () {
            carga.cerrar();
            entrada.value = '';
            pintarReel();
        });
    }

    function subirFotos(entrada) {
        var archivos = Array.prototype.slice.call(entrada.files || []).slice(0, FOTOS_MAXIMO - estado.reel.fotos.length);
        if (!archivos.length) {
            texto('[data-ct-r-estado]', 'Un reel con tus fotos lleva hasta ' + FOTOS_MAXIMO + ' imágenes.');
            entrada.value = '';
            return;
        }
        var carga = cargando(entrada, 'Subiendo tus fotos…', '');
        var cadena = Promise.resolve();
        archivos.forEach(function (archivo) {
            cadena = cadena.then(function () {
                return pedirJson({action: 'arte_subir', tipo: 'historia', foto: archivo}).then(function (json) {
                    if (json.error || !json.token) { throw new Error(json.message || 'No se pudo subir una foto.'); }
                    estado.reel.fotos.push({token: json.token, url: json.url});
                    pintarReel();
                });
            });
        });
        cadena.then(function () {
            texto('[data-ct-r-estado]', '');
        }).catch(function (error) {
            texto('[data-ct-r-estado]', error.message);
        }).then(function () {
            carga.cerrar();
            entrada.value = '';
            pintarReel();
            guardarYa();
        });
    }

    function redesMarcadas() {
        var redes = [];
        $$('[data-ct-cuenta]:checked').forEach(function (cuenta) {
            if (!cuenta.disabled && redes.indexOf(cuenta.dataset.ctCuenta) === -1) { redes.push(cuenta.dataset.ctCuenta); }
        });
        return redes;
    }

    function pintarRedes() {
        if (!estado.tipo) { return; }
        var permitidas = redesTipo[estado.tipo] || [];
        $$('[data-ct-red-caja]').forEach(function (columna) {
            var red = columna.dataset.ctRedCaja;
            var admite = permitidas.indexOf(red) !== -1;
            columna.classList.toggle('ct-red-apagada', !admite);
            var nota = columna.querySelector('[data-ct-red-no]');
            nota.hidden = admite;
            nota.textContent = estado.tipo === 'carrusel' ? 'No recibe carruseles.' : 'No recibe reels: usa el tipo «Video».';
            Array.prototype.slice.call(columna.querySelectorAll('[data-ct-cuenta]')).forEach(function (cuenta) {
                cuenta.disabled = !admite;
                if (!admite) { cuenta.checked = false; }
            });
        });
        texto('[data-ct-redes-nota]', NOTA_REDES[estado.tipo] || '');
        var reel = estado.tipo === 'reel';
        texto('[data-ct-descarga-texto]', reel ? 'Un .zip con tu reel en 9:16, 4:5, 1:1 y 16:9, sin recortar: el video queda entero y el resto se rellena. Incluye el texto del post y una guía de qué archivo va en cada red. No necesitas marcar cuentas ni enviar a publicación, y no gasta más IA.' : 'Un .zip con todas tus diapositivas en 4:5 y en 1:1, numeradas en orden, y el texto del post. No necesitas marcar cuentas ni enviar a publicación, y no gasta más IA.');
        texto('[data-ct-descargar-rotulo]', reel ? 'Descargar reel' : 'Descargar diapositivas');
        $('[data-ct-reel-formatos]').hidden = !reel;
        $('[data-ct-editar]').hidden = !reel;
        var tiktok = $('[data-ct-tiktok]');
        tiktok.hidden = estado.tipo !== 'carrusel' || redesMarcadas().indexOf('tiktok') === -1;
        if (!tiktok.hidden) { creadorTiktok(); }
    }

    function creadorTiktok() {
        var cuenta = $('[data-ct-cuenta="tiktok"]:checked');
        var lista = $('[data-ct-tiktok-privacidad]');
        if (!cuenta || lista.dataset.ctCuentaCargada === cuenta.value) { return; }
        lista.dataset.ctCuentaCargada = cuenta.value;
        fetch(raiz.dataset.ciPlanificador + '?tiktok_creador=' + encodeURIComponent(cuenta.value), {credentials: 'same-origin'})
            .then(function (respuesta) { return respuesta.json(); }).then(function (json) {
                var elegida = lista.value;
                lista.textContent = '';
                var vacia = document.createElement('option');
                vacia.value = '';
                vacia.textContent = json.error ? json.message : 'Elige…';
                lista.appendChild(vacia);
                (json.privacidad || []).forEach(function (opcion) {
                    var nodo = document.createElement('option');
                    nodo.value = opcion.valor;
                    nodo.textContent = opcion.texto;
                    nodo.selected = opcion.valor === elegida;
                    lista.appendChild(nodo);
                });
                $('[data-ct-tiktok-comentarios]').disabled = json.comentarios === false;
            }).catch(function () {});
    }

    function aprueba() {
        var cuentas = $$('[data-ct-cuenta]:checked').filter(function (cuenta) { return !cuenta.disabled; });
        return cuentas.length > 0 && cuentas.every(function (cuenta) { return cuenta.hasAttribute('data-ct-aprueba'); });
    }

    function nombreCuenta(cuenta) {
        var etiqueta = caja.querySelector('label[for="' + cuenta.id + '"]');
        return etiqueta ? etiqueta.textContent.replace('· desconectada', '').trim() : '';
    }

    function lineaResumen(cuenta) {
        var red = cuenta.dataset.ctCuenta;
        var nombre = (NOMBRE_RED[red] || red) + ' (' + nombreCuenta(cuenta) + ')';
        if (estado.tipo === 'carrusel') {
            var cantidad = estado.carrusel.diapositivas.length;
            if (red === 'instagram') { return nombre + ': sale un carrusel con ' + cantidad + ' imágenes 4:5 en este orden y el copy.'; }
            if (red === 'facebook') { return nombre + ': sale una publicación con ' + cantidad + ' fotos en este orden y el copy.'; }
            if (red === 'tiktok') {
                return nombre + ': sale una publicación de ' + cantidad + ' fotos' +
                    ($('[data-ct-tiktok-modo]').value === 'borrador' ? ', como borrador en tu app de TikTok.' : '.');
            }
            return nombre + ': no recibe carruseles.';
        }
        if (estado.reel.modo === 'fotos') {
            return nombre + ': reel vertical con tus ' + estado.reel.fotos.length + ' fotos; el video se arma en el Planificador antes de publicarse.';
        }
        if (red === 'instagram') { return nombre + ': sale un reel con tu video y tu marca encima; también se ve en el feed.'; }
        if (red === 'facebook') { return nombre + ': sale como reel de la página con tu video y tu marca encima.'; }
        return nombre + ': no recibe reels.';
    }

    function pintarResumen() {
        var resumen = $('[data-ct-resumen]');
        var cuentas = $$('[data-ct-cuenta]:checked').filter(function (cuenta) { return !cuenta.disabled; });
        resumen.hidden = !cuentas.length;
        if (!cuentas.length) { return; }
        var lista = $('[data-ct-resumen-lista]');
        lista.textContent = '';
        cuentas.forEach(function (cuenta) {
            var item = document.createElement('li');
            item.textContent = lineaResumen(cuenta);
            lista.appendChild(item);
        });
        var ahora = $('[data-ct-ahora]').checked;
        var cuando;
        if (ahora) {
            cuando = aprueba() ? 'Como puedes aprobar, queda aprobado y se publica ahora mismo.'
                : 'Queda «Por aprobar»: saldrá apenas el dueño o un supervisor lo apruebe.';
        } else {
            cuando = aprueba() ? 'Queda «Por aprobar» a la hora elegida; puedes aprobarlo desde el Planificador.'
                : 'Queda «Por aprobar» a la hora elegida, hasta que el dueño o un supervisor lo apruebe.';
        }
        if (estado.tipo === 'reel' && estado.reel.modo === 'fotos') {
            cuando += ' Antes, arma el video en el Planificador: usa 1 de los reels de tu mes.';
        }
        texto('[data-ct-resumen-texto]', cuando);
    }

    function pintarMiniaturas() {
        var contenedor = $('[data-ct-miniaturas]');
        contenedor.textContent = '';
        var fuentes = [];
        if (estado.tipo === 'carrusel') {
            fuentes = estado.carrusel.diapositivas.map(function (d) { return d.previa || d.url; });
        } else if (estado.reel.modo === 'fotos') {
            fuentes = estado.reel.fotos.map(function (f) { return f.url; });
        } else if (estado.reel.cuadroUrl) {
            fuentes = [estado.reel.cuadroUrl];
        }
        fuentes.filter(Boolean).slice(0, 5).forEach(function (fuente) {
            var imagen = document.createElement('img');
            imagen.src = fuente;
            imagen.alt = '';
            contenedor.appendChild(imagen);
        });
        contenedor.classList.toggle('ct-miniaturas-reel', estado.tipo === 'reel');
    }

    function diapositivasJson() {
        return JSON.stringify(estado.carrusel.diapositivas.map(function (d) {
            return {token: d.token, titulo: d.titulo, texto: d.texto, boton: d.boton, precio: d.precio, escena: d.escena,
                diseno: propioDe(d)};
        }));
    }

    function editarReel(boton) {
        var error = $('[data-ct-error]');
        error.hidden = true;
        if (estado.reel.modo === 'fotos' || !estado.reel.video) {
            error.textContent = 'Primero arma el reel: con tu video o el hecho con IA se puede editar aquí; con tus fotos, el reel se arma al enviarlo a publicación y luego lo editas desde Mis posts.';
            error.hidden = false;
            return;
        }
        boton.disabled = true;
        pedirJson({action: 'edicion_abrir', token: estado.reel.video}).then(function (json) {
            if (json.error || !json.url) { throw new Error(json.message || ''); }
            window.location.href = json.url;
        }).catch(function (fallo) {
            error.textContent = (fallo && fallo.message) || 'No se pudo abrir el video para editarlo.';
            error.hidden = false;
            boton.disabled = false;
        });
    }

    function descargarReel(formato) {
        var error = $('[data-ct-error]');
        error.hidden = true;
        if (estado.reel.modo === 'fotos' || !estado.reel.video) {
            error.textContent = 'Primero arma el reel: con tu video o el hecho con IA se descarga aquí; con tus fotos, el reel se arma al enviarlo a publicación y luego lo bajas desde Mis posts.';
            error.hidden = false;
            return;
        }
        var datos = {action: formato ? 'video_formato' : 'descargar_zip', modo: 'todas', tipo: 'reel', modo_reel: estado.reel.modo,
            imagen_ia: estado.reel.video, datos_arte: JSON.stringify(datosArteReel()), arte_diseno: JSON.stringify(diseno('r')),
            hasta: $('[data-ct-r-hasta]').value, texto: textoPost(), formato_video: formato || ''};
        var carga = cargando(document.body, 'Armando tu reel…', 'Sin recortar: el video queda entero y el resto se rellena. No cierres esta página.', true);
        pedir(datos).then(function (respuesta) {
            if (!respuesta.ok) {
                return respuesta.json().then(function (json) { throw new Error((json && json.message) || ''); });
            }
            return respuesta.blob();
        }).then(function (blob) {
            var url = URL.createObjectURL(blob);
            var enlace = document.createElement('a');
            enlace.href = url;
            enlace.download = formato ? 'reel-' + formato + '.mp4' : 'reel-para-todas-las-redes.zip';
            document.body.appendChild(enlace);
            enlace.click();
            enlace.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        }).catch(function (fallo) {
            error.textContent = (fallo && fallo.message) || 'No se pudo armar la descarga. Inténtalo de nuevo.';
            error.hidden = false;
        }).then(function () { carga.cerrar(); });
    }

    function descargarDiapositivas(boton) {
        var error = $('[data-ct-error]');
        error.hidden = true;
        var falta = faltaCarrusel();
        if (falta) {
            error.textContent = falta;
            error.hidden = false;
            return;
        }
        var carga = cargando(boton, 'Armando tu .zip…', 'Todas las diapositivas en 4:5 y en 1:1, numeradas. No cierres esta página.', true);
        pedir({action: 'carrusel_zip', texto: textoPost(), arte_diseno: JSON.stringify(diseno('c')),
            diapositivas: diapositivasJson()}).then(function (respuesta) {
            if (!respuesta.ok) {
                return respuesta.json().then(function (json) { throw new Error((json && json.message) || ''); });
            }
            return respuesta.blob();
        }).then(function (blob) {
            var url = URL.createObjectURL(blob);
            var enlace = document.createElement('a');
            enlace.href = url;
            enlace.download = 'carrusel.zip';
            document.body.appendChild(enlace);
            enlace.click();
            enlace.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        }).catch(function (fallo) {
            error.textContent = (fallo && fallo.message) || 'No se pudo armar el .zip. Inténtalo de nuevo.';
            error.hidden = false;
        }).then(function () { carga.cerrar(); });
    }

    function textoPost() {
        return [$('[data-ct-copy]').value.trim(), $('[data-ct-hashtags]').value.trim()].filter(Boolean).join('\n\n');
    }

    function idea() {
        return (estado.tipo === 'reel' ? $('[data-ct-r-idea]') : $('[data-ct-c-idea]')).value;
    }

    function enviar(boton) {
        var error = $('[data-ct-error]');
        error.hidden = true;
        var cuentas = $$('[data-ct-cuenta]:checked').filter(function (c) { return !c.disabled; }).map(function (c) { return c.value; });
        if (!cuentas.length) {
            error.textContent = 'Elige al menos una cuenta donde publicar.';
            error.hidden = false;
            return;
        }
        var falta = estado.tipo === 'carrusel' ? faltaCarrusel() : faltaReel();
        if (falta) {
            error.textContent = falta;
            error.hidden = false;
            return;
        }
        var datos = {borrador: estado.borrador, consumos: JSON.stringify(estado.consumos), cuentas: cuentas,
            texto: textoPost(), idea: idea(), copy: $('[data-ct-copy]').value, hashtags: $('[data-ct-hashtags]').value,
            publicar_ahora: $('[data-ct-ahora]').checked ? '1' : '', programada_para: $('[data-ct-fecha]').value};
        if (window.PautaCrear) { datos.pauta = window.PautaCrear.datos('ct'); }
        if (!$('[data-ct-tiktok]').hidden) {
            datos.tiktok_modo = $('[data-ct-tiktok-modo]').value;
            datos.tiktok_privacidad = $('[data-ct-tiktok-privacidad]').value;
            datos.tiktok_comentarios = $('[data-ct-tiktok-comentarios]').checked ? 'on' : '';
        }
        if (estado.tipo === 'carrusel') {
            datos.action = 'carrusel_enviar';
            datos.titulo = (estado.carrusel.diapositivas[0] || {}).titulo || '';
            datos.estilo = $('[data-ct-c-estilo]').value;
            datos.arte_diseno = JSON.stringify(diseno('c'));
            datos.diapositivas = diapositivasJson();
        } else {
            datos.action = 'reel_enviar';
            if (window.CIReferencias) {
                var extra = window.CIReferencias.envio('ct-r', estado.consumos);
                datos.musica = extra.musica;
                datos.consumos = extra.consumos;
            }
            datos.modo = estado.reel.modo === 'fotos' ? 'fotos' : (estado.reel.cuadro && estado.reel.video ? 'ia' : 'video');
            datos.titulo = $('[data-ct-r-campo="titulo_arte"]').value || $('[data-ct-r-campo="gancho"]').value;
            datos.imagen_ia = estado.reel.video;
            datos.datos_arte = JSON.stringify(datosArteReel());
            datos.arte_diseno = JSON.stringify(diseno('r'));
            datos.hasta = $('[data-ct-r-hasta]').value;
            datos.fotos = JSON.stringify(estado.reel.fotos.map(function (f) { return f.token; }));
            ['gancho', 'frase_1', 'frase_2', 'frase_3', 'cierre'].forEach(function (campo) {
                datos[campo] = $('[data-ct-r-campo="' + campo + '"]').value;
            });
        }
        boton.disabled = true;
        var carrusel = estado.tipo === 'carrusel';
        var carga = cargando(boton, carrusel ? 'Armando tu carrusel…' : 'Armando tu reel…',
            'Queda en el Planificador como «Por aprobar». No cierres esta página.', true);
        pedirJson(datos).then(function (json) {
            if (json.error) {
                error.textContent = json.message || 'No se pudo enviar.';
                error.hidden = false;
                return '';
            }
            window.location.href = json.to || raiz.dataset.ciPlanificador;
            return 'sale';
        }).catch(function () {
            error.textContent = 'No se pudo enviar. Inténtalo de nuevo.';
            error.hidden = false;
            return '';
        }).then(function (resultado) {
            if (resultado !== 'sale') {
                carga.cerrar();
                boton.disabled = false;
            }
        });
    }

    function camposReel() {
        var campos = {};
        $$('[data-ct-r-campo]').forEach(function (control) { campos[control.dataset.ctRCampo] = control.value; });
        return campos;
    }

    function instantanea() {
        var carrusel = estado.tipo === 'carrusel';
        var primera = estado.carrusel.diapositivas[0] || {};
        var reelCampos = camposReel();
        var campos = carrusel ? {titulo_arte: primera.titulo || '', subtitulo: primera.texto || '', boton: '', precio: '', escena: primera.escena || ''}
            : {titulo_arte: reelCampos.titulo_arte, subtitulo: reelCampos.subtitulo, boton: reelCampos.boton, precio: '', escena: reelCampos.escena};
        var tokens = tokensBorrador();
        return {
            tipo: estado.tipo, vista: 'crear', idea: idea(), campos: campos,
            diseno: carrusel ? (estado.carrusel.diapositivas[0] ? disenoDe(estado.carrusel.diapositivas[0]) : diseno('c')) : diseno('r'),
            copy: $('[data-ct-copy]').value, hashtags: $('[data-ct-hashtags]').value,
            cuentas: $$('[data-ct-cuenta]:checked').map(function (c) { return c.value; }),
            fecha: $('[data-ct-fecha]').value, consumos: estado.consumos.slice(),
            referencias: window.CIReferencias && window.CIReferencias.instantanea ? window.CIReferencias.instantanea(['ct-c', 'ct-r']) : {},
            imagenes: tokens.map(function (token) { return {token: token, propia: false}; }),
            carrusel: {idea: $('[data-ct-c-idea]').value, cantidad: $('[data-ct-c-cantidad]').value,
                estilo: $('[data-ct-c-estilo]').value, diseno: diseno('c'), elegida: estado.carrusel.elegida,
                diapositivas: estado.carrusel.diapositivas.map(function (d) {
                    return {token: d.token, titulo: d.titulo, texto: d.texto, boton: d.boton, precio: d.precio, escena: d.escena,
                        diseno: propioDe(d)};
                })},
            reel: {idea: $('[data-ct-r-idea]').value, modo: estado.reel.modo, campos: reelCampos, diseno: diseno('r'),
                hasta: $('[data-ct-r-hasta]').value, estilo: $('[data-ct-r-estilo]').value,
                segundos: $('[data-ct-r-segundos]').value, video: estado.reel.video, cuadro: estado.reel.cuadro,
                cuadro_propio: estado.reel.cuadroPropio, primer: primerReel(),
                fotos: estado.reel.fotos.map(function (f) { return f.token; }), tarea: estado.reel.tarea}
        };
    }

    function tokensBorrador() {
        var tokens = [];
        function sumar(token) { if (token && tokens.indexOf(token) === -1) { tokens.push(token); } }
        estado.carrusel.diapositivas.forEach(function (d) { sumar(d.token); });
        sumar(estado.reel.cuadro);
        sumar(estado.reel.video);
        estado.reel.fotos.forEach(function (f) { sumar(f.token); });
        producto('ct-c').tokens.forEach(sumar);
        producto('ct-r').tokens.forEach(sumar);
        return tokens;
    }

    function elegidoBorrador() {
        if (estado.tipo === 'carrusel') { return (estado.carrusel.diapositivas[0] || {}).token || ''; }
        if (estado.reel.modo === 'fotos') { return (estado.reel.fotos[0] || {}).token || ''; }
        return estado.reel.video || estado.reel.cuadro || '';
    }

    function hayAlgo() {
        return Boolean(idea().trim() || tokensBorrador().length || estado.carrusel.diapositivas.some(function (d) { return d.titulo; }) ||
            $('[data-ct-r-campo="titulo_arte"]').value.trim());
    }

    function guardarBorrador(alSalir) {
        porGuardar = false;
        if (!estado.tipo || estado.restaurando || !hayAlgo()) { return; }
        if (respaldo && respaldo.ocupado()) { return; }
        var datos = instantanea();
        var sello = respaldo ? respaldo.sello() : 0;
        datos.sello_local = sello;
        var antes = estado.borrador;
        var envio = {action: 'guardar_borrador', borrador: antes, datos: JSON.stringify(datos),
            tokens: JSON.stringify(tokensBorrador()), elegido: elegidoBorrador()};
        if (respaldo) { respaldo.anotar('ct', sello, envio, String(idea() || '').replace(/\s+/g, ' ').trim()); }
        if (alSalir === true && !antes) { return; }
        var aviso = raiz.querySelector('[data-ci-guardado]');
        if (aviso) { aviso.textContent = 'Guardando…'; }
        pedirJson(envio, alSalir).then(function (json) {
            if (json.error || !json.borrador) {
                porGuardar = true;
                if (aviso) { aviso.textContent = json.message || 'No se pudo guardar el borrador.'; }
                return;
            }
            if (respaldo) { respaldo.confirmar('ct', sello, antes, String(json.borrador)); }
            estado.borrador = String(json.borrador);
            if (window.history && window.history.replaceState) {
                var direccion = new URL(window.location.href);
                direccion.searchParams.delete('vista');
                direccion.searchParams.delete('filtro');
                direccion.searchParams.set('borrador', estado.borrador);
                window.history.replaceState(null, '', direccion.pathname + direccion.search);
            }
            var ahora = new Date();
            if (aviso) {
                aviso.textContent = 'Borrador guardado ' + String(ahora.getHours()).padStart(2, '0') + ':' +
                    String(ahora.getMinutes()).padStart(2, '0');
            }
        }).catch(function () {
            porGuardar = true;
            if (aviso) { aviso.textContent = 'No se pudo guardar el borrador.'; }
        });
    }

    function guardarAlSalir() {
        if (!porGuardar) { return; }
        clearTimeout(temporizadorBorrador);
        guardarBorrador(true);
    }

    function programarGuardado() {
        if (estado.restaurando) { return; }
        porGuardar = true;
        clearTimeout(temporizadorBorrador);
        temporizadorBorrador = setTimeout(guardarBorrador, ESPERA_BORRADOR);
    }

    function guardarYa() {
        clearTimeout(temporizadorBorrador);
        guardarBorrador();
    }

    function restaurar() {
        var guardado = leerJson(raiz.dataset.ciBorrador);
        var datos = guardado.datos || {};
        if (!guardado.id || TIPOS.indexOf(datos.tipo) === -1) { return false; }
        estado.restaurando = true;
        estado.borrador = String(guardado.id);
        estado.consumos = Array.isArray(datos.consumos) ? datos.consumos.slice() : [];
        var disponibles = {};
        (guardado.imagenes || []).forEach(function (imagen) { disponibles[imagen.token] = imagen; });
        var carrusel = datos.carrusel || {};
        $('[data-ct-c-idea]').value = carrusel.idea || '';
        if (carrusel.cantidad) { $('[data-ct-c-cantidad]').value = carrusel.cantidad; }
        if (carrusel.estilo) { $('[data-ct-c-estilo]').value = carrusel.estilo; }
        ponerDiseno('c', carrusel.diseno);
        estado.carrusel.diapositivas = (carrusel.diapositivas || []).slice(0, MAXIMO).map(function (d) {
            var imagen = disponibles[d.token];
            return nuevaDiapositiva({token: imagen ? d.token : '', url: imagen ? imagen.url : '', titulo: d.titulo,
                texto: d.texto, boton: d.boton, precio: d.precio, escena: d.escena, diseno: d.diseno});
        });
        estado.carrusel.elegida = Math.min(parseInt(carrusel.elegida, 10) || 0, Math.max(0, estado.carrusel.diapositivas.length - 1));
        var reel = datos.reel || {};
        $('[data-ct-r-idea]').value = reel.idea || '';
        Object.keys(reel.campos || {}).forEach(function (campo) {
            var control = $('[data-ct-r-campo="' + campo + '"]');
            if (control && typeof reel.campos[campo] === 'string') { control.value = reel.campos[campo]; }
        });
        ponerDiseno('r', reel.diseno);
        if (reel.hasta !== undefined) { $('[data-ct-r-hasta]').value = reel.hasta; }
        if (reel.estilo) { $('[data-ct-r-estilo]').value = reel.estilo; }
        if (reel.segundos) { $('[data-ct-r-segundos]').value = reel.segundos; }
        var video = disponibles[reel.video];
        estado.reel.video = video ? reel.video : '';
        estado.reel.videoUrl = video ? video.video || '' : '';
        var cuadro = disponibles[reel.cuadro];
        estado.reel.cuadro = cuadro ? reel.cuadro : '';
        estado.reel.cuadroUrl = cuadro ? cuadro.url : '';
        estado.reel.cuadroPropio = Boolean(cuadro && reel.cuadro_propio);
        var primer = $('input[name="ct_r_primer"][value="' + (reel.primer === 'mia' ? 'mia' : 'ia') + '"]');
        if (primer) { primer.checked = true; }
        estado.reel.fotos = (reel.fotos || []).filter(function (token) { return disponibles[token]; }).map(function (token) {
            return {token: token, url: disponibles[token].url};
        });
        estado.reel.tarea = reel.tarea && reel.tarea.id ? {id: String(reel.tarea.id), segundos: reel.tarea.segundos || 0} : null;
        if (window.CIReferencias && window.CIReferencias.restaurar) { window.CIReferencias.restaurar(datos.referencias || {}, disponibles, guardado.musicas || {}); }
        $('[data-ct-copy]').value = datos.copy || '';
        $('[data-ct-hashtags]').value = datos.hashtags || '';
        if (datos.fecha) { $('[data-ct-fecha]').value = datos.fecha; }
        var cuentas = (datos.cuentas || []).map(String);
        $$('[data-ct-cuenta]').forEach(function (cuenta) { cuenta.checked = cuentas.indexOf(cuenta.value) !== -1; });
        var radio = raiz.querySelector('input[name="ci_tipo"][value="' + datos.tipo + '"]');
        if (radio) {
            radio.checked = true;
            radio.dispatchEvent(new Event('change', {bubbles: true}));
        }
        modoReel(reel.modo === 'ia' || reel.modo === 'fotos' ? reel.modo : 'video');
        segunTipo();
        todasLasPrevias();
        capa();
        if (estado.reel.tarea) { sondear(); }
        if (datos.aviso_generacion) { texto('[data-ct-r-estado]', datos.aviso_generacion); }
        estado.restaurando = false;
        actualizarCosto();
        var aviso = raiz.querySelector('[data-ci-guardado]');
        if (aviso) { aviso.textContent = 'Borrador recuperado'; }
        return true;
    }

    caja.addEventListener('click', function (evento) {
        evento.stopPropagation();
        var boton = evento.target.closest('button');
        if (!boton || !caja.contains(boton) || boton.disabled) { return; }
        if (boton.hasAttribute('data-ct-c-proponer')) { proponer(boton); }
        else if (boton.hasAttribute('data-ct-c-mano')) { aMano(); }
        else if (boton.hasAttribute('data-ct-c-todas')) { generarTodas(boton); }
        else if (boton.hasAttribute('data-ct-c-generar')) { generarUna(boton); }
        else if (boton.dataset.ctCElegir !== undefined) {
            estado.carrusel.elegida = parseInt(boton.dataset.ctCElegir, 10) || 0;
            texto('[data-ct-c-estado-una]', '');
            pintarCarrusel();
        }
        else if (boton.hasAttribute('data-ct-c-agregar')) { agregarDiapositiva(); }
        else if (boton.hasAttribute('data-ct-c-aplicar')) { aplicarATodas(); }
        else if (boton.dataset.ctCMover) { moverDiapositiva(parseInt(boton.dataset.ctCMover, 10)); }
        else if (boton.hasAttribute('data-ct-c-quitar')) { quitarDiapositiva(); }
        else if (boton.dataset.ctIr) { irPaso(boton.dataset.ctIr); }
        else if (boton.dataset.ctRModo) { modoReel(boton.dataset.ctRModo); capa(); programarGuardado(); }
        else if (boton.hasAttribute('data-ct-r-textos')) { textosReel(boton); }
        else if (boton.hasAttribute('data-ct-r-generar')) { generarReel(boton); }
        else if (boton.hasAttribute('data-ct-r-animar')) { boton.disabled = true; animar(boton); }
        else if (boton.dataset.ctRQuitarFoto !== undefined) {
            estado.reel.fotos.splice(parseInt(boton.dataset.ctRQuitarFoto, 10) || 0, 1);
            pintarReel();
            guardarYa();
        }
        else if (boton.hasAttribute('data-ct-enviar')) { enviar(boton); }
        else if (boton.hasAttribute('data-ct-descargar')) { if (estado.tipo === 'reel') { descargarReel(''); } else { descargarDiapositivas(boton); } }
        else if (boton.hasAttribute('data-ct-editar')) { editarReel(boton); }
        else if (boton.dataset.ctReelFormato) { descargarReel(boton.dataset.ctReelFormato); }
    });

    caja.addEventListener('input', function (evento) {
        evento.stopPropagation();
        var campo = evento.target;
        if (campo.dataset.ctCCampo) {
            var diapositiva = elegida();
            if (diapositiva) {
                diapositiva[campo.dataset.ctCCampo] = campo.value;
                if (campo.dataset.ctCCampo !== 'escena') { programarPrevia(); }
            }
        } else if (campo.dataset.ctRCampo) {
            if (['titulo_arte', 'subtitulo', 'boton'].indexOf(campo.dataset.ctRCampo) !== -1) { capa(); }
        }
        if (estado.paso === 'publicar') { pintarResumen(); }
        programarGuardado();
    });

    caja.addEventListener('change', function (evento) {
        evento.stopPropagation();
        var campo = evento.target;
        if (campo.hasAttribute('data-ct-c-foto')) { subirFoto(campo); return; }
        if (campo.hasAttribute('data-ct-r-video')) { subirVideo(campo); return; }
        if (campo.hasAttribute('data-ct-r-fotos')) { subirFotos(campo); return; }
        if (campo.hasAttribute('data-ct-r-foto-cuadro')) { subirCuadroReel(campo); return; }
        if (campo.dataset.ctCDiseno) {
            if (campo.dataset.ctCDiseno === 'posicion') {
                cambiarTodas(function (propio) {
                    if (!propio.libre) { return false; }
                    propio.libre = null;
                    return true;
                });
            } else if (campo.dataset.ctCDiseno === 'logo') {
                cambiarTodas(function (propio) {
                    if (!propio.libre || !propio.libre.logo) { return false; }
                    window.CrearIAEditor.logoEnEsquina(propio.libre, campo.value);
                    return true;
                });
            }
            todasLasPrevias();
        } else if (campo.dataset.ctRDiseno) {
            capa();
        } else if (campo.hasAttribute('data-ct-r-segundos') || campo.name === 'ct_r_primer') {
            pintarReel();
        } else if (campo.dataset.ctCuenta) {
            pintarRedes();
        }
        if (estado.paso === 'publicar') { pintarResumen(); }
        programarGuardado();
    });

    $$('[data-ct-soltar]').forEach(function (zona) {
        ['dragenter', 'dragover'].forEach(function (tipo) {
            zona.addEventListener(tipo, function (evento) {
                evento.preventDefault();
                zona.classList.add('ct-soltar-activa');
            });
        });
        ['dragleave', 'drop'].forEach(function (tipo) {
            zona.addEventListener(tipo, function () { zona.classList.remove('ct-soltar-activa'); });
        });
        zona.addEventListener('drop', function (evento) {
            evento.preventDefault();
            var entrada = document.getElementById(zona.htmlFor);
            if (entrada && evento.dataTransfer && evento.dataTransfer.files.length) {
                entrada.files = evento.dataTransfer.files;
                entrada.dispatchEvent(new Event('change', {bubbles: true}));
            }
        });
    });

    raiz.addEventListener('change', function (evento) {
        if (evento.target.name === 'ci_tipo') { segunTipo(); }
    });

    raiz.addEventListener('ci-referencias', function (evento) {
        if (evento.detail && String(evento.detail.clave).indexOf('ct-') === 0) { programarGuardado(); }
    });

    function cambiarImagenDiapositiva(boton, pedido) {
        var diapositiva = estado.carrusel.cargada;
        if (!diapositiva || !diapositiva.token) { return; }
        boton.disabled = true;
        editor.texto('[data-ci-ia-estado]', '');
        var carga = cargando(boton, 'La IA está cambiando la imagen de esta diapositiva…', 'Puede tardar hasta un minuto. No cierres esta página.');
        pedirJson({action: 'ia_cambiar_imagen', imagen_ia: diapositiva.token, pedido: pedido, escena: escenaDe(diapositiva),
            estilo: $('[data-ct-c-estilo]').value, posicion: diseno('c').posicion, tipo: 'publicacion'}).then(function (json) {
            if (json.error) { editor.texto('[data-ci-ia-estado]', json.message); return; }
            if (!json.imagen || !json.imagen.token) { editor.texto('[data-ci-ia-estado]', 'No llegó ninguna imagen. Inténtalo de nuevo.'); return; }
            if (estado.carrusel.cargada === diapositiva) { editor.guardarDeshacer(true); }
            diapositiva.token = json.imagen.token;
            diapositiva.url = json.imagen.url;
            diapositiva.firma = '';
            pintarCarrusel();
            encolarPrevia([estado.carrusel.diapositivas.indexOf(diapositiva)]);
            guardarYa();
            editor.texto('[data-ci-ia-estado]', 'Listo: la diapositiva tiene la imagen nueva. «Deshacer» vuelve a la anterior.');
            editor.pintarBarra();
        }).catch(function () {
            editor.texto('[data-ci-ia-estado]', 'No se pudo cambiar la imagen. Inténtalo de nuevo.');
        }).then(function () {
            carga.cerrar();
            boton.disabled = false;
        });
    }

    function montarEditor() {
        var zona = $('[data-ct-c-editor-arte]');
        if (!zona || !window.CrearIAEditor) { return; }
        editor = window.CrearIAEditor.montar(zona, {
            defecto: leerJson(raiz.dataset.ciLibreDefecto),
            ambito: $('[data-ct-panel="carrusel"]'),
            esVideo: function () { return false; },
            conMedio: function () { return Boolean(estado.carrusel.cargada && estado.carrusel.cargada.token); },
            nombreLienzo: function () { return 'Diapositiva ' + (estado.carrusel.elegida + 1) + ' · 4:5'; },
            zoom: function () { return estado.carrusel.cargada ? estado.carrusel.cargada.diseno.zoom : 1; },
            ponerZoom: function (valor) {
                if (estado.carrusel.cargada) { estado.carrusel.cargada.diseno.zoom = parseFloat(valor) || 1; }
            },
            componer: function () {
                sincronizar();
                programarPrevia();
                programarGuardado();
            },
            textoDe: function (clave) {
                var diapositiva = estado.carrusel.cargada;
                return diapositiva && CAMPO_DIAPOSITIVA[clave] ? diapositiva[CAMPO_DIAPOSITIVA[clave]] || '' : '';
            },
            largoTexto: function (clave) {
                var control = $('[data-ct-c-campo="' + CAMPO_DIAPOSITIVA[clave] + '"]');
                return control && control.maxLength > 0 ? control.maxLength : 120;
            },
            ponerTexto: function (clave, valor) {
                var diapositiva = estado.carrusel.cargada;
                var campo = CAMPO_DIAPOSITIVA[clave];
                if (!diapositiva || !campo) { return; }
                diapositiva[campo] = valor;
                var control = $('[data-ct-c-campo="' + campo + '"]');
                if (control) { control.value = valor; }
                programarPrevia();
                programarGuardado();
            },
            leerGlobal: function (nombre) {
                var control = $('[data-ct-c-diseno="' + nombre + '"]');
                return control ? control.value : '';
            },
            ponerGlobal: function (nombre, valor) {
                var control = $('[data-ct-c-diseno="' + nombre + '"]');
                if (!control || control.value === valor) { return; }
                control.value = valor;
                control.dispatchEvent(new Event('change', {bubbles: true}));
            },
            idea: function () { return $('[data-ct-c-idea]').value; },
            pedirJson: pedirJson,
            guardarYa: guardarYa,
            instantanea: function () {
                var diapositiva = estado.carrusel.cargada || {};
                return {token: diapositiva.token || '', url: diapositiva.url || '', titulo: diapositiva.titulo || '',
                    texto: diapositiva.texto || '', boton: diapositiva.boton || '', precio: diapositiva.precio || ''};
            },
            restaurar: function (previo) {
                var diapositiva = estado.carrusel.cargada;
                if (!diapositiva) { return; }
                ['titulo', 'texto', 'boton', 'precio'].forEach(function (campo) {
                    if (typeof previo[campo] === 'string') { diapositiva[campo] = previo[campo]; }
                });
                if (previo.token && previo.token !== diapositiva.token) {
                    diapositiva.token = previo.token;
                    diapositiva.url = previo.url || diapositiva.url;
                    diapositiva.firma = '';
                }
                pintarCarrusel();
                guardarYa();
            },
            iaImagen: cambiarImagenDiapositiva,
            subir: function () { $('[data-ct-c-foto]').click(); },
            ampliar: function () { if (window.CrearIAAmpliar && window.CrearIAAmpliar.carrusel) { window.CrearIAAmpliar.carrusel(); } }
        });
    }

    montarEditor();
    if (!restaurar()) { segunTipo(); }
    if (respaldo) { respaldo.alSalir(guardarAlSalir); }
    window.CTVideoProducto = {
        ocupado: function () { return Boolean(estado.reel.tarea); },
        borrador: function () { return estado.borrador; },
        tipo: function () { return 'reel'; },
        iniciar: function (json) {
            estado.reel.tarea = {id: String(json.id), segundos: json.segundos};
            estado.reel.modo = 'ia';
            if (json.borrador) { estado.borrador = String(json.borrador); }
            texto('[data-ct-r-progreso-texto]', 'Generando tu clip de ' + json.segundos + ' s con IA… Tarda unos minutos.');
            pintarReel();
            guardarYa();
            temporizadorSondeo = setTimeout(sondear, ESPERA_SONDEO);
        }
    };
})();
