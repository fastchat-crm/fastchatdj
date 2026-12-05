(function () {
    document.addEventListener('submit', function (evento) {
        var formulario = evento.target;
        if (!formulario.matches('form[data-pl-confirmar]') || formulario.dataset.plConfirmado === '1') {
            return;
        }
        evento.preventDefault();
        var seguir = function () {
            formulario.dataset.plConfirmado = '1';
            formulario.submit();
        };
        if (typeof Swal === 'undefined') {
            if (window.confirm(formulario.dataset.plConfirmar)) {
                seguir();
            }
            return;
        }
        Swal.fire({
            target: formulario.closest('.modal') || 'body',
            titleText: formulario.dataset.plConfirmar,
            type: 'warning',
            showCancelButton: true,
            confirmButtonText: fcT('Sí, continuar'),
            cancelButtonText: fcT('Cancelar'),
            confirmButtonColor: getComputedStyle(document.documentElement).getPropertyValue('--fc-btn-primario').trim() || '#0d6efd',
            cancelButtonColor: '#6b7280'
        }).then(function (resultado) {
            if (resultado.value) {
                seguir();
            }
        });
    });
})();

(function () {
    var modal = document.getElementById('pl-modal-pieza');
    if (!modal) {
        return;
    }
    var dialogo = modal.querySelector('.modal-dialog');
    var disparador = null;
    var cargando = false;
    var urlPrevia = '';
    var conBootstrap = typeof bootstrap !== 'undefined' && !!bootstrap.Modal;
    var ver = document.getElementById('pl-modal-ver');

    document.body.appendChild(modal);

    function miles(numero) {
        return String(numero).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    }

    function contar() {
        var texto = modal.querySelector('#pl-texto');
        var cuenta = modal.querySelector('#pl-texto-cuenta');
        if (!texto || !cuenta) {
            return;
        }
        var instagram = modal.querySelector('input[name="cuentas"][data-pl-red="instagram"]:checked');
        var limite = parseInt(instagram ? cuenta.dataset.plLimiteIg : cuenta.dataset.plLimite, 10);
        var largo = texto.value.length;
        cuenta.textContent = fcF('%1 de %2 caracteres', miles(largo), miles(limite));
        cuenta.classList.toggle('pl-excedido', largo > limite);
    }

    function resumir() {
        var resumen = modal.querySelector('#pl-cuentas-resumen');
        if (!resumen) {
            return;
        }
        var total = modal.querySelectorAll('input[name="cuentas"]:checked').length;
        if (total === 0) {
            resumen.textContent = fcT('Ninguna cuenta elegida todavía.');
        } else if (total === 1) {
            resumen.textContent = fcT('1 cuenta elegida.');
        } else {
            resumen.textContent = fcF('%s cuentas elegidas.', total);
        }
    }

    function previsualizar(campo) {
        var previa = modal.querySelector('#pl-previa');
        var imagen = modal.querySelector('#pl-previa-img');
        var nota = modal.querySelector('#pl-previa-nota');
        var archivo = campo.files && campo.files[0];
        if (!previa || !imagen || !nota) {
            return;
        }
        if (urlPrevia) {
            URL.revokeObjectURL(urlPrevia);
            urlPrevia = '';
        }
        if (!archivo || archivo.type.indexOf('image/') !== 0) {
            if (previa.dataset.plActual) {
                imagen.src = previa.dataset.plActual;
                nota.textContent = fcT('Imagen actual. Sube otra para reemplazarla.');
            } else {
                imagen.removeAttribute('src');
                previa.hidden = true;
            }
            return;
        }
        urlPrevia = URL.createObjectURL(archivo);
        imagen.src = urlPrevia;
        nota.textContent = previa.dataset.plActual ? fcF('Imagen nueva: %s. Se guarda con el borrador y reemplaza a la actual.', archivo.name) : fcF('Imagen nueva: %s. Se guarda con el borrador.', archivo.name);
        previa.hidden = false;
    }

    function preparar() {
        contar();
        resumir();
    }

    function visible(elemento) {
        return elemento && elemento.offsetParent !== null ? elemento : null;
    }

    function enfocar() {
        var campo = modal.querySelector('.is-invalid, .pl-con-error input') || modal.querySelector('#pl-texto');
        if (!campo) {
            return;
        }
        campo.focus();
        if (campo.tagName === 'TEXTAREA') {
            campo.setSelectionRange(campo.value.length, campo.value.length);
        }
    }

    function mostrar() {
        if (conBootstrap) {
            bootstrap.Modal.getOrCreateInstance(modal).show();
            return;
        }
        modal.classList.add('show', 'd-block');
        modal.removeAttribute('aria-hidden');
        enfocar();
    }

    function alCerrar() {
        var consulta = new URLSearchParams(window.location.search);
        if (modal.dataset.plVolver) {
            window.location.replace(modal.dataset.plVolver);
            return;
        }
        if (consulta.has('nueva') || consulta.has('editar')) {
            consulta.delete('nueva');
            consulta.delete('editar');
            var resto = consulta.toString();
            window.history.replaceState(null, '', window.location.pathname + (resto ? '?' + resto : ''));
        }
        if (ver && disparador && ver.contains(disparador) && conBootstrap) {
            ver.dispatchEvent(new CustomEvent('pl:volver', {detail: disparador}));
            return;
        }
        if (disparador && document.contains(disparador)) {
            disparador.focus();
        }
    }

    function cerrarSinBootstrap() {
        modal.classList.remove('show', 'd-block');
        modal.setAttribute('aria-hidden', 'true');
        alCerrar();
    }

    function cargar(enlace) {
        if (cargando) {
            return;
        }
        var icono = enlace.querySelector('i');
        var clases = icono ? icono.className : '';
        cargando = true;
        enlace.setAttribute('aria-busy', 'true');
        if (icono) {
            icono.className = 'spinner-border spinner-border-sm me-2';
        }
        fetch(enlace.href, {credentials: 'same-origin'}).then(function (respuesta) {
            if (!respuesta.ok) {
                throw new Error('estado');
            }
            return respuesta.text();
        }).then(function (html) {
            var contenido = new DOMParser().parseFromString(html, 'text/html').querySelector('#pl-modal-pieza .modal-content');
            if (!contenido) {
                throw new Error('formulario');
            }
            while (dialogo.firstChild) {
                dialogo.removeChild(dialogo.firstChild);
            }
            dialogo.appendChild(document.importNode(contenido, true));
            modal.classList.add('fade');
            disparador = enlace;
            preparar();
            if (ver && ver.contains(enlace) && ver.classList.contains('show')) {
                ver.dataset.plCediendo = '1';
                ver.addEventListener('hidden.bs.modal', mostrar, {once: true});
                bootstrap.Modal.getOrCreateInstance(ver).hide();
                return;
            }
            mostrar();
        }).catch(function () {
            window.location.href = enlace.href;
        }).then(function () {
            cargando = false;
            enlace.removeAttribute('aria-busy');
            if (icono) {
                icono.className = clases;
            }
        });
    }

    document.addEventListener('click', function (evento) {
        var enlace = evento.target.closest ? evento.target.closest('a[data-pl-modal]') : null;
        if (!enlace || evento.defaultPrevented || evento.button !== 0 || evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) {
            return;
        }
        if (!conBootstrap || !window.fetch || !window.DOMParser) {
            return;
        }
        evento.preventDefault();
        cargar(enlace);
    });

    modal.addEventListener('shown.bs.modal', enfocar);

    modal.addEventListener('hidden.bs.modal', alCerrar);

    modal.addEventListener('click', function (evento) {
        if (!conBootstrap && evento.target.closest('[data-bs-dismiss="modal"]')) {
            cerrarSinBootstrap();
        }
    });

    modal.addEventListener('keydown', function (evento) {
        if (!conBootstrap && evento.key === 'Escape') {
            cerrarSinBootstrap();
        }
    });

    modal.addEventListener('input', function (evento) {
        if (evento.target.id === 'pl-texto') {
            contar();
        }
    });

    modal.addEventListener('change', function (evento) {
        if (evento.target.name === 'cuentas') {
            contar();
            resumir();
        }
        if (evento.target.id === 'pl-imagen') {
            previsualizar(evento.target);
        }
    });

    modal.addEventListener('submit', function (evento) {
        var quien = evento.submitter;
        if (quien && quien.name) {
            var copia = document.createElement('input');
            copia.type = 'hidden';
            copia.name = quien.name;
            copia.value = quien.value;
            copia.setAttribute('data-pl-copia', '');
            evento.target.appendChild(copia);
        }
        evento.target.querySelectorAll('button[type="submit"]').forEach(function (boton) {
            boton.disabled = true;
        });
    });

    window.addEventListener('pageshow', function () {
        modal.querySelectorAll('button[type="submit"]').forEach(function (boton) {
            boton.disabled = false;
        });
        modal.querySelectorAll('input[data-pl-copia]').forEach(function (copia) {
            copia.remove();
        });
    });

    if (modal.dataset.plAbierto === '1') {
        var pieza = parseInt(modal.dataset.plPieza, 10);
        disparador = (pieza ? (ver && ver.querySelector('.pl-panel a[data-pl-modal="editar"]')) || visible(document.querySelector('.pl-panel a[data-pl-modal="editar"]')) || visible(document.querySelector('a[data-pl-modal="editar"][data-pl-pieza="' + pieza + '"]')) : null) || visible(document.querySelector('a[data-pl-modal="nueva"]'));
        preparar();
        mostrar();
    }
})();

