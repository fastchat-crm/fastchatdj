(function () {
    'use strict';

    var ESPERA = 300;
    var temporizadores = new WeakMap();
    var vistas = new WeakMap();

    function panel(elemento) {
        return elemento.closest('[data-pc-crear]');
    }

    function ajustar(contenedor) {
        return contenedor.querySelector('[data-pc-ajustar]');
    }

    function formulario(contenedor) {
        return contenedor.closest('form');
    }

    function csrf(form) {
        var campo = form.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function tipoPieza(form) {
        var tipo = form.querySelector('input[name="tipo"]:checked');
        return tipo ? tipo.value : 'publicacion';
    }

    function marcado(raiz, nombre) {
        var elegido = raiz.querySelector('input[name="' + nombre + '"]:checked');
        return elegido ? elegido.value : '';
    }

    function marcar(raiz, nombre, valor) {
        var opcion = raiz.querySelector('input[name="' + nombre + '"][value="' + valor + '"]');
        if (opcion && !opcion.disabled) { opcion.checked = true; }
    }

    function diseno(contenedor) {
        var zona = ajustar(contenedor);
        var zoom = zona.querySelector('[data-pc-diseno-campo="zoom"]');
        return {
            esquema: marcado(zona, 'pc_arte_esquema'),
            posicion: marcado(zona, 'pc_arte_posicion'),
            logo: marcado(zona, 'pc_arte_logo'),
            color: marcado(zona, 'pc_arte_color'),
            letra: marcado(zona, 'pc_arte_letra'),
            fondo: marcado(zona, 'pc_arte_fondo'),
            zoom: zoom ? parseFloat(zoom.value) || 1 : 1
        };
    }

    function guardarDiseno(contenedor) {
        ajustar(contenedor).querySelector('[data-pc-diseno]').value = JSON.stringify(diseno(contenedor));
    }

    function aviso(contenedor, quitados, sobra) {
        var caja = ajustar(contenedor).querySelector('[data-pc-arte-aviso]');
        var partes = [];
        if (quitados.indexOf('subtitulo') !== -1) { partes.push('el subtítulo'); }
        if (quitados.indexOf('boton') !== -1) { partes.push('el botón'); }
        var texto = '';
        if (partes.length) {
            texto = 'No cupo ' + partes.join(' ni ') + ' en este arte: acórtalo o déjalo en el texto del post.';
        }
        if (sobra) {
            texto += (texto ? ' ' : '') + 'Del título no cupo «' + sobra + '»: acórtalo o pásalo al texto del post.';
        }
        caja.textContent = texto;
        caja.hidden = !texto;
    }

    function componer(contenedor) {
        var zona = ajustar(contenedor);
        var form = formulario(contenedor);
        var token = form.querySelector('[data-pl-ia-token]');
        if (!token || !token.value) { return; }
        guardarDiseno(contenedor);
        var estado = zona.querySelector('[data-pc-arte-estado]');
        estado.textContent = 'Actualizando el arte…';
        var datos = new FormData();
        datos.append('action', 'arte_componer');
        datos.append('csrfmiddlewaretoken', csrf(form));
        datos.append('imagen_ia', token.value);
        datos.append('tipo', tipoPieza(form));
        datos.append('datos_arte', contenedor.querySelector('[data-pc-arte]').value || '{}');
        datos.append('arte_diseno', zona.querySelector('[data-pc-diseno]').value);
        datos.append('guias', zona.querySelector('[data-pc-guias]').checked ? '1' : '0');
        fetch(contenedor.dataset.pcUrl, {method: 'POST', body: datos, credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(function (respuesta) {
            if (!respuesta.ok) {
                return respuesta.json().then(function (json) { throw new Error(json.message || ''); });
            }
            var quitados = (respuesta.headers.get('X-Arte-Quitados') || '').split(',').filter(Boolean);
            var sobra = decodeURIComponent(respuesta.headers.get('X-Arte-Sobra') || '');
            return respuesta.blob().then(function (blob) {
                var imagen = zona.querySelector('[data-pc-arte-previa]');
                var anterior = vistas.get(imagen);
                var url = URL.createObjectURL(blob);
                imagen.src = url;
                vistas.set(imagen, url);
                if (anterior) { URL.revokeObjectURL(anterior); }
                aviso(contenedor, quitados, sobra);
                contenedor.dataset.pcSobra = sobra;
                estado.textContent = '';
            });
        }).catch(function (error) {
            estado.textContent = (error && error.message) || 'No se pudo actualizar el arte. Inténtalo de nuevo.';
        });
    }

    function programar(contenedor) {
        var zona = ajustar(contenedor);
        if (!zona || zona.hidden) { return; }
        clearTimeout(temporizadores.get(contenedor));
        temporizadores.set(contenedor, setTimeout(function () { componer(contenedor); }, ESPERA));
        zona.querySelector('[data-pc-arte-confirmado]').textContent = '';
    }

    function miniaturas(contenedor) {
        var destino = ajustar(contenedor).querySelector('[data-pc-arte-miniaturas]');
        destino.textContent = '';
        contenedor.querySelectorAll('[data-pc-galeria] .pc-variante').forEach(function (variante) {
            var copia = variante.cloneNode(true);
            copia.removeAttribute('id');
            destino.appendChild(copia);
        });
    }

    function mostrar(contenedor) {
        var zona = ajustar(contenedor);
        if (!zona) { return; }
        if (zona.hidden) {
            marcar(zona, 'pc_arte_posicion', marcado(contenedor, 'pc_posicion') || 'arriba');
            zona.hidden = false;
        }
        miniaturas(contenedor);
        sincronizarCopy(contenedor);
        programar(contenedor);
    }

    function aplicarEsquema(contenedor, opcion) {
        var zona = ajustar(contenedor);
        marcar(zona, 'pc_arte_posicion', opcion.dataset.posicion);
        marcar(zona, 'pc_arte_logo', opcion.dataset.logo);
        marcar(zona, 'pc_arte_fondo', opcion.dataset.fondo);
        if (tipoPieza(formulario(contenedor)) === 'historia' && opcion.dataset.posicion === 'abajo') {
            marcar(zona, 'pc_arte_posicion', 'arriba');
        }
    }

    function subirFoto(entrada) {
        var contenedor = panel(entrada);
        var archivo = entrada.files && entrada.files[0];
        if (!contenedor || !archivo) { return; }
        var form = formulario(contenedor);
        var estado = contenedor.querySelector('[data-pc-estado-imagen]');
        estado.textContent = 'Subiendo tu foto…';
        var datos = new FormData();
        datos.append('action', 'arte_subir');
        datos.append('csrfmiddlewaretoken', csrf(form));
        datos.append('tipo', tipoPieza(form));
        datos.append('foto', archivo);
        fetch(contenedor.dataset.pcUrl, {method: 'POST', body: datos, credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(function (respuesta) {
            return respuesta.json();
        }).then(function (json) {
            entrada.value = '';
            if (json.error) {
                estado.textContent = json.message || 'No se pudo subir la foto.';
                return;
            }
            var principal = form.querySelector('#pl-imagen');
            if (principal && principal.value) {
                principal.value = '';
                principal.dispatchEvent(new Event('change', {bubbles: true}));
            }
            form.querySelector('[data-pl-ia-token]').value = json.token;
            var nota = form.querySelector('[data-pl-ia-elegida]');
            if (nota) { nota.hidden = false; }
            contenedor.querySelectorAll('.pc-variante').forEach(function (otra) {
                otra.setAttribute('aria-pressed', 'false');
            });
            estado.textContent = 'Usaremos tu foto: ajusta el arte abajo.';
            mostrar(contenedor);
        }).catch(function () {
            estado.textContent = 'No se pudo subir la foto. Inténtalo de nuevo.';
        });
    }

    function textoPieza(contenedor) {
        return formulario(contenedor).querySelector('#pl-texto');
    }

    function sincronizarCopy(contenedor) {
        var copia = ajustar(contenedor).querySelector('[data-pc-arte-copy]');
        var texto = textoPieza(contenedor);
        if (copia && texto && document.activeElement !== copia) { copia.value = texto.value; }
    }

    function pasarSobraAlTexto(contenedor) {
        var sobra = (contenedor.dataset.pcSobra || '').trim();
        var texto = textoPieza(contenedor);
        if (!sobra || !texto || texto.value.indexOf(sobra) !== -1) { return; }
        escribirTexto(contenedor, (texto.value.trim() ? texto.value.trim() + '\n\n' : '') + sobra);
    }

    function escribirTexto(contenedor, valor) {
        var texto = textoPieza(contenedor);
        if (!texto) { return; }
        texto.value = valor;
        texto.dispatchEvent(new Event('input', {bubbles: true}));
    }

    function otroCopy(boton) {
        var contenedor = panel(boton);
        var form = formulario(contenedor);
        var idea = contenedor.querySelector('[data-pc-idea]');
        var estado = ajustar(contenedor).querySelector('[data-pc-copy-estado]');
        if (!idea || !idea.value.trim()) {
            estado.textContent = 'Escribe la idea del post en el paso 1.';
            return;
        }
        boton.disabled = true;
        estado.textContent = 'Escribiendo otro copy…';
        var datos = new FormData();
        datos.append('action', 'ia_textos');
        datos.append('csrfmiddlewaretoken', csrf(form));
        datos.append('idea', idea.value);
        datos.append('tipo', tipoPieza(form));
        fetch(contenedor.dataset.pcUrl, {method: 'POST', body: datos, credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(function (respuesta) {
            return respuesta.json();
        }).then(function (json) {
            if (json.error) {
                estado.textContent = json.message || 'No se pudo escribir otro copy.';
                return;
            }
            var partes = [json.copy || ''];
            if (json.hashtags && json.hashtags.length) { partes.push(json.hashtags.join(' ')); }
            var nuevo = partes.filter(function (parte) { return parte.trim(); }).join('\n\n');
            escribirTexto(contenedor, nuevo);
            ajustar(contenedor).querySelector('[data-pc-arte-copy]').value = nuevo;
            estado.textContent = 'Listo: el título y la imagen no cambiaron.';
        }).catch(function () {
            estado.textContent = 'No se pudo escribir otro copy. Inténtalo de nuevo.';
        }).then(function () { boton.disabled = false; });
    }

    function copiar(boton) {
        var contenedor = panel(boton);
        var copia = ajustar(contenedor).querySelector('[data-pc-arte-copy]');
        var estado = ajustar(contenedor).querySelector('[data-pc-copy-estado]');
        var hecho = function () { estado.textContent = 'Copiado.'; };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(copia.value).then(hecho, function () {
                copia.select();
                estado.textContent = 'Selecciona y copia con Ctrl+C.';
            });
        } else {
            copia.select();
            estado.textContent = 'Selecciona y copia con Ctrl+C.';
        }
    }

    function pintarMuestras(raiz) {
        raiz.querySelectorAll('[data-pc-muestra]').forEach(function (muestra) {
            muestra.style.backgroundColor = muestra.dataset.pcMuestra;
        });
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('.pc-variante, [data-pc-otra], [data-pc-arte-listo], [data-pc-copiar], [data-pc-otro-copy]');
        if (!boton || !panel(boton)) { return; }
        var contenedor = panel(boton);
        if (boton.hasAttribute('data-pc-copiar')) {
            copiar(boton);
        } else if (boton.hasAttribute('data-pc-otro-copy')) {
            otroCopy(boton);
        } else if (boton.classList.contains('pc-variante')) {
            setTimeout(function () { mostrar(contenedor); }, 0);
        } else if (boton.hasAttribute('data-pc-otra')) {
            var galeria = contenedor.querySelector('[data-pc-galeria]');
            var generar = contenedor.querySelector('[data-pc-generar]');
            (galeria && !galeria.hidden ? galeria : generar).scrollIntoView({block: 'center'});
        } else {
            guardarDiseno(contenedor);
            pasarSobraAlTexto(contenedor);
            ajustar(contenedor).querySelector('[data-pc-arte-confirmado]').textContent =
                'Listo: este arte se guarda con el borrador. Ahora elige tus redes.';
        }
    });

    document.addEventListener('change', function (evento) {
        var campo = evento.target;
        if (!campo.closest) { return; }
        if (campo.matches('[data-pc-subir]')) {
            subirFoto(campo);
            return;
        }
        var contenedor = panel(campo);
        if (!contenedor || !ajustar(contenedor)) { return; }
        if (campo.matches('[data-pc-esquema]')) {
            aplicarEsquema(contenedor, campo);
        }
        if (campo.closest('[data-pc-ajustar]') || campo.matches('[data-pc-campo]')) {
            programar(contenedor);
        }
    });

    document.addEventListener('input', function (evento) {
        var campo = evento.target;
        if (campo.matches && campo.matches('#pl-texto')) {
            var caja = campo.form && campo.form.querySelector('[data-pc-crear]');
            if (caja && ajustar(caja)) { sincronizarCopy(caja); }
            return;
        }
        var contenedor = campo.closest && panel(campo);
        if (!contenedor || !ajustar(contenedor)) { return; }
        if (campo.matches('[data-pc-arte-copy]')) {
            escribirTexto(contenedor, campo.value);
            return;
        }
        if (campo.matches('[data-pc-campo], [data-pc-diseno-campo="zoom"]')) {
            programar(contenedor);
        }
    });

    document.addEventListener('shown.bs.modal', function (evento) {
        pintarMuestras(evento.target);
    });

    pintarMuestras(document);
})();
