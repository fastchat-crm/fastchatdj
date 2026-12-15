(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    if (!raiz) { return; }
    var cajas = Array.prototype.slice.call(raiz.querySelectorAll('[data-vp]'));
    if (!cajas.length) { return; }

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

    function minutos(segundos) {
        var s = Math.max(0, Math.round(segundos));
        return Math.floor(s / 60) + ' min ' + String(s % 60).padStart(2, '0') + ' s';
    }

    var cuadros = {};

    function montar(caja) {
        var prefijo = caja.dataset.vp;
        var destino = caja.dataset.vpDestino;
        var maximo = parseInt(caja.dataset.vpMaximo, 10) || 4;
        var fotos = [];
        var inicio = 0;
        var reloj = 0;
        var referencia = null;

        function $(selector) { return caja.querySelector(selector); }
        function $$(selector) { return Array.prototype.slice.call(caja.querySelectorAll(selector)); }
        function anfitrion() { return destino === 'reel' ? window.CTVideoProducto : window.CIVideoProducto; }
        function texto(selector, valor) { var nodo = $(selector); if (nodo) { nodo.textContent = valor || ''; } }
        function marcado(nombre) { var radio = caja.querySelector('input[name="vp_' + prefijo + '_' + nombre + '"]:checked'); return radio ? radio : null; }

        function error(mensaje) {
            var nodo = $('[data-vp-error]');
            nodo.textContent = mensaje || '';
            nodo.hidden = !mensaje;
        }

        function ocupado() {
            var a = anfitrion();
            return Boolean(a && a.ocupado && a.ocupado());
        }

        function modo() { var radio = marcado('modo'); return radio ? radio.value : ''; }
        function refSegundos() {
            var radio = marcado('refseg');
            var pedidos = radio ? parseInt(radio.value, 10) : 10;
            return referencia && referencia.duracion ? Math.max(2, Math.min(pedidos, Math.floor(referencia.duracion))) : pedidos;
        }

        function pintarModo() {
            var copiando = Boolean(modo());
            var caja_ref = $('[data-vp-ref-caja]');
            if (caja_ref) { caja_ref.hidden = !copiando; }
            $('[data-vp-camara-caja]').hidden = copiando;
            $('[data-vp-camara-titulo]').classList.toggle('d-none', copiando);
            pintarPasara();
            botones();
        }

        function pintarPasara() {
            var camara = marcado('camara');
            var duracion = marcado('duracion');
            var segundos = duracion ? parseInt(duracion.value, 10) : 5;
            var nombreCamara = camara ? caja.querySelector('label[for="' + camara.id + '"]').textContent.toLowerCase() : '';
            var cantidad = fotos.length;
            var texto = (caja.dataset.vpPasara || '').replace('{segundos}', String(segundos))
                .replace('{fotos}', cantidad > 1 ? 'tus ' + cantidad + ' fotos' : 'tu foto')
                .replace('{camara}', nombreCamara)
                .replace('{sonido}', $('[data-vp-sonido]').checked ? ', con sonido de ambiente y efectos' : ', sin sonido');
            var cobrados = segundos;
            if (modo()) {
                var ref = refSegundos();
                cobrados = Math.min(30, segundos + ref);
                texto = (caja.dataset.vpPasaraCopia || '').split('{segundos}').join(String(segundos))
                    .replace('{modo}', modo() === 'movimiento' ? 'el movimiento de la cámara' : 'el estilo')
                    .split('{ref}').join(String(ref)).split('{cobro}').join(String(cobrados));
            }
            var precio = parseFloat(caja.dataset.vpPrecio);
            if (caja.hasAttribute('data-vp-ve-costos') && precio > 0) {
                texto += ' Costo estimado ≈ $' + (precio * cobrados).toFixed(2).replace('.', ',') + (caja.hasAttribute('data-vp-por-confirmar') ? ' (precio por confirmar).' : '.');
            }
            $('[data-vp-pasara]').textContent = texto;
        }

        function pintarFotos() {
            var lista = $('[data-vp-fotos]');
            lista.textContent = '';
            fotos.forEach(function (foto, i) {
                var item = document.createElement('div');
                item.className = 'vp-foto';
                var imagen = document.createElement('img');
                imagen.src = foto.url;
                imagen.alt = 'Foto ' + (i + 1) + ' del producto';
                var quitar = document.createElement('button');
                quitar.type = 'button';
                quitar.className = 'vp-foto-quitar';
                quitar.setAttribute('aria-label', 'Quitar la foto ' + (i + 1));
                quitar.textContent = '×';
                quitar.addEventListener('click', function () { quitarFoto(foto); });
                item.appendChild(imagen);
                item.appendChild(quitar);
                lista.appendChild(item);
            });
            $$('[data-vp-producto]').forEach(function (casilla) {
                casilla.checked = fotos.some(function (f) { return f.producto === casilla.value; });
            });
            pintarVistas();
            pintarPasara();
            botones();
        }

        function botones() {
            $('[data-vp-generar]').disabled = !fotos.length || ocupado() || caja.hasAttribute('data-vp-sin-motor') || Boolean(modo() && !referencia);
        }

        function agregarFoto(foto) {
            if (fotos.some(function (f) { return (foto.token && f.token === foto.token) || (foto.producto && f.producto === foto.producto); })) { return true; }
            if (fotos.length >= maximo) {
                texto('[data-vp-estado-fotos]', 'Puedes usar hasta ' + maximo + ' fotos del producto.');
                return false;
            }
            fotos.push(foto);
            texto('[data-vp-estado-fotos]', '');
            return true;
        }

        function quitarFoto(foto) {
            fotos = fotos.filter(function (f) { return f !== foto; });
            pintarFotos();
        }

        function pintarVistas() {
            var vistas = (window.CIVistasAngulos && window.CIVistasAngulos()) || [];
            var lista = $('[data-vp-vistas-lista]');
            lista.textContent = '';
            vistas.forEach(function (vista) {
                var usada = fotos.some(function (f) { return f.token === vista.token; });
                var boton = document.createElement('button');
                boton.type = 'button';
                boton.className = 'vp-foto vp-foto-elegible' + (usada ? ' vp-foto-usada' : '');
                boton.setAttribute('aria-pressed', String(usada));
                boton.setAttribute('aria-label', 'Usar esta vista como referencia');
                var imagen = document.createElement('img');
                imagen.src = vista.url;
                imagen.alt = '';
                boton.appendChild(imagen);
                boton.addEventListener('click', function () {
                    if (usada) { fotos = fotos.filter(function (f) { return f.token !== vista.token; }); pintarFotos(); return; }
                    if (agregarFoto({token: vista.token, url: vista.url})) { pintarFotos(); }
                });
                lista.appendChild(boton);
            });
            $('[data-vp-vistas]').hidden = !vistas.length;
        }

        function subir(archivo) {
            texto('[data-vp-estado-fotos]', 'Subiendo tu foto…');
            pedir({action: 'arte_subir', tipo: 'publicacion', foto: archivo}).then(function (json) {
                if (json.error || !json.token) { throw new Error(json.message || ''); }
                if (agregarFoto({token: json.token, url: json.url})) { texto('[data-vp-estado-fotos]', ''); pintarFotos(); }
            }).catch(function (fallo) {
                texto('[data-vp-estado-fotos]', (fallo && fallo.message) || 'No pudimos leer esa foto. Sube un JPG, PNG o WebP de hasta 20 MB.');
            });
        }

        function subirReferencia(archivo) {
            texto('[data-vp-estado-ref]', 'Subiendo tu video de referencia…');
            referencia = null;
            pedir({action: 'edicion_subir', archivo: archivo}).then(function (json) {
                if (json.error || json.tipo !== 'video') { throw new Error(json.tipo && json.tipo !== 'video' ? 'La referencia debe ser un video.' : json.message || ''); }
                referencia = {fuente: json.fuente, duracion: json.duracion};
                var nombre = $('[data-vp-ref-nombre]');
                nombre.textContent = (archivo.name || 'Video') + ' · ' + Math.round(json.duracion) + ' s';
                nombre.hidden = false;
                texto('[data-vp-estado-ref]', json.duracion < 2 ? 'Ese video dura menos de 2 segundos: elige otro.' : '');
                if (json.duracion < 2) { referencia = null; }
                pintarPasara();
                botones();
            }).catch(function (fallo) {
                texto('[data-vp-estado-ref]', (fallo && fallo.message) || 'No pudimos leer ese video. Sube un MP4, MOV o WebM normal.');
                botones();
            });
        }

        function progreso() {
            window.clearInterval(reloj);
            var a = anfitrion();
            if (!a || !a.ocupado || !a.ocupado()) {
                texto('[data-vp-progreso]', inicio ? 'Listo o detenido: revisa tu borrador.' : '');
                botones();
                return;
            }
            texto('[data-vp-progreso]', 'La IA está armando tu video… ' + minutos((Date.now() - inicio) / 1000) + '. Puedes seguir trabajando: queda en tu borrador.');
            botones();
            reloj = window.setInterval(progreso, 1500);
        }

        function generar() {
            error('');
            var a = anfitrion();
            if (!a) { error('Esta pantalla todavía no está lista. Recarga la página.'); return; }
            if (!fotos.length) { error('Elige al menos una foto de tu producto.'); return; }
            if (modo() && !referencia) { error('Sube el video de referencia o elige «No copiar».'); return; }
            if (ocupado()) { error('Ya se está generando un video: espera a que termine.'); return; }
            var camara = marcado('camara');
            var duracion = marcado('duracion');
            $('[data-vp-generar]').disabled = true;
            texto('[data-vp-progreso]', 'Pidiendo tu video a la IA…');
            pedir({action: 'video_producto', fotos: JSON.stringify(fotos.filter(function (f) { return f.token; }).map(function (f) { return f.token; })),
                productos: JSON.stringify(fotos.filter(function (f) { return f.producto; }).map(function (f) { return f.producto; })),
                camara: camara ? camara.value : '', segundos: duracion ? duracion.value : '5', proporcion: $('[data-vp-proporcion]').value,
                sonido: $('[data-vp-sonido]').checked ? '1' : '', escena: $('[data-vp-escena]').value, destino: destino,
                modo: modo(), referencia: modo() && referencia ? referencia.fuente : '', ref_segundos: modo() ? refSegundos() : '',
                borrador: a.borrador ? a.borrador() : '', tipo: a.tipo ? a.tipo() : 'video'}).then(function (json) {
                if (json.error || !json.id) { throw new Error(json.message || ''); }
                inicio = Date.now();
                a.iniciar(json);
                progreso();
            }).catch(function (fallo) {
                texto('[data-vp-progreso]', '');
                error((fallo && fallo.message) || 'No se pudo pedir el video. Inténtalo de nuevo.');
                botones();
            });
        }

        caja.addEventListener('change', function (evento) {
            var campo = evento.target;
            if (campo.matches('[data-vp-producto]')) {
                if (campo.checked) {
                    if (!agregarFoto({producto: campo.value, url: campo.dataset.url})) { campo.checked = false; return; }
                } else {
                    fotos = fotos.filter(function (f) { return f.producto !== campo.value; });
                }
                pintarFotos();
            } else if (campo.matches('[data-vp-modo]')) {
                pintarModo();
            } else if (campo.matches('[data-vp-ref-archivo]')) {
                if (campo.files && campo.files[0]) { subirReferencia(campo.files[0]); }
                campo.value = '';
            } else if (campo.matches('[data-vp-archivo]')) {
                if (campo.files && campo.files[0]) { subir(campo.files[0]); }
                campo.value = '';
            } else {
                pintarPasara();
            }
        });
        caja.addEventListener('click', function (evento) {
            if (evento.target.closest('[data-vp-generar]')) { generar(); }
        });
        caja.addEventListener('mouseenter', pintarVistas);
        document.addEventListener('ci-vistas-angulos', pintarVistas);

        cuadros[prefijo] = {
            agregar: function (lista) {
                lista.forEach(function (v) { agregarFoto({token: v.token, url: v.url}); });
                pintarFotos();
            },
            continuar: function () { progreso(); }
        };
        pintarFotos();
        window.setTimeout(progreso, 1200);
    }

    cajas.forEach(montar);
    window.CIVideoProductoBloques = cuadros;
})();