(function () {
    'use strict';

    var propuestas = new WeakMap();

    function caja(elemento) {
        return elemento.closest('[data-pl-ia]');
    }

    function hilo(contenedor) {
        if (!propuestas.has(contenedor)) { propuestas.set(contenedor, {turnos: [], actual: null}); }
        return propuestas.get(contenedor);
    }

    function pintar(contenedor) {
        var lista = contenedor.querySelector('[data-pl-ia-hilo]');
        var estado = hilo(contenedor);
        lista.textContent = '';
        estado.turnos.forEach(function (turno) {
            var burbuja = document.createElement('div');
            burbuja.className = 'pl-ia-burbuja ' + (turno.rol === 'yo' ? 'pl-ia-yo' : 'pl-ia-ia');
            burbuja.textContent = turno.texto;
            lista.appendChild(burbuja);
        });
    }

    function enviar(boton) {
        var contenedor = caja(boton);
        var campo = contenedor.querySelector('[data-pl-ia-mensaje]');
        var estadoTexto = contenedor.querySelector('[data-pl-ia-estado]');
        var estado = hilo(contenedor);
        var mensaje = campo.value.trim();
        if (!mensaje) { estadoTexto.textContent = 'Cuéntale a la IA qué quieres publicar.'; return; }
        var elegido = modo(contenedor);
        if (elegido !== 'texto') {
            pasara(contenedor, elegido);
            return;
        }
        var datos = new FormData();
        datos.append('action', 'ia_proponer');
        datos.append('mensaje', mensaje);
        datos.append('historial', JSON.stringify(estado.turnos));
        var antes = contenedor.closest('form').querySelector('#pl-texto').value;
        datos.append('texto_actual', antes);
        datos.append('csrfmiddlewaretoken', contenedor.closest('form').querySelector('[name=csrfmiddlewaretoken]').value);
        estado.antes = contenedor.closest('form').querySelector('#pl-texto').value;
        boton.disabled = true;
        estadoTexto.textContent = 'Pensando...';
        fetch(contenedor.dataset.plIaUrl, {method: 'POST', body: datos, credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}})
            .then(function (respuesta) { return respuesta.json(); })
            .then(function (json) {
                if (json.error) { estadoTexto.textContent = json.message; return; }
                estado.turnos.push({rol: 'yo', texto: mensaje});
                estado.turnos.push({rol: 'ia', texto: json.texto});
                campo.value = '';
                estadoTexto.textContent = '';
                pintar(contenedor);
                mostrar(contenedor, json, antes);
            })
            .catch(function () { estadoTexto.textContent = 'No se pudo completar la propuesta. Inténtalo de nuevo.'; })
            .then(function () { boton.disabled = false; });
    }

    function mostrar(contenedor, json, antes) {
        var estado = hilo(contenedor);
        var conTexto = !!json.texto;
        estado.actual = conTexto ? json : null;
        contenedor.querySelector('[data-pl-ia-propuesta]').hidden = false;
        contenedor.querySelector('[data-pl-ia-texto-caja]').hidden = !conTexto;
        contenedor.querySelector('[data-pl-ia-texto]').textContent = json.texto || '';
        contenedor.querySelector('[data-pl-ia-antes-caja]').hidden = !conTexto || !antes.trim();
        contenedor.querySelector('[data-pl-ia-antes]').textContent = antes;
        contenedor.querySelector('[data-pl-ia-imagen]').textContent = json.idea_imagen && !json.imagen ? 'Idea de imagen: ' + json.idea_imagen : '';
        contenedor.querySelector('[data-pl-ia-comparar]').hidden = !json.imagen;
        contenedor.querySelector('[data-pl-ia-usar-imagen]').hidden = !json.imagen;
        if (json.imagen) {
            estado.imagen = json.imagen;
            comparar(contenedor, json.imagen);
        }
    }

    function modo(contenedor) {
        var elegido = contenedor.querySelector('[data-pl-ia-modo]:checked');
        return elegido ? elegido.value : 'texto';
    }

    function tipoPieza(formulario) {
        var tipo = formulario.querySelector('#pl-tipo');
        return tipo ? tipo.value : 'publicacion';
    }

    function imagenActual(formulario) {
        var tipo = tipoPieza(formulario);
        var imagen = tipo === 'carrusel' || tipo === 'reel' ? formulario.querySelector('.pl-carrusel-item img') : formulario.querySelector('#pl-previa-img');
        return imagen && imagen.getAttribute('src') ? imagen.getAttribute('src') : '';
    }

    function pasara(contenedor, elegido) {
        var aviso = contenedor.querySelector('[data-pl-ia-pasara]');
        var estadoTexto = contenedor.querySelector('[data-pl-ia-estado]');
        if (contenedor.dataset.plIaSinImagen) {
            aviso.hidden = true;
            estadoTexto.textContent = contenedor.dataset.plIaSinImagen;
            return;
        }
        var tipo = tipoPieza(contenedor.closest('form'));
        var detalle = {
            historia: 'Será vertical 9:16, a pantalla completa.',
            reel: 'Será vertical 9:16 y reemplazará la primera escena del reel.',
            carrusel: 'Tendrá la proporción de la portada (4:5 o cuadrada) y reemplazará la portada, la primera imagen.',
            publicacion: 'Será vertical 4:5, la del feed.'
        }[tipo] || '';
        if (elegido === 'ambos') {
            detalle += ' También se propondrá un texto nuevo.';
        }
        contenedor.querySelector('[data-pl-ia-pasara-detalle]').textContent = detalle + ' Nada se guarda hasta que uses la imagen y guardes el borrador.';
        estadoTexto.textContent = '';
        aviso.hidden = false;
        aviso.querySelector('[data-pl-ia-generar]').focus();
    }

    function figura(enlace, imagen, url) {
        enlace.setAttribute('href', url);
        imagen.setAttribute('src', url);
    }

    function comparar(contenedor, datos) {
        var formulario = contenedor.closest('form');
        var actual = imagenActual(formulario);
        var cajaActual = contenedor.querySelector('[data-pl-ia-actual-caja]');
        cajaActual.hidden = !actual;
        if (actual) {
            figura(contenedor.querySelector('[data-pl-ia-actual-enlace]'), contenedor.querySelector('[data-pl-ia-actual]'), actual);
        }
        figura(contenedor.querySelector('[data-pl-ia-nueva-enlace]'), contenedor.querySelector('[data-pl-ia-nueva]'), datos.url);
        contenedor.querySelector('[data-pl-ia-proporcion]').textContent = 'Nueva, generada con IA (' + datos.proporcion + ')';
    }

    function generar(boton) {
        var contenedor = caja(boton);
        var formulario = contenedor.closest('form');
        var campo = contenedor.querySelector('[data-pl-ia-mensaje]');
        var estadoTexto = contenedor.querySelector('[data-pl-ia-estado]');
        var estado = hilo(contenedor);
        var mensaje = campo.value.trim();
        var elegido = modo(contenedor);
        var aviso = contenedor.querySelector('[data-pl-ia-pasara]');
        if (!mensaje) { estadoTexto.textContent = 'Cuéntale a la IA cómo quieres la imagen.'; return; }
        var antes = formulario.querySelector('#pl-texto').value;
        var pieza = formulario.querySelector('input[name="pieza"]');
        var datos = new FormData();
        datos.append('action', 'ia_imagen');
        datos.append('modo', elegido);
        datos.append('mensaje', mensaje);
        datos.append('historial', JSON.stringify(estado.turnos));
        datos.append('texto_actual', antes);
        datos.append('tipo', tipoPieza(formulario));
        datos.append('pieza', pieza ? pieza.value : '');
        datos.append('csrfmiddlewaretoken', formulario.querySelector('[name=csrfmiddlewaretoken]').value);
        boton.disabled = true;
        estadoTexto.textContent = 'Generando la imagen. Puede tardar hasta un minuto...';
        fetch(contenedor.dataset.plIaUrl, {method: 'POST', body: datos, credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}})
            .then(function (respuesta) { return respuesta.json(); })
            .then(function (json) {
                if (json.error) { estadoTexto.textContent = json.message; return; }
                estado.turnos.push({rol: 'yo', texto: mensaje});
                estado.turnos.push({rol: 'ia', texto: json.texto || 'Imagen generada con IA.'});
                campo.value = '';
                estadoTexto.textContent = '';
                aviso.hidden = true;
                pintar(contenedor);
                mostrar(contenedor, json, antes);
            })
            .catch(function () { estadoTexto.textContent = 'No se pudo generar la imagen. Inténtalo de nuevo.'; })
            .then(function () { boton.disabled = false; });
    }

    function elegida(formulario, token, url) {
        var campo = formulario.querySelector('[data-pl-ia-token]');
        var nota = formulario.querySelector('[data-pl-ia-elegida]');
        campo.value = token;
        nota.hidden = !token;
        if (!token) {
            return;
        }
        var archivo = formulario.querySelector('#pl-imagen');
        if (archivo && archivo.value) {
            archivo.value = '';
            archivo.dispatchEvent(new Event('change', {bubbles: true}));
        }
        var previa = formulario.querySelector('#pl-previa');
        var imagen = formulario.querySelector('#pl-previa-img');
        var texto = formulario.querySelector('#pl-previa-nota');
        if (previa && imagen && texto && url && tipoPieza(formulario) !== 'carrusel' && tipoPieza(formulario) !== 'reel') {
            imagen.src = url;
            texto.textContent = 'Imagen generada con IA. Se guarda cuando guardes el borrador.';
            previa.hidden = false;
        }
    }

    function usarImagen(boton) {
        var contenedor = caja(boton);
        var datos = hilo(contenedor).imagen;
        if (!datos) { return; }
        elegida(contenedor.closest('form'), datos.token, datos.url);
        contenedor.querySelector('[data-pl-ia-estado]').textContent = 'Listo: la imagen se guardará con el borrador.';
    }

    function noUsar(boton) {
        var formulario = boton.closest('form');
        var previa = formulario.querySelector('#pl-previa');
        elegida(formulario, '', '');
        if (previa) {
            var imagen = formulario.querySelector('#pl-previa-img');
            var texto = formulario.querySelector('#pl-previa-nota');
            if (previa.dataset.plActual) {
                imagen.src = previa.dataset.plActual;
                texto.textContent = 'Imagen actual. Sube otra para reemplazarla.';
            } else {
                imagen.removeAttribute('src');
                previa.hidden = true;
            }
        }
    }

    function debeConfirmar(escrito, aplicado) {
        return escrito.trim() !== '' && escrito !== (aplicado || '');
    }

    function usar(boton) {
        var contenedor = caja(boton);
        var estadoUso = hilo(contenedor);
        var propuesta = estadoUso.actual;
        var formulario = contenedor.closest('form');
        if (!propuesta) { return; }
        var titulo = formulario.querySelector('#pl-titulo');
        var texto = formulario.querySelector('#pl-texto');
        if (debeConfirmar(texto.value, estadoUso.aplicado) && !window.confirm((formulario.querySelector('input[name="pieza"]') ? 'Esto reemplaza el texto actual de la pieza. ¿Continuar?' : 'Esto reemplaza el texto que escribiste. ¿Continuar?'))) { return; }
        if (!titulo.value.trim()) { titulo.value = propuesta.titulo; }
        texto.value = propuesta.texto;
        estadoUso.aplicado = propuesta.texto;
        var marcaTexto = formulario.querySelector('[data-pl-ia-texto]');
        if (marcaTexto) { marcaTexto.value = '1'; }
        texto.dispatchEvent(new Event('input', {bubbles: true}));
        texto.focus();
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-pl-ia-enviar], [data-pl-ia-usar], [data-pl-ia-generar], [data-pl-ia-cancelar], [data-pl-ia-usar-imagen], [data-pl-ia-no-usar]');
        if (!boton) { return; }
        if (boton.hasAttribute('data-pl-ia-enviar')) {
            enviar(boton);
        } else if (boton.hasAttribute('data-pl-ia-usar')) {
            usar(boton);
        } else if (boton.hasAttribute('data-pl-ia-generar')) {
            generar(boton);
        } else if (boton.hasAttribute('data-pl-ia-cancelar')) {
            caja(boton).querySelector('[data-pl-ia-pasara]').hidden = true;
            caja(boton).querySelector('[data-pl-ia-enviar]').focus();
        } else if (boton.hasAttribute('data-pl-ia-usar-imagen')) {
            usarImagen(boton);
        } else {
            noUsar(boton);
        }
    });

    document.addEventListener('change', function (evento) {
        var campo = evento.target;
        if (campo.id === 'pl-imagen' && campo.value && campo.form) {
            var token = campo.form.querySelector('[data-pl-ia-token]');
            var nota = campo.form.querySelector('[data-pl-ia-elegida]');
            if (token) { token.value = ''; }
            if (nota) { nota.hidden = true; }
        }
        if (campo.matches && campo.matches('[data-pl-ia-modo]')) {
            var contenedor = caja(campo);
            contenedor.querySelector('[data-pl-ia-pasara]').hidden = true;
            contenedor.querySelector('[data-pl-ia-enviar]').textContent = campo.value === 'texto' ? 'Proponer' : 'Continuar';
        }
    });

    document.addEventListener('shown.bs.modal', function (evento) {
        var contenedor = evento.target.querySelector('[data-pl-ia][data-pl-ia-foco]');
        if (!contenedor) { return; }
        contenedor.scrollIntoView({block: 'center'});
        contenedor.querySelector('[data-pl-ia-mensaje]').focus();
    });
})();

