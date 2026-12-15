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
        var pasara = formulario.dataset.plPasara || '';
        if (typeof Swal === 'undefined') {
            if (window.confirm(formulario.dataset.plConfirmar + (pasara ? '\n\n' + pasara : ''))) {
                seguir();
            }
            return;
        }
        Swal.fire({
            target: formulario.closest('.modal') || 'body',
            titleText: formulario.dataset.plConfirmar,
            text: pasara,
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
        modal.querySelectorAll('.pl-como-fila:not([hidden])').forEach(function (fila) {
            var propio = parseInt(fila.dataset.plLimite, 10);
            if (propio && propio < limite) {
                limite = propio;
            }
        });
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

    modal.addEventListener('pl:como', contar);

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
        var tipo = formulario.querySelector('input[name="tipo"]:checked');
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
        var tipo = formulario ? formulario.querySelector('input[name="tipo"]:checked') : null;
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
        var tipo = formulario.querySelector('input[name="tipo"]:checked');
        if (!tipo) {
            return;
        }
        var carrusel = tipo.value === 'carrusel';
        var reel = tipo.value === 'reel';
        var video = tipo.value === 'video';
        var origen = formulario.querySelector('input[name="origen_reel"]:checked');
        var armado = reel && !!origen && origen.value === 'armado';
        formulario.querySelectorAll('[data-pl-sencilla]').forEach(function (elemento) { elemento.hidden = carrusel || reel || video; });
        formulario.querySelectorAll('[data-pl-carrusel]').forEach(function (elemento) { elemento.hidden = !(carrusel || armado); });
        formulario.querySelectorAll('[data-pl-solo-carrusel]').forEach(function (elemento) { elemento.hidden = !carrusel; });
        formulario.querySelectorAll('[data-pl-solo-reel]').forEach(function (elemento) { elemento.hidden = !reel; });
        formulario.querySelectorAll('[data-pl-reel-armado]').forEach(function (elemento) { elemento.hidden = !armado; });
        var lista = formulario.querySelector('[data-pl-carrusel]');
        if (lista && (carrusel || armado)) {
            pintar(lista);
        }
        formulario.querySelectorAll('input[name="cuentas"][data-pl-tipos]').forEach(function (casilla) {
            var motivo = tipo.value === 'video' ? (casilla.dataset.plMotivoVideo || '') : '';
            var admite = !motivo && (' ' + casilla.dataset.plTipos + ' ').indexOf(' ' + tipo.value + ' ') !== -1;
            var nota = casilla.nextElementSibling ? casilla.nextElementSibling.querySelector('[data-pl-no-admite]') : null;
            casilla.disabled = !admite;
            if (!admite) {
                casilla.checked = false;
            }
            if (nota) {
                if (!nota.dataset.plTexto) {
                    nota.dataset.plTexto = nota.textContent;
                }
                nota.textContent = motivo || nota.dataset.plTexto;
                nota.hidden = admite;
            }
        });
        formulario.dispatchEvent(new CustomEvent('pl:tipo', {bubbles: true, detail: tipo.value}));
    }

    document.addEventListener('change', function (evento) {
        if ((evento.target.name === 'tipo' || evento.target.name === 'origen_reel') && evento.target.type === 'radio') {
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

(function () {
    'use strict';

    function cambio(evento) {
        var campo = evento.target;
        var formulario = campo.form;
        if (!formulario || !formulario.matches('[data-pl-auto]') || campo.tagName !== 'SELECT') {
            return;
        }
        formulario.submit();
    }

    document.addEventListener('change', cambio);
    document.querySelectorAll('form[data-pl-auto] .pl-filtros-enviar').forEach(function (boton) {
        boton.classList.add('visually-hidden');
    });
})();

(function () {
    'use strict';
    var modal = document.getElementById('pl-modal-pieza');
    if (!modal) {
        return;
    }
    var NOMBRES_RED = {instagram: 'Instagram', facebook: 'Facebook', tiktok: 'TikTok', linkedin: 'LinkedIn', youtube: 'YouTube'};
    var NOMBRES = {2: fcT('Siguiente: dónde'), 3: fcT('Siguiente: contenido'), 4: fcT('Siguiente: cuándo')};

    function formulario() {
        return modal.querySelector('form[data-pl-pasos]');
    }

    function dosCifras(numero) {
        return (numero < 10 ? '0' : '') + numero;
    }

    function fechaLocal(fecha) {
        return fecha.getFullYear() + '-' + dosCifras(fecha.getMonth() + 1) + '-' + dosCifras(fecha.getDate()) + 'T' + dosCifras(fecha.getHours()) + ':' + dosCifras(fecha.getMinutes());
    }

    function textoFecha(valor) {
        if (!valor) {
            return '—';
        }
        var partes = valor.split('T');
        var dia = partes[0].split('-');
        return dia[2] + '/' + dia[1] + ' · ' + (partes[1] || '').slice(0, 5);
    }

    function resumir(form) {
        var tipo = form.querySelector('input[name="tipo"]:checked');
        var cuentas = form.querySelectorAll('input[name="cuentas"]:checked').length;
        var ahora = form.querySelector('#pl-cuando-ahora');
        var texto = form.querySelector('#pl-texto');
        var titulo = form.querySelector('#pl-titulo');
        var nombres = [];
        form.querySelectorAll('input[name="cuentas"]:checked').forEach(function (casilla) {
            var nombre = NOMBRES_RED[casilla.dataset.plRed] || casilla.dataset.plRed;
            if (nombres.indexOf(nombre) === -1) {
                nombres.push(nombre);
            }
        });
        var conIa = form.querySelector('input[data-pl-ia-texto]') && form.querySelector('input[data-pl-ia-texto]').value === '1';
        var largo = texto ? texto.value.trim().length : 0;
        var resumenes = {
            1: tipo ? tipo.dataset.plTipoNombre : '—',
            2: cuentas === 0 ? '—' : nombres.join(', ') + (cuentas > nombres.length ? ' · ' + fcF('%s cuentas', cuentas) : ''),
            3: (titulo && titulo.value.trim() ? titulo.value.trim() : '—') + (largo ? ' · ' + fcF('%s caracteres', largo) : '') + (conIa ? ' · ' + fcT('Con IA') : ''),
            4: ahora && ahora.checked ? fcT('Ahora') : textoFecha((form.querySelector('#pl-fecha') || {}).value)
        };
        Object.keys(resumenes).forEach(function (numero) {
            var caja = form.querySelector('[data-pl-resumen="' + numero + '"]');
            if (caja) {
                caja.textContent = resumenes[numero];
            }
        });
        var pie = form.querySelector('[data-pl-pie-resumen]');
        if (pie) {
            pie.textContent = (tipo ? tipo.dataset.plTipoNombre : '') + (cuentas ? ' · ' + (cuentas === 1 ? fcT('1 cuenta') : fcF('%s cuentas', cuentas)) : '');
        }
    }

    function ir(form, numero) {
        numero = Math.max(1, Math.min(4, numero));
        form.dataset.plPaso = String(numero);
        form.querySelectorAll('[data-pl-paso]').forEach(function (panel) {
            panel.hidden = panel.dataset.plPaso !== String(numero);
        });
        form.querySelectorAll('[data-pl-ir]').forEach(function (boton) {
            var paso = parseInt(boton.dataset.plIr, 10);
            boton.classList.toggle('pl-paso-actual', paso === numero);
            boton.classList.toggle('pl-paso-hecho', paso < numero);
            if (paso === numero) {
                boton.setAttribute('aria-current', 'step');
            } else {
                boton.removeAttribute('aria-current');
            }
        });
        var atras = form.querySelector('[data-pl-atras]');
        var siguiente = form.querySelector('[data-pl-siguiente]');
        atras.hidden = numero === 1;
        siguiente.hidden = numero === 4;
        if (numero < 4) {
            siguiente.querySelector('[data-pl-siguiente-texto]').textContent = NOMBRES[numero + 1];
        }
        form.querySelectorAll('[data-pl-guardar]').forEach(function (boton) {
            boton.hidden = numero !== 4;
        });
        cuando(form);
        resumir(form);
        var cuerpo = form.querySelector('.modal-body');
        if (cuerpo) {
            cuerpo.scrollTop = 0;
        }
    }

    function cuando(form) {
        var ahora = form.querySelector('#pl-cuando-ahora');
        var elegidoAhora = !!ahora && ahora.checked;
        var caja = form.querySelector('[data-pl-fecha-caja]');
        var nota = form.querySelector('[data-pl-ahora-nota]');
        if (caja) {
            caja.hidden = elegidoAhora;
        }
        if (nota) {
            nota.hidden = !elegidoAhora;
        }
        var revisar = form.querySelector('[data-pl-guardar]:not([name="aprobar"])');
        if (revisar) {
            revisar.disabled = elegidoAhora;
        }
    }

    function video(form) {
        var tipo = form.querySelector('input[name="tipo"]:checked');
        var boton = form.querySelector('[data-pl-ia-video]');
        if (!boton || !tipo) {
            return;
        }
        var nota = form.querySelector('[data-pl-video-tipo="' + tipo.value + '"]');
        var habilitada = !!nota && nota.dataset.plVideoOk === '1';
        boton.disabled = !habilitada;
        if (!habilitada) {
            boton.setAttribute('aria-pressed', 'false');
        }
        form.querySelectorAll('[data-pl-video-tipo]').forEach(function (parrafo) {
            parrafo.hidden = parrafo !== nota || (habilitada && boton.getAttribute('aria-pressed') !== 'true');
        });
    }

    function iniciar() {
        var form = formulario();
        if (!form || form.dataset.plIniciado === '1') {
            return;
        }
        form.dataset.plIniciado = '1';
        var inicial = parseInt(form.dataset.plPasoInicial, 10) || 1;
        var servidor = Date.parse(form.dataset.plAhora || '');
        form.dataset.plDesfase = String(isNaN(servidor) ? 0 : servidor - Date.now());
        ir(form, inicial);
        video(form);
    }

    modal.addEventListener('show.bs.modal', iniciar);
    if (modal.dataset.plAbierto === '1') {
        iniciar();
    }

    modal.addEventListener('click', function (evento) {
        var form = formulario();
        if (!form) {
            return;
        }
        var destino = evento.target.closest('[data-pl-ir], [data-pl-siguiente], [data-pl-atras], [data-pl-ia-video]');
        if (!destino) {
            return;
        }
        var actual = parseInt(form.dataset.plPaso, 10) || 1;
        if (destino.hasAttribute('data-pl-ir')) {
            ir(form, parseInt(destino.dataset.plIr, 10));
        } else if (destino.hasAttribute('data-pl-siguiente')) {
            ir(form, actual + 1);
        } else if (destino.hasAttribute('data-pl-atras')) {
            ir(form, actual - 1);
        } else {
            destino.setAttribute('aria-pressed', destino.getAttribute('aria-pressed') === 'true' ? 'false' : 'true');
            video(form);
        }
    });

    modal.addEventListener('change', function (evento) {
        var form = formulario();
        if (!form || !form.dataset.plPaso) {
            return;
        }
        if (evento.target.matches('[data-pl-cuando]')) {
            cuando(form);
        }
        if (evento.target.name === 'tipo') {
            video(form);
        }
        resumir(form);
    });

    modal.addEventListener('input', function (evento) {
        var form = formulario();
        if (form && form.dataset.plPaso && (evento.target.id === 'pl-titulo' || evento.target.id === 'pl-texto')) {
            resumir(form);
        }
    });

    modal.addEventListener('keydown', function (evento) {
        var form = formulario();
        if (!form || !form.dataset.plPaso || evento.key !== 'Enter' || evento.target.tagName !== 'INPUT') {
            return;
        }
        if (form.dataset.plPaso !== '4' && evento.target.type !== 'submit') {
            evento.preventDefault();
            ir(form, parseInt(form.dataset.plPaso, 10) + 1);
        }
    });

    modal.addEventListener('submit', function (evento) {
        var form = evento.target;
        var ahora = form.querySelector('#pl-cuando-ahora');
        var fecha = form.querySelector('#pl-fecha');
        if (ahora && ahora.checked && fecha) {
            var momento = new Date(Date.now() + (parseInt(form.dataset.plDesfase, 10) || 0) + 2 * 60000);
            fecha.value = fechaLocal(momento);
        }
    }, true);
})();

(function () {
    'use strict';
    var modal = document.getElementById('pl-modal-pieza');
    if (!modal) {
        return;
    }

    function formulario() {
        return modal.querySelector('form[data-pl-pasos]');
    }

    function esVideo(form) {
        var tipo = form.querySelector('input[name="tipo"]:checked');
        return !!tipo && tipo.value === 'video';
    }

    function reelSubido(form) {
        var tipo = form.querySelector('input[name="tipo"]:checked');
        var origen = form.querySelector('input[name="origen_reel"]:checked');
        return !!tipo && tipo.value === 'reel' && !!origen && origen.value === 'subido';
    }

    function problemaReel(form) {
        var campo = form.querySelector('[data-pl-video]');
        var reproductor = form.querySelector('[data-pl-video-reproductor]');
        if (!campo || !reproductor) {
            return '';
        }
        var archivo = campo.files && campo.files[0];
        if (archivo && ['mp4', 'mov'].indexOf((archivo.name.split('.').pop() || '').toLowerCase()) === -1) {
            return fcT('Un reel se sube en MP4 o MOV.');
        }
        var ancho = reproductor.videoWidth;
        var alto = reproductor.videoHeight;
        if (ancho && alto && Math.abs(ancho / alto - 9 / 16) > 0.01) {
            return fcF('Un reel es vertical 9:16 (1080 × 1920). Tu video es %1 × %2.', ancho, alto);
        }
        if (ancho && alto && (ancho < 540 || alto < 960)) {
            return fcF('Un reel mide al menos 540 × 960 (mejor 1080 × 1920). Tu video es %1 × %2.', ancho, alto);
        }
        var segundos = parseInt(campo.dataset.plSegundos, 10);
        var maximo = parseInt(campo.dataset.plReelMaximoSeg, 10);
        if (!isNaN(segundos) && (segundos < 3 || segundos > maximo)) {
            return fcF('El video dura %1: un reel dura de 3 a %2 s.', segundosTexto(segundos), maximo);
        }
        return '';
    }

    function faltanReel(form) {
        var campo = form.querySelector('[data-pl-video]');
        var reproductor = form.querySelector('[data-pl-video-reproductor]');
        var lista = [];
        if (!campo) {
            return lista;
        }
        if (!(campo.files && campo.files.length) && !(reproductor && reproductor.getAttribute('src'))) {
            lista.push(fcT('sube tu video vertical'));
        }
        var problema = problemaReel(form);
        if (problema) {
            lista.push(problema);
        }
        return lista;
    }

    function tipoTiktok(form) {
        var tipo = form.querySelector('input[name="tipo"]:checked');
        return !!tipo && ['video', 'publicacion', 'carrusel'].indexOf(tipo.value) !== -1;
    }

    function borrador(form) {
        var modo = form.querySelector('[data-pl-tiktok-modo]:checked');
        return !!modo && modo.value === 'borrador';
    }

    function modos(form) {
        var caja = form.querySelector('[data-pl-tiktok]');
        if (!caja) {
            return;
        }
        var video = esVideo(form);
        var enBorrador = borrador(form);
        caja.querySelector('[data-pl-tiktok-directo]').hidden = enBorrador;
        caja.querySelector('[data-pl-tiktok-bandeja]').hidden = !enBorrador;
        caja.querySelectorAll('[data-pl-tiktok-solo-video]').forEach(function (elemento) {
            elemento.hidden = !video;
            if (!video) {
                elemento.querySelectorAll('input').forEach(function (casilla) { casilla.checked = false; });
            }
        });
        caja.querySelectorAll('[data-pl-tiktok-solo-foto]').forEach(function (elemento) {
            elemento.hidden = video;
            if (video) {
                elemento.querySelectorAll('input').forEach(function (casilla) { casilla.checked = false; });
            }
        });
    }

    function cuentaTiktok(form) {
        var marcadas = form.querySelectorAll('input[name="cuentas"][data-pl-red="tiktok"]:checked');
        if (marcadas.length > 1) {
            return 'varias';
        }
        return marcadas.length === 1 ? marcadas[0].value : '';
    }

    function segundosTexto(segundos) {
        if (segundos >= 60) {
            var resto = segundos % 60;
            return Math.floor(segundos / 60) + ' min ' + (resto < 10 ? '0' : '') + resto + ' s';
        }
        return segundos + ' s';
    }

    function motivoVideoRed(form, red) {
        var campo = form.querySelector('[data-pl-video]');
        var reproductor = form.querySelector('[data-pl-video-reproductor]');
        if (!campo || (red !== 'instagram' && red !== 'facebook')) {
            return '';
        }
        var nombre = red === 'instagram' ? 'Instagram' : 'Facebook';
        var archivo = campo.files && campo.files[0];
        var extension = archivo ? (archivo.name.split('.').pop() || '').toLowerCase() : '';
        if (archivo && ['mp4', 'mov'].indexOf(extension) === -1) {
            return fcF('%1: el reel se sube en MP4 o MOV; tu video es %2.', nombre, extension.toUpperCase());
        }
        var segundos = parseInt(campo.dataset.plSegundos, 10);
        var maximo = parseInt(red === 'instagram' ? campo.dataset.plIgMaximoSeg : campo.dataset.plReelMaximoSeg, 10);
        if (!isNaN(segundos) && !isNaN(maximo) && (segundos < 3 || segundos > maximo)) {
            var rango = maximo >= 60 && maximo % 60 === 0 ? '3 s a ' + (maximo / 60) + ' min' : '3 a ' + maximo + ' s';
            return fcF('%1: el reel debe durar de %2', nombre, rango) + '; ' + fcF('tu video dura %s.', segundosTexto(segundos));
        }
        var ancho = reproductor ? reproductor.videoWidth : 0;
        var alto = reproductor ? reproductor.videoHeight : 0;
        if (red === 'facebook' && ancho && alto && Math.abs(ancho / alto - 9 / 16) > 0.01) {
            return fcF('Facebook: el reel es vertical 9:16; tu video es %1 × %2.', ancho, alto);
        }
        if (red === 'facebook' && ancho && alto && (ancho < 540 || alto < 960)) {
            return fcF('Facebook: el reel mide al menos 540 × 960; tu video es %1 × %2.', ancho, alto);
        }
        return '';
    }

    function apagarPorVideo(form) {
        var video = esVideo(form);
        form.querySelectorAll('input[name="cuentas"][data-pl-tipos]').forEach(function (casilla) {
            var motivo = video ? motivoVideoRed(form, casilla.dataset.plRed) : '';
            if (motivo) {
                casilla.dataset.plMotivoVideo = motivo;
            } else {
                delete casilla.dataset.plMotivoVideo;
            }
            if (!video || (' ' + casilla.dataset.plTipos + ' ').indexOf(' video ') === -1) {
                return;
            }
            var nota = casilla.nextElementSibling ? casilla.nextElementSibling.querySelector('[data-pl-no-admite]') : null;
            casilla.disabled = !!motivo;
            if (motivo) {
                casilla.checked = false;
            }
            if (nota) {
                if (!nota.dataset.plTexto) {
                    nota.dataset.plTexto = nota.textContent;
                }
                nota.textContent = motivo || nota.dataset.plTexto;
                nota.hidden = !motivo;
            }
        });
    }

    function alternar(form) {
        apagarPorVideo(form);
        var video = esVideo(form);
        var subido = reelSubido(form);
        var tipo = form.querySelector('input[name="tipo"]:checked');
        form.querySelectorAll('[data-pl-solo-video]').forEach(function (elemento) { elemento.hidden = !video; });
        form.querySelectorAll('[data-pl-no-video]').forEach(function (elemento) { elemento.hidden = video; });
        form.querySelectorAll('[data-pl-video-caja]').forEach(function (elemento) { elemento.hidden = !(video || subido); });
        form.querySelectorAll('[data-pl-reel-subido]').forEach(function (elemento) { elemento.hidden = !subido; });
        form.querySelectorAll('[data-pl-subir-aviso]').forEach(function (elemento) { elemento.hidden = video || (!!tipo && tipo.value === 'reel'); });
        var conTiktok = tipoTiktok(form) && !!cuentaTiktok(form);
        var caja = form.querySelector('[data-pl-tiktok]');
        if (caja) {
            caja.hidden = !(video || conTiktok);
        }
        form.querySelectorAll('[data-pl-solo-tiktok]').forEach(function (elemento) { elemento.hidden = !conTiktok; });
        modos(form);
        cargar(form);
        validar(form);
    }

    function opciones(caja, visibles) {
        caja.querySelector('[data-pl-tiktok-opciones]').hidden = !visibles;
        if (!visibles) {
            caja.querySelector('[data-pl-tiktok-cuenta]').hidden = true;
        }
    }

    function avisar(caja, texto) {
        var estado = caja.querySelector('[data-pl-tiktok-estado]');
        estado.textContent = texto;
        estado.hidden = !texto;
    }

    function cargar(form) {
        var caja = form.querySelector('[data-pl-tiktok]');
        if (!caja) {
            return;
        }
        var cuenta = tipoTiktok(form) ? cuentaTiktok(form) : '';
        if (cuenta === (caja.dataset.plCuenta || '') && caja.dataset.plConsultada === '1') {
            return;
        }
        caja.dataset.plCuenta = cuenta;
        caja.dataset.plConsultada = '1';
        caja.dataset.plListo = '';
        opciones(caja, false);
        if (!cuenta) {
            avisar(caja, fcT('Elige la cuenta de TikTok en el paso 2: aquí verás sus opciones.'));
            return;
        }
        if (cuenta === 'varias') {
            avisar(caja, fcT('Elige una sola cuenta de TikTok por pieza: cada cuenta tiene sus propias opciones.'));
            return;
        }
        avisar(caja, fcT('Consultando tu cuenta de TikTok…'));
        fetch(caja.dataset.plTiktokUrl + '?tiktok_creador=' + encodeURIComponent(cuenta), {
            credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}
        }).then(function (respuesta) {
            return respuesta.json();
        }).then(function (json) {
            if (caja.dataset.plCuenta !== cuenta) {
                return;
            }
            if (json.error) {
                caja.dataset.plConsultada = '';
                avisar(caja, json.message || fcT('No se pudo consultar TikTok. Vuelve a intentarlo.'));
            } else {
                pintar(form, caja, json);
            }
            validar(form);
        }).catch(function () {
            if (caja.dataset.plCuenta === cuenta) {
                caja.dataset.plConsultada = '';
                avisar(caja, fcT('No se pudo consultar TikTok. Vuelve a intentarlo.'));
                validar(form);
            }
        });
    }

    function pintar(form, caja, json) {
        caja.querySelector('[data-pl-tiktok-nombre]').textContent = json.nombre || '';
        caja.querySelector('[data-pl-tiktok-usuario]').textContent = json.usuario ? '@' + json.usuario : '';
        var avatar = caja.querySelector('[data-pl-tiktok-avatar]');
        var vacio = caja.querySelector('[data-pl-tiktok-sin-avatar]');
        if (json.avatar) {
            avatar.src = json.avatar;
        }
        avatar.hidden = !json.avatar;
        vacio.hidden = !!json.avatar;
        caja.querySelector('[data-pl-tiktok-cuenta]').hidden = false;
        if (!json.puede_publicar) {
            avisar(caja, fcT('TikTok no deja publicar directo en esta cuenta en este momento: envíalo como borrador o vuelve a intentarlo más tarde.'));
        }
        var lista = caja.querySelector('[data-pl-tiktok-privacidad]');
        var elegido = lista.value || lista.dataset.plValor || '';
        while (lista.options.length > 1) {
            lista.remove(1);
        }
        json.privacidad.forEach(function (opcion) {
            var elemento = document.createElement('option');
            elemento.value = opcion.valor;
            elemento.textContent = opcion.texto;
            elemento.dataset.plTexto = opcion.texto;
            lista.appendChild(elemento);
        });
        lista.value = json.privacidad.some(function (opcion) { return opcion.valor === elegido; }) ? elegido : '';
        lista.dataset.plValor = '';
        caja.querySelectorAll('[data-pl-tiktok-interaccion]').forEach(function (casilla) {
            var permitido = !!json[casilla.dataset.plTiktokInteraccion];
            casilla.disabled = !permitido;
            if (!permitido) {
                casilla.checked = false;
            }
            var nota = casilla.parentNode.querySelector('[data-pl-tiktok-apagado]');
            if (nota) {
                nota.hidden = permitido;
            }
        });
        caja.dataset.plMaximo = json.duracion_maxima ? String(json.duracion_maxima) : '';
        caja.querySelector('[data-pl-tiktok-sandbox]').hidden = !!json.auditada;
        if (json.puede_publicar) {
            avisar(caja, '');
        }
        caja.dataset.plPuede = json.puede_publicar ? '1' : '';
        opciones(caja, true);
        caja.dataset.plListo = '1';
        modos(form);
        comercial(form);
    }

    function comercial(form) {
        var caja = form.querySelector('[data-pl-tiktok]');
        if (!caja) {
            return;
        }
        var divulgar = caja.querySelector('[data-pl-tiktok-divulgar]');
        var propia = caja.querySelector('#pl-tiktok-marca-propia');
        var pagada = caja.querySelector('#pl-tiktok-contenido-marca');
        caja.querySelector('[data-pl-tiktok-marcas]').hidden = !divulgar.checked;
        if (!divulgar.checked) {
            propia.checked = false;
            pagada.checked = false;
        }
        var etiqueta = caja.querySelector('[data-pl-tiktok-etiqueta]');
        etiqueta.textContent = pagada.checked ? etiqueta.dataset.plTextoPagada : (propia.checked ? etiqueta.dataset.plTextoPropia : '');
        etiqueta.hidden = !etiqueta.textContent;
        caja.querySelector('[data-pl-tiktok-sin-marca]').hidden = !(divulgar.checked && !propia.checked && !pagada.checked);
        caja.querySelector('[data-pl-tiktok-solo-marca]').hidden = !pagada.checked;
        var lista = caja.querySelector('[data-pl-tiktok-privacidad]');
        Array.prototype.forEach.call(lista.options, function (opcion) {
            if (opcion.value !== 'SELF_ONLY') {
                return;
            }
            opcion.disabled = pagada.checked;
            opcion.title = pagada.checked ? lista.dataset.plTextoMarca : '';
            opcion.textContent = (opcion.dataset.plTexto || opcion.textContent) + (pagada.checked ? ' · ' + lista.dataset.plTextoMarca : '');
            if (pagada.checked && lista.value === 'SELF_ONLY') {
                lista.value = '';
            }
        });
    }

    function duracion(form) {
        var campo = form.querySelector('[data-pl-video]');
        var caja = form.querySelector('[data-pl-tiktok]');
        if (!campo || !caja) {
            return '';
        }
        var segundos = parseInt(campo.dataset.plSegundos, 10);
        var aviso = caja.querySelector('[data-pl-tiktok-duracion]');
        var maximo = parseInt(caja.dataset.plMaximo, 10);
        var texto = '';
        if (!isNaN(segundos)) {
            if (segundos < parseInt(campo.dataset.plMinimoSeg, 10) || segundos > parseInt(campo.dataset.plMaximoSeg, 10)) {
                texto = fcF('El video dura %s: debe durar de 3 s a 10 min.', segundosTexto(segundos));
            } else if (!isNaN(maximo) && segundos > maximo) {
                texto = fcF('Tu cuenta de TikTok publica videos de hasta %1: este dura %2.', segundosTexto(maximo), segundosTexto(segundos));
            }
        }
        aviso.textContent = texto;
        aviso.hidden = !texto;
        return texto;
    }

    function elegirVideo(form, campo) {
        var error = form.querySelector('[data-pl-video-error]');
        var previa = form.querySelector('[data-pl-video-previa]');
        var reproductor = form.querySelector('[data-pl-video-reproductor]');
        var nota = form.querySelector('[data-pl-video-nota]');
        var archivo = campo.files && campo.files[0];
        error.hidden = true;
        error.textContent = '';
        delete campo.dataset.plSegundos;
        if (!archivo) {
            return;
        }
        var extension = (archivo.name.split('.').pop() || '').toLowerCase();
        var maximo = parseInt(campo.dataset.plMaximoMb, 10);
        var problema = '';
        if (['mp4', 'mov', 'webm'].indexOf(extension) === -1) {
            problema = fcT('Sube el video en MP4, MOV o WebM.');
        } else if (archivo.size > maximo * 1024 * 1024) {
            problema = fcF('El video pesa más de %s MB: súbelo más liviano.', maximo);
        }
        if (problema) {
            error.textContent = problema;
            error.hidden = false;
            campo.value = '';
            var nombre = campo.parentNode.querySelector('[data-pl-archivo-nombre]');
            if (nombre) {
                nombre.textContent = nombre.dataset.plVacio || '';
            }
            return;
        }
        if (reproductor.dataset.plObjeto) {
            URL.revokeObjectURL(reproductor.dataset.plObjeto);
        }
        var url = URL.createObjectURL(archivo);
        reproductor.dataset.plObjeto = url;
        reproductor.src = url;
        previa.hidden = false;
        nota.textContent = fcT('Vista previa del video elegido: así se publica.');
        reproductor.onloadedmetadata = function () {
            if (isFinite(reproductor.duration)) {
                campo.dataset.plSegundos = String(Math.round(reproductor.duration));
            }
            if (reelSubido(form)) {
                var problema = problemaReel(form);
                error.textContent = problema;
                error.hidden = !problema;
            }
            alternar(form);
        };
    }

    function faltan(form) {
        var lista = [];
        var campo = form.querySelector('[data-pl-video]');
        var caja = form.querySelector('[data-pl-tiktok]');
        var reproductor = form.querySelector('[data-pl-video-reproductor]');
        if (!campo || !caja) {
            return lista;
        }
        var video = esVideo(form);
        if (video && !(campo.files && campo.files.length) && !(reproductor && reproductor.getAttribute('src'))) {
            lista.push(fcT('sube tu video'));
        }
        var texto = video ? duracion(form) : '';
        if (texto) {
            lista.push(texto);
        }
        var cuenta = cuentaTiktok(form);
        if (!cuenta) {
            if (video && !form.querySelector('input[name="cuentas"]:checked')) {
                lista.push(fcT('elige al menos una cuenta'));
            }
        } else if (cuenta === 'varias') {
            lista.push(fcT('deja una sola cuenta de TikTok'));
        } else if (caja.dataset.plListo !== '1') {
            lista.push(fcT('espera las opciones de tu cuenta de TikTok'));
        } else if (!borrador(form)) {
            if (caja.dataset.plPuede !== '1') {
                lista.push(fcT('TikTok no deja publicar directo ahora: envíalo como borrador'));
            }
            if (!caja.querySelector('[data-pl-tiktok-privacidad]').value) {
                lista.push(fcT('elige quién puede verlo en TikTok'));
            }
            var divulgar = caja.querySelector('[data-pl-tiktok-divulgar]');
            if (divulgar.checked && !caja.querySelector('[data-pl-tiktok-marca]:checked')) {
                lista.push(fcT('indica si el contenido comercial es de tu marca o de un tercero'));
            }
        }
        return lista;
    }

    function validar(form) {
        var lista = tipoTiktok(form) ? faltan(form) : (reelSubido(form) ? faltanReel(form) : []);
        var aviso = form.querySelector('[data-pl-tiktok-falta]');
        if (aviso) {
            aviso.textContent = lista.length ? fcT('Para guardar falta:') + ' ' + lista.join('; ') + '.' : '';
            aviso.hidden = !lista.length;
        }
        var ahora = form.querySelector('#pl-cuando-ahora');
        form.querySelectorAll('[data-pl-guardar]').forEach(function (boton) {
            boton.disabled = lista.length > 0 || (boton.name !== 'aprobar' && !!ahora && ahora.checked);
        });
    }

    function iniciar() {
        var form = formulario();
        if (!form) {
            return;
        }
        var caja = form.querySelector('[data-pl-tiktok]');
        if (caja) {
            caja.dataset.plConsultada = '';
        }
        alternar(form);
    }

    modal.addEventListener('show.bs.modal', iniciar);
    if (modal.dataset.plAbierto === '1') {
        iniciar();
    }

    modal.addEventListener('change', function (evento) {
        var form = formulario();
        if (!form) {
            return;
        }
        var campo = evento.target;
        if (campo.name === 'tipo' || campo.name === 'origen_reel') {
            alternar(form);
            return;
        }
        if (campo.matches('[data-pl-video]')) {
            elegirVideo(form, campo);
            apagarPorVideo(form);
        } else if (campo.name === 'cuentas') {
            alternar(form);
            return;
        } else if (campo.matches('[data-pl-tiktok-modo]')) {
            modos(form);
        } else if (campo.matches('[data-pl-tiktok-divulgar], [data-pl-tiktok-marca]')) {
            comercial(form);
        }
        validar(form);
    });

    modal.addEventListener('click', function (evento) {
        if (!evento.target.closest('[data-pl-ir], [data-pl-siguiente], [data-pl-atras]')) {
            return;
        }
        var form = formulario();
        if (form) {
            window.setTimeout(function () { validar(form); }, 0);
        }
    });
})();

(function () {
    'use strict';

    var conBootstrap = !!(window.bootstrap && bootstrap.Modal);

    function alCuerpo(modal) {
        if (modal.parentNode === document.body) {
            return;
        }
        var previo = document.getElementById(modal.id);
        if (previo && previo !== modal && previo.parentNode === document.body) {
            previo.parentNode.removeChild(previo);
        }
        document.body.appendChild(modal);
    }

    function moverTodos(raiz) {
        (raiz || document).querySelectorAll('.pl-modal-red').forEach(alCuerpo);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { moverTodos(); });
    } else {
        moverTodos();
    }

    document.addEventListener('pl:contenido', function (evento) {
        moverTodos(evento.target);
    });

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest ? evento.target.closest('[data-bs-target^="#pl-red-modal-"]') : null;
        if (!boton || !conBootstrap) {
            return;
        }
        var modal = document.querySelector(boton.getAttribute('data-bs-target'));
        if (!modal) {
            return;
        }
        alCuerpo(modal);
        var ver = boton.closest('#pl-modal-ver');
        if (!ver || !ver.classList.contains('show')) {
            return;
        }
        evento.preventDefault();
        evento.stopPropagation();
        modal.plDesde = boton;
        ver.dataset.plCediendo = '1';
        ver.addEventListener('hidden.bs.modal', function abrir() {
            ver.removeEventListener('hidden.bs.modal', abrir);
            bootstrap.Modal.getOrCreateInstance(modal).show();
        });
        bootstrap.Modal.getOrCreateInstance(ver).hide();
    }, true);

    document.addEventListener('hidden.bs.modal', function (evento) {
        var modal = evento.target;
        if (!modal.classList || !modal.classList.contains('pl-modal-red') || !modal.plDesde) {
            return;
        }
        var desde = modal.plDesde;
        modal.plDesde = null;
        if (modal.dataset.plEnviado === '1') {
            return;
        }
        var ver = document.getElementById('pl-modal-ver');
        if (ver && ver.contains(desde)) {
            ver.dispatchEvent(new CustomEvent('pl:volver', {detail: desde}));
        }
    });

    document.addEventListener('shown.bs.modal', function (evento) {
        if (!evento.target.classList || !evento.target.classList.contains('pl-modal-red')) {
            return;
        }
        var campo = evento.target.querySelector('textarea, input[type="file"]');
        if (campo) {
            campo.focus();
        }
    });

    document.addEventListener('submit', function (evento) {
        var formulario = evento.target;
        if (!formulario.matches || !formulario.matches('.pl-red-form')) {
            return;
        }
        var modal = formulario.closest('.pl-modal-red');
        if (modal) {
            modal.dataset.plEnviado = '1';
        }
        window.setTimeout(function () {
            formulario.querySelectorAll('button[type="submit"]').forEach(function (boton) {
                boton.disabled = true;
            });
        }, 0);
    });

    window.addEventListener('pageshow', function () {
        document.querySelectorAll('.pl-red-form button[type="submit"]').forEach(function (boton) {
            boton.disabled = false;
        });
        document.querySelectorAll('.pl-modal-red').forEach(function (modal) {
            delete modal.dataset.plEnviado;
        });
    });
})();

