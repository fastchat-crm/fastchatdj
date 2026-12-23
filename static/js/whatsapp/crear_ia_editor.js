(function () {
    'use strict';

    var ELEMENTOS = ['titulo', 'subtitulo', 'boton', 'precio', 'logo'];
    var NOMBRES = {titulo: 'Título', subtitulo: 'Subtítulo', boton: 'Botón', precio: 'Precio', logo: 'Logo'};
    var TEXTOS_ALINEABLES = ['titulo', 'subtitulo', 'logo'];
    var CON_COLOR = ['titulo', 'subtitulo', 'boton', 'precio'];
    var CON_PLACA = ['titulo', 'subtitulo', 'precio'];
    var CON_NEGRITA = ['titulo', 'subtitulo'];
    var CAMPO_DE = {titulo: 'titulo_arte', subtitulo: 'subtitulo', boton: 'boton', precio: 'precio'};
    var NOMBRES_ALINEAR = {left: 'Alineado a la izquierda', center: 'Centrado', right: 'Alineado a la derecha'};
    var ICONOS_CAPA = {titulo: 'fa-heading', subtitulo: 'fa-align-left', boton: 'fa-hand-pointer', precio: 'fa-tag',
        logo: 'fa-copyright', foto: 'fa-image'};
    var ESQUINAS_LOGO = {sup_izq: [0, 0], sup_der: [1, 0], inf_izq: [0, 1], inf_centro: [0.5, 1], inf_der: [1, 1]};
    var MINIMO = 0.03;
    var MAX_DESHACER = 30;
    var ANCHO_ARTE = 1080;
    var MARGEN_SEGURO = 0.065;
    var IMAN = 6;
    var PULSACION_LARGA = 500;
    var ZOOM_PARA_MOVER = 1.15;

    function leerJson(texto) {
        try {
            var datos = JSON.parse(texto || '{}');
            return datos && typeof datos === 'object' ? datos : {};
        } catch (error) {
            return {};
        }
    }

    function leerJsonNulo(texto) {
        try {
            var datos = JSON.parse(texto || 'null');
            return datos && typeof datos === 'object' ? datos : null;
        } catch (error) {
            return null;
        }
    }

    function redondear(valor) {
        return Math.round(valor * 10000) / 10000;
    }

    function acotar(caja) {
        caja.w = Math.min(Math.max(caja.w, MINIMO), 1);
        caja.h = Math.min(Math.max(caja.h, MINIMO), 1);
        caja.x = Math.min(Math.max(caja.x, 0), 1 - caja.w);
        caja.y = Math.min(Math.max(caja.y, 0), 1 - caja.h);
        ['x', 'y', 'w', 'h'].forEach(function (lado) { caja[lado] = redondear(caja[lado]); });
        return caja;
    }

    function copiaCaja(caja, clave) {
        var copia = {x: Number(caja.x) || 0, y: Number(caja.y) || 0, w: Number(caja.w) || MINIMO, h: Number(caja.h) || MINIMO,
            alinear: caja.alinear || (clave === 'logo' ? 'right' : 'left'), oculto: caja.oculto === true};
        if (caja.color) { copia.color = caja.color; }
        if (caja.fondo) { copia.fondo = caja.fondo; }
        if (caja.placa) { copia.placa = caja.placa; }
        if (caja.sombra && caja.sombra !== 'auto') { copia.sombra = caja.sombra; }
        if (Number(caja.opacidad) >= 20 && Number(caja.opacidad) < 100) { copia.opacidad = Math.round(Number(caja.opacidad)); }
        if (typeof caja.negrita === 'boolean') { copia.negrita = caja.negrita; }
        if (typeof caja.orden === 'number') { copia.orden = caja.orden; }
        return copia;
    }

    function copiaLibre(libre) {
        if (!libre || typeof libre !== 'object') { return null; }
        var copia = {};
        Object.keys(libre).forEach(function (clave) {
            if (ELEMENTOS.indexOf(clave) !== -1 && libre[clave] && typeof libre[clave] === 'object') {
                copia[clave] = copiaCaja(libre[clave], clave);
            }
        });
        return copia;
    }

    function escalar(caja, factor) {
        var cx = caja.x + caja.w / 2;
        var cy = caja.y + caja.h / 2;
        caja.w *= factor;
        caja.h *= factor;
        caja.x = cx - caja.w / 2;
        caja.y = cy - caja.h / 2;
    }

    function logoEnEsquina(libre, valor) {
        if (!libre || !libre.logo || valor === 'ninguno') { return; }
        var esquina = ESQUINAS_LOGO[valor];
        if (!esquina) { return; }
        var caja = libre.logo;
        caja.x = esquina[0] === 0.5 ? (1 - caja.w) / 2 : esquina[0] ? 1 - MARGEN_SEGURO - caja.w : MARGEN_SEGURO;
        caja.y = esquina[1] ? 1 - MARGEN_SEGURO - caja.h : MARGEN_SEGURO;
        caja.alinear = esquina[0] === 0.5 ? 'center' : esquina[0] ? 'right' : 'left';
        caja.oculto = false;
        acotar(caja);
    }

    function instantanea(libre, encuadre, zoom, extra) {
        var datos = {libre: libre || null, encuadre: encuadre || null, zoom: String(zoom || 1)};
        if (extra !== undefined) { datos.extra = extra; }
        return JSON.stringify(datos);
    }

    function lista(valor) {
        return Array.isArray(valor) ? valor : [];
    }

    function nombresDe(claves) {
        return claves.map(function (clave) { return (NOMBRES[clave] || clave).toLowerCase(); }).join(' y ');
    }

    function montar(raiz, opciones) {
        var o = opciones || {};
        var estado = {cajas: {}, cajasAuto: {}, libre: null, encuadre: null, elegido: '', grupo: [], tocarVarios: false, deshacer: [],
            destinoColor: 'color', pocoContraste: [], escalaVista: 'ajustar'};
        var ia = {modo: '', elemento: '', campo: '', propuesta: '', video: null};
        var menu = {clave: '', tactil: false, desde: 0, grupo: false};
        var POSICIONES_GRUPO = {izquierda: ['x', 0], centro: ['x', 0.5], derecha: ['x', 1], arriba: ['y', 0], medio: ['y', 0.5], abajo: ['y', 1]};
        var arrastre = null;
        var edicionTexto = null;
        var punteroTactil = false;
        var DEFECTO = o.defecto || {};
        var ambito = o.ambito || raiz;

        function $(selector, base) { return (base || raiz).querySelector(selector); }
        function $$(selector, base) { return Array.prototype.slice.call((base || raiz).querySelectorAll(selector)); }

        function texto(selector, valor) {
            var nodo = $(selector);
            if (nodo) { nodo.textContent = valor || ''; }
        }

        function llamar(nombre) {
            var funcion = o[nombre];
            return typeof funcion === 'function' ? funcion.apply(null, Array.prototype.slice.call(arguments, 1)) : undefined;
        }

        function esVideo() { return Boolean(llamar('esVideo')); }
        function conMedio() { return Boolean(llamar('conMedio')); }
        function componer() { llamar('componer'); }

        function zoom() {
            var valor = parseFloat(llamar('zoom'));
            return valor > 0 ? valor : 1;
        }

        function ponerZoom(valor) { llamar('ponerZoom', valor); }

        function textoDe(clave) {
            var valor = llamar('textoDe', clave);
            return typeof valor === 'string' ? valor : '';
        }

        function activo() {
            var valor = llamar('activo');
            return valor === undefined ? raiz.offsetParent !== null : Boolean(valor);
        }

        function foto(conExtra) {
            return instantanea(estado.libre, estado.encuadre, zoom(), conExtra ? llamar('instantanea') || null : undefined);
        }

        function avisoArte(resultado) {
            var caja = $('[data-ci-aviso-arte]');
            if (!caja) { return; }
            var quitados = lista(resultado.quitados);
            var partes = [];
            if (quitados.indexOf('subtitulo') !== -1) { partes.push('el subtítulo'); }
            if (quitados.indexOf('boton') !== -1) { partes.push('el botón'); }
            var mensaje = partes.length ? 'No cupo ' + partes.join(' ni ') + ' en este arte: acórtalo o déjalo en el copy.' : '';
            if (resultado.sobra) { mensaje += (mensaje ? ' ' : '') + 'Del título no cupo «' + resultado.sobra + '»: acórtalo.'; }
            var desborda = lista(resultado.desborda);
            if (desborda.length) {
                mensaje += (mensaje ? ' ' : '') + 'No entra todo el texto de ' + nombresDe(desborda) + ' en su caja: agrándala o acorta el texto.';
            }
            var inseguros = lista(resultado.inseguros);
            if (inseguros.length) {
                mensaje += (mensaje ? ' ' : '') + 'Ojo: ' + nombresDe(inseguros) + ' queda donde la red pone sus botones y puede taparse' +
                    (o.textoZonas ? ' (' + o.textoZonas + ')' : '') + '.';
            }
            caja.textContent = mensaje;
            caja.hidden = !mensaje;
        }

        function recibirCajas(cajas) {
            estado.cajas = cajas && typeof cajas === 'object' ? cajas : {};
            if (!estado.libre) {
                estado.cajasAuto = {};
                Object.keys(estado.cajas).forEach(function (clave) { estado.cajasAuto[clave] = copiaCaja(estado.cajas[clave], clave); });
            }
            if (estado.libre) {
                Object.keys(estado.cajas).forEach(function (clave) {
                    if (!estado.libre[clave]) { estado.libre[clave] = copiaCaja(estado.cajas[clave], clave); }
                });
            }
            if (estado.elegido && estado.elegido !== 'foto' && !cajaDe(estado.elegido)) { estado.elegido = ''; }
            estado.grupo = estado.grupo.filter(function (clave) { return Boolean(cajaDe(clave)); });
            if (estado.grupo.length < 2) { estado.grupo = []; }
            if (estado.grupo.length && estado.grupo.indexOf(estado.elegido) === -1) { estado.elegido = estado.grupo[estado.grupo.length - 1]; }
            pintarCajas();
        }

        function recibir(resultado) {
            resultado = resultado || {};
            estado.pocoContraste = lista(resultado.pocoContraste);
            recibirCajas(resultado.cajas);
            avisoArte(resultado);
        }

        function cajaDe(clave) {
            if (estado.libre && estado.libre[clave]) { return estado.libre[clave]; }
            return estado.cajas[clave] || null;
        }

        function esGrupo() {
            return estado.grupo.length > 1;
        }

        function seleccion() {
            if (esGrupo()) { return estado.grupo.slice(); }
            return estado.elegido && estado.elegido !== 'foto' && cajaDe(estado.elegido) ? [estado.elegido] : [];
        }

        function enSeleccion(clave) {
            return esGrupo() ? estado.grupo.indexOf(clave) !== -1 : clave === estado.elegido;
        }

        function marcoDe(cajas) {
            var marco = {x: 1, y: 1, fx: 0, fy: 0};
            cajas.forEach(function (caja) {
                marco.x = Math.min(marco.x, caja.x);
                marco.y = Math.min(marco.y, caja.y);
                marco.fx = Math.max(marco.fx, caja.x + caja.w);
                marco.fy = Math.max(marco.fy, caja.y + caja.h);
            });
            return {x: marco.x, y: marco.y, w: Math.max(marco.fx - marco.x, 0), h: Math.max(marco.fy - marco.y, 0)};
        }

        function todosOcultos() {
            var claves = seleccion();
            return claves.length > 0 && claves.every(function (clave) { return cajaDe(clave).oculto; });
        }

        function presentes() {
            return ELEMENTOS.filter(function (clave) { return Boolean(estado.cajas[clave] || (estado.libre && estado.libre[clave])); });
        }

        function ordenDe(clave) {
            var caja = cajaDe(clave);
            return caja && typeof caja.orden === 'number' ? caja.orden : ELEMENTOS.indexOf(clave);
        }

        function porOrden() {
            return presentes().sort(function (a, b) {
                return (ordenDe(a) - ordenDe(b)) || (ELEMENTOS.indexOf(a) - ELEMENTOS.indexOf(b));
            });
        }

        function esNegrita(clave, caja) {
            return caja && typeof caja.negrita === 'boolean' ? caja.negrita : clave === 'titulo';
        }

        function medioVisible() {
            var video = $('[data-ci-video-caja]');
            if (video && !video.hidden) { return video; }
            var previa = $('[data-ci-previa]');
            return previa && previa.getAttribute('src') && !previa.hidden ? previa : null;
        }

        function ubicar(nodo, caja) {
            nodo.style.left = (caja.x * 100) + '%';
            nodo.style.top = (caja.y * 100) + '%';
            nodo.style.width = (caja.w * 100) + '%';
            nodo.style.height = (caja.h * 100) + '%';
        }

        function pintarCajas() {
            var capaEdicion = $('[data-ci-edicion]');
            var medio = medioVisible();
            var claves = porOrden();
            if (!capaEdicion || arrastre) { return; }
            if (!medio || !medio.offsetWidth || !claves.length) {
                capaEdicion.hidden = true;
                pintarBarra();
                return;
            }
            var conFoco = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.ciElemento : '';
            capaEdicion.hidden = false;
            capaEdicion.style.left = medio.offsetLeft + 'px';
            capaEdicion.style.top = medio.offsetTop + 'px';
            capaEdicion.style.width = medio.offsetWidth + 'px';
            capaEdicion.style.height = medio.offsetHeight + 'px';
            capaEdicion.textContent = '';
            capaEdicion.classList.toggle('ci-edicion-grupo', esGrupo());
            claves.forEach(function (clave) {
                var caja = cajaDe(clave);
                var nodo = document.createElement('div');
                nodo.className = 'ci-caja' + (CAMPO_DE[clave] ? ' ci-caja-texto' : '') + (caja.oculto ? ' ci-caja-oculta' : '') +
                    (enSeleccion(clave) ? ' ci-caja-elegida' : '');
                nodo.dataset.ciElemento = clave;
                nodo.tabIndex = 0;
                nodo.setAttribute('role', 'button');
                nodo.setAttribute('aria-pressed', enSeleccion(clave) ? 'true' : 'false');
                nodo.setAttribute('aria-label', NOMBRES[clave] + (caja.oculto ? ' (oculto)' : '') + ': arrastra para moverlo, flechas para afinar, Supr para ocultarlo, Ctrl+clic o Ctrl+Enter para elegir varios y clic derecho o Mayús+F10 para más opciones');
                var nombre = document.createElement('span');
                nombre.className = 'ci-caja-nombre';
                nombre.textContent = NOMBRES[clave] + (caja.oculto ? ' · oculto' : '');
                nodo.appendChild(nombre);
                ['nw', 'ne', 'sw', 'se'].forEach(function (esquina) {
                    var asa = document.createElement('span');
                    asa.className = 'ci-asa ci-asa-' + esquina;
                    asa.dataset.ciAsa = esquina;
                    asa.setAttribute('aria-hidden', 'true');
                    nodo.appendChild(asa);
                });
                ubicar(nodo, caja);
                capaEdicion.appendChild(nodo);
                if (conFoco === clave && raiz.contains(document.activeElement)) { nodo.focus({preventScroll: true}); }
            });
            pintarBarra();
        }

        function pintarBarra() {
            if (!$('[data-ci-barra-nombre]')) { return; }
            var grupo = esGrupo();
            var elegido = grupo ? '' : estado.elegido === 'foto' ? (conMedio() ? 'foto' : '') : (estado.elegido && cajaDe(estado.elegido) ? estado.elegido : '');
            var caja = elegido && elegido !== 'foto' ? cajaDe(elegido) : null;
            var esTexto = Boolean(CAMPO_DE[elegido]);
            var nombre = llamar('nombreLienzo') || 'Arte';
            if (elegido === 'foto') {
                nombre = esVideo() ? 'Video' : 'Foto';
            } else if (caja) {
                nombre = NOMBRES[elegido] + (caja.oculto ? ' · oculto' : '');
            }
            var chip = $('[data-ci-barra-nombre]');
            chip.textContent = grupo ? estado.grupo.length + ' elementos' : nombre;
            chip.title = grupo ? 'Ctrl+clic para sumar o quitar elementos · Esc para soltarlos'
                : elegido === 'foto' && !esVideo() ? 'Arrastra la foto para reencuadrarla'
                    : caja ? 'Ctrl+clic para elegir varios' : 'Toca un texto, el logo o la foto para editarlo · Ctrl+clic para elegir varios';
            chip.classList.toggle('ci-barra-nombre-elemento', Boolean(caja));
            $('[data-ci-barra-lienzo]').hidden = Boolean(elegido) || grupo;
            $('[data-ci-barra-varios]').hidden = !grupo;
            $$('[data-ci-espejo-radio]').forEach(function (selector) {
                var valor = llamar('leerGlobal', selector.dataset.ciEspejoRadio);
                if (valor) { selector.value = valor; }
            });
            $('[data-ci-barra-elemento]').hidden = !caja;
            var negrita = $('[data-ci-accion="negrita"]');
            negrita.hidden = CON_NEGRITA.indexOf(elegido) === -1;
            negrita.setAttribute('aria-pressed', caja && esNegrita(elegido, caja) ? 'true' : 'false');
            $('[data-ci-barra-alinear]').hidden = TEXTOS_ALINEABLES.indexOf(elegido) === -1;
            var alineacion = (caja && caja.alinear) || 'left';
            var cicloAlinear = $('[data-ci-accion="alinear-ciclo"]');
            cicloAlinear.firstElementChild.className = 'fa fa-align-' + alineacion;
            cicloAlinear.title = NOMBRES_ALINEAR[alineacion] + ' · clic para cambiar';
            cicloAlinear.setAttribute('aria-label', NOMBRES_ALINEAR[alineacion] + ', clic para cambiar');
            var ocultar = $('[data-ci-accion="ocultar"]');
            var oculto = grupo ? todosOcultos() : Boolean(caja && caja.oculto);
            ocultar.setAttribute('aria-label', (oculto ? 'Mostrar' : 'Ocultar') + (grupo ? ' los ' + estado.grupo.length : ''));
            ocultar.title = oculto ? 'Mostrar' : 'Ocultar (Supr)';
            ocultar.firstElementChild.className = 'fa ' + (oculto ? 'fa-eye' : 'fa-eye-slash');
            $('[data-ci-barra-ocultar]').hidden = !caja && !grupo;
            var conColor = CON_COLOR.indexOf(elegido) !== -1;
            $('[data-ci-barra-color]').hidden = !conColor;
            $('[data-ci-barra-destino]').hidden = elegido !== 'boton';
            var campo = elegido === 'boton' ? estado.destinoColor : 'color';
            $$('[data-ci-accion="destino"]').forEach(function (boton) {
                boton.setAttribute('aria-pressed', boton.dataset.ciValor === estado.destinoColor ? 'true' : 'false');
            });
            $$('[data-ci-accion="color"]').forEach(function (boton) {
                boton.setAttribute('aria-pressed', ((caja && caja[campo]) || '') === boton.dataset.ciValor ? 'true' : 'false');
            });
            var pocoContraste = conColor && estado.pocoContraste.indexOf(elegido) !== -1;
            $('[data-ci-barra-aviso]').hidden = !pocoContraste;
            pintarColorActual(caja ? caja[campo] || '' : '', pocoContraste);
            if (!conColor) { cerrarColor(); }
            $('[data-ci-barra-placa]').hidden = CON_PLACA.indexOf(elegido) === -1;
            $('[data-ci-barra-placa-elegir]').value = (caja && caja.placa) || '';
            $('[data-ci-barra-foto]').hidden = elegido !== 'foto';
            $('[data-ci-ia-abrir="texto"]').hidden = !esTexto;
            $('[data-ci-ia-abrir="imagen"]').hidden = !(elegido === 'foto' && !esVideo());
            $('[data-ci-ia-abrir="video"]').hidden = !(elegido === 'foto' && esVideo());
            $('[data-ci-barra-ia]').hidden = !(esTexto || elegido === 'foto');
            $('[data-ci-accion="deshacer"]').disabled = !estado.deshacer.length;
            $('[data-ci-accion="opciones"]').hidden = !elegido && !grupo;
            $('[data-ci-accion="automatico"]').hidden = !estado.libre || Boolean(elegido) || grupo;
            $('[data-ci-accion="centrar"]').hidden = !estado.encuadre;
            pintarCapas();
            pintarMenu();
        }

        function pintarColorActual(valor, aviso) {
            var actual = $('[data-ci-color-actual]');
            var muestra = valor ? $('[data-ci-accion="color"][data-ci-valor="' + valor + '"]') : null;
            actual.style.backgroundColor = muestra ? muestra.dataset.ciMuestra : '';
            actual.textContent = muestra ? '' : 'A';
            actual.classList.toggle('ci-color-auto', !muestra);
            var boton = $('[data-ci-color-abrir]');
            boton.classList.toggle('ci-color-boton-aviso', Boolean(aviso));
            boton.title = aviso ? 'Color · se lee poco sobre lo que tiene debajo' : 'Color';
        }

        function abrirColor(x, y) {
            var pop = $('[data-ci-color-pop]');
            if (CON_COLOR.indexOf(estado.elegido) === -1) { return; }
            pop.hidden = false;
            pop.style.left = Math.max(8, Math.min(x, window.innerWidth - pop.offsetWidth - 8)) + 'px';
            pop.style.top = Math.max(8, Math.min(y, window.innerHeight - pop.offsetHeight - 8)) + 'px';
            $('[data-ci-color-abrir]').setAttribute('aria-expanded', 'true');
            var elegida = $('[data-ci-accion="color"][aria-pressed="true"]', pop) || $('[data-ci-accion="color"]', pop);
            if (elegida) { elegida.focus({preventScroll: true}); }
        }

        function cerrarColor() {
            var pop = $('[data-ci-color-pop]');
            if (!pop || pop.hidden) { return; }
            pop.hidden = true;
            $('[data-ci-color-abrir]').setAttribute('aria-expanded', 'false');
        }

        function puedeAmpliar() {
            return typeof o.ampliar === 'function' && Boolean(window.CrearIAAmpliar);
        }

        function pintarMenu() {
            var nodoMenu = $('[data-ci-menu]');
            if (!nodoMenu || nodoMenu.hidden) { return; }
            var grupo = menu.grupo && esGrupo();
            var clave = grupo ? '' : menu.clave;
            var caja = clave === 'foto' ? null : cajaDe(clave);
            var orden = porOrden();
            var visibles = grupo ? {frente: true, atras: true, ocultar: true, deshacer: true} : {editar: Boolean(CAMPO_DE[clave]),
                ia: Boolean(CAMPO_DE[clave]) || clave === 'foto', subir: clave === 'foto',
                reencuadrar: clave === 'foto' && !esVideo(), frente: Boolean(caja), atras: Boolean(caja), ocultar: Boolean(caja),
                restablecer: caja ? true : clave === 'foto' && !esVideo(), color: CON_COLOR.indexOf(clave) !== -1, deshacer: true,
                ampliar: clave === 'foto' && puedeAmpliar()};
            $$('[data-ci-menu-accion]', nodoMenu).forEach(function (item) {
                var accion = item.dataset.ciMenuAccion;
                item.hidden = !visibles[accion];
                item.disabled = (accion === 'deshacer' && !estado.deshacer.length) || (!grupo && (
                    ((accion === 'frente' || accion === 'atras') && orden.length < 2) ||
                    (accion === 'frente' && orden[orden.length - 1] === clave) || (accion === 'atras' && orden[0] === clave)));
            });
            var filas = grupo ? {grupo: true} : {tamano: Boolean(caja), alinear: TEXTOS_ALINEABLES.indexOf(clave) !== -1,
                placa: CON_PLACA.indexOf(clave) !== -1, sombra: CON_PLACA.indexOf(clave) !== -1,
                opacidad: CON_PLACA.indexOf(clave) !== -1};
            $$('[data-ci-menu-fila]', nodoMenu).forEach(function (fila) { fila.hidden = !filas[fila.dataset.ciMenuFila]; });
            $('[data-ci-menu-linea]').hidden = !caja && !grupo;
            nodoMenu.setAttribute('aria-label', grupo ? 'Opciones de ' + estado.grupo.length + ' elementos' : 'Opciones');
            var negrita = $('[data-ci-menu-editor="negrita"]', nodoMenu);
            negrita.hidden = CON_NEGRITA.indexOf(clave) === -1;
            negrita.setAttribute('aria-checked', caja && esNegrita(clave, caja) ? 'true' : 'false');
            $$('[data-ci-menu-editor="alinear"]', nodoMenu).forEach(function (boton) {
                boton.setAttribute('aria-checked', caja && caja.alinear === boton.dataset.ciValor ? 'true' : 'false');
            });
            $('[data-ci-menu-placa]').value = (caja && caja.placa) || '';
            $('[data-ci-menu-sombra]').value = (caja && caja.sombra) || 'auto';
            $('[data-ci-menu-opacidad]').value = (caja && caja.opacidad) || 100;
            texto('[data-ci-menu-ocultar]', (grupo ? todosOcultos() : caja && caja.oculto) ? 'Mostrar' : 'Ocultar');
            texto('[data-ci-menu-subir]', esVideo() ? 'Cambiar video' : 'Subir otra foto');
            texto('[data-ci-menu-ia]', clave === 'foto' ? (esVideo() ? 'Rehacer este video con IA…' : 'Cambiar foto con IA…') : 'Cambiar con IA…');
        }

        function filaCapa(listaCapas, clave) {
            var caja = clave === 'foto' ? null : cajaDe(clave);
            var fila = document.createElement('li');
            fila.className = 'ci-capa' + (enSeleccion(clave) ? ' ci-capa-elegida' : '') + (caja && caja.oculto ? ' ci-capa-oculta' : '');
            var elegirCapa = document.createElement('button');
            elegirCapa.type = 'button';
            elegirCapa.className = 'ci-capa-nombre';
            elegirCapa.dataset.ciCapa = clave;
            elegirCapa.setAttribute('aria-pressed', enSeleccion(clave) ? 'true' : 'false');
            if (caja) { elegirCapa.title = 'Ctrl+clic para elegir varios'; }
            var icono = document.createElement('i');
            icono.className = 'fa ' + (clave === 'foto' && esVideo() ? 'fa-video' : ICONOS_CAPA[clave]);
            icono.setAttribute('aria-hidden', 'true');
            var nombre = document.createElement('span');
            nombre.textContent = clave === 'foto' ? (esVideo() ? 'Video' : 'Foto') : NOMBRES[clave];
            var detalle = document.createElement('span');
            detalle.className = 'ci-capa-detalle';
            detalle.textContent = CAMPO_DE[clave] ? textoDe(clave) : (clave === 'foto' ? 'Fondo' : '');
            elegirCapa.appendChild(icono);
            elegirCapa.appendChild(nombre);
            elegirCapa.appendChild(detalle);
            fila.appendChild(elegirCapa);
            if (caja) {
                var ojo = document.createElement('button');
                ojo.type = 'button';
                ojo.className = 'btn btn-light btn-sm ci-capa-ojo';
                ojo.dataset.ciCapaVer = clave;
                ojo.setAttribute('aria-label', (caja.oculto ? 'Mostrar ' : 'Ocultar ') + NOMBRES[clave]);
                ojo.title = caja.oculto ? 'Mostrar' : 'Ocultar';
                var ojoIcono = document.createElement('i');
                ojoIcono.className = 'fa ' + (caja.oculto ? 'fa-eye-slash' : 'fa-eye');
                ojoIcono.setAttribute('aria-hidden', 'true');
                ojo.appendChild(ojoIcono);
                fila.appendChild(ojo);
            }
            listaCapas.appendChild(fila);
        }

        function pintarCapas() {
            var panel = $('[data-ci-capas]');
            var listaCapas = $('[data-ci-capas-lista]');
            if (!panel || panel.hidden || !listaCapas) { return; }
            listaCapas.textContent = '';
            porOrden().reverse().forEach(function (clave) { filaCapa(listaCapas, clave); });
            if (conMedio()) { filaCapa(listaCapas, 'foto'); }
        }

        function marcar() {
            var capaEdicion = $('[data-ci-edicion]');
            if (capaEdicion) { capaEdicion.classList.toggle('ci-edicion-grupo', esGrupo()); }
            $$('.ci-caja').forEach(function (nodo) {
                var activa = enSeleccion(nodo.dataset.ciElemento);
                nodo.classList.toggle('ci-caja-elegida', activa);
                nodo.setAttribute('aria-pressed', activa ? 'true' : 'false');
            });
            pintarBarra();
        }

        function elegir(clave) {
            estado.elegido = clave || '';
            estado.grupo = [];
            if (ia.modo === 'texto' && ia.elemento !== estado.elegido) { cerrarIA(); }
            if ((ia.modo === 'imagen' || ia.modo === 'video') && estado.elegido && estado.elegido !== 'foto') { cerrarIA(); }
            marcar();
        }

        function alternar(clave) {
            if (!clave || clave === 'foto' || !cajaDe(clave)) { return; }
            var claves = seleccion();
            var indice = claves.indexOf(clave);
            if (indice === -1) { claves.push(clave); } else { claves.splice(indice, 1); }
            if (claves.length < 2) { elegir(claves[0] || ''); return; }
            terminarTexto(true);
            cerrarIA();
            cerrarColor();
            estado.grupo = claves;
            estado.elegido = indice === -1 ? clave : claves[claves.length - 1];
            marcar();
        }

        function cambiarGrupo(ajuste) {
            var claves = seleccion();
            if (!claves.length) { return; }
            var marco = marcoDe(claves.map(cajaDe));
            guardarDeshacer();
            entrarLibre();
            claves.forEach(function (clave) {
                if (!estado.libre[clave]) { estado.libre[clave] = copiaCaja(cajaDe(clave), clave); }
                ajuste(estado.libre[clave], marco);
                acotar(estado.libre[clave]);
            });
            pintarCajas();
            componer();
        }

        function alinearGrupo(lado) {
            var regla = POSICIONES_GRUPO[lado];
            if (!regla) { return; }
            var largo = regla[0] === 'x' ? 'w' : 'h';
            cambiarGrupo(function (caja, marco) { caja[regla[0]] = marco[regla[0]] + (marco[largo] - caja[largo]) * regla[1]; });
        }

        function moverGrupo(dx, dy) {
            cambiarGrupo(function (caja, marco) {
                caja.x += Math.min(Math.max(dx, -marco.x), 1 - marco.x - marco.w);
                caja.y += Math.min(Math.max(dy, -marco.y), 1 - marco.y - marco.h);
            });
        }

        function ocultarGrupo(ocultos) {
            var valor = ocultos === undefined ? !todosOcultos() : ocultos;
            cambiarGrupo(function (caja) { caja.oculto = valor; });
        }

        function guardarDeshacer(antes) {
            estado.deshacer.push(antes === undefined ? foto() : antes);
            if (estado.deshacer.length > MAX_DESHACER) { estado.deshacer.shift(); }
        }

        function entrarLibre() {
            if (estado.libre) { return; }
            estado.libre = {};
            Object.keys(estado.cajas).forEach(function (clave) { estado.libre[clave] = copiaCaja(estado.cajas[clave], clave); });
        }

        function cambiar(clave, ajuste) {
            if (!clave || !cajaDe(clave)) { return; }
            guardarDeshacer();
            entrarLibre();
            if (!estado.libre[clave]) { estado.libre[clave] = copiaCaja(cajaDe(clave), clave); }
            ajuste(estado.libre[clave]);
            acotar(estado.libre[clave]);
            pintarCajas();
            componer();
        }

        function cerrarIA() {
            ia.modo = '';
            ia.propuesta = '';
            ia.video = null;
            var panel = $('[data-ci-ia-panel]');
            if (panel) { panel.hidden = true; }
        }

        function mostrarPanel(modo) {
            texto('[data-ci-ia-titulo]', modo === 'texto' ? 'Pedir a la IA · ' + NOMBRES[estado.elegido]
                : modo === 'video' ? 'Rehacer este video con IA' : 'Pedir a la IA un cambio en la imagen');
            $$('[data-ci-ia-chips]').forEach(function (grupo) { grupo.hidden = grupo.dataset.ciIaChips !== modo; });
            $$('[data-ci-ia-pasara]').forEach(function (nota) { nota.hidden = nota.dataset.ciIaPasara !== modo; });
            $('[data-ci-ia-pedido]').placeholder = modo === 'texto' ? 'Ej.: hazlo más corto y directo'
                : modo === 'video' ? 'Ej.: más movimiento de cámara' : 'Ej.: que sea de noche';
            $('[data-ci-ia-panel]').hidden = false;
        }

        function ocultarPropuesta() {
            $('[data-ci-ia-propuesta]').hidden = true;
            var previa = $('[data-ci-ia-video]');
            previa.hidden = true;
            previa.removeAttribute('src');
        }

        function abrirIA(modo) {
            var campo = CAMPO_DE[estado.elegido];
            if (modo === 'texto' && !campo) { return; }
            ia.modo = modo;
            ia.elemento = estado.elegido;
            ia.campo = campo || '';
            ia.propuesta = '';
            ia.video = null;
            ocultarPropuesta();
            mostrarPanel(modo);
            $('[data-ci-ia-pedido]').value = '';
            texto('[data-ci-ia-estado]', modo === 'video' && llamar('videoEnCurso') ? 'Ya se está rehaciendo tu video con IA…' : '');
            $('[data-ci-ia-pedido]').focus();
        }

        function pedirIA(boton) {
            var pedido = $('[data-ci-ia-pedido]').value.trim();
            if (!pedido) { texto('[data-ci-ia-estado]', 'Escribe qué quieres cambiar o elige un ejemplo.'); return; }
            if (ia.modo === 'imagen') { llamar('iaImagen', boton, pedido); return; }
            if (ia.modo === 'video') { llamar('iaVideo', boton, pedido); return; }
            var campo = ia.campo;
            var elemento = ia.elemento;
            boton.disabled = true;
            $('[data-ci-ia-propuesta]').hidden = true;
            texto('[data-ci-ia-estado]', 'La IA está escribiendo una propuesta…');
            o.pedirJson({action: 'ia_elemento', campo: campo, actual: textoDe(elemento), pedido: pedido,
                idea: llamar('idea') || ''}).then(function (json) {
                if (json.error) { texto('[data-ci-ia-estado]', json.message); return; }
                if (ia.modo !== 'texto' || ia.campo !== campo) { return; }
                ia.propuesta = json.propuesta || '';
                texto('[data-ci-ia-texto]', ia.propuesta);
                $('[data-ci-ia-propuesta]').hidden = !ia.propuesta;
                texto('[data-ci-ia-estado]', '');
            }).catch(function () {
                texto('[data-ci-ia-estado]', 'No se pudo pedir el cambio. Inténtalo de nuevo.');
            }).then(function () { boton.disabled = false; });
        }

        function descartarPropuesta() {
            if (ia.video) { llamar('iaDescartarVideo', ia.video); }
            ia.propuesta = '';
            ia.video = null;
            ocultarPropuesta();
            texto('[data-ci-ia-estado]', 'Descartado: no cambió nada.');
        }

        function usarPropuesta() {
            if (ia.modo === 'video' && ia.video) {
                guardarDeshacer(foto(true));
                var elegido = ia.video;
                ia.video = null;
                ocultarPropuesta();
                llamar('iaUsarVideo', elegido);
                texto('[data-ci-ia-estado]', 'Listo: tu video ahora es el clip nuevo. «Deshacer» vuelve al anterior.');
                pintarBarra();
                return;
            }
            if (ia.modo !== 'texto' || !ia.propuesta) { return; }
            guardarDeshacer(foto(true));
            llamar('ponerTexto', ia.elemento, ia.propuesta);
            llamar('guardarYa');
            ia.propuesta = '';
            $('[data-ci-ia-propuesta]').hidden = true;
            texto('[data-ci-ia-estado]', 'Listo: se aplicó. «Deshacer» lo revierte.');
            pintarBarra();
        }

        function deshacer() {
            if (!estado.deshacer.length) { return; }
            var previo = leerJsonNulo(estado.deshacer.pop()) || {};
            estado.libre = previo.libre && typeof previo.libre === 'object' ? previo.libre : null;
            estado.encuadre = previo.encuadre && typeof previo.encuadre === 'object' ? previo.encuadre : null;
            if (previo.zoom) { ponerZoom(previo.zoom); }
            if (previo.extra && typeof previo.extra === 'object') { llamar('restaurar', previo.extra); }
            pintarCajas();
            componer();
        }

        function accionEditor(boton) {
            var accion = boton.dataset.ciAccion;
            if (accion === 'deshacer') {
                deshacer();
            } else if (accion === 'centrar') {
                guardarDeshacer();
                estado.encuadre = null;
                pintarBarra();
                componer();
            } else if (accion === 'destino') {
                estado.destinoColor = boton.dataset.ciValor === 'fondo' ? 'fondo' : 'color';
                pintarBarra();
            } else if (accion === 'color') {
                var destino = estado.elegido === 'boton' ? estado.destinoColor : 'color';
                cambiar(estado.elegido, function (caja) {
                    if (boton.dataset.ciValor) { caja[destino] = boton.dataset.ciValor; } else { delete caja[destino]; }
                });
            } else if (accion === 'placa') {
                cambiar(estado.elegido, function (caja) {
                    if (boton.dataset.ciValor) { caja.placa = boton.dataset.ciValor; } else { delete caja.placa; }
                });
            } else if (accion === 'automatico') {
                guardarDeshacer();
                estado.libre = null;
                pintarCajas();
                componer();
            } else if (accion === 'mas' || accion === 'menos') {
                cambiar(estado.elegido, function (caja) { escalar(caja, accion === 'mas' ? 1.1 : 0.9); });
            } else if (accion === 'alinear') {
                cambiar(estado.elegido, function (caja) { caja.alinear = boton.dataset.ciValor; });
            } else if (accion === 'alinear-ciclo') {
                cambiar(estado.elegido, function (caja) {
                    var orden = ['left', 'center', 'right'];
                    caja.alinear = orden[(orden.indexOf(caja.alinear) + 1) % orden.length];
                });
            } else if (accion === 'ocultar') {
                if (esGrupo()) { ocultarGrupo(); } else { cambiar(estado.elegido, function (caja) { caja.oculto = !caja.oculto; }); }
            } else if (accion === 'frente' || accion === 'atras') {
                moverCapa(seleccion(), accion === 'frente');
            } else if (accion === 'negrita') {
                var clave = estado.elegido;
                cambiar(clave, function (caja) { caja.negrita = !esNegrita(clave, caja); });
            } else if (accion === 'reencuadrar') {
                reencuadrar();
            } else if (accion === 'acercar') {
                acercarFoto(parseFloat(boton.dataset.ciValor) || 0);
            } else if (accion === 'opciones') {
                var rect = boton.getBoundingClientRect();
                abrirMenu(estado.elegido, rect.left, rect.bottom + 4, false);
            }
        }

        function moverCapa(claves, alFrente) {
            claves = [].concat(claves);
            var orden = porOrden();
            var mover = orden.filter(function (clave) { return claves.indexOf(clave) !== -1; });
            if (!mover.length) { return; }
            var resto = orden.filter(function (clave) { return claves.indexOf(clave) === -1; });
            guardarDeshacer();
            entrarLibre();
            orden = alFrente ? resto.concat(mover) : mover.concat(resto);
            orden.forEach(function (otra, indice) {
                if (!estado.libre[otra]) { estado.libre[otra] = copiaCaja(cajaDe(otra), otra); }
                estado.libre[otra].orden = indice;
            });
            pintarCajas();
            componer();
        }

        function restablecer(clave) {
            if (clave === 'foto') {
                guardarDeshacer();
                estado.encuadre = null;
                ponerZoom(1);
                pintarBarra();
                componer();
                return;
            }
            var base = (estado.cajasAuto && estado.cajasAuto[clave]) || DEFECTO[clave];
            if (!base) { return; }
            cambiar(clave, function (caja) {
                ['x', 'y', 'w', 'h'].forEach(function (lado) {
                    if (typeof base[lado] === 'number') { caja[lado] = base[lado]; }
                });
                if (base.alinear) { caja.alinear = base.alinear; }
                caja.oculto = false;
            });
        }

        function reencuadrar() {
            elegir('foto');
            if (zoom() < ZOOM_PARA_MOVER) {
                guardarDeshacer();
                ponerZoom(ZOOM_PARA_MOVER);
                componer();
            }
            texto('[data-ci-barra-nombre]', 'Arrastra la foto para elegir qué parte se ve');
        }

        function acercarFoto(paso) {
            if (!paso) { return; }
            var actual = zoom();
            var nuevo = Math.round(Math.min(Math.max(actual + paso * 0.1, 1), 2.5) * 100) / 100;
            if (nuevo === actual) { return; }
            guardarDeshacer();
            ponerZoom(nuevo);
            pintarBarra();
            componer();
        }

        function itemsMenu() {
            return $$('[data-ci-menu-accion], [data-ci-menu-editor], [data-ci-menu-placa], [data-ci-menu-alinear-grupo]', $('[data-ci-menu]')).filter(function (item) {
                return !item.disabled && item.offsetParent !== null;
            });
        }

        function abrirMenu(clave, x, y, tactil) {
            if (!clave || (clave === 'foto' ? !conMedio() : !cajaDe(clave))) { return; }
            terminarTexto(true);
            if (!enSeleccion(clave)) { elegir(clave); }
            var nodoMenu = $('[data-ci-menu]');
            cerrarColor();
            menu.clave = clave;
            menu.grupo = esGrupo();
            menu.tactil = Boolean(tactil);
            menu.desde = Date.now();
            menu.x = x;
            menu.y = y;
            nodoMenu.hidden = false;
            pintarMenu();
            var izquierda = Math.min(x + 2, window.innerWidth - nodoMenu.offsetWidth - 8);
            var arriba = Math.min(y + 2, window.innerHeight - nodoMenu.offsetHeight - 8);
            nodoMenu.style.left = Math.max(8, izquierda) + 'px';
            nodoMenu.style.top = Math.max(8, arriba) + 'px';
            var primero = itemsMenu()[0];
            if (primero) { primero.focus({preventScroll: true}); }
        }

        function cerrarMenu(devolverFoco) {
            var nodoMenu = $('[data-ci-menu]');
            if (!nodoMenu || nodoMenu.hidden) { return; }
            nodoMenu.hidden = true;
            if (devolverFoco) {
                var nodo = $('.ci-caja[data-ci-elemento="' + menu.clave + '"]');
                if (nodo) { nodo.focus({preventScroll: true}); }
            }
        }

        function accionMenu(accion) {
            if (menu.tactil && Date.now() - menu.desde < 350) { return; }
            var clave = menu.clave;
            cerrarMenu(['editar', 'ia', 'subir', 'color'].indexOf(accion) === -1);
            if (accion === 'color') {
                abrirColor(menu.x, menu.y);
            } else if (accion === 'deshacer') {
                deshacer();
            } else if (accion === 'editar') {
                editarTexto(clave);
            } else if (accion === 'ia') {
                abrirIA(clave === 'foto' ? (esVideo() ? 'video' : 'imagen') : 'texto');
            } else if (accion === 'subir') {
                llamar('subir');
            } else if (accion === 'reencuadrar') {
                reencuadrar();
            } else if (accion === 'frente' || accion === 'atras') {
                moverCapa(menu.grupo ? seleccion() : clave, accion === 'frente');
            } else if (accion === 'ocultar') {
                if (menu.grupo) { ocultarGrupo(); } else { cambiar(clave, function (caja) { caja.oculto = !caja.oculto; }); }
            } else if (accion === 'restablecer') {
                restablecer(clave);
            } else if (accion === 'ampliar' && puedeAmpliar()) {
                llamar('ampliar');
            }
        }

        function editarTexto(clave) {
            var caja = cajaDe(clave);
            var capaEdicion = $('[data-ci-edicion]');
            if (!CAMPO_DE[clave] || !caja || capaEdicion.hidden) { return; }
            terminarTexto(true);
            if (clave !== estado.elegido || esGrupo()) { elegir(clave); }
            var editor = $('[data-ci-texto-lienzo]');
            var entrada = $('[data-ci-texto-lienzo-campo]');
            var ancho = capaEdicion.offsetWidth;
            var original = textoDe(clave);
            editor.style.left = Math.max(0, capaEdicion.offsetLeft + Math.min(caja.x * ancho, ancho - 180)) + 'px';
            editor.style.top = (capaEdicion.offsetTop + caja.y * capaEdicion.offsetHeight) + 'px';
            editor.style.width = Math.min(Math.max(caja.w * ancho, 180), ancho) + 'px';
            entrada.maxLength = parseInt(llamar('largoTexto', clave), 10) || 120;
            entrada.value = original;
            entrada.setAttribute('aria-label', 'Texto de ' + NOMBRES[clave]);
            edicionTexto = {clave: clave, original: original};
            editor.hidden = false;
            entrada.focus({preventScroll: true});
            entrada.setSelectionRange(entrada.value.length, entrada.value.length);
        }

        function terminarTexto(guardar) {
            if (!edicionTexto) { return; }
            var datos = edicionTexto;
            edicionTexto = null;
            var entrada = $('[data-ci-texto-lienzo-campo]');
            $('[data-ci-texto-lienzo]').hidden = true;
            if (guardar && entrada.value !== datos.original) {
                guardarDeshacer(foto(true));
                llamar('ponerTexto', datos.clave, entrada.value);
            }
            var nodo = $('.ci-caja[data-ci-elemento="' + datos.clave + '"]');
            if (nodo && document.activeElement === entrada) { nodo.focus({preventScroll: true}); }
        }

        function aplicarEscala(escala) {
            var lienzo = $('[data-ci-lienzo]');
            var ajustar = !(parseFloat(escala) > 0);
            estado.escalaVista = ajustar ? 'ajustar' : escala;
            lienzo.classList.toggle('ci-lienzo-ampliado', !ajustar);
            var ancho = ajustar ? '' : Math.round(ANCHO_ARTE * parseFloat(escala)) + 'px';
            $('[data-ci-previa]').style.width = ancho;
            var video = $('[data-ci-video-caja]');
            if (video) { video.style.width = ancho; }
            $$('[data-ci-escala]').forEach(function (boton) {
                boton.setAttribute('aria-pressed', boton.dataset.ciEscala === estado.escalaVista ? 'true' : 'false');
            });
            terminarTexto(true);
            pintarCajas();
        }

        function imantarEje(inicio, lado, umbral, margen) {
            var lineas = [['centro', 0.5], ['inicio', 0], ['inicio', margen], ['fin', 1], ['fin', 1 - margen]];
            var mejor = null;
            lineas.forEach(function (linea) {
                var punto = linea[0] === 'centro' ? inicio + lado / 2 : linea[0] === 'inicio' ? inicio : inicio + lado;
                var distancia = Math.abs(punto - linea[1]);
                if (distancia <= umbral && (!mejor || distancia < mejor.distancia)) {
                    mejor = {distancia: distancia, linea: linea[1], tipo: linea[0] === 'centro' ? 'centro' : (linea[1] === 0 || linea[1] === 1) ? 'borde' : 'margen',
                        inicio: linea[0] === 'centro' ? linea[1] - lado / 2 : linea[0] === 'inicio' ? linea[1] : linea[1] - lado};
                }
            });
            return mejor;
        }

        function imantar(caja, ancho, alto) {
            var menor = Math.min(ancho, alto);
            var guias = [];
            var enX = imantarEje(caja.x, caja.w, IMAN / ancho, MARGEN_SEGURO * menor / ancho);
            var enY = imantarEje(caja.y, caja.h, IMAN / alto, MARGEN_SEGURO * menor / alto);
            if (enX) {
                caja.x = enX.inicio;
                guias.push({eje: 'v', linea: enX.linea, tipo: enX.tipo});
            }
            if (enY) {
                caja.y = enY.inicio;
                guias.push({eje: 'h', linea: enY.linea, tipo: enY.tipo});
            }
            return guias;
        }

        function pintarGuias(guias) {
            var capaEdicion = $('[data-ci-edicion]');
            $$('.ci-guia', capaEdicion).forEach(function (guia) { guia.parentNode.removeChild(guia); });
            (guias || []).forEach(function (datos) {
                var guia = document.createElement('span');
                guia.className = 'ci-guia ci-guia-' + datos.eje + ' ci-guia-' + datos.tipo;
                guia.setAttribute('aria-hidden', 'true');
                guia.style[datos.eje === 'v' ? 'left' : 'top'] = (datos.linea * 100) + '%';
                capaEdicion.appendChild(guia);
            });
        }

        function cancelarArrastre() {
            if (!arrastre) { return; }
            clearTimeout(arrastre.pulsacion);
            if (arrastre.fondo) {
                var previa = $('[data-ci-previa]');
                previa.style.transform = '';
                previa.style.clipPath = '';
                $('[data-ci-edicion]').classList.remove('ci-edicion-moviendo');
            }
            var nodo = arrastre.nodo;
            var inicial = arrastre.inicial;
            var miembros = arrastre.grupo || [];
            arrastre = null;
            pintarGuias([]);
            if (nodo && inicial) { ubicar(nodo, inicial); }
            miembros.forEach(function (miembro) { if (miembro.nodo) { ubicar(miembro.nodo, miembro.inicial); } });
        }

        function programarPulsacion(evento, clave) {
            if (!arrastre || evento.pointerType === 'mouse') { return; }
            arrastre.tactil = true;
            arrastre.pulsacion = setTimeout(function () {
                if (!arrastre || arrastre.movido) { return; }
                var x = arrastre.x0;
                var y = arrastre.y0;
                cancelarArrastre();
                abrirMenu(clave, x, y, true);
            }, PULSACION_LARGA);
        }

        function teclado(evento) {
            if (!activo()) { return; }
            var nodoMenu = $('[data-ci-menu]');
            if (!nodoMenu.hidden) {
                var items = itemsMenu();
                var actual = items.indexOf(document.activeElement);
                if (evento.key === 'Escape') {
                    evento.preventDefault();
                    cerrarMenu(true);
                } else if ((evento.key === 'ArrowDown' || evento.key === 'ArrowUp') && evento.target.tagName !== 'SELECT') {
                    evento.preventDefault();
                    var siguiente = items[(actual + (evento.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length] || items[0];
                    if (siguiente) { siguiente.focus(); }
                } else if (evento.key === 'Tab') {
                    cerrarMenu(false);
                }
                return;
            }
            var pop = $('[data-ci-color-pop]');
            if (!pop.hidden && evento.key === 'Escape') {
                evento.preventDefault();
                cerrarColor();
                $('[data-ci-color-abrir]').focus({preventScroll: true});
                return;
            }
            var objetivo = evento.target;
            if (objetivo && (objetivo.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(objetivo.tagName))) { return; }
            if (objetivo !== document.body && !ambito.contains(objetivo)) { return; }
            var enCaja = objetivo.closest ? objetivo.closest('.ci-caja') : null;
            if (enCaja && !raiz.contains(enCaja)) { return; }
            var clave = enCaja ? enCaja.dataset.ciElemento : estado.elegido;
            if ((evento.ctrlKey || evento.metaKey) && !evento.shiftKey && (evento.key === 'z' || evento.key === 'Z')) {
                evento.preventDefault();
                deshacer();
                return;
            }
            if (evento.key === 'Escape') {
                if (estado.elegido) { elegir(''); }
                return;
            }
            if (enCaja && (evento.key === 'ContextMenu' || (evento.shiftKey && evento.key === 'F10'))) {
                evento.preventDefault();
                var rect = enCaja.getBoundingClientRect();
                abrirMenu(clave, rect.left, rect.bottom, false);
                return;
            }
            if (enCaja && (evento.key === 'Enter' || evento.key === ' ')) {
                evento.preventDefault();
                if (evento.ctrlKey || evento.metaKey || evento.shiftKey) {
                    alternar(clave);
                } else if (evento.key === 'Enter' && clave === estado.elegido && CAMPO_DE[clave]) { editarTexto(clave); } else { elegir(clave); }
                return;
            }
            if (!clave || clave === 'foto' || !cajaDe(clave)) { return; }
            var capaEdicion = $('[data-ci-edicion]');
            var px = evento.shiftKey ? 10 : 1;
            var flechas = {ArrowLeft: [-px, 0], ArrowRight: [px, 0], ArrowUp: [0, -px], ArrowDown: [0, px]};
            if (flechas[evento.key]) {
                evento.preventDefault();
                if (!enSeleccion(clave)) { elegir(clave); }
                var ancho = capaEdicion.clientWidth || 540;
                var alto = capaEdicion.clientHeight || 675;
                if (esGrupo()) {
                    moverGrupo(flechas[evento.key][0] / ancho, flechas[evento.key][1] / alto);
                    return;
                }
                cambiar(clave, function (caja) {
                    caja.x += flechas[evento.key][0] / ancho;
                    caja.y += flechas[evento.key][1] / alto;
                });
            } else if (evento.key === 'Delete' || evento.key === 'Backspace') {
                evento.preventDefault();
                if (!enSeleccion(clave)) { elegir(clave); }
                if (esGrupo()) { ocultarGrupo(true); } else { cambiar(clave, function (caja) { caja.oculto = true; }); }
            }
        }

        function empezarFondo(evento) {
            var capaEdicion = $('[data-ci-edicion]');
            if (estado.elegido !== 'foto') { elegir('foto'); }
            if (esVideo()) {
                arrastre = {nada: true, x0: evento.clientX, y0: evento.clientY, movido: false};
                return;
            }
            evento.preventDefault();
            if (capaEdicion.setPointerCapture) { capaEdicion.setPointerCapture(evento.pointerId); }
            capaEdicion.classList.add('ci-edicion-moviendo');
            arrastre = {fondo: true, x0: evento.clientX, y0: evento.clientY, ancho: capaEdicion.clientWidth || 1,
                alto: capaEdicion.clientHeight || 1, inicial: estado.encuadre || {x: 0, y: 0}, antes: foto(), movido: false, actual: null};
        }

        function moverFondo(evento) {
            var px = evento.clientX - arrastre.x0;
            var py = evento.clientY - arrastre.y0;
            if (!arrastre.movido && Math.abs(px) + Math.abs(py) < (arrastre.tactil ? 8 : 3)) { return; }
            clearTimeout(arrastre.pulsacion);
            if (!arrastre.movido && zoom() < ZOOM_PARA_MOVER) {
                ponerZoom(ZOOM_PARA_MOVER);
                arrastre.acerco = true;
                texto('[data-ci-barra-nombre]', 'Acercamos un poco la foto para que puedas moverla');
            }
            arrastre.movido = true;
            var limite = function (valor) { return Math.round(Math.min(Math.max(valor, -0.5), 0.5) * 10000) / 10000; };
            arrastre.actual = {x: limite(arrastre.inicial.x - px / arrastre.ancho), y: limite(arrastre.inicial.y - py / arrastre.alto)};
            var previa = $('[data-ci-previa]');
            previa.style.transform = 'translate(' + px + 'px, ' + py + 'px)';
            previa.style.clipPath = 'inset(' + Math.max(0, -py) + 'px ' + Math.max(0, px) + 'px ' + Math.max(0, py) + 'px ' + Math.max(0, -px) + 'px)';
        }

        function soltarFondo(hecho) {
            var previa = $('[data-ci-previa]');
            previa.style.transform = '';
            previa.style.clipPath = '';
            $('[data-ci-edicion]').classList.remove('ci-edicion-moviendo');
            if (!hecho.movido || !hecho.actual) { pintarBarra(); return; }
            guardarDeshacer(hecho.antes);
            estado.encuadre = hecho.actual.x || hecho.actual.y ? hecho.actual : null;
            pintarBarra();
            if (hecho.acerco) { texto('[data-ci-barra-nombre]', 'Acercamos un poco la foto para que puedas moverla'); }
            componer();
        }

        function empezarArrastre(evento) {
            if (evento.button !== undefined && evento.button !== 0) { return; }
            punteroTactil = evento.pointerType !== 'mouse';
            cerrarMenu(false);
            var nodo = evento.target.closest('.ci-caja');
            if (!nodo) {
                empezarFondo(evento);
                programarPulsacion(evento, 'foto');
                return;
            }
            var clave = nodo.dataset.ciElemento;
            var asa = evento.target.closest('[data-ci-asa]');
            var capaEdicion = $('[data-ci-edicion]');
            var sumar = evento.ctrlKey || evento.metaKey || evento.shiftKey || estado.tocarVarios;
            evento.preventDefault();
            if (sumar) {
                alternar(clave);
                if (!enSeleccion(clave)) { return; }
            } else if (!esGrupo() || !enSeleccion(clave)) {
                elegir(clave);
            } else {
                estado.elegido = clave;
            }
            nodo.focus({preventScroll: true});
            if (nodo.setPointerCapture) { nodo.setPointerCapture(evento.pointerId); }
            var miembros = esGrupo() ? seleccion().map(function (otra) {
                return {clave: otra, nodo: $('.ci-caja[data-ci-elemento="' + otra + '"]'), inicial: copiaCaja(cajaDe(otra), otra)};
            }) : null;
            arrastre = {clave: clave, nodo: miembros ? null : nodo, asa: asa && !miembros ? asa.dataset.ciAsa : '', x0: evento.clientX,
                y0: evento.clientY, ancho: capaEdicion.clientWidth || 1, alto: capaEdicion.clientHeight || 1,
                inicial: miembros ? null : copiaCaja(cajaDe(clave), clave), antes: foto(), movido: false, actual: null,
                grupo: miembros, marco: miembros ? marcoDe(miembros.map(function (miembro) { return miembro.inicial; })) : null,
                sumado: Boolean(sumar)};
            programarPulsacion(evento, clave);
        }

        function seguirArrastre(evento) {
            if (!arrastre) { return; }
            var umbral = arrastre.tactil ? 8 : 3;
            if (arrastre.nada) {
                if (Math.abs(evento.clientX - arrastre.x0) + Math.abs(evento.clientY - arrastre.y0) >= umbral) {
                    clearTimeout(arrastre.pulsacion);
                    arrastre.movido = true;
                }
                return;
            }
            if (arrastre.fondo) { moverFondo(evento); return; }
            var dx = (evento.clientX - arrastre.x0) / arrastre.ancho;
            var dy = (evento.clientY - arrastre.y0) / arrastre.alto;
            if (!arrastre.movido && Math.abs(evento.clientX - arrastre.x0) + Math.abs(evento.clientY - arrastre.y0) < umbral) { return; }
            clearTimeout(arrastre.pulsacion);
            arrastre.movido = true;
            if (arrastre.grupo) { arrastrarGrupo(dx, dy); return; }
            var ini = arrastre.inicial;
            var caja = copiaCaja(ini, arrastre.clave);
            var asa = arrastre.asa;
            if (!asa) {
                caja.x = ini.x + dx;
                caja.y = ini.y + dy;
            } else {
                if (asa.indexOf('e') !== -1) { caja.w = ini.w + dx; }
                if (asa.indexOf('w') !== -1) { caja.w = ini.w - dx; caja.x = ini.x + Math.min(dx, ini.w - MINIMO); }
                if (asa.indexOf('s') !== -1) { caja.h = ini.h + dy; }
                if (asa.indexOf('n') !== -1) { caja.h = ini.h - dy; caja.y = ini.y + Math.min(dy, ini.h - MINIMO); }
            }
            arrastre.actual = acotar(caja);
            if (!asa) {
                var guias = imantar(arrastre.actual, arrastre.ancho, arrastre.alto);
                acotar(arrastre.actual);
                pintarGuias(guias);
            }
            ubicar(arrastre.nodo, arrastre.actual);
        }

        function arrastrarGrupo(dx, dy) {
            var marco = arrastre.marco;
            var movido = {x: marco.x + Math.min(Math.max(dx, -marco.x), 1 - marco.x - marco.w),
                y: marco.y + Math.min(Math.max(dy, -marco.y), 1 - marco.y - marco.h), w: marco.w, h: marco.h};
            var guias = imantar(movido, arrastre.ancho, arrastre.alto);
            arrastre.actuales = arrastre.grupo.map(function (miembro) {
                var caja = copiaCaja(miembro.inicial, miembro.clave);
                caja.x = miembro.inicial.x + movido.x - marco.x;
                caja.y = miembro.inicial.y + movido.y - marco.y;
                acotar(caja);
                if (miembro.nodo) { ubicar(miembro.nodo, caja); }
                return {clave: miembro.clave, caja: caja};
            });
            pintarGuias(guias);
        }

        function terminarArrastre() {
            if (!arrastre) { return; }
            var hecho = arrastre;
            arrastre = null;
            clearTimeout(hecho.pulsacion);
            pintarGuias([]);
            if (hecho.nada) { return; }
            if (hecho.fondo) { soltarFondo(hecho); return; }
            if (hecho.grupo) {
                if (!hecho.movido || !hecho.actuales) {
                    if (!hecho.sumado) { elegir(hecho.clave); }
                    return;
                }
                guardarDeshacer(hecho.antes);
                entrarLibre();
                hecho.actuales.forEach(function (miembro) { estado.libre[miembro.clave] = miembro.caja; });
                pintarCajas();
                componer();
                return;
            }
            if (!hecho.movido || !hecho.actual) { return; }
            guardarDeshacer(hecho.antes);
            entrarLibre();
            estado.libre[hecho.clave] = hecho.actual;
            pintarCajas();
            componer();
        }

        raiz.addEventListener('click', function (evento) {
            var boton = evento.target.closest('button, a');
            if (!boton || !raiz.contains(boton)) { return; }
            if (boton.dataset.ciMenuAccion) { accionMenu(boton.dataset.ciMenuAccion); return; }
            if (boton.dataset.ciMenuEditor) {
                if (menu.tactil && Date.now() - menu.desde < 350) { return; }
                accionEditor({dataset: {ciAccion: boton.dataset.ciMenuEditor, ciValor: boton.dataset.ciValor || ''}});
                return;
            }
            if (boton.hasAttribute('data-ci-color-abrir')) {
                if ($('[data-ci-color-pop]').hidden) {
                    var rectColor = boton.getBoundingClientRect();
                    abrirColor(rectColor.left, rectColor.bottom + 6);
                } else {
                    cerrarColor();
                }
                return;
            }
            if (boton.dataset.ciCapa) {
                var capa = boton.dataset.ciCapa;
                if (capa !== 'foto' && (evento.ctrlKey || evento.metaKey || evento.shiftKey || estado.tocarVarios)) {
                    alternar(capa);
                } else {
                    elegir(capa === estado.elegido && !esGrupo() ? '' : capa);
                }
                return;
            }
            if (boton.hasAttribute('data-ci-varios')) {
                estado.tocarVarios = !estado.tocarVarios;
                boton.setAttribute('aria-pressed', estado.tocarVarios ? 'true' : 'false');
                return;
            }
            if (boton.dataset.ciCapaVer) {
                cambiar(boton.dataset.ciCapaVer, function (caja) { caja.oculto = !caja.oculto; });
                return;
            }
            if (boton.dataset.ciEscala) { aplicarEscala(boton.dataset.ciEscala); return; }
            if (boton.hasAttribute('data-ci-capas-abrir')) {
                var panelCapas = $('[data-ci-capas]');
                panelCapas.hidden = !panelCapas.hidden;
                boton.setAttribute('aria-expanded', panelCapas.hidden ? 'false' : 'true');
                pintarCapas();
                return;
            }
            if (boton.dataset.ciAccion) { accionEditor(boton); return; }
            if (boton.dataset.ciIaAbrir) { abrirIA(boton.dataset.ciIaAbrir); return; }
            if (boton.hasAttribute('data-ci-ia-cerrar')) { cerrarIA(); return; }
            if (boton.hasAttribute('data-ci-ia-chip')) {
                $('[data-ci-ia-pedido]').value = boton.textContent.trim();
                pedirIA($('[data-ci-ia-pedir]'));
                return;
            }
            if (boton.hasAttribute('data-ci-ia-pedir')) { pedirIA(boton); return; }
            if (boton.hasAttribute('data-ci-ia-usar')) { usarPropuesta(); return; }
            if (boton.hasAttribute('data-ci-ia-descartar')) { descartarPropuesta(); }
        });

        raiz.addEventListener('change', function (evento) {
            var campo = evento.target;
            if (campo.dataset.ciEspejoRadio) {
                llamar('ponerGlobal', campo.dataset.ciEspejoRadio, campo.value);
                return;
            }
            if (campo.hasAttribute('data-ci-menu-sombra') || campo.hasAttribute('data-ci-menu-opacidad')) {
                var valorMenu = campo.value;
                var esSombra = campo.hasAttribute('data-ci-menu-sombra');
                cambiar(menu.clave, function (caja) {
                    if (esSombra) {
                        if (valorMenu && valorMenu !== 'auto') { caja.sombra = valorMenu; } else { delete caja.sombra; }
                    } else if (Number(valorMenu) < 100) {
                        caja.opacidad = Math.round(Number(valorMenu));
                    } else {
                        delete caja.opacidad;
                    }
                });
                return;
            }
            if (campo.hasAttribute('data-ci-menu-placa')) {
                var placaMenu = campo.value;
                var claveMenu = menu.clave;
                cerrarMenu(true);
                cambiar(claveMenu, function (caja) {
                    if (placaMenu) { caja.placa = placaMenu; } else { delete caja.placa; }
                });
                return;
            }
            if (campo.hasAttribute('data-ci-barra-alinear-grupo') || campo.hasAttribute('data-ci-menu-alinear-grupo')) {
                var lado = campo.value;
                campo.value = '';
                if (campo.hasAttribute('data-ci-menu-alinear-grupo')) { cerrarMenu(true); }
                alinearGrupo(lado);
                return;
            }
            if (campo.hasAttribute('data-ci-barra-placa-elegir')) {
                var valorPlaca = campo.value;
                cambiar(estado.elegido, function (caja) {
                    if (valorPlaca) { caja.placa = valorPlaca; } else { delete caja.placa; }
                });
            }
        });

        var capaEdicion = $('[data-ci-edicion]');
        var lienzo = $('[data-ci-lienzo]');
        capaEdicion.addEventListener('pointerdown', empezarArrastre);
        capaEdicion.addEventListener('pointermove', seguirArrastre);
        capaEdicion.addEventListener('pointerup', terminarArrastre);
        capaEdicion.addEventListener('pointercancel', terminarArrastre);
        lienzo.addEventListener('contextmenu', function (evento) {
            evento.preventDefault();
            if (evento.target.closest('[data-ci-texto-lienzo]')) { return; }
            var nodo = evento.target.closest('.ci-caja');
            var tactil = punteroTactil || Boolean(arrastre && arrastre.tactil);
            if (arrastre) { cancelarArrastre(); }
            abrirMenu(nodo ? nodo.dataset.ciElemento : 'foto', evento.clientX, evento.clientY, tactil);
        });
        capaEdicion.addEventListener('dblclick', function (evento) {
            var nodo = evento.target.closest('.ci-caja');
            if (nodo && CAMPO_DE[nodo.dataset.ciElemento]) { editarTexto(nodo.dataset.ciElemento); }
        });
        capaEdicion.addEventListener('focusin', function (evento) {
            var nodo = evento.target.closest('.ci-caja');
            if (nodo && !esGrupo() && !enSeleccion(nodo.dataset.ciElemento)) { elegir(nodo.dataset.ciElemento); }
        });
        document.addEventListener('keydown', teclado);
        document.addEventListener('pointerdown', function (evento) {
            var nodoMenu = $('[data-ci-menu]');
            if (!nodoMenu.hidden && !nodoMenu.contains(evento.target)) { cerrarMenu(false); }
            var pop = $('[data-ci-color-pop]');
            if (!pop.hidden && !pop.contains(evento.target) && !evento.target.closest('[data-ci-color-abrir]')) { cerrarColor(); }
        }, true);
        window.addEventListener('resize', function () {
            cerrarMenu(false);
            terminarTexto(true);
            pintarCajas();
        });
        window.addEventListener('scroll', function () { cerrarMenu(false); cerrarColor(); }, {passive: true});
        raiz.addEventListener('pointerdown', function (evento) {
            if (evento.target === raiz || evento.target === lienzo) { elegir(''); }
        });
        var entradaTexto = $('[data-ci-texto-lienzo-campo]');
        entradaTexto.addEventListener('keydown', function (evento) {
            if (evento.key === 'Enter') {
                evento.preventDefault();
                terminarTexto(true);
            } else if (evento.key === 'Escape') {
                evento.preventDefault();
                terminarTexto(false);
            }
        });
        entradaTexto.addEventListener('blur', function () { terminarTexto(true); });
        $('[data-ci-previa]').addEventListener('load', pintarCajas);
        var video = $('[data-ci-video]');
        if (video) { video.addEventListener('loadedmetadata', pintarCajas); }
        $('[data-ci-ia-pedido]').addEventListener('keydown', function (evento) {
            if (evento.key === 'Enter') {
                evento.preventDefault();
                pedirIA($('[data-ci-ia-pedir]'));
            } else if (evento.key === 'Escape') {
                cerrarIA();
            }
        });

        return {
            $: $,
            texto: texto,
            ia: ia,
            recibir: recibir,
            datos: function () {
                return {libre: estado.libre, encuadre: estado.encuadre, cajasAuto: estado.cajasAuto};
            },
            cargar: function (datos) {
                datos = datos || {};
                cancelarArrastre();
                terminarTexto(false);
                cerrarMenu(false);
                cerrarColor();
                cerrarIA();
                estado.libre = datos.libre && typeof datos.libre === 'object' ? datos.libre : null;
                estado.encuadre = datos.encuadre && typeof datos.encuadre === 'object' ? datos.encuadre : null;
                if (Array.isArray(datos.deshacer)) { estado.deshacer = datos.deshacer; }
                estado.cajas = {};
                estado.grupo = [];
                estado.cajasAuto = datos.cajasAuto && typeof datos.cajasAuto === 'object' ? datos.cajasAuto : {};
                estado.pocoContraste = [];
                if (datos.respuesta) { recibir(datos.respuesta); } else { avisoArte({}); pintarCajas(); }
            },
            automatico: function () {
                if (!estado.libre) { return false; }
                guardarDeshacer();
                estado.libre = null;
                pintarCajas();
                return true;
            },
            logoEnEsquina: function (valor) {
                if (!estado.libre || !estado.libre.logo) { return false; }
                guardarDeshacer();
                logoEnEsquina(estado.libre, valor);
                pintarCajas();
                return true;
            },
            guardarDeshacer: function (conExtra) { guardarDeshacer(foto(conExtra)); },
            pintar: pintarCajas,
            pintarBarra: pintarBarra,
            elegir: elegir,
            elegido: function () { return estado.elegido; },
            abrirIA: abrirIA,
            cerrarIA: cerrarIA,
            ocultarPropuesta: ocultarPropuesta
        };
    }

    window.CrearIAEditor = {montar: montar, logoEnEsquina: logoEnEsquina, copiaLibre: copiaLibre, instantanea: instantanea,
        MAX_DESHACER: MAX_DESHACER, leerJson: leerJson};
})();