(function () {
    'use strict';

    var estados = new WeakMap();
    var arrastrado = null;

    function zona(elemento) {
        return elemento && elemento.closest ? elemento.closest('[data-pl-carrusel]') : null;
    }

    function estado(contenedor) {
        if (!estados.has(contenedor)) {
            var items = [];
            contenedor.querySelectorAll('.pl-carrusel-item').forEach(function (li) {
                var alt = li.querySelector('.pl-carrusel-alt');
                items.push({token: li.dataset.plToken, url: li.dataset.plUrl, alt: alt ? alt.value : '', archivo: null, indice: -1});
            });
            estados.set(contenedor, {items: items, conTransferencia: typeof DataTransfer !== 'undefined'});
        }
        return estados.get(contenedor);
    }

    function esReel(contenedor) {
        var formulario = contenedor.closest('form');
        var tipo = formulario ? formulario.querySelector('#pl-tipo') : null;
        return !!tipo && tipo.value === 'reel';
    }

    function maximo(contenedor) {
        if (esReel(contenedor)) {
            return parseInt(contenedor.dataset.plMaximoReel, 10) || 5;
        }
        return parseInt(contenedor.dataset.plMaximo, 10) || 10;
    }

    function minimo(contenedor) {
        return esReel(contenedor) ? 3 : 2;
    }

    function boton(clase, icono, etiqueta, datos) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn ' + clase + ' pl-btn pl-btn-icono';
        b.setAttribute('aria-label', etiqueta);
        Object.keys(datos).forEach(function (clave) { b.setAttribute(clave, datos[clave]); });
        var i = document.createElement('i');
        i.className = 'fa ' + icono;
        i.setAttribute('aria-hidden', 'true');
        b.appendChild(i);
        return b;
    }

    function sincronizarArchivos(contenedor, datos) {
        var campo = contenedor.querySelector('#pl-imagenes');
        if (!datos.conTransferencia || !campo) {
            return;
        }
        var transferencia = new DataTransfer();
        var indice = 0;
        datos.items.forEach(function (item) {
            if (item.archivo) {
                transferencia.items.add(item.archivo);
                item.indice = indice;
                item.token = 'n' + indice;
                indice += 1;
            }
        });
        campo.files = transferencia.files;
    }

    function pintar(contenedor, enfocar) {
        var datos = estado(contenedor);
        var lista = contenedor.querySelector('.pl-carrusel-lista');
        var total = datos.items.length;
        sincronizarArchivos(contenedor, datos);
        lista.textContent = '';
        datos.items.forEach(function (item, posicion) {
            var numero = posicion + 1;
            var li = document.createElement('li');
            li.className = 'pl-carrusel-item';
            li.draggable = true;
            li.dataset.plToken = item.token;
            li.dataset.plPosicion = String(posicion);
            var marca = document.createElement('span');
            marca.className = 'pl-carrusel-numero';
            marca.setAttribute('aria-hidden', 'true');
            marca.textContent = String(numero);
            var imagen = document.createElement('img');
            imagen.className = 'pl-carrusel-img';
            imagen.src = item.url;
            imagen.alt = 'Imagen ' + numero + ' del carrusel';
            imagen.width = 540;
            imagen.height = 540;
            var alt = document.createElement('input');
            alt.type = 'text';
            alt.className = 'form-control pl-control pl-carrusel-alt';
            alt.name = 'alt_' + item.token;
            alt.maxLength = 300;
            alt.value = item.alt || '';
            alt.placeholder = 'Texto alternativo (opcional)';
            alt.setAttribute('aria-label', 'Texto alternativo de la imagen ' + numero);
            var botones = document.createElement('span');
            botones.className = 'pl-carrusel-botones';
            var antes = boton('btn-light', 'fa-arrow-left', 'Mover la imagen ' + numero + ' antes', {'data-pl-mover': '-1'});
            var despues = boton('btn-light', 'fa-arrow-right', 'Mover la imagen ' + numero + ' después', {'data-pl-mover': '1'});
            antes.disabled = posicion === 0;
            despues.disabled = posicion === total - 1;
            botones.appendChild(antes);
            botones.appendChild(despues);
            botones.appendChild(boton('btn-danger', 'fa-trash-can', 'Quitar la imagen ' + numero, {'data-pl-quitar': ''}));
            li.appendChild(marca);
            li.appendChild(imagen);
            li.appendChild(alt);
            li.appendChild(botones);
            lista.appendChild(li);
        });
        contenedor.querySelector('#pl-orden-medios').value = datos.items.map(function (item) { return item.token; }).join(',');
        var cuenta = contenedor.querySelector('#pl-carrusel-cuenta');
        var texto = total + ' de ' + maximo(contenedor) + ' imágenes';
        if (total < minimo(contenedor)) {
            texto += ': agrega al menos ' + (minimo(contenedor) - total) + ' más';
        } else if (total > maximo(contenedor)) {
            texto += ': quita ' + (total - maximo(contenedor));
        }
        cuenta.textContent = enfocar && enfocar.anuncio ? enfocar.anuncio + ' ' + texto : texto;
        cuenta.classList.toggle('pl-excedido', total < minimo(contenedor) || total > maximo(contenedor));
        if (enfocar && typeof enfocar.posicion === 'number') {
            var fila = lista.children[Math.min(enfocar.posicion, total - 1)];
            var objetivo = fila ? fila.querySelector(enfocar.selector) : null;
            if (objetivo && objetivo.disabled) {
                objetivo = fila.querySelector('[data-pl-mover]:not([disabled])');
            }
            if (objetivo) {
                objetivo.focus();
            } else {
                contenedor.querySelector('#pl-imagenes').focus();
            }
        }
    }

    function mover(contenedor, desde, hasta, selector) {
        var datos = estado(contenedor);
        if (hasta < 0 || hasta >= datos.items.length || desde === hasta) {
            return;
        }
        var item = datos.items.splice(desde, 1)[0];
        datos.items.splice(hasta, 0, item);
        pintar(contenedor, {posicion: hasta, selector: selector, anuncio: 'Imagen movida a la posición ' + (hasta + 1) + '.'});
    }

    function agregar(contenedor, campo) {
        var datos = estado(contenedor);
        var archivos = Array.prototype.slice.call(campo.files || []);
        if (!datos.conTransferencia) {
            datos.items = datos.items.filter(function (item) { return !item.archivo; });
        } else {
            archivos = archivos.filter(function (archivo) {
                return !datos.items.some(function (item) { return item.archivo === archivo; });
            });
        }
        var libres = maximo(contenedor) - datos.items.length;
        var aviso = '';
        archivos.forEach(function (archivo, indice) {
            if (!/^image\/(jpeg|png)$/.test(archivo.type)) {
                aviso = 'Solo se aceptan imágenes JPG o PNG.';
                return;
            }
            if (libres <= 0) {
                aviso = (esReel(contenedor) ? 'El reel' : 'El carrusel') + ' lleva hasta ' + maximo(contenedor) + ' imágenes: no se agregaron todas.';
                return;
            }
            datos.items.push({token: 'n' + indice, url: URL.createObjectURL(archivo), alt: '', archivo: archivo, indice: indice});
            libres -= 1;
        });
        pintar(contenedor, {anuncio: aviso});
    }

    function alternarTipo(formulario) {
        var tipo = formulario.querySelector('#pl-tipo');
        if (!tipo) {
            return;
        }
        var carrusel = tipo.value === 'carrusel';
        var reel = tipo.value === 'reel';
        formulario.querySelectorAll('[data-pl-sencilla]').forEach(function (elemento) { elemento.hidden = carrusel || reel; });
        formulario.querySelectorAll('[data-pl-carrusel]').forEach(function (elemento) { elemento.hidden = !(carrusel || reel); });
        formulario.querySelectorAll('[data-pl-solo-carrusel]').forEach(function (elemento) { elemento.hidden = !carrusel; });
        formulario.querySelectorAll('[data-pl-solo-reel]').forEach(function (elemento) { elemento.hidden = !reel; });
        var lista = formulario.querySelector('[data-pl-carrusel]');
        if (lista && (carrusel || reel)) {
            pintar(lista);
        }
        formulario.querySelectorAll('input[name="cuentas"][data-pl-admite-carrusel="0"]').forEach(function (casilla) {
            casilla.disabled = carrusel;
            if (carrusel) {
                casilla.checked = false;
            }
        });
    }

    document.addEventListener('change', function (evento) {
        if (evento.target.id === 'pl-tipo') {
            alternarTipo(evento.target.closest('form'));
            return;
        }
        var contenedor = zona(evento.target);
        if (contenedor && evento.target.id === 'pl-imagenes') {
            agregar(contenedor, evento.target);
        }
    });

    document.addEventListener('input', function (evento) {
        var contenedor = zona(evento.target);
        if (!contenedor || !evento.target.classList.contains('pl-carrusel-alt')) {
            return;
        }
        var fila = evento.target.closest('.pl-carrusel-item');
        var datos = estado(contenedor);
        var posicion = Array.prototype.indexOf.call(fila.parentNode.children, fila);
        if (datos.items[posicion]) {
            datos.items[posicion].alt = evento.target.value;
        }
    });

    document.addEventListener('click', function (evento) {
        var control = evento.target.closest ? evento.target.closest('[data-pl-mover], [data-pl-quitar]') : null;
        var contenedor = zona(control);
        if (!contenedor) {
            return;
        }
        var fila = control.closest('.pl-carrusel-item');
        var posicion = Array.prototype.indexOf.call(fila.parentNode.children, fila);
        var datos = estado(contenedor);
        if (control.hasAttribute('data-pl-quitar')) {
            var quitado = datos.items.splice(posicion, 1)[0];
            if (quitado && quitado.archivo) {
                URL.revokeObjectURL(quitado.url);
            }
            pintar(contenedor, {posicion: posicion, selector: '[data-pl-quitar]', anuncio: 'Imagen quitada.'});
            return;
        }
        var paso = parseInt(control.dataset.plMover, 10);
        mover(contenedor, posicion, posicion + paso, '[data-pl-mover="' + paso + '"]');
    });

    document.addEventListener('dragstart', function (evento) {
        var fila = evento.target.closest ? evento.target.closest('.pl-carrusel-item') : null;
        if (!fila || !zona(fila)) {
            return;
        }
        arrastrado = fila;
        fila.classList.add('pl-arrastrando');
        evento.dataTransfer.effectAllowed = 'move';
        evento.dataTransfer.setData('text/plain', fila.dataset.plToken || '');
    });

    document.addEventListener('dragover', function (evento) {
        var fila = evento.target.closest ? evento.target.closest('.pl-carrusel-item') : null;
        if (!arrastrado || !fila || zona(fila) !== zona(arrastrado)) {
            return;
        }
        evento.preventDefault();
        evento.dataTransfer.dropEffect = 'move';
    });

    document.addEventListener('drop', function (evento) {
        var fila = evento.target.closest ? evento.target.closest('.pl-carrusel-item') : null;
        if (!arrastrado || !fila || zona(fila) !== zona(arrastrado)) {
            return;
        }
        evento.preventDefault();
        var lista = fila.parentNode;
        var desde = Array.prototype.indexOf.call(lista.children, arrastrado);
        var hasta = Array.prototype.indexOf.call(lista.children, fila);
        var contenedor = zona(fila);
        arrastrado = null;
        mover(contenedor, desde, hasta, '[data-pl-mover="-1"]');
    });

    document.addEventListener('dragend', function () {
        if (arrastrado) {
            arrastrado.classList.remove('pl-arrastrando');
        }
        arrastrado = null;
    });

    document.addEventListener('slid.bs.carousel', function (evento) {
        var vista = evento.target.closest ? evento.target.closest('.pl-vista-carrusel') : null;
        if (!vista) {
            return;
        }
        var total = vista.querySelectorAll('.carousel-item').length;
        var contador = vista.querySelector('[data-pl-contador]');
        if (contador) {
            contador.textContent = (evento.to + 1) + ' / ' + total;
        }
        var puntos = vista.nextElementSibling;
        if (puntos && puntos.classList.contains('pl-carrusel-puntos')) {
            Array.prototype.forEach.call(puntos.children, function (punto, indice) {
                punto.classList.toggle('active', indice === evento.to);
                if (indice === evento.to) {
                    punto.setAttribute('aria-current', 'true');
                } else {
                    punto.removeAttribute('aria-current');
                }
            });
        }
    });
})();

