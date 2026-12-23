(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    if (!raiz) { return; }

    var CAMPOS = ['titulo_arte', 'subtitulo', 'boton', 'precio'];
    var ESPERA = 300;
    var estado = {tipo: 'publicacion', token: '', pieza: '', video: '', imagenes: [], urls: [], adaptados: [], capaUrl: '', previaUrl: '',
        horizontales: {}, horizontalDe: '', horizontalFallo: '', borrador: '', vista: 'crear', restaurando: false, videoIA: null, consumos: [],
        videoGen: null, vCuadro: null};
    var CAMPO_DE = {titulo: 'titulo_arte', subtitulo: 'subtitulo', boton: 'boton', precio: 'precio'};
    var ESPERA_SONDEO = 8000;
    var temporizadorSondeo = null;
    var temporizadorGen = null;
    var relojGen = null;
    var vPanel = raiz.querySelector('[data-ci-v]');
    var formatos = leerJson(raiz.dataset.ciFormatos);
    var descargaLista = leerJson(raiz.dataset.ciDescarga);
    var temporizador = null;
    var temporizadorCapa = null;
    var temporizadorBorrador = null;
    var porGuardar = false;
    var respaldo = window.CIRespaldo || null;
    var ESPERA_BORRADOR = 1500;
    var ESPERA_ADAPTAR = 600;
    var adaptacion = {corriendo: false, pendiente: false, temporizador: null};
    var editor = null;

    function leerJson(texto) {
        try {
            var datos = JSON.parse(texto || '{}');
            return datos && typeof datos === 'object' ? datos : {};
        } catch (error) {
            return {};
        }
    }

    function $(selector, base) { return (base || raiz).querySelector(selector); }
    function $$(selector, base) { return Array.prototype.slice.call((base || raiz).querySelectorAll(selector)); }

    function csrf() {
        var campo = $('[name=csrfmiddlewaretoken]');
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

    function cargando(boton, mensaje, detalle, pantalla) {
        var caja = pantalla ? document.body : (boton.closest('[data-ci-carga], .ci-tarjeta, .card, section') || raiz);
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
        caja.classList.add('ci-con-carga');
        caja.appendChild(capa);
        var inicio = Date.now();
        var intervalo = window.setInterval(function () {
            reloj.textContent = Math.floor((Date.now() - inicio) / 1000) + ' s';
        }, 1000);
        return function () {
            window.clearInterval(intervalo);
            if (capa.parentNode) { capa.parentNode.removeChild(capa); }
            caja.classList.remove('ci-con-carga');
        };
    }

    function anotarConsumos(json) {
        (json && Array.isArray(json.consumos) ? json.consumos : []).forEach(function (id) {
            if (estado.consumos.indexOf(id) === -1) { estado.consumos.push(id); }
        });
    }

    function pedirJson(datos, alSalir) {
        return pedir(datos, alSalir).then(function (respuesta) { return respuesta.json(); }).then(function (json) {
            var primero = Array.isArray(json) ? (json[0] || {}) : json;
            anotarConsumos(primero);
            return primero;
        });
    }

    function producto() {
        return window.CIReferencias ? window.CIReferencias.producto('ci') : {tokens: [], urls: [], modo: 'mejorar', cantidad: 0};
    }

    function pedirImagen(datos) {
        return pedir(datos).then(function (respuesta) {
            if (!respuesta.ok) {
                return respuesta.json().then(function (json) { throw new Error((json && json.message) || ''); });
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

    function lista(valor) {
        return (valor || '').split(',').filter(Boolean);
    }

    function marcado(nombre) {
        var elegido = $('input[name="' + nombre + '"]:checked');
        return elegido ? elegido.value : '';
    }

    function marcar(nombre, valor) {
        var opcion = $('input[name="' + nombre + '"][value="' + valor + '"]');
        if (opcion && !opcion.disabled) { opcion.checked = true; }
    }

    function texto(selector, valor) {
        var nodo = $(selector);
        if (nodo) { nodo.textContent = valor || ''; }
    }

    function esVideo() { return estado.tipo === 'video' || estado.medio === 'video'; }

    var LLAVE_PESTANA = 'ci_pestana';

    function recordarPestana(vista) {
        var pestana = vista === 'posts' || vista === 'angulos' || vista === 'editar' ? vista : 'crear';
        try {
            window.localStorage.setItem(LLAVE_PESTANA, JSON.stringify({pestana: pestana, url: window.location.pathname + window.location.search}));
        } catch (error) {
            return;
        }
    }

    function pestanaRecordada() {
        try {
            var guardada = JSON.parse(window.localStorage.getItem(LLAVE_PESTANA) || 'null');
            if (guardada && guardada.url === window.location.pathname + window.location.search &&
                (guardada.pestana === 'posts' || guardada.pestana === 'angulos' || guardada.pestana === 'editar')) {
                return guardada.pestana;
            }
        } catch (error) {
            return '';
        }
        return '';
    }

    function moverSonido(alEditor) {
        var musica = $('[data-cm="ci"]');
        var destino = $(alEditor ? '[data-ci-sonido-arte]' : '[data-ci-sonido-origen]');
        if (musica && destino && musica.parentNode !== destino) { destino.appendChild(musica); }
        botonSonido();
    }

    function botonSonido() {
        var editar = $('[data-ci-sonido-editar]');
        if (editar) {
            editar.dataset.ciEditarVideo = estado.borrador || '';
            editar.disabled = !estado.borrador;
        }
    }

    function ir(vista) {
        if (vista === 'arte' && !estado.token && !estado.pieza) {
            texto('[data-ci-estado-imagen]', 'Primero genera una imagen con IA o sube tu foto o video.');
            vista = 'crear';
        }
        recordarPestana(vista);
        $$('[data-ci-vista]').forEach(function (seccion) { seccion.hidden = seccion.dataset.ciVista !== vista; });
        if (vista !== 'posts') {
            estado.vista = vista;
            programarGuardado();
        }
        $$('.ci-nav-pestanas [data-ci-ir]').forEach(function (boton) {
            var activa = boton.dataset.ciIr === vista || (vista !== 'posts' && vista !== 'angulos' && vista !== 'editar' && boton.dataset.ciIr === 'crear');
            boton.classList.toggle('ci-nav-activa', activa);
            if (activa) { boton.setAttribute('aria-current', 'page'); } else { boton.removeAttribute('aria-current'); }
        });
        moverSonido(vista === 'arte' && esVideo());
        if (vista === 'arte') {
            espejar();
            componer();
        }
        if (vista === 'redes') {
            pintarRedes();
            programarAdaptar();
        }
        window.scrollTo(0, 0);
    }

    function contarPalabras() {
        var titulo = $('[data-ci-campo="titulo_arte"]');
        var n = titulo.value.trim() ? titulo.value.trim().split(/\s+/).length : 0;
        $$('[data-ci-palabras]').forEach(function (cuenta) {
            cuenta.textContent = n + ' de 6 palabras';
            cuenta.classList.toggle('text-danger', n > 6);
        });
    }

    function espejar() {
        CAMPOS.forEach(function (campo) {
            var origen = $('[data-ci-campo="' + campo + '"]');
            var espejo = $('[data-ci-espejo="' + campo + '"]');
            if (origen && espejo && document.activeElement !== espejo) { espejo.value = origen.value; }
        });
        $('[data-ci-espejo-copy]').value = $('[data-ci-copy]').value;
        $('[data-ci-espejo-hashtags]').value = $('[data-ci-hashtags]').value;
        contarPalabras();
    }

    function datosArte() {
        var arte = {};
        CAMPOS.concat(['escena']).forEach(function (campo) {
            var control = $('[data-ci-campo="' + campo + '"]');
            arte[campo] = control ? control.value.trim() : '';
        });
        arte.posicion = marcado('ci_arte_posicion') || marcado('ci_posicion');
        arte.estilo = marcado('ci_estilo');
        return arte;
    }

    function diseno() {
        var zoom = $('[data-ci-diseno="zoom"]');
        var datos = {posicion: marcado('ci_arte_posicion'), logo: marcado('ci_arte_logo'), color: marcado('ci_arte_color'),
            letra: marcado('ci_arte_letra'), fondo: marcado('ci_arte_fondo'), zoom: zoom ? parseFloat(zoom.value) || 1 : 1};
        var franja = $('[data-ci-diseno="franja_opacidad"]');
        if (franja && Number(franja.value) < 100) { datos.franja_opacidad = Number(franja.value); }
        var propio = editor ? editor.datos() : {};
        if (propio.libre) { datos.libre = propio.libre; }
        if (propio.encuadre) { datos.encuadre = propio.encuadre; }
        return datos;
    }

    function textoPost() {
        var partes = [$('[data-ci-copy]').value.trim(), $('[data-ci-hashtags]').value.trim()];
        return partes.filter(Boolean).join('\n\n');
    }

    function base() {
        return {imagen_ia: estado.token, pieza: estado.token ? '' : estado.pieza, tipo: estado.tipo, medio: estado.medio || '',
            datos_arte: JSON.stringify(datosArte()), arte_diseno: JSON.stringify(diseno()),
            horizontales: calidadActiva() ? JSON.stringify(estado.horizontales) : ''};
    }

    function calidadActiva() {
        var casilla = $('[data-ci-calidad]');
        return Boolean(casilla && casilla.checked && !casilla.disabled && !esVideo());
    }

    function esFormatoHorizontal(formato) {
        var partes = String(formato.medidas || '').split('×');
        return partes.length === 2 && parseInt(partes[0], 10) / parseInt(partes[1], 10) >= 1.3;
    }

    function paresElegidos() {
        var pares = [];
        redesMarcadas().forEach(function (red) {
            var opciones = opcionesRed(red);
            if (!opciones) { return; }
            var elegidos = [].concat((estado.formatosElegidos || {})[red] || []);
            var lista = opciones.formatos.filter(function (f) { return elegidos.indexOf(f.clave) !== -1; });
            (lista.length ? lista : [opciones.formatos[0]]).forEach(function (formato) { pares.push([opciones, formato]); });
        });
        return pares;
    }

    function pasaraCalidad() {
        var caja = $('[data-ci-pasara-calidad]');
        if (!caja) { return; }
        var horizontales = paresElegidos().filter(function (par) { return esFormatoHorizontal(par[1]); });
        var nueva = calidadActiva() && horizontales.length && estado.horizontalDe !== claveHorizontal();
        caja.hidden = !calidadActiva();
        if (!calidadActiva()) { return; }
        if (!horizontales.length) {
            texto('[data-ci-pasara-calidad-texto]', 'Ninguno de los formatos elegidos es horizontal: no se genera nada.');
        } else if (!nueva) {
            texto('[data-ci-pasara-calidad-texto]', 'Ya tienes la imagen horizontal de este arte: no se genera otra.');
        } else {
            texto('[data-ci-pasara-calidad-texto]', 'se generará 1 imagen nueva con IA en horizontal (16:9) para ' +
                horizontales.length + (horizontales.length === 1 ? ' formato' : ' formatos') +
                ', con la misma escena, estilo y posición. Cuenta para el tope de IA del mes.');
        }
    }

    function claveHorizontal() {
        return [estado.token || estado.pieza, $('[data-ci-campo="escena"]').value.trim(), marcado('ci_estilo'),
            marcado('ci_arte_posicion')].join('|');
    }

    function prepararHorizontal(pares) {
        var horizontales = pares.filter(function (par) { return esFormatoHorizontal(par[1]); });
        estado.horizontalFallo = '';
        if (!calidadActiva() || !horizontales.length) { return Promise.resolve(); }
        if (estado.horizontalDe === claveHorizontal() && Object.keys(estado.horizontales).length) {
            horizontales.forEach(function (par) {
                if (!estado.horizontales[par[1].clave]) { estado.horizontales[par[1].clave] = estado.horizontales._token; }
            });
            return Promise.resolve();
        }
        var escena = $('[data-ci-campo="escena"]').value.trim() || $('[data-ci-idea]').value.trim();
        var listo = cargando($('[data-ci-adaptar]'), 'Creando la imagen horizontal con IA…',
            'Para los formatos horizontales, con la misma escena. Puede tardar hasta un minuto.', true);
        return pedirJson({action: 'ia_horizontal', escena: escena, estilo: marcado('ci_estilo'),
            posicion: marcado('ci_arte_posicion')}).then(function (json) {
            if (json.error || !json.token) { throw new Error(json.message || ''); }
            estado.horizontales = {_token: json.token};
            horizontales.forEach(function (par) { estado.horizontales[par[1].clave] = json.token; });
            estado.horizontalDe = claveHorizontal();
            guardarYa();
        }).catch(function (error) {
            estado.horizontales = {};
            estado.horizontalDe = '';
            estado.horizontalFallo = (error && error.message) || 'No se pudo crear la imagen horizontal.';
        }).then(function () { listo(); });
    }

    function cambiarUrl(imagen, blob, clave) {
        if (estado[clave]) { URL.revokeObjectURL(estado[clave]); }
        estado[clave] = URL.createObjectURL(blob);
        imagen.src = estado[clave];
    }

    function componer() {
        programarGuardado();
        if ($('[data-ci-vista="arte"]').hidden || (!estado.token && !estado.pieza)) { return; }
        clearTimeout(temporizador);
        temporizador = setTimeout(function () {
            editor.texto('[data-ci-estado-arte]', 'Actualizando el arte…');
            var datos = base();
            datos.action = 'arte_componer';
            datos.guias = $('[data-ci-guias]').checked ? '1' : '0';
            pedirImagen(datos).then(function (resultado) {
                cambiarUrl($e('[data-ci-previa]'), resultado.blob, 'previaUrl');
                var miniatura = $('[data-ci-miniatura]');
                if (miniatura) { miniatura.src = estado.previaUrl; }
                editor.recibir(resultado);
                editor.texto('[data-ci-estado-arte]', '');
            }).catch(function (error) {
                editor.texto('[data-ci-estado-arte]', (error && error.message) || 'No se pudo actualizar el arte.');
            });
            if (esVideo()) { capa(); }
        }, ESPERA);
    }

    function conMedio() {
        return Boolean(estado.token || estado.pieza) && !(esVideo() && !estado.video);
    }

    function formatoLienzo() {
        var medida = $('label[for="ci-tipo-' + estado.tipo + '"] .ci-tipo-medida');
        var proporcion = medida ? medida.textContent.split('·')[0].trim() : '';
        return proporcion ? 'Formato ' + proporcion : '';
    }

    function $e(selector) { return editor.$(selector); }

    function instantaneaIA() {
        var campos = {};
        CAMPOS.forEach(function (campo) { campos[campo] = $('[data-ci-campo="' + campo + '"]').value; });
        return {campos: campos, token: estado.token, video: estado.video || ''};
    }

    function ponerTexto(clave, valor) {
        var control = $('[data-ci-campo="' + CAMPO_DE[clave] + '"]');
        if (!control) { return; }
        control.value = valor;
        espejar();
        componer();
    }

    function restaurarIA(previo) {
        if (previo.campos && typeof previo.campos === 'object') {
            CAMPOS.forEach(function (campo) {
                if (typeof previo.campos[campo] === 'string') { $('[data-ci-campo="' + campo + '"]').value = previo.campos[campo]; }
            });
            espejar();
        }
        if (previo.token && previo.token !== estado.token) {
            estado.token = previo.token;
            pintarTira();
        }
        if (typeof previo.video === 'string' && previo.video !== (estado.video || '')) {
            estado.video = previo.video;
            mostrarVideo();
        }
        if (previo.campos || previo.token) { programarGuardado(); }
    }

    function pedirVideoIA(boton, pedido) {
        if (estado.videoIA) { editor.texto('[data-ci-ia-estado]', 'Ya se está generando un cambio en tu video: espera a que termine.'); return; }
        var reproductor = $e('[data-ci-video]');
        boton.disabled = true;
        editor.ocultarPropuesta();
        editor.texto('[data-ci-ia-estado]', 'Pidiendo el clip…');
        pedirJson({action: 'ia_video', imagen_ia: estado.token, pieza: estado.token ? '' : estado.pieza, pedido: pedido,
            borrador: estado.borrador, tipo: estado.tipo, pieza_abierta: estado.pieza || '',
            segundo: reproductor && reproductor.currentTime ? reproductor.currentTime.toFixed(2) : '0'}).then(function (json) {
            if (json.error) { editor.texto('[data-ci-ia-estado]', json.message); return; }
            estado.videoIA = {id: json.id, segundos: json.segundos || 0};
            adoptarBorrador(json.borrador);
            guardarYa();
            editor.texto('[data-ci-ia-estado]', 'Generando tu clip de ' + (json.segundos || '') + ' s con IA. Tarda unos minutos: puedes seguir trabajando.');
            programarSondeo(ESPERA_SONDEO);
        }).catch(function () {
            editor.texto('[data-ci-ia-estado]', 'No se pudo pedir el cambio. Inténtalo de nuevo.');
        }).then(function () { boton.disabled = false; });
    }

    function adoptarBorrador(id) {
        if (!id || estado.pieza || estado.borrador === String(id)) { return; }
        estado.borrador = String(id);
    }

    function sumarImagen(json) {
        var previa = estado.imagenes.some(function (imagen) { return imagen.token === json.token; });
        if (!previa) { estado.imagenes.push({token: json.token, url: json.url, video: json.video || '', propia: true}); }
    }

    function programarSondeo(espera) {
        clearTimeout(temporizadorSondeo);
        temporizadorSondeo = setTimeout(sondearVideo, espera);
    }

    function minutos(segundos) {
        var total = Math.max(0, parseInt(segundos, 10) || 0);
        return Math.floor(total / 60) + ':' + String(total % 60).padStart(2, '0');
    }

    function sondearVideo() {
        if (!estado.videoIA) { return; }
        var pedido = estado.videoIA;
        pedirJson({action: 'ia_video_estado', id: pedido.id}).then(function (json) {
            if (!estado.videoIA || estado.videoIA.id !== pedido.id) { return; }
            if (json.estado === 'generando') {
                if (editor.ia.modo === 'video') { editor.texto('[data-ci-ia-estado]', 'Generando tu clip con IA… ' + minutos(json.transcurrido)); }
                programarSondeo(ESPERA_SONDEO);
                return;
            }
            estado.videoIA = null;
            if (json.estado !== 'listo' || !json.token) {
                if (editor.ia.modo !== 'video') { editor.abrirIA('video'); }
                editor.texto('[data-ci-ia-estado]', json.message || 'No se pudo generar el video.');
                guardarYa();
                return;
            }
            sumarImagen(json);
            pintarTira();
            if (editor.ia.modo !== 'video') { editor.abrirIA('video'); }
            editor.ia.video = {token: json.token, video: json.video || ''};
            editor.texto('[data-ci-ia-texto]', 'Tu clip nuevo está listo. Tu video no cambió: pulsa «Usar» para ponerlo.');
            var previa = $e('[data-ci-ia-video]');
            previa.src = json.video || '';
            previa.hidden = !json.video;
            $e('[data-ci-ia-propuesta]').hidden = false;
            editor.texto('[data-ci-ia-estado]', '');
            guardarYa();
        }).catch(function () {
            programarSondeo(ESPERA_SONDEO * 2);
        });
    }

    function descartarVideoIA(propuesta) {
        estado.imagenes = estado.imagenes.filter(function (imagen) { return imagen.token !== propuesta.token; });
        pintarTira();
        guardarYa();
    }

    function usarVideoIA(propuesta) {
        estado.token = propuesta.token;
        estado.video = propuesta.video;
        pintarTira();
        mostrarVideo();
        componer();
        guardarYa();
    }

    function campoV(nombre) { return $('[data-ci-v-campo="' + nombre + '"]'); }

    function primerCuadro() {
        var radio = $('input[name="ci_v_primer"]:checked');
        return radio && radio.value === 'mia' ? 'mia' : 'ia';
    }

    function dinero(valor) {
        var cifra = valor > 0 && valor < 0.01 ? valor.toFixed(3) : valor.toFixed(2);
        return '$' + cifra.replace('.', ',');
    }

    function textoGen() {
        var pedido = estado.videoGen;
        if (!pedido) { return; }
        texto('[data-ci-v-progreso-texto]', 'Generando tu video de ' + (pedido.segundos || '') + ' s con IA… ' +
            minutos((Date.now() - pedido.inicio) / 1000) + '. Puedes seguir escribiendo; al terminar se abre en «Ajusta tu video».');
    }

    function pintarVideoIA() {
        if (!vPanel) { return; }
        var mia = primerCuadro() === 'mia';
        $$('[data-ci-v-solo-ia]').forEach(function (nodo) { nodo.hidden = mia; });
        $('[data-ci-v-mia]').hidden = !mia;
        var cuadro = estado.vCuadro;
        $('[data-ci-v-cuadro-caja]').hidden = !cuadro;
        if (cuadro && $('[data-ci-v-cuadro]').getAttribute('src') !== cuadro.url) { $('[data-ci-v-cuadro]').src = cuadro.url; }
        var segundos = parseInt(campoV('segundos').value, 10) || 5;
        var precioImagen = parseFloat((vPanel.dataset.ciVPrecioImagen || '').replace(',', '.')) || 0;
        var precioSegundo = parseFloat((vPanel.dataset.ciVPrecioSegundo || '').replace(',', '.')) || 0;
        var sonido = window.CIReferencias ? window.CIReferencias.sonido('ci') : {conMusica: false, costo: 0};
        var costo = (mia ? 0 : precioImagen) + precioSegundo * segundos + sonido.costo;
        texto('[data-ci-v-pasara]', (mia ? 'no se genera ninguna imagen: tu foto se recorta al centro a 9:16 y la IA de video la anima en un clip de '
            : 'se generará 1 imagen vertical 9:16 con IA y luego la IA de video la anima en un clip de ') + segundos +
            (sonido.conMusica ? ' s, con música: el clip sale de la IA sin sonido y al enviar se le pone la música que elijas abajo' +
                (sonido.ia ? ' (1 pista de 30 s creada con IA)' : '') + '.' : ' s, sin sonido.') + ' Tarda unos minutos y puedes seguir trabajando. Al terminar, el video se abre en «Ajusta tu video» como si lo hubieras subido: ahí le pones el título y el logo y después eliges TikTok, LinkedIn o YouTube. Cuenta para el tope de IA del mes.' +
            (vPanel.hasAttribute('data-ci-v-ve-costos') && costo > 0 ? ' Costo estimado: ≈' + dinero(costo) + '.' : ''));
        texto('[data-ci-v-generar-texto]', mia ? 'Animar mi imagen con IA' : (cuadro && !cuadro.propia ? 'Generar otro video con IA' : 'Generar video con IA'));
        $('[data-ci-v-generar]').disabled = Boolean(estado.videoGen) || vPanel.hasAttribute('data-ci-v-sin-video') ||
            (!mia && vPanel.hasAttribute('data-ci-v-sin-imagen'));
        $('[data-ci-v-animar]').hidden = mia || !cuadro || Boolean(estado.videoGen);
        $('[data-ci-v-animar]').disabled = vPanel.hasAttribute('data-ci-v-sin-video');
        $('[data-ci-v-progreso]').hidden = !estado.videoGen;
        window.clearInterval(relojGen);
        relojGen = null;
        if (estado.videoGen) {
            textoGen();
            relojGen = window.setInterval(textoGen, 1000);
        }
    }

    function programarSondeoGen(espera) {
        clearTimeout(temporizadorGen);
        temporizadorGen = setTimeout(sondearGen, espera);
    }

    function sondearGen() {
        var pedido = estado.videoGen;
        if (!pedido) { return; }
        pedirJson({action: 'ia_video_estado', id: pedido.id}).then(function (json) {
            if (estado.videoGen !== pedido) { return; }
            if (json.estado === 'generando') {
                pedido.inicio = Date.now() - (parseInt(json.transcurrido, 10) || 0) * 1000;
                if (json.segundos) { pedido.segundos = json.segundos; }
                programarSondeoGen(ESPERA_SONDEO);
                return;
            }
            estado.videoGen = null;
            if (json.estado === 'listo' && json.token) {
                sumarImagen(json);
                estado.token = json.token;
                estado.video = json.video || '';
                pintarTira();
                mostrarVideo();
                texto('[data-ci-estado-imagen]', 'Listo: tu video con IA está en «Ajusta tu video».');
                guardarYa();
                if (estado.vista === 'crear' && esVideo()) { ir('arte'); }
            } else {
                texto('[data-ci-estado-imagen]', json.message || 'No se pudo generar el video.');
                guardarYa();
            }
            pintarVideoIA();
        }).catch(function () {
            programarSondeoGen(ESPERA_SONDEO * 2);
        });
    }

    function animarVideo() {
        var cuadro = estado.vCuadro;
        if (!cuadro || !cuadro.token) { return Promise.resolve(); }
        return pedirJson({action: 'video_animar', imagen_ia: cuadro.token, movimiento: campoV('movimiento').value,
            segundos: campoV('segundos').value, borrador: estado.borrador, tipo: estado.tipo}).then(function (json) {
            if (json.error || !json.id) {
                texto('[data-ci-estado-imagen]', json.message || 'No se pudo pedir el video.');
                return;
            }
            estado.videoGen = {id: String(json.id), segundos: json.segundos, inicio: Date.now()};
            adoptarBorrador(json.borrador);
            texto('[data-ci-estado-imagen]', '');
            pintarVideoIA();
            guardarYa();
            programarSondeoGen(ESPERA_SONDEO);
        }).catch(function () {
            texto('[data-ci-estado-imagen]', 'No se pudo pedir el video. Inténtalo de nuevo.');
        });
    }

    function generarVideoIA(boton) {
        if (estado.videoGen) { return; }
        var cerrar;
        var prod = producto();
        if (primerCuadro() !== 'mia' && prod.tokens.length && prod.modo === 'tal_cual') {
            estado.vCuadro = {token: prod.tokens[0], url: prod.urls[0], propia: true};
            boton.disabled = true;
            cerrar = cargando(boton, 'Pidiendo tu video con IA…', 'La IA de video anima la foto de tu producto.', true);
            animarVideo().then(function () { cerrar(); pintarVideoIA(); });
            return;
        }
        if (primerCuadro() === 'mia') {
            if (!estado.vCuadro || !estado.vCuadro.propia) {
                texto('[data-ci-estado-imagen]', 'Sube la foto que la IA va a animar.');
                return;
            }
            boton.disabled = true;
            cerrar = cargando(boton, 'Pidiendo tu video con IA…', 'La IA de video anima tu foto.', true);
            animarVideo().then(function () { cerrar(); pintarVideoIA(); });
            return;
        }
        var escena = campoV('escena').value.trim() || $('[data-ci-campo="escena"]').value.trim() || $('[data-ci-idea]').value.trim();
        if (!escena && !prod.tokens.length) {
            texto('[data-ci-estado-imagen]', 'Cuenta qué debe mostrar el video.');
            campoV('escena').focus();
            return;
        }
        boton.disabled = true;
        texto('[data-ci-estado-imagen]', '');
        cerrar = cargando(boton, prod.tokens.length ? 'La IA está mejorando la foto de tu producto…' : 'Generando el primer cuadro 9:16 de tu video…',
            'Después la IA de video lo anima.', true);
        pedirJson({action: 'tipos_imagen', tipo: 'video', escena: escena, estilo: campoV('estilo').value,
            posicion: marcado('ci_posicion') || 'arriba', productos: prod.tokens.length ? JSON.stringify(prod.tokens) : ''}).then(function (json) {
            if (json.error || !json.imagen) { throw new Error(json.message || 'No se pudo generar la imagen.'); }
            if (json.imagen.tal_cual && window.CIReferencias) { window.CIReferencias.avisoProducto('ci', json.imagen.aviso || ''); }
            estado.vCuadro = {token: json.imagen.token, url: json.imagen.url, propia: !!json.imagen.tal_cual};
            pintarVideoIA();
            guardarYa();
            return animarVideo();
        }).catch(function (error) {
            texto('[data-ci-estado-imagen]', error.message || 'No se pudo generar el video.');
        }).then(function () {
            cerrar();
            pintarVideoIA();
        });
    }

    function subirCuadro(entrada) {
        var archivo = entrada.files && entrada.files[0];
        if (!archivo) { return; }
        var cerrar = cargando(entrada, 'Subiendo tu foto…', 'Será el primer cuadro de tu video.');
        pedirJson({action: 'arte_subir', tipo: 'video', foto: archivo}).then(function (json) {
            if (json.error || !json.token) {
                texto('[data-ci-estado-imagen]', json.message || 'No se pudo subir la foto.');
                return;
            }
            estado.vCuadro = {token: json.token, url: json.url, propia: true};
            texto('[data-ci-estado-imagen]', 'Listo: pulsa «Animar mi imagen con IA».');
            guardarYa();
        }).catch(function () {
            texto('[data-ci-estado-imagen]', 'No se pudo subir la foto. Inténtalo de nuevo.');
        }).then(function () {
            cerrar();
            entrada.value = '';
            pintarVideoIA();
        });
    }

    function cambiarImagenIA(boton, pedido) {
        var escena = ($('[data-ci-campo="escena"]').value || '').trim() || $('[data-ci-idea]').value.trim();
        boton.disabled = true;
        editor.texto('[data-ci-ia-estado]', '');
        var listo = cargando(boton, 'La IA está cambiando tu imagen…', 'Puede tardar hasta un minuto. No cierres esta página.');
        pedirJson({action: 'ia_cambiar_imagen', imagen_ia: estado.token, pieza: estado.token ? '' : estado.pieza, pedido: pedido, escena: escena,
            estilo: marcado('ci_estilo'), posicion: marcado('ci_arte_posicion') || marcado('ci_posicion'),
            tipo: estado.tipo}).then(function (json) {
            if (json.error) { editor.texto('[data-ci-ia-estado]', json.message); return; }
            if (!json.imagen || !json.imagen.token) { editor.texto('[data-ci-ia-estado]', 'No llegó ninguna imagen. Inténtalo de nuevo.'); return; }
            editor.guardarDeshacer(true);
            estado.imagenes.push({token: json.imagen.token, url: json.imagen.url});
            estado.token = json.imagen.token;
            pintarTira();
            componer();
            guardarYa();
            editor.texto('[data-ci-ia-estado]', 'Listo: la imagen nueva quedó elegida y está en la tira. «Deshacer» vuelve a la anterior.');
            editor.pintarBarra();
        }).catch(function () {
            editor.texto('[data-ci-ia-estado]', 'No se pudo cambiar la imagen. Inténtalo de nuevo.');
        }).then(function () { listo(); boton.disabled = false; });
    }

    function capa() {
        clearTimeout(temporizadorCapa);
        temporizadorCapa = setTimeout(function () {
            var datos = base();
            datos.action = 'video_capa';
            pedirImagen(datos).then(function (resultado) {
                cambiarUrl($e('[data-ci-capa]'), resultado.blob, 'capaUrl');
            }).catch(function () {});
        }, ESPERA * 2);
    }

    function mostrarVideo() {
        var caja = $e('[data-ci-video-caja]');
        var video = $e('[data-ci-video]');
        var conVideo = esVideo() && Boolean(estado.video);
        caja.hidden = !conVideo;
        $e('[data-ci-previa]').hidden = conVideo;
        if (conVideo && video.getAttribute('src') !== estado.video) {
            video.src = estado.video;
            video.play().catch(function () {});
        }
    }

    function segunTipo() {
        var elegido = marcado('ci_tipo') || 'publicacion';
        var conMedio = elegido === 'publicacion' || elegido === 'historia';
        $('[data-ci-medio-caja]').hidden = !conMedio;
        var medio = conMedio ? (marcado('ci_medio') || 'imagen') : 'imagen';
        estado.tipo = medio === 'video' && elegido === 'publicacion' ? 'video' : elegido;
        estado.medio = medio === 'video' && elegido === 'historia' ? 'video' : '';
        var nota = $('[data-ci-medio-nota]');
        nota.hidden = !conMedio || medio !== 'video';
        nota.textContent = elegido === 'historia' ? 'Tu historia sale como video vertical 9:16 de 3 a 60 s en Instagram y Facebook, y dura 24 h.'
            : 'Tu publicación sale como video vertical 9:16: reel en Instagram y Facebook, y video en TikTok, LinkedIn y YouTube.';
        var video = esVideo();
        $$('[data-ci-solo-video]').forEach(function (nodo) { nodo.hidden = !video; });
        $$('[data-ci-solo-imagen]').forEach(function (nodo) { nodo.hidden = video; });
        texto('[data-ci-titulo-medio]', video ? 'Video' : 'Imagen');
        texto('[data-ci-etiqueta-medio]', video ? 'Video' : 'Imagen');
        texto('[data-ci-titulo-editor]', video ? 'Ajusta tu video' : 'Ajusta tu arte');
        var activo = $('.ci-segmento-activo[data-ci-origen]');
        if (!activo || activo.hidden) { origen(video ? 'video' : 'ia'); }
        if (estado.tipo === 'historia' || video) {
            var permitidas = (raiz.dataset.ciHistoria || '').split(' ');
            ['ci_posicion', 'ci_arte_posicion'].forEach(function (nombre) {
                if (permitidas.indexOf(marcado(nombre)) === -1) { marcar(nombre, 'arriba'); }
            });
        }
        pasara();
        mostrarVideo();
        pintarVideoIA();
    }

    function origen(clave) {
        $$('[data-ci-origen]').forEach(function (boton) {
            var activo = boton.dataset.ciOrigen === clave;
            boton.classList.toggle('ci-segmento-activo', activo);
            boton.setAttribute('aria-selected', activo ? 'true' : 'false');
        });
        $$('[data-ci-panel-origen]').forEach(function (panel) { panel.hidden = panel.dataset.ciPanelOrigen !== clave; });
    }

    function pasara() {
        var n = $('[data-ci-variantes]').value;
        var forma = estado.tipo === 'historia' ? ' Será vertical 9:16, a pantalla completa.' : ' Será vertical 4:5, la del feed.';
        texto('[data-ci-pasara-texto]', (raiz.dataset.ciPasara || '').replace('{n}', n) + forma);
    }

    function llenarTextos(json, soloCopy) {
        if (!soloCopy) {
            CAMPOS.forEach(function (campo) {
                var control = $('[data-ci-campo="' + campo + '"]');
                if (control && typeof json[campo] === 'string') { control.value = json[campo]; }
            });
            if (json.escena) {
                $('[data-ci-campo="escena"]').value = json.escena;
                if (vPanel && !campoV('escena').value.trim()) { campoV('escena').value = json.escena; }
            }
            if (json.posicion) {
                marcar('ci_posicion', json.posicion);
                marcar('ci_arte_posicion', json.posicion);
            }
        }
        $('[data-ci-copy]').value = json.copy || '';
        $('[data-ci-hashtags]').value = (json.hashtags || []).join(' ');
        espejar();
    }

    function generarTextos(boton) {
        var idea = $('[data-ci-idea]').value.trim();
        if (!idea) { texto('[data-ci-estado-textos]', 'Describe tu post: de qué trata, a quién va y qué quieres lograr.'); return; }
        boton.disabled = true;
        texto('[data-ci-estado-textos]', 'Escribiendo los textos…');
        var listo = cargando(boton, 'La IA está escribiendo tus textos…', 'Título, subtítulo, botón, copy y hashtags. Suele tardar entre 5 y 30 segundos.');
        pedirJson({action: 'ia_textos', idea: idea, tipo: estado.tipo, productos: producto().cantidad}).then(function (json) {
            if (json.error) { texto('[data-ci-estado-textos]', json.message); return; }
            llenarTextos(json, false);
            guardarYa();
            texto('[data-ci-textos-nombre]', 'Volver a generar textos');
            texto('[data-ci-estado-textos]', 'Listo: revisa y ajusta los textos. Ahora la imagen.');
        }).catch(function () {
            texto('[data-ci-estado-textos]', 'No se pudieron generar los textos. Inténtalo de nuevo.');
        }).then(function () { listo(); boton.disabled = false; });
    }

    function otroCopy(boton) {
        var idea = $('[data-ci-idea]').value.trim();
        if (!idea) { texto('[data-ci-estado-copy]', 'Escribe la idea del post en «Crear post».'); return; }
        boton.disabled = true;
        texto('[data-ci-estado-copy]', 'Escribiendo otro copy…');
        var listo = cargando(boton, 'La IA está escribiendo otro copy…', 'El título y la imagen no cambian.');
        pedirJson({action: 'ia_textos', idea: idea, tipo: estado.tipo, productos: producto().cantidad}).then(function (json) {
            if (json.error) { texto('[data-ci-estado-copy]', json.message); return; }
            llenarTextos(json, true);
            guardarYa();
            texto('[data-ci-estado-copy]', 'Listo: el título y la imagen no cambiaron.');
        }).catch(function () {
            texto('[data-ci-estado-copy]', 'No se pudo escribir otro copy.');
        }).then(function () { listo(); boton.disabled = false; });
    }

    function pintarTira() {
        var tira = $('[data-ci-tira]');
        tira.textContent = '';
        estado.imagenes.forEach(function (imagen, indice) {
            var boton = document.createElement('button');
            boton.type = 'button';
            boton.className = 'ci-variante';
            boton.dataset.ciToken = imagen.token;
            boton.setAttribute('aria-pressed', imagen.token === estado.token ? 'true' : 'false');
            boton.setAttribute('aria-label', 'Usar la variante ' + (indice + 1));
            var foto = document.createElement('img');
            foto.src = imagen.url;
            foto.alt = 'Variante ' + (indice + 1);
            boton.appendChild(foto);
            tira.appendChild(boton);
        });
    }

    function usarProductoTalCual(prod) {
        estado.imagenes = prod.tokens.map(function (token, indice) { return {token: token, url: prod.urls[indice], propia: true}; });
        estado.token = estado.imagenes[0].token;
        guardarYa();
        marcar('ci_arte_posicion', marcado('ci_posicion'));
        texto('[data-ci-estado-imagen]', '');
        pintarTira();
        ir('arte');
    }

    function generarImagen(boton) {
        var prod = producto();
        if (prod.tokens.length && prod.modo === 'tal_cual') { usarProductoTalCual(prod); return; }
        if (raiz.dataset.ciSinImagen) { texto('[data-ci-estado-imagen]', raiz.dataset.ciSinImagen); return; }
        var escena = $('[data-ci-campo="escena"]').value.trim() || $('[data-ci-idea]').value.trim();
        if (!escena && !prod.tokens.length) { texto('[data-ci-estado-imagen]', 'Cuenta qué debe mostrar la imagen.'); return; }
        boton.disabled = true;
        texto('[data-ci-estado-imagen]', 'Generando las imágenes. Puede tardar hasta un minuto…');
        var listo = cargando(boton, prod.tokens.length ? 'La IA está mejorando la foto de tu producto…' : 'Generando tus imágenes con IA…',
            'Puede tardar hasta un minuto. No cierres esta página.');
        pedirJson({action: 'ia_variantes', escena: escena, estilo: marcado('ci_estilo'), posicion: marcado('ci_posicion'),
            variantes: $('[data-ci-variantes]').value, tipo: estado.tipo,
            productos: prod.tokens.length ? JSON.stringify(prod.tokens) : ''}).then(function (json) {
            if (json.error) { texto('[data-ci-estado-imagen]', json.message); return; }
            if (json.tal_cual) {
                if (window.CIReferencias) { window.CIReferencias.avisoProducto('ci', json.aviso || ''); }
                usarProductoTalCual(prod);
                return;
            }
            estado.imagenes = json.imagenes || [];
            if (!estado.imagenes.length) { texto('[data-ci-estado-imagen]', 'No llegó ninguna imagen. Inténtalo de nuevo.'); return; }
            estado.token = estado.imagenes[0].token;
            guardarYa();
            marcar('ci_arte_posicion', marcado('ci_posicion'));
            texto('[data-ci-estado-imagen]', '');
            pintarTira();
            ir('arte');
        }).catch(function () {
            texto('[data-ci-estado-imagen]', 'No se pudo generar la imagen. Inténtalo de nuevo.');
        }).then(function () { listo(); boton.disabled = false; });
    }

    function subir(entrada) {
        var archivo = entrada.files && entrada.files[0];
        if (!archivo) { return; }
        var video = entrada.dataset.ciSubir === 'video';
        texto('[data-ci-estado-imagen]', video ? 'Subiendo tu video… puede tardar un poco.' : 'Subiendo tu foto…');
        editor.texto('[data-ci-estado-arte]', video ? 'Subiendo tu video…' : 'Subiendo tu foto…');
        var datos = {action: video ? 'video_subir' : 'arte_subir', tipo: estado.tipo};
        datos[video ? 'video' : 'foto'] = archivo;
        pedirJson(datos).then(function (json) {
            entrada.value = '';
            if (json.error) {
                texto('[data-ci-estado-imagen]', json.message);
                editor.texto('[data-ci-estado-arte]', json.message);
                return;
            }
            estado.token = json.token;
            estado.video = video ? (json.video || '') : estado.video;
            estado.imagenes = estado.imagenes.filter(function (imagen) { return !imagen.propia; });
            estado.imagenes.unshift({token: json.token, url: json.url, propia: true});
            guardarYa();
            texto('[data-ci-estado-imagen]', '');
            pintarTira();
            mostrarVideo();
            ir('arte');
        }).catch(function () {
            texto('[data-ci-estado-imagen]', 'No se pudo subir el archivo. Inténtalo de nuevo.');
        });
    }

    function tiposDeRed(caja) {
        return (caja.dataset.ciRedTipos || '').split(' ');
    }

    function redesMarcadas() {
        var redes = [];
        $$('[data-ci-cuenta]:checked').forEach(function (cuenta) {
            var caja = cuenta.closest('[data-ci-red-caja]');
            if (caja && !cuenta.disabled && tiposDeRed(caja).indexOf(estado.tipo) !== -1 && redes.indexOf(cuenta.dataset.ciCuenta) === -1) {
                redes.push(cuenta.dataset.ciCuenta);
            }
        });
        return redes;
    }

    function opcionesRed(red) {
        var lista = esVideo() ? (formatos.video || []) : (formatos[estado.tipo] || []);
        for (var i = 0; i < lista.length; i += 1) {
            if (lista[i].red === red) { return lista[i]; }
        }
        return null;
    }

    function duracionVideo() {
        if (!esVideo() || !estado.video) { return null; }
        if (estado.videoMeta && estado.videoMeta.url === estado.video) { return estado.videoMeta.segundos; }
        var url = estado.video;
        estado.videoMeta = {url: url, segundos: null};
        var sonda = document.createElement('video');
        sonda.preload = 'metadata';
        sonda.onloadedmetadata = function () {
            if (estado.videoMeta && estado.videoMeta.url === url && isFinite(sonda.duration)) {
                estado.videoMeta.segundos = Math.round(sonda.duration);
                pintarRedes();
            }
        };
        sonda.src = url;
        return null;
    }

    function motivoVideo(caja) {
        var rango = ((esHistoria() ? caja.dataset.ciRedHistoriaSeg : caja.dataset.ciRedReelSeg) || '').split('-');
        var segundos = duracionVideo();
        if (rango.length !== 2 || segundos === null) { return ''; }
        var minimo = parseInt(rango[0], 10);
        var maximo = parseInt(rango[1], 10);
        if (segundos >= minimo && segundos <= maximo) { return ''; }
        var tope = maximo > 90 && maximo % 60 === 0 ? minimo + ' s a ' + (maximo / 60) + ' min' : minimo + ' a ' + maximo + ' s';
        var dura = segundos >= 60 ? Math.floor(segundos / 60) + ' min ' + String(segundos % 60).padStart(2, '0') + ' s' : segundos + ' s';
        return nombreRed(caja.dataset.ciRedCaja) + ': ' + (esHistoria() ? 'la historia' : 'el reel') + ' debe durar de ' + tope + '; tu video dura ' + dura + '.';
    }

    function pintarRedes() {
        var previos = estado.formatosElegidos || {};
        $$('[data-ci-red-caja]').forEach(function (caja) {
            var red = caja.dataset.ciRedCaja;
            var admite = tiposDeRed(caja).indexOf(estado.tipo) !== -1;
            var motivo = admite ? motivoVideo(caja) : '';
            if (motivo) { admite = false; }
            var cuadro = $('.ci-red', caja);
            var nota = $('[data-ci-red-no]', caja);
            if (!nota.dataset.ciTexto) { nota.dataset.ciTexto = nota.textContent; }
            nota.textContent = motivo || nota.dataset.ciTexto;
            cuadro.classList.toggle('ci-red-apagada', !admite);
            nota.hidden = admite;
            $$('[data-ci-cuenta]', caja).forEach(function (cuenta) { cuenta.disabled = !admite; });
            cuadro.classList.toggle('ci-red-elegida', admite && $$('[data-ci-cuenta]:checked', caja).length > 0);
            var zona = $('[data-ci-formatos-de]', caja);
            zona.textContent = '';
            if (!admite) { return; }
            var opciones = opcionesRed(red);
            if (!opciones) {
                if (esVideo()) {
                    var nota = document.createElement('span');
                    nota.className = 'ci-tenue';
                    nota.textContent = 'Video vertical 9:16 · 1080×1920';
                    zona.appendChild(nota);
                }
                return;
            }
            var elegidos = previos[red] ? [].concat(previos[red]) : null;
            var propios = opciones.formatos.filter(function (formato) { return !formato.aparte; });
            var apartes = opciones.formatos.filter(function (formato) { return formato.aparte; });
            var elegido = propios.filter(function (formato) { return elegidos && elegidos.indexOf(formato.clave) !== -1; })[0] || propios[0];
            if (propios.length) {
                var titulo = document.createElement('span');
                titulo.className = 'ci-red-formato-titulo';
                titulo.textContent = esHistoria() ? 'Historia' : (red === 'instagram' || red === 'facebook' ? 'Publicación en el feed' : 'Publicación');
                zona.appendChild(titulo);
            }
            propios.forEach(function (formato) {
                zona.appendChild(opcionFormato(red, formato, 'radio', formato === elegido));
            });
            apartes.forEach(function (formato) {
                var casilla = opcionFormato(red, formato, 'checkbox', Boolean(elegidos && elegidos.indexOf(formato.clave) !== -1));
                $('label', casilla).textContent = 'También como ' + formato.nombre.split(' ')[0].toLowerCase() + ' ';
                var aparte = document.createElement('span');
                aparte.className = 'ci-tenue';
                aparte.textContent = formato.medidas + ' · pieza aparte';
                $('label', casilla).appendChild(aparte);
                zona.appendChild(casilla);
            });
            var otros = propios.filter(function (formato) { return formato !== elegido; });
            if (otros.length && !esVideo()) {
                var descarga = document.createElement('div');
                descarga.className = 'ci-red-descarga';
                var rotulo = document.createElement('span');
                rotulo.className = 'ci-tenue';
                rotulo.textContent = 'Solo para descargar:';
                descarga.appendChild(rotulo);
                otros.forEach(function (formato) {
                    var boton = document.createElement('button');
                    boton.type = 'button';
                    boton.className = 'btn btn-light btn-sm';
                    boton.dataset.ciDescargar = red;
                    boton.dataset.ciDescargarFormato = formato.clave;
                    boton.textContent = formato.nombre;
                    descarga.appendChild(boton);
                });
                zona.appendChild(descarga);
            }
        });
        guardarFormatos();
        $$('[data-ci-red-caja]').forEach(function (caja) { asegurarCuenta(caja.dataset.ciRedCaja); });
        pintarCopys();
        extras();
        pintarResumen();
        pintarDescarga();
    }

    function esHistoria() {
        return estado.tipo === 'historia';
    }

    function opcionFormato(red, formato, clase, marcada) {
        var envoltura = document.createElement('div');
        envoltura.className = 'form-check';
        var casilla = document.createElement('input');
        casilla.type = clase;
        casilla.className = 'form-check-input';
        casilla.id = 'ci-formato-' + red + '-' + formato.clave;
        casilla.value = formato.clave;
        casilla.dataset.ciFormato = red;
        if (clase === 'radio') { casilla.name = 'ci_feed_' + red; }
        casilla.checked = marcada;
        var etiqueta = document.createElement('label');
        etiqueta.className = 'form-check-label';
        etiqueta.htmlFor = casilla.id;
        etiqueta.textContent = formato.nombre + ' ';
        var medida = document.createElement('span');
        medida.className = 'ci-tenue';
        medida.textContent = formato.medidas;
        etiqueta.appendChild(medida);
        envoltura.appendChild(casilla);
        envoltura.appendChild(etiqueta);
        return envoltura;
    }

    function formatosParaEnviar() {
        var redes = redesMarcadas();
        var tocados = estado.formatosTocados || {};
        var salida = {};
        Object.keys(estado.formatosElegidos || {}).forEach(function (red) {
            if (redes.indexOf(red) !== -1 || tocados[red]) { salida[red] = estado.formatosElegidos[red]; }
        });
        return salida;
    }

    function redSinCuenta() {
        var redes = redesMarcadas();
        var formatos = formatosParaEnviar();
        return Object.keys(formatos).filter(function (red) { return formatos[red].length && redes.indexOf(red) === -1; })[0] || '';
    }

    function aprueba() {
        var cuentas = $$('[data-ci-cuenta]:checked').filter(function (cuenta) { return !cuenta.disabled; });
        return cuentas.length > 0 && cuentas.every(function (cuenta) { return cuenta.hasAttribute('data-ci-aprueba'); });
    }

    function lineaResumen(red) {
        var nombre = nombreRed(red);
        if (esVideo() && esHistoria()) { return nombre + ': 1 historia en video (24 h)'; }
        if (esVideo()) {
            if (red === 'instagram' || red === 'facebook') { return nombre + ': 1 reel'; }
            return nombre + ': 1 video';
        }
        if (esHistoria()) { return nombre + ': 1 historia (24 h)'; }
        var opciones = opcionesRed(red);
        if (!opciones) { return nombre + ': 1 publicación'; }
        var elegidos = [].concat((estado.formatosElegidos || {})[red] || []);
        var propios = opciones.formatos.filter(function (f) { return !f.aparte; });
        var propio = propios.filter(function (f) { return elegidos.indexOf(f.clave) !== -1; })[0] || propios[0];
        var proporcion = propio ? propio.nombre.replace(/^[^0-9]*/, '') : '';
        var texto;
        if (propio && propio.clave === 'tiktok') {
            texto = nombre + ': 1 foto vertical';
        } else {
            texto = nombre + ': 1 publicación ' + proporcion + (red === 'instagram' || red === 'facebook' ? ' en el feed' : '');
        }
        opciones.formatos.forEach(function (f) {
            if (f.aparte && elegidos.indexOf(f.clave) !== -1) { texto += ' + 1 historia (24 h)'; }
        });
        return texto;
    }

    function pintarResumen() {
        var caja = $('[data-ci-resumen]');
        if (!caja) { return; }
        var redes = redesMarcadas();
        caja.hidden = !redes.length;
        if (!redes.length) { return; }
        var lista = $('[data-ci-resumen-lista]');
        lista.textContent = '';
        redes.forEach(function (red) {
            var item = document.createElement('li');
            item.textContent = lineaResumen(red);
            lista.appendChild(item);
        });
        var ahora = $('[data-ci-ahora]');
        var cuando;
        if (ahora && ahora.checked) {
            cuando = aprueba() ? 'Como puedes aprobar, queda aprobado y se publica ahora mismo.'
                : 'Queda «Por aprobar»: saldrá apenas el dueño o un supervisor lo apruebe.';
        } else {
            cuando = aprueba() ? 'Queda «Por aprobar» a la hora elegida; puedes aprobarlo desde el Planificador.'
                : 'Queda «Por aprobar» a la hora elegida, hasta que el dueño o un supervisor lo apruebe.';
        }
        texto('[data-ci-resumen-texto]', cuando);
    }

    function guardarFormatos() {
        var datos = {};
        $$('[data-ci-formato]:checked').forEach(function (casilla) {
            var red = casilla.dataset.ciFormato;
            datos[red] = (datos[red] || []).concat([casilla.value]);
        });
        estado.formatosElegidos = datos;
    }

    function nombreRed(red) {
        var caja = $('[data-ci-red-caja="' + red + '"] .ci-red-nombre');
        return caja ? caja.textContent.trim() : red;
    }

    function pintarCopys() {
        var redes = redesMarcadas();
        var pestanas = $('[data-ci-copy-pestanas]');
        var paneles = $('[data-ci-copy-paneles]');
        var previos = estado.textosRed || {};
        $$('[data-ci-copy-red]').forEach(function (caja) { previos[caja.dataset.ciCopyRed] = caja.value; });
        estado.textosRed = previos;
        pestanas.textContent = '';
        paneles.textContent = '';
        $('[data-ci-copy-vacio]').hidden = redes.length > 0;
        redes.forEach(function (red, indice) {
            var pestana = document.createElement('button');
            pestana.type = 'button';
            pestana.className = 'ci-pildora' + (indice === 0 ? ' ci-pildora-activa' : '');
            pestana.textContent = nombreRed(red);
            pestana.setAttribute('role', 'tab');
            pestana.setAttribute('aria-selected', indice === 0 ? 'true' : 'false');
            pestana.dataset.ciCopyPestana = red;
            pestanas.appendChild(pestana);
            var panel = document.createElement('div');
            panel.className = 'ci-copy-panel';
            panel.hidden = indice !== 0;
            panel.dataset.ciCopyPanel = red;
            var area = document.createElement('textarea');
            area.className = 'form-control';
            area.rows = 6;
            area.maxLength = 5000;
            area.id = 'ci-copy-' + red;
            area.setAttribute('aria-label', 'Copy para ' + nombreRed(red));
            area.dataset.ciCopyRed = red;
            area.value = typeof previos[red] === 'string' && previos[red] ? previos[red] : textoPost();
            var fila = document.createElement('div');
            fila.className = 'ci-fila ci-fila-apretada';
            var copiar = document.createElement('button');
            copiar.type = 'button';
            copiar.className = 'btn btn-light btn-sm';
            copiar.dataset.ciCopiar = area.id;
            copiar.textContent = 'Copiar';
            var cuenta = document.createElement('span');
            cuenta.className = 'ci-tenue';
            cuenta.dataset.ciCuentaCaracteres = '';
            cuenta.textContent = area.value.length + ' caracteres';
            fila.appendChild(copiar);
            fila.appendChild(cuenta);
            panel.appendChild(area);
            panel.appendChild(fila);
            paneles.appendChild(panel);
        });
    }

    function extras() {
        var redes = redesMarcadas();
        var tiktok = $('[data-ci-tiktok]');
        tiktok.hidden = redes.indexOf('tiktok') === -1;
        $('[data-ci-youtube]').hidden = redes.indexOf('youtube') === -1;
        var titulo = $('[data-ci-yt-titulo]');
        if (!titulo.value) { titulo.value = $('[data-ci-campo="titulo_arte"]').value; }
        if (!tiktok.hidden) { creadorTiktok(); }
    }

    function creadorTiktok() {
        var cuenta = $('[data-ci-cuenta="tiktok"]:checked');
        var lista = $('[data-ci-tiktok-privacidad]');
        if (!cuenta || lista.dataset.ciCuenta === cuenta.value) { return; }
        lista.dataset.ciCuenta = cuenta.value;
        fetch(raiz.dataset.ciPlanificador + '?tiktok_creador=' + encodeURIComponent(cuenta.value), {credentials: 'same-origin'})
            .then(function (respuesta) { return respuesta.json(); }).then(function (json) {
                var elegida = lista.dataset.ciElegida || lista.value;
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
                var comentarios = $('[data-ci-tiktok-comentarios]');
                comentarios.disabled = json.comentarios === false;
            }).catch(function () {});
    }

    function adaptar() {
        var grilla = $('[data-ci-adaptados]');
        var redes = redesMarcadas();
        estado.urls.forEach(function (url) { URL.revokeObjectURL(url); });
        estado.urls = [];
        estado.adaptados = [];
        grilla.textContent = '';
        if (esVideo()) {
            texto('[data-ci-estado-adaptar]', 'El video sale en 9:16 en todas las redes: la vista previa es la de tu editor.');
            return;
        }
        if (!redes.length) { texto('[data-ci-estado-adaptar]', 'Marca al menos una cuenta.'); return; }
        $('[data-ci-adaptados-caja]').hidden = false;
        texto('[data-ci-estado-adaptar]', 'Adaptando tu arte…');
        var pares = paresElegidos();
        pares.forEach(function (par) { estado.adaptados.push([par[0].red, par[1].clave]); });
        return prepararHorizontal(pares).then(function () {
            pasaraCalidad();
            return pintarAdaptados(grilla, pares);
        });
    }

    function programarAdaptar() {
        window.clearTimeout(adaptacion.temporizador);
        adaptacion.temporizador = window.setTimeout(correrAdaptar, ESPERA_ADAPTAR);
    }

    function correrAdaptar() {
        if (adaptacion.corriendo) {
            adaptacion.pendiente = true;
            return;
        }
        if (esVideo() || !redesMarcadas().length) {
            adaptar();
            return;
        }
        adaptacion.corriendo = true;
        var caja = $('[data-ci-adaptados-caja]');
        caja.hidden = false;
        var listo = cargando(caja, 'Adaptando tu arte a cada red…', 'Así se verá en cada formato que marcaste.');
        Promise.resolve(adaptar()).catch(function () {}).then(function () {
            listo();
            adaptacion.corriendo = false;
            if (adaptacion.pendiente) {
                adaptacion.pendiente = false;
                correrAdaptar();
            }
        });
    }

    function cuentasDe(caja) {
        return $$('[data-ci-cuenta]', caja).filter(function (cuenta) { return !cuenta.disabled; });
    }

    function asegurarCuenta(red, marcarSola) {
        var caja = $('[data-ci-red-caja="' + red + '"]');
        if (!caja) { return; }
        var cuentas = cuentasDe(caja);
        var marcadas = cuentas.filter(function (cuenta) { return cuenta.checked; });
        var formatos = $$('[data-ci-formato]:checked', caja);
        if (marcarSola && formatos.length && !marcadas.length && cuentas.length === 1) {
            cuentas[0].checked = true;
            marcadas = cuentas;
        }
        var aviso = $('[data-ci-red-elige]', caja);
        if (aviso) { aviso.hidden = !(formatos.length && !marcadas.length && cuentas.length > 1); }
    }

    function pintarAdaptados(grilla, pares) {
        return Promise.all(pares.map(function (par) {
            var columna = document.createElement('div');
            columna.className = 'col-6 col-md-4 col-xl-3';
            var figura = document.createElement('figure');
            figura.className = 'ci-adaptado';
            var imagen = document.createElement('img');
            imagen.alt = par[0].nombre + ' · ' + par[1].nombre;
            var pie = document.createElement('figcaption');
            var nombre = document.createElement('strong');
            nombre.textContent = par[0].nombre + ' · ' + par[1].nombre.toLowerCase();
            var medida = document.createElement('span');
            medida.className = 'ci-tenue d-block';
            medida.textContent = par[1].medidas;
            var descargar = document.createElement('button');
            descargar.type = 'button';
            descargar.className = 'btn btn-light btn-sm mt-1';
            descargar.textContent = 'Descargar';
            descargar.dataset.ciDescargar = par[0].red;
            descargar.dataset.ciDescargarFormato = par[1].clave;
            pie.appendChild(nombre);
            pie.appendChild(medida);
            pie.appendChild(descargar);
            figura.appendChild(imagen);
            figura.appendChild(pie);
            columna.appendChild(figura);
            grilla.appendChild(columna);
            if (calidadActiva() && esFormatoHorizontal(par[1])) {
                var nota = document.createElement('span');
                nota.className = 'ci-adaptado-nota d-block' + (estado.horizontales[par[1].clave] ? '' : ' ci-adaptado-nota-fallo');
                nota.textContent = estado.horizontales[par[1].clave] ? 'Imagen nueva con IA en horizontal'
                    : (estado.horizontalFallo || 'No se pudo crear la imagen horizontal') + ' Se adaptó tu arte.';
                pie.insertBefore(nota, descargar);
            }
            var datos = base();
            datos.action = 'arte_adaptar';
            datos.red = par[0].red;
            datos.formato = par[1].clave;
            return pedirImagen(datos).then(function (resultado) {
                var url = URL.createObjectURL(resultado.blob);
                estado.urls.push(url);
                imagen.src = url;
            }).catch(function (error) {
                medida.textContent = (error && error.message) || 'No se pudo adaptar.';
            });
        })).then(function () {
            texto('[data-ci-estado-adaptar]', 'Listo: así sale en cada red.');
        });
    }

    function descargar(red, formato) {
        var datos = base();
        datos.action = 'arte_adaptar';
        datos.red = red;
        datos.formato = formato;
        datos.completo = '1';
        return pedirImagen(datos).then(function (resultado) {
            var url = URL.createObjectURL(resultado.blob);
            var enlace = document.createElement('a');
            enlace.href = url;
            enlace.download = 'arte-' + red + '-' + formato + '.jpg';
            document.body.appendChild(enlace);
            enlace.click();
            enlace.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        }).catch(function () {});
    }

    function descargarTodo(boton) {
        var listo;
        var antes = estado.adaptados.length ? Promise.resolve() : (adaptar() || Promise.resolve());
        antes.then(function () {
            if (!estado.adaptados.length) { return; }
            listo = cargando(boton, 'Armando tu .zip…', 'Todas las redes y formatos a tamaño completo, con el copy de cada red.', true);
            var datos = base();
            datos.action = 'descargar_zip';
            datos.pares = JSON.stringify(estado.adaptados);
            datos.textos_red = JSON.stringify(textosRed());
            datos.texto = textoPost();
            return pedir(datos).then(function (respuesta) {
                if (!respuesta.ok) {
                    return respuesta.json().then(function (json) { throw new Error((json && json.message) || ''); });
                }
                return respuesta.blob();
            }).then(function (blob) {
                var url = URL.createObjectURL(blob);
                var enlace = document.createElement('a');
                enlace.href = url;
                enlace.download = 'crear-con-ia.zip';
                document.body.appendChild(enlace);
                enlace.click();
                enlace.remove();
                setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
                texto('[data-ci-estado-adaptar]', 'Listo: descargaste todo en un .zip.');
            }).catch(function (error) {
                texto('[data-ci-estado-adaptar]', (error && error.message) || 'No se pudo armar el .zip. Inténtalo de nuevo.');
            });
        }).then(function () { if (listo) { listo(); } });
    }

    function pintarDescarga() {
        var caja = $('[data-ci-descarga-todas]');
        if (!caja) { return; }
        var lista = descargaLista[esVideo() ? 'video' : estado.tipo];
        caja.hidden = !lista;
        var vacio = $('[data-ci-descarga-lista]', caja);
        vacio.textContent = '';
        (lista || []).forEach(function (red) {
            var item = document.createElement('li');
            item.textContent = red.nombre + ': ' + red.formatos.map(function (f) { return f.nombre + ' ' + f.medidas; }).join(' · ');
            vacio.appendChild(item);
        });
        $('[data-ci-video-formatos]', caja).hidden = !esVideo();
    }

    function pedirArchivo(datos, nombre, mensaje, detalle) {
        var error = $('[data-ci-error]');
        error.hidden = true;
        var listo = cargando(document.body, mensaje, detalle, true);
        return pedir(datos).then(function (respuesta) {
            if (!respuesta.ok) {
                return respuesta.json().then(function (json) { throw new Error((json && json.message) || ''); });
            }
            return respuesta.blob();
        }).then(function (blob) {
            var url = URL.createObjectURL(blob);
            var enlace = document.createElement('a');
            enlace.href = url;
            enlace.download = nombre;
            document.body.appendChild(enlace);
            enlace.click();
            enlace.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
            guardarBorrador();
        }).catch(function (fallo) {
            error.textContent = (fallo && fallo.message) || 'No se pudo armar la descarga. Inténtalo de nuevo.';
            error.hidden = false;
        }).then(function () { listo(); });
    }

    function datosDescarga(accion) {
        var datos = base();
        datos.action = accion;
        datos.textos_red = JSON.stringify(textosRed());
        datos.texto = textoPost();
        datos.hasta = $('[data-ci-hasta]').value;
        return datos;
    }

    function descargarParaTodas() {
        var datos = datosDescarga('descargar_zip');
        datos.modo = 'todas';
        pedirArchivo(datos, 'para-todas-las-redes.zip', esVideo() ? 'Armando tus videos…' : 'Armando tu .zip…',
            esVideo() ? 'Se arma el video en 4 formatos; puede tardar un poco. No cierres esta página.'
                : 'Todas las redes y formatos a tamaño completo, con el copy de cada red.');
    }

    function descargarVideoFormato(clave) {
        var datos = datosDescarga('video_formato');
        datos.formato_video = clave;
        pedirArchivo(datos, 'video-' + clave + '.mp4', 'Armando tu video…', 'Sin recortar: el video queda entero y el resto se rellena. No cierres esta página.');
    }

    function descargarReelArmado(boton) {
        var aviso = $('[data-ci-posts-error]');
        aviso.hidden = true;
        if (!boton.dataset.ciReelArmado) {
            aviso.textContent = 'Primero arma el reel: todavía no tiene su video. Cuando esté listo podrás descargarlo en todos los formatos.';
            aviso.hidden = false;
            return;
        }
        var listo = cargando(document.body, 'Armando tu .zip…', 'Tu reel en 9:16, 4:5, 1:1 y 16:9, sin gastar IA. No cierres esta página.', true);
        pedir({action: 'reel_armado', pieza: boton.dataset.ciReelZip}).then(function (respuesta) {
            if (!respuesta.ok) {
                return respuesta.json().then(function (json) { throw new Error((json && json.message) || ''); });
            }
            return respuesta.blob();
        }).then(function (blob) {
            var url = URL.createObjectURL(blob);
            var enlace = document.createElement('a');
            enlace.href = url;
            enlace.download = 'reel-para-todas-las-redes.zip';
            document.body.appendChild(enlace);
            enlace.click();
            enlace.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        }).catch(function (fallo) {
            aviso.textContent = (fallo && fallo.message) || 'No se pudo armar la descarga. Inténtalo de nuevo.';
            aviso.hidden = false;
        }).then(function () { listo(); });
    }

    function textosRed() {
        var datos = {};
        $$('[data-ci-copy-red]').forEach(function (caja) { datos[caja.dataset.ciCopyRed] = caja.value; });
        return datos;
    }

    function enviar(boton) {
        var error = $('[data-ci-error]');
        error.hidden = true;
        var cuentas = $$('[data-ci-cuenta]:checked').filter(function (c) { return !c.disabled; }).map(function (c) { return c.value; });
        if (!cuentas.length) {
            error.textContent = 'Elige al menos una cuenta donde publicar.';
            error.hidden = false;
            return;
        }
        guardarFormatos();
        var falta = redSinCuenta();
        if (falta) {
            error.textContent = 'Marca la cuenta de ' + nombreRed(falta) + ' o quita sus formatos.';
            error.hidden = false;
            return;
        }
        var datos = base();
        datos.action = 'enviar';
        datos.pieza = estado.pieza;
        datos.borrador = estado.borrador;
        datos.consumos = JSON.stringify(estado.consumos);
        datos.cuentas = cuentas;
        datos.titulo = $('[data-ci-campo="titulo_arte"]').value.trim();
        datos.texto = textoPost();
        datos.idea = $('[data-ci-idea]').value;
        datos.copy = $('[data-ci-copy]').value;
        datos.hashtags = $('[data-ci-hashtags]').value;
        datos.formatos_red = JSON.stringify(formatosParaEnviar());
        datos.textos_red = JSON.stringify(textosRed());
        var ahora = $('[data-ci-ahora]');
        datos.publicar_ahora = ahora && ahora.checked ? '1' : '';
        datos.programada_para = $('[data-ci-fecha]').value;
        datos.hasta = $('[data-ci-hasta]').value;
        if (window.PautaCrear) { datos.pauta = window.PautaCrear.datos('ci'); }
        if (esVideo() && window.CIReferencias) {
            var extra = window.CIReferencias.envio('ci', estado.consumos);
            datos.musica = extra.musica;
            datos.consumos = extra.consumos;
        }
        if (!$('[data-ci-tiktok]').hidden) {
            datos.tiktok_modo = $('[data-ci-tiktok-modo]').value;
            datos.tiktok_privacidad = $('[data-ci-tiktok-privacidad]').value;
            datos.tiktok_comentarios = $('[data-ci-tiktok-comentarios]').checked ? 'on' : '';
        }
        if (!$('[data-ci-youtube]').hidden) {
            datos.yt_titulo = $('[data-ci-yt-titulo]').value;
            datos.yt_privacidad = $('[data-ci-yt-privacidad]').value;
        }
        boton.disabled = true;
        var nombre = boton.innerHTML;
        boton.textContent = esVideo() ? 'Armando tu video…' : 'Enviando…';
        var listo = cargando(boton, esVideo() ? 'Armando tu video…' : 'Enviando tu publicación…',
            'Queda en el Planificador como «Por aprobar». No cierres esta página.', true);
        pedirJson(datos).then(function (json) {
            if (json.error) {
                error.textContent = json.message || 'No se pudo enviar.';
                error.hidden = false;
                return;
            }
            window.location.href = json.to || raiz.dataset.ciPlanificador;
            return 'sale';
        }).catch(function () {
            error.textContent = 'No se pudo enviar. Inténtalo de nuevo.';
            error.hidden = false;
        }).then(function (resultado) {
            if (resultado !== 'sale') { listo(); }
            boton.disabled = false;
            boton.innerHTML = nombre;
        });
    }

    function copiar(id) {
        var area = document.getElementById(id);
        if (!area) { return; }
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(area.value).catch(function () { area.select(); });
        } else {
            area.select();
        }
    }

    function tokensBorrador() {
        var tokens = [];
        estado.imagenes.forEach(function (imagen) {
            if (imagen.token && tokens.indexOf(imagen.token) === -1) { tokens.push(imagen.token); }
        });
        if (estado.token && tokens.indexOf(estado.token) === -1) { tokens.push(estado.token); }
        Object.keys(estado.horizontales || {}).forEach(function (clave) {
            var token = estado.horizontales[clave];
            if (typeof token === 'string' && token && tokens.indexOf(token) === -1) { tokens.push(token); }
        });
        if (esVideo() && estado.vCuadro && tokens.indexOf(estado.vCuadro.token) === -1) { tokens.push(estado.vCuadro.token); }
        producto().tokens.forEach(function (token) { if (tokens.indexOf(token) === -1) { tokens.push(token); } });
        return tokens;
    }

    function generarVideoGuardado() {
        if (!vPanel) { return null; }
        return {primer: primerCuadro(), escena: campoV('escena').value, movimiento: campoV('movimiento').value,
            estilo: campoV('estilo').value, segundos: campoV('segundos').value,
            cuadro: estado.vCuadro ? estado.vCuadro.token : '', cuadro_propio: Boolean(estado.vCuadro && estado.vCuadro.propia),
            tarea: estado.videoGen ? {id: estado.videoGen.id, segundos: estado.videoGen.segundos || 0} : null};
    }

    function instantanea() {
        var campos = {};
        CAMPOS.concat(['escena']).forEach(function (campo) {
            var control = $('[data-ci-campo="' + campo + '"]');
            campos[campo] = control ? control.value : '';
        });
        var copias = estado.textosRed || {};
        $$('[data-ci-copy-red]').forEach(function (caja) { copias[caja.dataset.ciCopyRed] = caja.value; });
        var calidad = $('[data-ci-calidad]');
        return {tipo: estado.tipo, medio: estado.medio || '', vista: estado.vista, idea: $('[data-ci-idea]').value, campos: campos,
            posicion: marcado('ci_posicion'), estilo: marcado('ci_estilo'), variantes: $('[data-ci-variantes]').value,
            copy: $('[data-ci-copy]').value, hashtags: $('[data-ci-hashtags]').value, diseno: diseno(),
            cuentas: $$('[data-ci-cuenta]:checked').map(function (c) { return c.value; }),
            formatos: estado.formatosElegidos || {}, textos_red: copias, fecha: $('[data-ci-fecha]').value,
            hasta: $('[data-ci-hasta]').value, calidad: Boolean(calidad && calidad.checked),
            horizontales: estado.horizontales || {}, horizontal_de: estado.horizontalDe, video_ia: estado.videoIA || null,
            consumos: estado.consumos.slice(), generar_video: esVideo() ? generarVideoGuardado() : null,
            referencias: window.CIReferencias && window.CIReferencias.instantanea ? window.CIReferencias.instantanea(['ci']) : {},
            imagenes: estado.imagenes.filter(function (imagen) { return imagen.token; }).map(function (imagen) {
                return {token: imagen.token, propia: Boolean(imagen.propia)};
            })};
    }

    function hayAlgo() {
        return Boolean($('[data-ci-idea]').value.trim() || $('[data-ci-campo="titulo_arte"]').value.trim() ||
            estado.imagenes.length || $('[data-ci-copy]').value.trim() ||
            (esVideo() && (estado.vCuadro || estado.videoGen || (vPanel && campoV('escena').value.trim()))));
    }

    function guardarBorrador(alSalir) {
        porGuardar = false;
        if (estado.pieza || estado.restaurando || estado.tipo === 'carrusel' || estado.tipo === 'reel' || !hayAlgo()) { return; }
        if (respaldo && respaldo.ocupado()) { return; }
        if (alSalir === true && !estado.borrador) {
            var previo = instantanea();
            if (respaldo) { respaldo.anotar('ci', respaldo.sello(), {action: 'guardar_borrador', borrador: '', datos: JSON.stringify(previo),
                tokens: JSON.stringify(tokensBorrador()), elegido: estado.token}, tituloRespaldo(previo)); }
            return;
        }
        texto('[data-ci-guardado]', 'Guardando…');
        var datos = instantanea();
        var sello = respaldo ? respaldo.sello() : 0;
        datos.sello_local = sello;
        var antes = estado.borrador;
        var envio = {action: 'guardar_borrador', borrador: antes, datos: JSON.stringify(datos),
            tokens: JSON.stringify(tokensBorrador()), elegido: estado.token};
        if (respaldo) { respaldo.anotar('ci', sello, envio, tituloRespaldo(datos)); }
        pedirJson(envio, alSalir).then(function (json) {
            if (json.error || !json.borrador) {
                porGuardar = true;
                texto('[data-ci-guardado]', json.message || 'No se pudo guardar el borrador.');
                return;
            }
            if (respaldo) { respaldo.confirmar('ci', sello, antes, String(json.borrador)); }
            estado.borrador = String(json.borrador);
            botonSonido();
            if (window.history && window.history.replaceState) {
                var direccion = new URL(window.location.href);
                direccion.searchParams.delete('vista');
                direccion.searchParams.delete('filtro');
                direccion.searchParams.set('borrador', estado.borrador);
                window.history.replaceState(null, '', direccion.pathname + direccion.search);
            }
            var ahora = new Date();
            texto('[data-ci-guardado]', 'Borrador guardado ' + String(ahora.getHours()).padStart(2, '0') + ':' +
                String(ahora.getMinutes()).padStart(2, '0'));
        }).catch(function () {
            porGuardar = true;
            texto('[data-ci-guardado]', 'No se pudo guardar el borrador.');
        });
    }

    function tituloRespaldo(datos) {
        var campos = datos.campos || {};
        return String(campos.titulo_arte || datos.idea || '').replace(/\s+/g, ' ').trim();
    }

    function guardarAlSalir() {
        if (!porGuardar) { return; }
        clearTimeout(temporizadorBorrador);
        guardarBorrador(true);
    }

    function programarGuardado() {
        if (estado.pieza || estado.restaurando) { return; }
        porGuardar = true;
        clearTimeout(temporizadorBorrador);
        temporizadorBorrador = setTimeout(guardarBorrador, ESPERA_BORRADOR);
    }

    function guardarYa() {
        clearTimeout(temporizadorBorrador);
        guardarBorrador();
    }

    function restaurarBorrador() {
        var guardado = leerJson(raiz.dataset.ciBorrador);
        if (!guardado.id) { return false; }
        var datos = guardado.datos || {};
        if (datos.tipo === 'carrusel' || datos.tipo === 'reel') { return false; }
        estado.restaurando = true;
        estado.borrador = String(guardado.id);
        estado.consumos = Array.isArray(datos.consumos) ? datos.consumos.slice() : [];
        if (datos.tipo) { marcar('ci_tipo', datos.tipo); }
        marcar('ci_medio', datos.medio === 'video' ? 'video' : 'imagen');
        segunTipo();
        $('[data-ci-idea]').value = datos.idea || '';
        var campos = datos.campos || {};
        CAMPOS.concat(['escena']).forEach(function (campo) {
            var control = $('[data-ci-campo="' + campo + '"]');
            if (control && typeof campos[campo] === 'string') { control.value = campos[campo]; }
        });
        if (datos.posicion) { marcar('ci_posicion', datos.posicion); }
        if (datos.estilo) { marcar('ci_estilo', datos.estilo); }
        if (datos.variantes) { $('[data-ci-variantes]').value = datos.variantes; }
        $('[data-ci-copy]').value = datos.copy || '';
        $('[data-ci-hashtags]').value = datos.hashtags || '';
        var guardadoDiseno = datos.diseno || {};
        ['posicion', 'logo', 'color', 'letra', 'fondo'].forEach(function (campo) {
            if (guardadoDiseno[campo]) { marcar('ci_arte_' + campo, guardadoDiseno[campo]); }
        });
        if (guardadoDiseno.zoom) { $('[data-ci-diseno="zoom"]').value = guardadoDiseno.zoom; }
        $('[data-ci-diseno="franja_opacidad"]').value = guardadoDiseno.franja_opacidad || 100;
        texto('[data-ci-franja-valor]', (guardadoDiseno.franja_opacidad || 100) + ' %');
        editor.cargar({libre: guardadoDiseno.libre, encuadre: guardadoDiseno.encuadre});
        var cuentas = (datos.cuentas || []).map(String);
        $$('[data-ci-cuenta]').forEach(function (cuenta) { cuenta.checked = cuentas.indexOf(cuenta.value) !== -1; });
        estado.formatosElegidos = datos.formatos || {};
        estado.textosRed = datos.textos_red || {};
        if (datos.fecha) { $('[data-ci-fecha]').value = datos.fecha; }
        if (datos.hasta) { $('[data-ci-hasta]').value = datos.hasta; }
        var calidad = $('[data-ci-calidad]');
        if (calidad) { calidad.checked = Boolean(datos.calidad); }
        var disponibles = {};
        var propias = {};
        (datos.imagenes || []).forEach(function (imagen) { if (imagen && imagen.propia) { propias[imagen.token] = true; } });
        var horizontalesGuardadas = Object.keys(datos.horizontales || {}).map(function (clave) { return datos.horizontales[clave]; });
        (guardado.imagenes || []).forEach(function (imagen) { disponibles[imagen.token] = imagen; });
        var generar = datos.generar_video || {};
        var cuadroGuardado = typeof generar.cuadro === 'string' ? generar.cuadro : '';
        var referencias = datos.referencias || {};
        var fotosProducto = ((referencias.productos || {}).ci || {}).tokens || [];
        if (window.CIReferencias && window.CIReferencias.restaurar) { window.CIReferencias.restaurar(referencias, disponibles, guardado.musicas || {}); }
        estado.imagenes = (guardado.imagenes || []).filter(function (imagen) {
            var enPantalla = (datos.imagenes || []).some(function (otra) { return otra && otra.token === imagen.token; });
            return (horizontalesGuardadas.indexOf(imagen.token) === -1 && imagen.token !== cuadroGuardado &&
                fotosProducto.indexOf(imagen.token) === -1) || enPantalla;
        }).map(function (imagen) {
            return {token: imagen.token, url: imagen.url, video: imagen.video || '', propia: Boolean(imagen.propia || propias[imagen.token])};
        });
        var elegidoValido = estado.imagenes.some(function (imagen) { return imagen.token === datos.elegido; });
        estado.token = elegidoValido ? datos.elegido : (estado.imagenes[0] ? estado.imagenes[0].token : '');
        estado.vCuadro = cuadroGuardado && disponibles[cuadroGuardado] ?
            {token: cuadroGuardado, url: disponibles[cuadroGuardado].url, propia: Boolean(generar.cuadro_propio)} : null;
        if (vPanel) {
            if (generar.primer === 'mia') { marcar('ci_v_primer', 'mia'); }
            ['escena', 'movimiento', 'estilo', 'segundos'].forEach(function (campo) {
                if (typeof generar[campo] === 'string' && generar[campo]) { campoV(campo).value = generar[campo]; }
            });
        }
        estado.videoGen = generar.tarea && generar.tarea.id ?
            {id: String(generar.tarea.id), segundos: generar.tarea.segundos || 0, inicio: Date.now()} : null;
        if (estado.videoGen) { programarSondeoGen(1000); }
        if (esVideo() && (estado.vCuadro || estado.videoGen) && !estado.token) { origen('video_ia'); }
        estado.video = estado.token && disponibles[estado.token] ? disponibles[estado.token].video || '' : '';
        estado.horizontales = {};
        Object.keys(datos.horizontales || {}).forEach(function (clave) {
            if (disponibles[datos.horizontales[clave]]) { estado.horizontales[clave] = datos.horizontales[clave]; }
        });
        estado.horizontalDe = Object.keys(estado.horizontales).length ? datos.horizontal_de || '' : '';
        estado.videoIA = datos.video_ia && datos.video_ia.id ? {id: String(datos.video_ia.id), segundos: datos.video_ia.segundos || 0} : null;
        if (estado.videoIA) { programarSondeo(1000); }
        if (datos.aviso_generacion) { texto('[data-ci-estado-imagen]', datos.aviso_generacion); }
        pintarTira();
        mostrarVideo();
        pintarVideoIA();
        espejar();
        pasara();
        var vista = datos.vista === 'arte' || datos.vista === 'redes' || datos.vista === 'angulos' || datos.vista === 'editar' ? datos.vista : 'crear';
        if (vista !== 'crear' && vista !== 'angulos' && vista !== 'editar' && !estado.token) { vista = 'crear'; }
        if (vista === 'crear' && estado.token) { vista = 'arte'; }
        if (pestanaRecordada() === 'posts') { vista = 'posts'; }
        ir(vista);
        if (estado.videoIA && vista === 'arte') { editor.abrirIA('video'); }
        estado.restaurando = false;
        texto('[data-ci-guardado]', 'Borrador recuperado');
        return true;
    }

    function duplicar(boton) {
        boton.disabled = true;
        var datos = {action: 'duplicar'};
        if (boton.dataset.ciDuplicarBorrador) { datos.borrador = boton.dataset.ciDuplicarBorrador; }
        if (boton.dataset.ciDuplicarPieza) { datos.pieza = boton.dataset.ciDuplicarPieza; }
        pedirJson(datos).then(function (json) {
            if (json.error || !json.to) { window.alert(json.message || 'No se pudo duplicar.'); boton.disabled = false; return; }
            window.location.href = json.to;
        }).catch(function () {
            window.alert('No se pudo duplicar el post.');
            boton.disabled = false;
        });
    }

    function eliminarBorrador(boton) {
        if (!window.confirm('¿Eliminar este borrador? Se borran sus imágenes y no se puede deshacer.')) { return; }
        boton.disabled = true;
        pedirJson({action: 'eliminar_borrador', borrador: boton.dataset.ciEliminarBorrador}).then(function (json) {
            if (json.error) { window.alert(json.message || 'No se pudo eliminar.'); boton.disabled = false; return; }
            var tarjeta = $('[data-ci-borrador-tarjeta="' + boton.dataset.ciEliminarBorrador + '"]');
            if (tarjeta) { tarjeta.parentNode.removeChild(tarjeta); }
            if (respaldo) { respaldo.olvidar(boton.dataset.ciEliminarBorrador); }
            if (String(boton.dataset.ciEliminarBorrador) === estado.borrador) { estado.borrador = ''; }
        }).catch(function () {
            window.alert('No se pudo eliminar el borrador.');
            boton.disabled = false;
        });
    }

    function reabrir() {
        var abierta = leerJson(raiz.dataset.ciAbierta);
        if (!abierta.pieza) { return false; }
        estado.pieza = String(abierta.pieza);
        marcar('ci_tipo', abierta.tipo);
        var arte = leerJson(abierta.datos_arte);
        CAMPOS.concat(['escena']).forEach(function (campo) {
            var control = $('[data-ci-campo="' + campo + '"]');
            if (control && arte[campo]) { control.value = arte[campo]; }
        });
        var guardado = leerJson(abierta.diseno);
        ['posicion', 'logo', 'color', 'letra', 'fondo'].forEach(function (campo) {
            if (guardado[campo]) { marcar('ci_arte_' + campo, guardado[campo]); }
        });
        if (guardado.zoom) { $('[data-ci-diseno="zoom"]').value = guardado.zoom; }
        $('[data-ci-diseno="franja_opacidad"]').value = guardado.franja_opacidad || 100;
        texto('[data-ci-franja-valor]', (guardado.franja_opacidad || 100) + ' %');
        editor.cargar({libre: guardado.libre, encuadre: guardado.encuadre});
        if (arte.posicion) { marcar('ci_posicion', arte.posicion); }
        $('[data-ci-idea]').value = abierta.idea || '';
        $('[data-ci-copy]').value = abierta.copy || (abierta.hashtags ? '' : abierta.texto || '');
        $('[data-ci-hashtags]').value = abierta.hashtags || '';
        estado.textosRed = abierta.textos_red && typeof abierta.textos_red === 'object' ? abierta.textos_red : {};
        estado.formatosElegidos = leerJson(abierta.formatos_red);
        estado.video = abierta.video_url || '';
        if (abierta.hasta) { $('[data-ci-hasta]').value = abierta.hasta; }
        if (abierta.tiktok_modo) { $('[data-ci-tiktok-modo]').value = abierta.tiktok_modo; }
        $('[data-ci-tiktok-privacidad]').dataset.ciElegida = abierta.tiktok_privacidad || '';
        if (abierta.imagen) { estado.imagenes = [{token: '', url: abierta.imagen, propia: true}]; }
        segunTipo();
        ir('arte');
        if (abierta.video_ia && abierta.video_ia.id) {
            estado.videoIA = {id: String(abierta.video_ia.id), segundos: abierta.video_ia.segundos || 0};
            editor.abrirIA('video');
            programarSondeo(1000);
        }
        return true;
    }

    function pintarMuestras() {
        $$('[data-ci-muestra]').forEach(function (muestra) { muestra.style.backgroundColor = muestra.dataset.ciMuestra; });
    }

    editor = window.CrearIAEditor.montar($('[data-ci-vista="arte"] .ci-editor-centro'), {
        defecto: leerJson(raiz.dataset.ciLibreDefecto),
        ambito: raiz,
        textoZonas: 'actívalo en «Mostrar márgenes y zonas seguras»',
        activo: function () { return !$('[data-ci-vista="arte"]').hidden; },
        esVideo: esVideo,
        conMedio: conMedio,
        nombreLienzo: formatoLienzo,
        zoom: function () {
            var zoom = $('[data-ci-diseno="zoom"]');
            return zoom ? zoom.value : 1;
        },
        ponerZoom: function (valor) {
            var zoom = $('[data-ci-diseno="zoom"]');
            if (zoom) { zoom.value = valor; }
        },
        componer: componer,
        textoDe: function (clave) {
            var control = CAMPO_DE[clave] ? $('[data-ci-campo="' + CAMPO_DE[clave] + '"]') : null;
            return control ? control.value : '';
        },
        largoTexto: function (clave) {
            var espejo = $('[data-ci-espejo="' + CAMPO_DE[clave] + '"]');
            return espejo && espejo.maxLength > 0 ? espejo.maxLength : 120;
        },
        ponerTexto: ponerTexto,
        leerGlobal: function (nombre) { return marcado('ci_arte_' + nombre); },
        ponerGlobal: function (nombre, valor) {
            var radio = $('input[name="ci_arte_' + nombre + '"][value="' + valor + '"]');
            if (radio && !radio.checked && !radio.disabled) {
                radio.checked = true;
                radio.dispatchEvent(new Event('change', {bubbles: true}));
            }
        },
        idea: function () { return $('[data-ci-idea]').value; },
        pedirJson: pedirJson,
        guardarYa: guardarYa,
        instantanea: instantaneaIA,
        restaurar: restaurarIA,
        iaImagen: cambiarImagenIA,
        iaVideo: pedirVideoIA,
        videoEnCurso: function () { return Boolean(estado.videoIA); },
        iaUsarVideo: usarVideoIA,
        iaDescartarVideo: descartarVideoIA,
        subir: function () {
            var entrada = $(esVideo() ? '#ci-video' : '#ci-foto');
            if (entrada) { entrada.click(); }
        },
        ampliar: function () { if (window.CrearIAAmpliar) { window.CrearIAAmpliar.arte(); } }
    });

    raiz.addEventListener('click', function (evento) {
        var boton = evento.target.closest('button, a');
        if (!boton || !raiz.contains(boton)) { return; }
        if (boton.dataset.ciIr) { ir(boton.dataset.ciIr); return; }
        if (boton.hasAttribute('data-ci-ejemplo')) {
            $('[data-ci-idea]').value = boton.textContent.trim();
            $('[data-ci-idea]').focus();
        } else if (boton.hasAttribute('data-ci-textos')) {
            generarTextos(boton);
        } else if (boton.hasAttribute('data-ci-v-generar')) {
            if (!boton.disabled) { generarVideoIA(boton); }
        } else if (boton.hasAttribute('data-ci-v-animar')) {
            if (!boton.disabled && !estado.videoGen) {
                boton.disabled = true;
                animarVideo().then(pintarVideoIA);
            }
        } else if (boton.hasAttribute('data-ci-generar')) {
            generarImagen(boton);
        } else if (boton.dataset.ciOrigen) {
            origen(boton.dataset.ciOrigen);
        } else if (boton.classList.contains('ci-variante')) {
            if (boton.dataset.ciToken) {
                estado.token = boton.dataset.ciToken;
                var elegida = estado.imagenes.filter(function (imagen) { return imagen.token === estado.token; })[0];
                if (esVideo() && elegida && elegida.video) {
                    estado.video = elegida.video;
                    mostrarVideo();
                }
                pintarTira();
                componer();
            }
        } else if (boton.hasAttribute('data-ci-otra')) {
            ir('crear');
            origen('ia');
            $('[data-ci-generar]').scrollIntoView({block: 'center'});
        } else if (boton.hasAttribute('data-ci-otro-copy')) {
            otroCopy(boton);
        } else if (boton.dataset.ciCopiar) {
            copiar(boton.dataset.ciCopiar);
        } else if (boton.hasAttribute('data-ci-adaptar')) {
            correrAdaptar();
        } else if (boton.dataset.ciDescargar) {
            descargar(boton.dataset.ciDescargar, boton.dataset.ciDescargarFormato);
        } else if (boton.hasAttribute('data-ci-descargar-todo')) {
            descargarTodo(boton);
        } else if (boton.hasAttribute('data-ci-descargar-redes')) {
            descargarParaTodas();
        } else if (boton.dataset.ciReelZip) {
            descargarReelArmado(boton);
        } else if (boton.dataset.ciVideoFormato) {
            descargarVideoFormato(boton.dataset.ciVideoFormato);
        } else if (boton.hasAttribute('data-ci-enviar')) {
            enviar(boton);
        } else if (boton.dataset.ciEliminarBorrador) {
            eliminarBorrador(boton);
        } else if (boton.dataset.ciDuplicarBorrador || boton.dataset.ciDuplicarPieza) {
            duplicar(boton);
        } else if (boton.dataset.ciCopyPestana) {
            var red = boton.dataset.ciCopyPestana;
            $$('[data-ci-copy-pestana]').forEach(function (otra) {
                otra.classList.toggle('ci-pildora-activa', otra === boton);
                otra.setAttribute('aria-selected', otra === boton ? 'true' : 'false');
            });
            $$('[data-ci-copy-panel]').forEach(function (panel) { panel.hidden = panel.dataset.ciCopyPanel !== red; });
        }
    });

    raiz.addEventListener('input', function (evento) {
        var campo = evento.target;
        if (campo.dataset.ciEspejo) {
            $('[data-ci-campo="' + campo.dataset.ciEspejo + '"]').value = campo.value;
            contarPalabras();
            componer();
        } else if (campo.hasAttribute('data-ci-espejo-copy')) {
            $('[data-ci-copy]').value = campo.value;
        } else if (campo.hasAttribute('data-ci-espejo-hashtags')) {
            $('[data-ci-hashtags]').value = campo.value;
        } else if (campo.dataset.ciCampo) {
            contarPalabras();
        } else if (campo.dataset.ciDiseno === 'zoom') {
            componer();
        } else if (campo.dataset.ciDiseno === 'franja_opacidad') {
            texto('[data-ci-franja-valor]', campo.value + ' %');
            componer();
        } else if (campo.dataset.ciCopyRed) {
            var cuenta = campo.parentNode.querySelector('[data-ci-cuenta-caracteres]');
            if (cuenta) { cuenta.textContent = campo.value.length + ' caracteres'; }
        }
    });

    raiz.addEventListener('change', function (evento) {
        var campo = evento.target;
        if (campo.name === 'ci_tipo' || campo.name === 'ci_medio') {
            segunTipo();
        } else if (campo.dataset.ciSubir) {
            subir(campo);
        } else if (campo.hasAttribute('data-ci-v-foto')) {
            subirCuadro(campo);
        } else if (campo.name === 'ci_v_primer' || campo.dataset.ciVCampo === 'segundos') {
            pintarVideoIA();
        } else if (campo.dataset.ciDiseno || campo.hasAttribute('data-ci-guias')) {
            if (campo.name === 'ci_arte_posicion') {
                editor.automatico();
            } else if (campo.name === 'ci_arte_logo') {
                editor.logoEnEsquina(campo.value);
            }
            componer();
        } else if (campo.hasAttribute('data-ci-variantes')) {
            pasara();
        } else if (campo.dataset.ciCuenta) {
            pintarRedes();
            pasaraCalidad();
            programarAdaptar();
        } else if (campo.dataset.ciFormato) {
            estado.formatosTocados = estado.formatosTocados || {};
            estado.formatosTocados[campo.dataset.ciFormato] = true;
            guardarFormatos();
            var antes = redesMarcadas().length;
            asegurarCuenta(campo.dataset.ciFormato, true);
            if (redesMarcadas().length !== antes) {
                pintarRedes();
            }
            pasaraCalidad();
            pintarResumen();
            programarAdaptar();
        } else if (campo.hasAttribute('data-ci-ahora')) {
            $('[data-ci-fecha]').disabled = campo.checked;
            pintarResumen();
        } else if (campo.hasAttribute('data-ci-calidad')) {
            pasaraCalidad();
            programarAdaptar();
        }
    });

    $$('.ci-soltar').forEach(function (zona) {
        ['dragenter', 'dragover'].forEach(function (tipo) {
            zona.addEventListener(tipo, function (evento) {
                evento.preventDefault();
                zona.classList.add('ci-soltar-activa');
            });
        });
        ['dragleave', 'drop'].forEach(function (tipo) {
            zona.addEventListener(tipo, function () { zona.classList.remove('ci-soltar-activa'); });
        });
        zona.addEventListener('drop', function (evento) {
            evento.preventDefault();
            var entrada = document.getElementById(zona.htmlFor);
            if (entrada && evento.dataTransfer && evento.dataTransfer.files.length) {
                entrada.files = evento.dataTransfer.files;
                if (entrada.dataset.ciSubir) { subir(entrada); } else { subirCuadro(entrada); }
            }
        });
    });

    var video = $e('[data-ci-video]');
    video.addEventListener('timeupdate', function () {
        var hasta = parseFloat($('[data-ci-hasta]').value || '0');
        $e('[data-ci-capa]').classList.toggle('ci-video-capa-oculta', hasta > 0 && video.currentTime >= hasta);
    });

    raiz.addEventListener('ci-musica', function (evento) {
        if (evento.detail && evento.detail.clave === 'ci') { pintarVideoIA(); }
    });

    raiz.addEventListener('ci-referencias', function (evento) {
        if (evento.detail && evento.detail.clave === 'ci') { programarGuardado(); }
    });

    raiz.addEventListener('input', programarGuardado);
    raiz.addEventListener('change', programarGuardado);
    if (respaldo) { respaldo.alSalir(guardarAlSalir); }

    window.CIVideoProducto = {
        ocupado: function () { return Boolean(estado.videoGen); },
        borrador: function () { return estado.borrador; },
        tipo: function () { return estado.tipo; },
        iniciar: function (json) {
            estado.videoGen = {id: String(json.id), segundos: json.segundos, inicio: Date.now()};
            adoptarBorrador(json.borrador);
            texto('[data-ci-estado-imagen]', '');
            pintarVideoIA();
            guardarYa();
            programarSondeoGen(ESPERA_SONDEO);
        },
        abrirConVistas: function (vistas) {
            marcar('ci_tipo', 'video');
            segunTipo();
            origen('video_producto');
            ir('crear');
            if (window.CIVideoProductoBloques && window.CIVideoProductoBloques.ci) { window.CIVideoProductoBloques.ci.agregar(vistas); }
        }
    };

    raiz.addEventListener('click', function (evento) {
        if (evento.target.closest('[data-ci-continuar]')) {
            try {
                window.localStorage.removeItem(LLAVE_PESTANA);
            } catch (error) {
                return;
            }
        }
    });

    pintarMuestras();
    segunTipo();
    if (!reabrir() && !restaurarBorrador()) {
        ir(raiz.dataset.ciVistaInicial === 'posts' ? 'posts' : pestanaRecordada() || 'crear');
    }
})();
