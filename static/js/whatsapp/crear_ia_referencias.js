(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    if (!raiz) { return; }

    var productos = {};
    var musicas = {};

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

    function pedirJson(datos) {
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
        return fetch(raiz.dataset.ciUrl, {method: 'POST', body: form, credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(function (respuesta) {
            return respuesta.json();
        }).then(function (json) {
            return Array.isArray(json) ? (json[0] || {}) : json;
        });
    }

    function texto(nodo, valor) {
        if (nodo) { nodo.textContent = valor || ''; }
    }

    function tipoMarcado() {
        var radio = raiz.querySelector('input[name="ci_tipo"]:checked');
        return radio ? radio.value : 'publicacion';
    }

    function avisarCambio(clave) {
        raiz.dispatchEvent(new CustomEvent('ci-referencias', {detail: {clave: clave}}));
    }

    function soltar(zona, alSoltar) {
        ['dragenter', 'dragover'].forEach(function (tipo) {
            zona.addEventListener(tipo, function (evento) {
                evento.preventDefault();
                zona.classList.add('cr-soltar-activa');
            });
        });
        ['dragleave', 'drop'].forEach(function (tipo) {
            zona.addEventListener(tipo, function () { zona.classList.remove('cr-soltar-activa'); });
        });
        zona.addEventListener('drop', function (evento) {
            evento.preventDefault();
            evento.stopPropagation();
            if (evento.dataTransfer && evento.dataTransfer.files.length) { alSoltar(evento.dataTransfer.files); }
        });
    }

    function claseProducto(bloque) {
        var clase = bloque.caja.dataset.cpClase;
        if (clase && clase !== 'auto') { return clase; }
        var medio = raiz.querySelector('input[name="ci_medio"]:checked');
        return tipoMarcado() === 'video' || (tipoMarcado() === 'publicacion' && medio && medio.value === 'video') ? 'video' : 'publicacion';
    }

    function modoProducto(bloque) {
        var marcado = bloque.caja.querySelector('[data-cp-modo]:checked');
        return marcado ? marcado.value : 'mejorar';
    }

    function pintarProducto(bloque) {
        var lista = bloque.caja.querySelector('[data-cp-lista]');
        lista.textContent = '';
        bloque.fotos.forEach(function (foto, indice) {
            var item = document.createElement('li');
            item.className = 'cp-foto';
            var imagen = document.createElement('img');
            imagen.src = foto.url;
            imagen.alt = 'Foto ' + (indice + 1) + ' de tu producto';
            var quitar = document.createElement('button');
            quitar.type = 'button';
            quitar.className = 'cp-quitar';
            quitar.dataset.cpQuitar = String(indice);
            quitar.setAttribute('aria-label', 'Quitar la foto ' + (indice + 1));
            quitar.innerHTML = '<i class="fa fa-xmark" aria-hidden="true"></i>';
            item.appendChild(imagen);
            item.appendChild(quitar);
            lista.appendChild(item);
        });
        lista.hidden = !bloque.fotos.length;
        bloque.caja.querySelector('[data-cp-opciones]').hidden = !bloque.fotos.length;
        var textos = bloque.textos[claseProducto(bloque)] || bloque.textos.publicacion || {};
        texto(bloque.caja.querySelector('[data-cp-pasara]'), textos[modoProducto(bloque)] || '');
    }

    function subirProductos(bloque, archivos) {
        var estado = bloque.caja.querySelector('[data-cp-estado]');
        var libres = bloque.maximo - bloque.fotos.length;
        var lista = Array.prototype.slice.call(archivos || []);
        if (!lista.length) { return; }
        if (libres <= 0) {
            texto(estado, 'Ya tienes ' + bloque.maximo + ' fotos: quita una para subir otra.');
            return;
        }
        var sobran = lista.length > libres;
        lista = lista.slice(0, libres);
        texto(estado, 'Subiendo ' + (lista.length === 1 ? 'tu foto…' : 'tus fotos…'));
        pedirJson({action: 'producto_subir', tipo: claseProducto(bloque) === 'video' ? 'video' : 'publicacion',
            fotos: lista}).then(function (json) {
            if (json.error || !Array.isArray(json.fotos)) {
                texto(estado, json.message || 'No se pudo subir la foto.');
                return;
            }
            json.fotos.forEach(function (foto) { bloque.fotos.push({token: foto.token, url: foto.url}); });
            texto(estado, sobran ? 'Solo se subieron ' + lista.length + ': el máximo es ' + bloque.maximo + ' fotos.' : '');
            pintarProducto(bloque);
            avisarCambio(bloque.caja.dataset.cp);
        }).catch(function () {
            texto(estado, 'No se pudo subir la foto. Inténtalo de nuevo.');
        });
    }

    Array.prototype.slice.call(raiz.querySelectorAll('[data-cp]')).forEach(function (caja) {
        var bloque = {caja: caja, fotos: [], maximo: parseInt(caja.dataset.cpMaximo, 10) || 4,
            textos: leerJson(caja.dataset.cpTextos)};
        productos[caja.dataset.cp] = bloque;
        var entrada = caja.querySelector('[data-cp-archivo]');
        entrada.addEventListener('change', function () {
            subirProductos(bloque, entrada.files);
            entrada.value = '';
        });
        soltar(caja.querySelector('.cr-soltar'), function (archivos) { subirProductos(bloque, archivos); });
        caja.addEventListener('click', function (evento) {
            var quitar = evento.target.closest('[data-cp-quitar]');
            if (!quitar) { return; }
            bloque.fotos.splice(parseInt(quitar.dataset.cpQuitar, 10), 1);
            texto(caja.querySelector('[data-cp-estado]'), '');
            pintarProducto(bloque);
            avisarCambio(caja.dataset.cp);
        });
        caja.addEventListener('change', function (evento) {
            if (evento.target.hasAttribute('data-cp-modo')) { pintarProducto(bloque); }
        });
        pintarProducto(bloque);
    });

    raiz.addEventListener('change', function (evento) {
        if (evento.target.name !== 'ci_tipo' && evento.target.name !== 'ci_medio') { return; }
        Object.keys(productos).forEach(function (clave) { pintarProducto(productos[clave]); });
    });

    function modoMusica(bloque) {
        var si = bloque.caja.querySelector('[data-cm-si]:checked');
        var marcado = bloque.caja.querySelector('[data-cm-modo]:checked');
        return si && si.value === 'si' && marcado ? marcado.value : 'sin';
    }

    function avisarMusica(bloque) {
        raiz.dispatchEvent(new CustomEvent('ci-musica', {detail: {clave: bloque.caja.dataset.cm}}));
        avisarCambio(bloque.caja.dataset.cm);
    }

    function pintarMusica(bloque) {
        var modo = modoMusica(bloque);
        var si = bloque.caja.querySelector('[data-cm-si]:checked');
        bloque.caja.querySelector('[data-cm-opciones]').hidden = !(si && si.value === 'si');
        Array.prototype.slice.call(bloque.caja.querySelectorAll('[data-cm-panel]')).forEach(function (panel) {
            panel.hidden = panel.dataset.cmPanel !== modo;
        });
        var actual = modo !== 'sin' && bloque.actual && bloque.actual.origen === modo ? bloque.actual : null;
        var previa = bloque.caja.querySelector('[data-cm-previa]');
        var audio = bloque.caja.querySelector('[data-cm-audio]');
        previa.hidden = !actual;
        if (actual && audio.getAttribute('src') !== actual.url) { audio.setAttribute('src', actual.url); }
        if (!actual && audio.getAttribute('src')) {
            audio.pause();
            audio.removeAttribute('src');
        }
        texto(bloque.caja.querySelector('[data-cm-nombre]'), actual ? actual.nombre + (actual.segundos ? ' · ' + actual.segundos + ' s' : '') : '');
        bloque.caja.querySelector('[data-cm-otra]').hidden = !(actual && actual.origen === 'ia');
    }

    function subirMusica(bloque, archivo) {
        var estado = bloque.caja.querySelector('[data-cm-estado]');
        if (!archivo) { return; }
        var derechos = bloque.caja.querySelector('[data-cm-derechos]');
        if (!derechos.checked) {
            texto(estado, 'Marca la casilla: declara que tienes los derechos para usar esta música en redes.');
            derechos.focus();
            return;
        }
        texto(estado, 'Subiendo tu música…');
        pedirJson({action: 'musica_subir', musica: archivo, derechos: '1'}).then(function (json) {
            if (json.error || !json.musica) {
                texto(estado, json.message || 'No se pudo subir la música.');
                return;
            }
            bloque.actual = {token: json.musica.token, url: json.musica.url, nombre: json.musica.nombre,
                segundos: json.musica.segundos, origen: 'subir'};
            texto(estado, 'Listo: escúchala antes de enviar.');
            pintarMusica(bloque);
            avisarMusica(bloque);
        }).catch(function () {
            texto(estado, 'No se pudo subir la música. Inténtalo de nuevo.');
        });
    }

    function crearMusica(bloque, boton) {
        var estado = bloque.caja.querySelector('[data-cm-estado]');
        var idea = document.querySelector(bloque.caja.dataset.cmIdea || '[data-ci-idea]');
        var generar = bloque.caja.querySelector('[data-cm-generar]');
        boton.disabled = generar.disabled = true;
        texto(estado, 'Creando tu música con IA… suele tardar menos de un minuto. No cierres esta página.');
        pedirJson({action: 'musica_ia', idea: idea ? idea.value : '',
            animo: bloque.caja.querySelector('[data-cm-animo]').value}).then(function (json) {
            (Array.isArray(json.consumos) ? json.consumos : []).forEach(function (id) {
                if (bloque.consumos.indexOf(id) === -1) { bloque.consumos.push(id); }
            });
            if (json.error || !json.musica) {
                texto(estado, json.message || 'No se pudo crear la música.');
                return;
            }
            bloque.actual = {token: json.musica.token, url: json.musica.url, nombre: json.musica.nombre,
                segundos: json.musica.segundos, origen: 'ia'};
            texto(estado, 'Listo: escúchala. Si no te gusta, pide otra versión.');
            texto(bloque.caja.querySelector('[data-cm-generar-texto]'), 'Crear otra música con IA');
            pintarMusica(bloque);
            avisarMusica(bloque);
        }).catch(function () {
            texto(estado, 'No se pudo crear la música. Inténtalo de nuevo.');
        }).then(function () {
            boton.disabled = false;
            generar.disabled = false;
        });
    }

    Array.prototype.slice.call(raiz.querySelectorAll('[data-cm]')).forEach(function (caja) {
        var bloque = {caja: caja, actual: null, consumos: []};
        musicas[caja.dataset.cm] = bloque;
        var entrada = caja.querySelector('[data-cm-archivo]');
        entrada.addEventListener('change', function () {
            subirMusica(bloque, entrada.files && entrada.files[0]);
            entrada.value = '';
        });
        soltar(caja.querySelector('.cr-soltar'), function (archivos) { subirMusica(bloque, archivos[0]); });
        caja.addEventListener('change', function (evento) {
            if (evento.target.hasAttribute('data-cm-modo') || evento.target.hasAttribute('data-cm-si')) {
                texto(caja.querySelector('[data-cm-estado]'), '');
                pintarMusica(bloque);
                avisarMusica(bloque);
            }
        });
        caja.addEventListener('click', function (evento) {
            var boton = evento.target.closest('button');
            if (!boton) { return; }
            if (boton.hasAttribute('data-cm-generar') || boton.hasAttribute('data-cm-otra')) {
                crearMusica(bloque, boton);
            } else if (boton.hasAttribute('data-cm-quitar')) {
                bloque.actual = null;
                caja.querySelector('[data-cm-si][value="no"]').checked = true;
                texto(caja.querySelector('[data-cm-estado]'), 'Sin música.');
                pintarMusica(bloque);
                avisarMusica(bloque);
            }
        });
        pintarMusica(bloque);
    });

    window.CIReferencias = {
        producto: function (clave) {
            var bloque = productos[clave];
            if (!bloque) { return {tokens: [], urls: [], modo: 'mejorar', cantidad: 0}; }
            return {tokens: bloque.fotos.map(function (f) { return f.token; }),
                urls: bloque.fotos.map(function (f) { return f.url; }), modo: modoProducto(bloque),
                cantidad: bloque.fotos.length};
        },
        avisoProducto: function (clave, valor) {
            var bloque = productos[clave];
            if (bloque) { texto(bloque.caja.querySelector('[data-cp-estado]'), valor); }
        },
        sonido: function (clave) {
            var bloque = musicas[clave];
            var modo = bloque ? modoMusica(bloque) : 'sin';
            var precio = bloque ? parseFloat((bloque.caja.dataset.cmPrecio || '').replace(',', '.')) || 0 : 0;
            return {conMusica: modo !== 'sin', ia: modo === 'ia', costo: modo === 'ia' && !(bloque.actual && bloque.actual.origen === 'ia') ? precio : 0};
        },
        instantanea: function (claves) {
            var salida = {productos: {}, musicas: {}};
            claves.forEach(function (clave) {
                var producto = productos[clave];
                if (producto && producto.fotos.length) {
                    salida.productos[clave] = {tokens: producto.fotos.map(function (f) { return f.token; }), modo: modoProducto(producto)};
                }
                var musica = musicas[clave];
                if (musica) {
                    var si = musica.caja.querySelector('[data-cm-si]:checked');
                    var modo = musica.caja.querySelector('[data-cm-modo]:checked');
                    var actual = musica.actual || {};
                    salida.musicas[clave] = {si: Boolean(si && si.value === 'si'), modo: modo ? modo.value : '',
                        token: actual.token || '', nombre: actual.nombre || '', segundos: actual.segundos || 0, origen: actual.origen || ''};
                }
            });
            return salida;
        },
        restaurar: function (guardado, disponibles, musicasGuardadas) {
            var datos = guardado || {};
            Object.keys(datos.productos || {}).forEach(function (clave) {
                var producto = productos[clave];
                var previo = datos.productos[clave] || {};
                if (!producto) { return; }
                producto.fotos = (previo.tokens || []).filter(function (token) { return disponibles[token]; }).map(function (token) {
                    return {token: token, url: disponibles[token].url};
                });
                var modo = producto.caja.querySelector('[data-cp-modo][value="' + previo.modo + '"]');
                if (modo && !modo.disabled) { modo.checked = true; }
                pintarProducto(producto);
            });
            Object.keys(datos.musicas || {}).forEach(function (clave) {
                var musica = musicas[clave];
                var previa = datos.musicas[clave] || {};
                if (!musica) { return; }
                var si = musica.caja.querySelector('[data-cm-si][value="' + (previa.si ? 'si' : 'no') + '"]');
                if (si) { si.checked = true; }
                var modo = musica.caja.querySelector('[data-cm-modo][value="' + previa.modo + '"]');
                if (modo && !modo.disabled) { modo.checked = true; }
                var archivo = (musicasGuardadas || {})[previa.token];
                musica.actual = archivo ? {token: previa.token, url: archivo.url, nombre: archivo.nombre || previa.nombre,
                    segundos: archivo.segundos || previa.segundos, origen: previa.origen} : null;
                pintarMusica(musica);
            });
        },
        envio: function (clave, consumos) {
            var bloque = musicas[clave];
            var todos = (consumos || []).slice();
            var actual = bloque && modoMusica(bloque) !== 'sin' && bloque.actual && bloque.actual.origen === modoMusica(bloque) ? bloque.actual : null;
            (bloque ? bloque.consumos : []).forEach(function (id) {
                if (todos.indexOf(id) === -1) { todos.push(id); }
            });
            return {musica: actual ? actual.token : '', consumos: JSON.stringify(todos)};
        }
    };
})();