(function () {
    'use strict';

    document.addEventListener('change', function (evento) {
        var campo = evento.target;
        if (!campo.classList || !campo.classList.contains('pl-archivo-input')) {
            return;
        }
        var nombre = campo.parentNode.querySelector('[data-pl-archivo-nombre]');
        if (!nombre) {
            return;
        }
        var archivos = campo.files || [];
        if (archivos.length === 1) {
            nombre.textContent = archivos[0].name;
        } else if (archivos.length > 1) {
            nombre.textContent = fcF('%s archivos elegidos', archivos.length);
        } else {
            nombre.textContent = nombre.dataset.plVacio || '';
        }
    });

    function colorear(seccion) {
        var color = seccion.dataset.plReelColor || '';
        if (/^#[0-9a-fA-F]{6}$/.test(color)) {
            seccion.style.setProperty('--pl-reel-color', color);
        }
    }

    function esperar(seccion) {
        var url = seccion.dataset.plReelEspera;
        var inicial = seccion.dataset.plReelEstado;
        var intentos = 0;
        if (!url || !window.fetch) {
            return;
        }
        var revisar = function () {
            if (!document.contains(seccion)) {
                return;
            }
            intentos += 1;
            fetch(url, {credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}})
                .then(function (respuesta) { return respuesta.ok ? respuesta.json() : null; })
                .then(function (json) {
                    if (!json || json.error) {
                        return;
                    }
                    if (json.estado !== inicial) {
                        window.location.reload();
                        return;
                    }
                    var frase = seccion.querySelector('[data-pl-reel-frase]');
                    if (frase && json.frase) {
                        frase.textContent = json.frase;
                    }
                    if (intentos < 90) {
                        window.setTimeout(revisar, 10000);
                    }
                })
                .catch(function () {
                    if (intentos < 90) {
                        window.setTimeout(revisar, 20000);
                    }
                });
        };
        window.setTimeout(revisar, 10000);
    }

    function iniciar(raiz) {
        raiz.querySelectorAll('[data-pl-reel]').forEach(function (seccion) {
            colorear(seccion);
            if (seccion.dataset.plReelEspera) {
                esperar(seccion);
            }
        });
    }

    iniciar(document);

    document.addEventListener('pl:contenido', function (evento) {
        iniciar(evento.target);
    });

    document.addEventListener('input', function (evento) {
        var campo = evento.target;
        if (campo.matches && campo.matches('[data-pl-clip-descripcion]')) {
            campo.dataset.plEditado = '1';
        }
    });

    document.addEventListener('change', function (evento) {
        var opcion = evento.target;
        if (!opcion.matches || !opcion.matches('[data-pl-clip] input[name="escena"]')) {
            return;
        }
        var bloque = opcion.closest('[data-pl-clip]');
        var numero = bloque.querySelector('[data-pl-clip-escena]');
        if (numero) {
            numero.textContent = opcion.value;
        }
        var descripcion = bloque.querySelector('[data-pl-clip-descripcion]');
        if (descripcion && descripcion.dataset.plEditado !== '1') {
            descripcion.value = opcion.dataset.plClipTexto || '';
        }
    });
})();