(function () {
    'use strict';
    var modal = document.getElementById('pl-modal-pieza');
    if (!modal) {
        return;
    }
    var NOMBRES = {instagram: 'Instagram', facebook: 'Facebook', tiktok: 'TikTok', linkedin: 'LinkedIn', youtube: 'YouTube'};
    var propuesta = null;

    function formulario() {
        return modal.querySelector('form[data-pl-pasos]');
    }

    function tipo(form) {
        var elegido = form.querySelector('input[name="tipo"]:checked');
        return elegido ? elegido.value : 'publicacion';
    }

    function redes(form) {
        var lista = [];
        form.querySelectorAll('input[name="cuentas"]:checked').forEach(function (casilla) {
            if (lista.indexOf(casilla.dataset.plRed) === -1) {
                lista.push(casilla.dataset.plRed);
            }
        });
        return lista;
    }

    function como(form) {
        var marcadas = [];
        form.querySelectorAll('input[name="cuentas"]:checked').forEach(function (casilla) {
            marcadas.push(casilla.value);
        });
        var actual = tipo(form);
        var visibles = 0;
        form.querySelectorAll('.pl-como-fila').forEach(function (fila) {
            var ver = marcadas.indexOf(fila.dataset.plComoCuenta) !== -1 && fila.dataset.plComoTipo === actual;
            fila.hidden = !ver;
            visibles += ver ? 1 : 0;
        });
        var vacio = form.querySelector('[data-pl-como-vacio]');
        if (vacio) {
            vacio.hidden = visibles > 0;
        }
        form.dispatchEvent(new CustomEvent('pl:como', {bubbles: true}));
    }

    function limiteDe(form, red) {
        var limite = 0;
        var casilla = form.querySelector('input[name="cuentas"][data-pl-red="' + red + '"]:checked');
        var fila = casilla ? form.querySelector('.pl-como-fila[data-pl-como-cuenta="' + casilla.value + '"][data-pl-como-tipo="' + tipo(form) + '"]') : null;
        if (fila) {
            limite = parseInt(fila.dataset.plLimite, 10) || 0;
        }
        return limite || 5000;
    }

    function miles(numero) {
        return String(numero).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    }

    function pestanas(form) {
        var elegidas = redes(form);
        var tabs = form.querySelectorAll('[data-pl-tab-red]');
        var activa = form.querySelector('[data-pl-tab-red].active:not([hidden])');
        tabs.forEach(function (tab) {
            tab.hidden = elegidas.indexOf(tab.dataset.plTabRed) === -1;
        });
        var vacio = form.querySelector('[data-pl-red-vacio]');
        if (vacio) {
            vacio.hidden = elegidas.length > 0;
        }
        if (!activa && elegidas.length) {
            activar(form, elegidas[0]);
        } else if (activa) {
            activar(form, activa.dataset.plTabRed);
        } else {
            activar(form, '');
        }
        elegidas.forEach(function (red) {
            sincronizar(form, red);
        });
    }

    function activar(form, red) {
        form.querySelectorAll('[data-pl-tab-red]').forEach(function (tab) {
            var activa = tab.dataset.plTabRed === red && !tab.hidden;
            tab.classList.toggle('active', activa);
            tab.setAttribute('aria-selected', activa ? 'true' : 'false');
        });
        form.querySelectorAll('[data-pl-panel-red]').forEach(function (panel) {
            panel.hidden = panel.dataset.plPanelRed !== red;
        });
    }

    function sincronizar(form, red) {
        var campo = form.querySelector('[data-pl-texto-red="' + red + '"]');
        var general = form.querySelector('#pl-texto');
        var caja = form.querySelector('[data-pl-panel-red="' + red + '"]');
        if (!campo || !general || !caja) {
            return;
        }
        var limite = limiteDe(form, red);
        var cuenta = caja.querySelector('[data-pl-red-cuenta]');
        var largo = (campo.value || general.value).length;
        cuenta.textContent = fcF('%1 de %2 caracteres', miles(largo), miles(limite));
        cuenta.classList.toggle('pl-excedido', largo > limite);
        caja.querySelector('[data-pl-red-ayuda]').textContent = campo.value && campo.value !== general.value ? fcF('Esta versión sale solo en %s.', NOMBRES[red]) : fcF('Sin cambios: en %s sale el texto general.', NOMBRES[red]);
    }

    function adaptar(form) {
        var caja = form.querySelector('[data-pl-adaptar-caja]');
        var casilla = form.querySelector('[data-pl-adaptar]');
        if (!caja || !casilla) {
            return;
        }
        caja.hidden = !casilla.checked;
        if (!casilla.checked) {
            return;
        }
        var general = form.querySelector('#pl-texto');
        form.querySelectorAll('[data-pl-texto-red]').forEach(function (campo) {
            if (!campo.value && general.value) {
                campo.value = general.value;
                campo.dataset.plIgual = '1';
            }
        });
        pestanas(form);
    }

    function seguirGeneral(form) {
        var general = form.querySelector('#pl-texto');
        form.querySelectorAll('[data-pl-texto-red]').forEach(function (campo) {
            if (campo.dataset.plIgual === '1') {
                campo.value = general.value;
            }
        });
        pestanas(form);
    }

    function iniciar() {
        var form = formulario();
        if (!form || form.dataset.plComoIniciado === '1') {
            return;
        }
        form.dataset.plComoIniciado = '1';
        var general = form.querySelector('#pl-texto');
        form.querySelectorAll('[data-pl-texto-red]').forEach(function (campo) {
            campo.dataset.plIgual = campo.value === '' || campo.value === general.value ? '1' : '0';
        });
        como(form);
        adaptar(form);
    }

    modal.addEventListener('show.bs.modal', iniciar);
    if (modal.dataset.plAbierto === '1') {
        iniciar();
    }

    modal.addEventListener('change', function (evento) {
        var form = formulario();
        if (!form) {
            return;
        }
        if (evento.target.name === 'cuentas' || evento.target.name === 'tipo') {
            como(form);
            if (form.querySelector('[data-pl-adaptar]:checked')) {
                pestanas(form);
            }
        }
        if (evento.target.matches('[data-pl-adaptar]')) {
            adaptar(form);
        }
    });

    modal.addEventListener('input', function (evento) {
        var form = formulario();
        if (!form) {
            return;
        }
        if (evento.target.id === 'pl-texto' && form.querySelector('[data-pl-adaptar]:checked')) {
            seguirGeneral(form);
        }
        if (evento.target.matches('[data-pl-texto-red]')) {
            evento.target.dataset.plIgual = evento.target.value === form.querySelector('#pl-texto').value ? '1' : '0';
            sincronizar(form, evento.target.dataset.plTextoRed);
        }
    });

    modal.addEventListener('click', function (evento) {
        var tab = evento.target.closest('[data-pl-tab-red]');
        if (tab && formulario()) {
            activar(formulario(), tab.dataset.plTabRed);
        }
    });

    function estado(caja, texto) {
        caja.textContent = texto;
    }

    function pedir(boton, soloRedes) {
        var form = formulario();
        var caja = form.querySelector('[data-pl-pt]');
        var aviso = caja.querySelector('[data-pl-pt-estado]');
        var idea = caja.querySelector('[data-pl-pt-idea]').value.trim();
        var titulo = form.querySelector('#pl-titulo').value.trim();
        var general = form.querySelector('#pl-texto').value;
        var elegidas = redes(form);
        if (!idea && !titulo && !general.trim()) {
            estado(aviso, fcT('Escribe una idea corta o el título de la pieza.'));
            caja.querySelector('[data-pl-pt-idea]').focus();
            return;
        }
        var datos = new FormData();
        datos.append('action', 'ia_texto');
        datos.append('idea', idea);
        datos.append('titulo', titulo);
        datos.append('texto', soloRedes ? general : '');
        datos.append('tipo', tipo(form));
        datos.append('redes', elegidas.join(','));
        datos.append('adaptar', soloRedes || form.querySelector('[data-pl-adaptar]:checked') ? '1' : '0');
        datos.append('csrfmiddlewaretoken', form.querySelector('[name=csrfmiddlewaretoken]').value);
        var botones = form.querySelectorAll('[data-pl-pt-pedir], [data-pl-adaptar-ia]');
        botones.forEach(function (b) { b.disabled = true; });
        estado(aviso, fcT('Pensando...'));
        fetch(caja.dataset.plPtUrl, {method: 'POST', body: datos, credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}})
            .then(function (respuesta) { return respuesta.json(); })
            .then(function (json) {
                if (json.error) {
                    estado(aviso, json.message);
                    return;
                }
                estado(aviso, '');
                mostrar(form, json, soloRedes);
            })
            .catch(function () { estado(aviso, fcT('No se pudo completar la propuesta. Inténtalo de nuevo.')); })
            .then(function () { botones.forEach(function (b) { b.disabled = false; }); });
    }

    function mostrar(form, json, soloRedes) {
        var caja = form.querySelector('[data-pl-pt]');
        var titulo = form.querySelector('#pl-titulo').value.trim();
        var general = form.querySelector('#pl-texto').value;
        propuesta = {datos: json, soloRedes: soloRedes};
        caja.querySelector('[data-pl-pt-propuesta]').hidden = false;
        var antes = !soloRedes && (titulo || general.trim());
        caja.querySelector('[data-pl-pt-antes-caja]').hidden = !antes;
        caja.querySelector('[data-pl-pt-antes-titulo]').textContent = titulo;
        caja.querySelector('[data-pl-pt-antes-texto]').textContent = general;
        caja.querySelector('[data-pl-pt-despues-caja]').hidden = !!soloRedes;
        caja.querySelector('[data-pl-pt-despues-caja]').classList.toggle('col-md-6', !!antes);
        caja.querySelector('[data-pl-pt-titulo]').textContent = json.titulo;
        caja.querySelector('[data-pl-pt-texto]').textContent = json.texto;
        caja.querySelector('[data-pl-pt-cuenta]').textContent = fcF('%1 de %2 caracteres', miles(json.texto.length), miles(json.caracteres)) + (json.max_hashtags ? ' · ' + fcF('%1 de %2 hashtags', json.hashtags.length, json.max_hashtags) : (json.hashtags.length ? ' · ' + fcF('%s hashtags', json.hashtags.length) : ''));
        var porRed = caja.querySelector('[data-pl-pt-redes]');
        porRed.textContent = '';
        Object.keys(json.textos_red || {}).forEach(function (red) {
            var fila = document.createElement('div');
            fila.className = 'pl-ia-texto';
            var nombre = document.createElement('strong');
            nombre.textContent = NOMBRES[red] || red;
            var texto = document.createElement('div');
            texto.textContent = json.textos_red[red];
            fila.appendChild(nombre);
            fila.appendChild(texto);
            porRed.appendChild(fila);
        });
        caja.querySelector('[data-pl-pt-redes-caja]').hidden = !Object.keys(json.textos_red || {}).length;
        caja.querySelector('[data-pl-pt-propuesta]').scrollIntoView({block: 'nearest'});
    }

    function usar(form) {
        if (!propuesta) {
            return;
        }
        var datos = propuesta.datos;
        var general = form.querySelector('#pl-texto');
        if (!propuesta.soloRedes) {
            form.querySelector('#pl-titulo').value = datos.titulo;
            general.value = datos.texto;
            var marca = form.querySelector('input[data-pl-ia-texto]');
            if (marca) {
                marca.value = '1';
            }
            general.dispatchEvent(new Event('input', {bubbles: true}));
        }
        var conRedes = Object.keys(datos.textos_red || {});
        if (conRedes.length) {
            var casilla = form.querySelector('[data-pl-adaptar]');
            if (casilla) {
                casilla.checked = true;
                adaptar(form);
            }
            conRedes.forEach(function (red) {
                var campo = form.querySelector('[data-pl-texto-red="' + red + '"]');
                if (campo) {
                    campo.value = datos.textos_red[red];
                    campo.dataset.plIgual = '0';
                }
            });
            pestanas(form);
        }
        form.querySelector('[data-pl-pt-propuesta]').hidden = true;
        propuesta = null;
        form.querySelector('#pl-titulo').dispatchEvent(new Event('input', {bubbles: true}));
        form.querySelector('#pl-titulo').focus();
    }

    modal.addEventListener('click', function (evento) {
        var form = formulario();
        var boton = evento.target.closest('[data-pl-pt-pedir], [data-pl-adaptar-ia], [data-pl-pt-usar], [data-pl-pt-descartar]');
        if (!form || !boton) {
            return;
        }
        if (boton.hasAttribute('data-pl-pt-pedir')) {
            pedir(boton, false);
        } else if (boton.hasAttribute('data-pl-adaptar-ia')) {
            pedir(boton, true);
        } else if (boton.hasAttribute('data-pl-pt-usar')) {
            usar(form);
        } else {
            form.querySelector('[data-pl-pt-propuesta]').hidden = true;
            propuesta = null;
        }
    });
})();