(function () {
    'use strict';

    var modal = document.getElementById('pl-modal-ver');
    var conBootstrap = typeof bootstrap !== 'undefined' && !!bootstrap.Modal;

    function irA(vista, indice) {
        var items = vista.querySelectorAll('.carousel-item');
        if (!items[indice] || items[indice].classList.contains('active')) {
            return;
        }
        Array.prototype.forEach.call(items, function (item, posicion) {
            item.classList.toggle('active', posicion === indice);
        });
        var contador = vista.querySelector('[data-pl-contador]');
        if (contador) {
            contador.textContent = (indice + 1) + ' / ' + items.length;
        }
        var puntos = vista.nextElementSibling;
        if (puntos && puntos.classList.contains('pl-carrusel-puntos')) {
            Array.prototype.forEach.call(puntos.children, function (punto, posicion) {
                punto.classList.toggle('active', posicion === indice);
                if (posicion === indice) {
                    punto.setAttribute('aria-current', 'true');
                } else {
                    punto.removeAttribute('aria-current');
                }
            });
        }
    }

    function opciones(contenedor) {
        return {
            parentEl: contenedor,
            mainClass: 'pl-fancybox',
            groupAttr: 'data-fancybox',
            l10n: {
                CLOSE: 'Cerrar',
                NEXT: 'Siguiente',
                PREV: 'Anterior',
                MODAL: 'Cierra esta vista con la tecla Esc',
                ERROR: 'No se pudo abrir. Inténtalo de nuevo.',
                IMAGE_ERROR: 'No se encontró la imagen',
                ELEMENT_NOT_FOUND: 'No se encontró el contenido',
                AJAX_NOT_FOUND: 'No se encontró el contenido',
                AJAX_FORBIDDEN: 'No tienes acceso a este contenido',
                IFRAME_ERROR: 'No se pudo cargar la página',
                TOGGLE_ZOOM: 'Acercar o alejar',
                TOGGLE_THUMBS: 'Mostrar u ocultar miniaturas',
                TOGGLE_SLIDESHOW: 'Pasar las imágenes solas',
                TOGGLE_FULLSCREEN: 'Pantalla completa',
                DOWNLOAD: 'Descargar'
            },
            on: {
                keydown: function (fancybox, tecla, evento) {
                    if (contenedor && tecla === 'Escape') {
                        evento.stopPropagation();
                    }
                },
                destroy: function (fancybox) {
                    var diapositiva = fancybox.getSlide();
                    var origen = diapositiva && diapositiva.$trigger;
                    var vista = origen && origen.closest ? origen.closest('.pl-vista-carrusel') : null;
                    if (vista) {
                        irA(vista, Array.prototype.indexOf.call(vista.querySelectorAll('.carousel-item'), origen.closest('.carousel-item')));
                    }
                }
            }
        };
    }

    if (typeof Fancybox !== 'undefined') {
        Fancybox.bind('.pl-panel:not(.pl-ver) [data-fancybox^="pl-medios-"]', opciones(null));
        Fancybox.bind('.pl-lista [data-fancybox^="pl-tarjeta-"]', opciones(null));
        if (modal) {
            Fancybox.bind('#pl-modal-ver [data-fancybox^="pl-medios-"]', opciones(modal));
        }
        var editor = document.getElementById('pl-modal-pieza');
        if (editor) {
            Fancybox.bind('#pl-modal-pieza [data-fancybox^="pl-ia-"]', opciones(editor));
        }
    }

    if (!modal) {
        return;
    }

    var dialogo = modal.querySelector('.modal-dialog');
    var disparador = null;
    var foco = null;
    var cargando = false;

    document.body.appendChild(modal);

    function tarjeta(pieza) {
        var titulo = document.getElementById('pl-pieza-' + pieza);
        return titulo ? titulo.querySelector('a') : document.querySelector('#pl-tablero a[href$="pieza=' + pieza + '#pl-detalle"]');
    }

    function marcar(pieza) {
        document.querySelectorAll('#pl-tablero .pl-activa').forEach(function (elemento) {
            elemento.classList.remove('pl-activa');
        });
        document.querySelectorAll('#pl-tablero a[aria-current="true"][href*="#pl-detalle"]').forEach(function (enlace) {
            enlace.removeAttribute('aria-current');
        });
        var enlace = tarjeta(pieza);
        var contenedor = enlace ? enlace.closest('.pl-pieza') : null;
        if (contenedor) {
            contenedor.classList.add('pl-activa');
            enlace.setAttribute('aria-current', 'true');
        }
    }

    function direccion(pieza) {
        var consulta = new URLSearchParams(window.location.search);
        consulta.delete('editar');
        consulta.delete('ia');
        if (pieza) {
            consulta.set('pieza', pieza);
        } else {
            consulta.delete('pieza');
        }
        var resto = consulta.toString();
        window.history.replaceState(null, '', window.location.pathname + (resto ? '?' + resto : ''));
    }

    function mostrar() {
        if (conBootstrap) {
            bootstrap.Modal.getOrCreateInstance(modal).show();
            return;
        }
        modal.classList.add('show', 'd-block');
        modal.removeAttribute('aria-hidden');
        modal.focus();
    }

    function alCerrar() {
        if (modal.dataset.plCediendo === '1') {
            delete modal.dataset.plCediendo;
            return;
        }
        var contenido = modal.querySelector('.pl-ver');
        var pieza = contenido ? contenido.dataset.plPieza : '';
        direccion('');
        marcar('');
        var destino = disparador && document.contains(disparador) && disparador.offsetParent !== null ? disparador : tarjeta(pieza);
        disparador = null;
        if (destino) {
            destino.focus();
        }
    }

    function cerrarSinBootstrap() {
        modal.classList.remove('show', 'd-block');
        modal.setAttribute('aria-hidden', 'true');
        alCerrar();
    }

    function cargar(enlace) {
        if (cargando) {
            return;
        }
        cargando = true;
        enlace.setAttribute('aria-busy', 'true');
        fetch(enlace.href, {credentials: 'same-origin'}).then(function (respuesta) {
            if (!respuesta.ok) {
                throw new Error('estado');
            }
            return respuesta.text();
        }).then(function (html) {
            var contenido = new DOMParser().parseFromString(html, 'text/html').querySelector('#pl-modal-ver .pl-ver');
            if (!contenido) {
                throw new Error('detalle');
            }
            while (dialogo.firstChild) {
                dialogo.removeChild(dialogo.firstChild);
            }
            dialogo.appendChild(document.importNode(contenido, true));
            disparador = enlace;
            direccion(contenido.dataset.plPieza);
            marcar(contenido.dataset.plPieza);
            dialogo.firstChild.dispatchEvent(new CustomEvent('pl:contenido', {bubbles: true}));
            mostrar();
        }).catch(function () {
            window.location.href = enlace.href;
        }).then(function () {
            cargando = false;
            enlace.removeAttribute('aria-busy');
        });
    }

    document.addEventListener('click', function (evento) {
        var enlace = evento.target.closest ? evento.target.closest('#pl-tablero a[href$="#pl-detalle"]') : null;
        if (!enlace || evento.defaultPrevented || evento.button !== 0 || evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) {
            return;
        }
        if (!conBootstrap || !window.fetch || !window.DOMParser) {
            return;
        }
        evento.preventDefault();
        cargar(enlace);
    });

    modal.addEventListener('shown.bs.modal', function () {
        if (foco && document.contains(foco)) {
            foco.focus();
        }
        foco = null;
    });

    modal.addEventListener('hide.bs.modal', function (evento) {
        if (modal.querySelector('.swal2-container')) {
            evento.preventDefault();
        }
    });

    modal.addEventListener('hidden.bs.modal', alCerrar);

    modal.addEventListener('pl:volver', function (evento) {
        foco = evento.detail;
        mostrar();
    });

    modal.addEventListener('click', function (evento) {
        if (!conBootstrap && evento.target.closest('[data-bs-dismiss="modal"]')) {
            cerrarSinBootstrap();
        }
    });

    modal.addEventListener('keydown', function (evento) {
        if (!conBootstrap && evento.key === 'Escape') {
            cerrarSinBootstrap();
        }
    });

    var editor = document.getElementById('pl-modal-pieza');
    if (modal.dataset.plAbierto === '1' && modal.querySelector('.pl-ver') && !(editor && editor.dataset.plAbierto === '1')) {
        mostrar();
    }
})();

(function () {
    'use strict';

    function token() {
        var campo = document.querySelector('input[name="csrfmiddlewaretoken"]');
        return campo ? campo.value : '';
    }

    function linea(texto, clase) {
        var p = document.createElement('p');
        p.className = clase;
        p.textContent = texto;
        return p;
    }

    function pintar(caja, datos) {
        caja.textContent = '';
        var lista = document.createElement('ul');
        lista.className = 'pl-comprobado-lista';
        (datos.filas || []).forEach(function (fila) {
            var item = document.createElement('li');
            var estado;
            if (fila.listo) {
                item.className = 'pl-comprobado-listo';
                estado = fcT('Listo para publicar');
            } else if (fila.falta && fila.falta.length) {
                item.className = 'pl-comprobado-falta';
                estado = fcT('Falta activar:') + ' ' + fila.falta.join(', ');
            } else {
                item.className = 'pl-comprobado-duda';
                estado = fcT('No se pudo verificar');
            }
            var nombre = document.createElement('strong');
            nombre.textContent = fila.red + ' · ' + fila.cuenta + ': ';
            item.appendChild(nombre);
            item.appendChild(document.createTextNode(estado));
            lista.appendChild(item);
        });
        caja.appendChild(lista);
        caja.appendChild(linea(datos.mensaje || '', datos.todo_listo ? 'pl-comprobado-nota pl-comprobado-ok' : 'pl-comprobado-nota'));
        caja.hidden = false;
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest ? evento.target.closest('[data-pl-comprobar]') : null;
        if (!boton || boton.disabled || !window.fetch) {
            return;
        }
        var id = boton.getAttribute('data-pl-comprobar');
        var caja = document.querySelector('[data-pl-comprobado="' + id + '"]');
        var cuerpo = new URLSearchParams();
        cuerpo.append('csrfmiddlewaretoken', token());
        cuerpo.append('action', 'comprobar_permisos');
        cuerpo.append('pieza', id);
        var original = Array.prototype.map.call(boton.childNodes, function (nodo) { return nodo.cloneNode(true); });
        boton.disabled = true;
        boton.textContent = fcT('Comprobando con Meta…');
        fetch(window.location.pathname, {
            method: 'POST',
            headers: {'X-CSRFToken': token(), 'X-Requested-With': 'XMLHttpRequest'},
            credentials: 'same-origin',
            body: cuerpo
        }).then(function (r) {
            return r.ok ? r.json() : null;
        }).then(function (datos) {
            if (!datos || datos.error) {
                throw new Error(datos && datos.message ? datos.message : fcT('No se pudo comprobar. Inténtalo de nuevo.'));
            }
            if (caja) {
                pintar(caja, datos);
            }
            if (datos.todo_listo) {
                var hora = document.querySelector('[data-pl-hora="' + id + '"]');
                if (hora && window.bootstrap) {
                    bootstrap.Modal.getOrCreateInstance(hora).show();
                }
            }
        }).catch(function (error) {
            if (caja) {
                caja.textContent = '';
                caja.appendChild(linea(error.message, 'pl-comprobado-nota'));
                caja.hidden = false;
            }
        }).then(function () {
            boton.disabled = false;
            boton.textContent = '';
            original.forEach(function (nodo) { boton.appendChild(nodo); });
        });
    });
})();

(function () {
    function alCuerpo(modal) {
        if (modal.parentNode !== document.body) {
            document.body.appendChild(modal);
        }
    }
    function moverTodos() {
        document.querySelectorAll('.pl-modal-hora').forEach(alCuerpo);
    }
    function alIniciar() {
        moverTodos();
        if (document.querySelector('.pl-saliendo')) {
            window.setTimeout(function () {
                if (!document.querySelector('.modal.show')) {
                    window.location.reload();
                }
            }, 15000);
        }
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', alIniciar);
    } else {
        alIniciar();
    }
    document.addEventListener('shown.bs.modal', function (evento) {
        if (!evento.target.classList.contains('pl-modal-hora')) {
            return;
        }
        var campo = evento.target.querySelector('input[type="datetime-local"]');
        if (campo) {
            campo.focus();
        }
    });
})();
