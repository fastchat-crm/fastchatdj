(function () {
    'use strict';

    var raiz = document.getElementById('cv-ventana');
    if (!raiz || !window.bootstrap) return;
    if (raiz.parentElement !== document.body) document.body.appendChild(raiz);

    var ESTADOS = ['nuevo', 'respondido', 'oculto'];
    var SIN_CONEXION = fcT('No pudimos cargar los comentarios. Revisa tu conexión y vuelve a intentarlo.');
    var SIN_ACCESO = fcT('No pudimos abrir estos comentarios: vuelve a iniciar sesión o pide acceso a tu administrador. Recarga la página.');
    var SIN_RESPUESTA = fcT('No pudimos completar la acción. Revisa tu conexión y vuelve a intentarlo.');
    var nombres = ['resumen', 'plegar', 'plegar-miniatura', 'plegar-cuenta', 'plegar-extracto', 'plegar-rotulo', 'medio',
        'red', 'cuenta', 'fecha', 'texto', 'aviso-publicacion', 'enlace', 'enlace-texto', 'mensajes', 'cargando', 'error',
        'error-texto', 'reintentar', 'vacio', 'anteriores', 'lista', 'recientes', 'aviso', 'aviso-texto', 'aviso-cerrar',
        'hecho', 'confirmar', 'confirmar-texto', 'confirmar-si', 'confirmar-no', 'formulario', 'destino', 'enviar',
        'enviar-texto', 'pista', 'sin-acciones'];
    var partes = {};
    nombres.forEach(function (nombre) {
        partes[nombre] = raiz.querySelector('[data-cv="' + nombre + '"]');
    });
    var seccion = raiz.querySelector('.cv-publicacion');
    var campo = raiz.querySelector('#cv-texto');
    var formulario = partes.formulario;
    var modal = window.bootstrap.Modal.getOrCreateInstance(raiz);
    var estado = null;
    var turno = 0;
    var relojHecho = null;
    var empujado = false;
    var porAtras = false;
    var cerrarAlMostrar = false;
    var recargarAlVolver = false;

    function estadoPropio() {
        return !!(window.history.state && window.history.state.cv);
    }

    if (estadoPropio()) window.history.replaceState(null, '');

    function crear(etiqueta, clase, texto) {
        var nodo = document.createElement(etiqueta);
        if (clase) nodo.className = clase;
        if (texto !== undefined && texto !== null) nodo.textContent = texto;
        return nodo;
    }

    function icono(clase) {
        var nodo = crear('i', clase);
        nodo.setAttribute('aria-hidden', 'true');
        return nodo;
    }

    function vaciar(nodo) {
        while (nodo.firstChild) nodo.removeChild(nodo.firstChild);
    }

    function ver(nodo, visible) {
        nodo.hidden = !visible;
    }

    function esHttps(url) {
        return typeof url === 'string' && /^https:\/\//i.test(url);
    }

    function plural(cantidad, uno, varios) {
        return cantidad + ' ' + fcT(cantidad === 1 ? uno : varios);
    }

    function inicial(autor) {
        var letra = String(autor || '').replace(/^[^0-9A-Za-zÀ-ÿ]+/, '').charAt(0);
        return letra ? letra.toUpperCase() : '?';
    }

    function fechaLarga(iso) {
        var fecha = new Date(iso);
        if (isNaN(fecha.getTime())) return '';
        return fecha.toLocaleString('es', {day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit'});
    }

    function falla(mensaje) {
        var error = new Error(mensaje);
        error.claro = true;
        return error;
    }

    function leerJson(respuesta, sinJson) {
        var tipo = respuesta.headers.get('content-type') || '';
        if (tipo.indexOf('application/json') === -1) throw falla(sinJson);
        return respuesta.json();
    }

    function mismaPagina(ruta) {
        try {
            return new URL(ruta, window.location.href).origin === window.location.origin;
        } catch (error) {
            return false;
        }
    }

    function pedir(extra) {
        var destino = new URL(estado.url, window.location.href);
        var consulta = {action: 'hilo', cuenta: estado.cuenta, publicacion: estado.publicacion};
        Object.keys(extra || {}).forEach(function (clave) {
            consulta[clave] = extra[clave];
        });
        Object.keys(consulta).forEach(function (clave) {
            if (consulta[clave] !== '' && consulta[clave] !== null && consulta[clave] !== undefined) destino.searchParams.set(clave, consulta[clave]);
        });
        return fetch(destino.toString(), {
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'}
        }).then(function (respuesta) {
            return leerJson(respuesta, SIN_ACCESO);
        }).then(function (datos) {
            if (datos.error) throw falla(datos.message || SIN_CONEXION);
            return datos;
        });
    }

    function pintarMedio(publicacion) {
        var medio = partes.medio;
        vaciar(medio);
        medio.className = 'cv-medio';
        var esVideo = ['reel', 'video', 'short'].indexOf(publicacion.tipo) !== -1;
        if (esVideo && esHttps(publicacion.video)) {
            var video = crear('video', 'cv-video');
            video.controls = true;
            video.playsInline = true;
            video.preload = 'metadata';
            if (esHttps(publicacion.imagen)) video.poster = publicacion.imagen;
            video.addEventListener('error', function () {
                pintarImagen(publicacion, true, fcT('No pudimos reproducir el video aquí.'));
            });
            video.src = publicacion.video;
            medio.appendChild(video);
            return;
        }
        if (esHttps(publicacion.imagen)) {
            pintarImagen(publicacion, esVideo, esVideo ? 'Este ' + publicacion.nombre_tipo.toLowerCase() + ' se reproduce en ' + publicacion.nombre_red + '.' : '');
            return;
        }
        if (publicacion.texto && publicacion.tipo === 'texto') {
            medio.classList.add('cv-medio-texto');
            medio.appendChild(crear('p', 'cv-medio-cita', publicacion.texto));
            return;
        }
        medio.classList.add('cv-medio-vacio');
        medio.appendChild(icono(publicacion.icono_tipo || 'fa fa-image'));
        medio.appendChild(crear('span', '', fcT('Sin vista previa')));
    }

    function pintarImagen(publicacion, esVideo, nota) {
        var medio = partes.medio;
        vaciar(medio);
        medio.className = 'cv-medio';
        var imagen = crear('img', 'cv-imagen');
        imagen.alt = publicacion.nombre_tipo + ' de ' + publicacion.cuenta;
        imagen.referrerPolicy = 'no-referrer';
        imagen.decoding = 'async';
        imagen.addEventListener('error', function () {
            vaciar(medio);
            medio.classList.add('cv-medio-vacio');
            medio.appendChild(icono(publicacion.icono_tipo || 'fa fa-image'));
            medio.appendChild(crear('span', '', fcT('Sin vista previa')));
        });
        imagen.src = publicacion.imagen;
        if (esVideo && esHttps(publicacion.enlace)) {
            var enlace = crear('a', 'cv-medio-enlace');
            enlace.href = publicacion.enlace;
            enlace.target = '_blank';
            enlace.rel = 'noopener noreferrer';
            enlace.setAttribute('aria-label', 'Ver en ' + publicacion.nombre_red + ' (se abre en otra pestaña)');
            enlace.appendChild(imagen);
            var marca = crear('span', 'cv-medio-reproducir');
            marca.appendChild(icono('fa fa-play'));
            enlace.appendChild(marca);
            medio.appendChild(enlace);
        } else {
            medio.appendChild(imagen);
        }
        if (nota) medio.appendChild(crear('p', 'cv-medio-nota', nota));
    }

    function pintarPublicacion(publicacion) {
        estado.nombreRed = publicacion.nombre_red || 'la red';
        pintarMedio(publicacion);
        vaciar(partes.red);
        partes.red.appendChild(icono(publicacion.icono_red || 'fa fa-comment'));
        partes.red.appendChild(crear('span', '', publicacion.nombre_red + ' · ' + fcT(publicacion.nombre_tipo)));
        partes.cuenta.textContent = publicacion.cuenta || '';
        partes.fecha.textContent = publicacion.fecha_texto || '';
        if (publicacion.fecha) partes.fecha.setAttribute('datetime', publicacion.fecha);
        else partes.fecha.removeAttribute('datetime');
        partes.texto.textContent = publicacion.tipo === 'texto' && !publicacion.imagen ? '' : (publicacion.texto || '');
        ver(partes.texto, Boolean(partes.texto.textContent));
        partes['aviso-publicacion'].textContent = publicacion.aviso || '';
        ver(partes['aviso-publicacion'], Boolean(publicacion.aviso));
        if (esHttps(publicacion.enlace)) {
            partes.enlace.href = publicacion.enlace;
            partes['enlace-texto'].textContent = fcF('Ver en %s', publicacion.nombre_red);
            ver(partes.enlace, true);
        } else {
            partes.enlace.removeAttribute('href');
            ver(partes.enlace, false);
        }
        vaciar(partes['plegar-miniatura']);
        if (esHttps(publicacion.imagen)) {
            var miniatura = crear('img', '');
            miniatura.alt = '';
            miniatura.referrerPolicy = 'no-referrer';
            miniatura.src = publicacion.imagen;
            partes['plegar-miniatura'].appendChild(miniatura);
        } else {
            partes['plegar-miniatura'].appendChild(icono(publicacion.icono_tipo || 'fa fa-image'));
        }
        partes['plegar-cuenta'].textContent = (publicacion.cuenta || fcT('Publicación')) + ' · ' + publicacion.nombre_red;
        partes['plegar-extracto'].textContent = publicacion.texto || publicacion.nombre_tipo;
    }

    function pintarMensaje(mensaje) {
        var clase = ESTADOS.indexOf(mensaje.estado) !== -1 ? mensaje.estado : 'nuevo';
        var item = crear('li', 'cv-mensaje cv-mensaje-' + clase);
        item.setAttribute('data-id', mensaje.id);
        var avatar = crear('span', 'cv-avatar', inicial(mensaje.autor));
        avatar.setAttribute('aria-hidden', 'true');
        var cuerpo = crear('div', 'cv-mensaje-cuerpo');
        var burbuja = crear('div', 'cv-burbuja');
        var cabecera = crear('div', 'cv-burbuja-cabecera');
        cabecera.appendChild(crear('span', 'cv-autor', mensaje.autor));
        if (mensaje.en_hilo) {
            cabecera.appendChild(crear('span', 'cv-responde', mensaje.responde_a ? fcF('responde a %s', mensaje.responde_a) : fcT('responde a otro comentario')));
        }
        burbuja.appendChild(cabecera);
        burbuja.appendChild(crear('p', 'cv-texto', mensaje.texto || fcT('(sin texto)')));
        cuerpo.appendChild(burbuja);

        var meta = crear('div', 'cv-meta');
        var hora = crear('time', 'cv-hora', mensaje.hace);
        if (mensaje.fecha) {
            hora.setAttribute('datetime', mensaje.fecha);
            hora.title = fechaLarga(mensaje.fecha);
        }
        meta.appendChild(hora);
        meta.appendChild(crear('span', 'cv-insignia cv-insignia-' + clase, fcT(mensaje.estado_texto)));
        var auto = mensaje.automatica && typeof mensaje.automatica === 'object' ? mensaje.automatica : null;
        if (mensaje.mensaje_directo && !(auto && auto.privado)) {
            var directo = crear('span', 'cv-meta-dato');
            directo.appendChild(icono('fa fa-paper-plane'));
            directo.appendChild(crear('span', '', fcT('Mensaje directo enviado')));
            meta.appendChild(directo);
        }
        if (typeof mensaje.url_conversacion === 'string' && mensaje.url_conversacion.charAt(0) === '/') {
            var conversacion = crear('a', 'cv-meta-enlace', fcT('Ver conversación'));
            conversacion.href = mensaje.url_conversacion;
            meta.appendChild(conversacion);
        }
        cuerpo.appendChild(meta);

        if (auto) cuerpo.appendChild(pintarAutomatica(auto));

        if (mensaje.respuesta && !(auto && auto.publica)) {
            var respuesta = crear('div', 'cv-respuesta');
            respuesta.appendChild(crear('span', 'cv-respuesta-de', (fcT(mensaje.respuesta_de) || fcT('Respuesta')) + (mensaje.respuesta_hace ? ' · ' + mensaje.respuesta_hace : '')));
            respuesta.appendChild(crear('p', 'cv-texto', mensaje.respuesta));
            cuerpo.appendChild(respuesta);
        }

        if (estado.acciones) {
            var acciones = crear('div', 'cv-acciones');
            acciones.appendChild(boton('responder', 'fa fa-reply', fcT('Responder'), mensaje.autor));
            acciones.appendChild(boton('enviar_dm', 'fa fa-envelope', fcT('Mensaje'), mensaje.autor, fcT(' directo')));
            if (clase === 'oculto') acciones.appendChild(boton('mostrar', 'fa fa-eye', fcT('Mostrar'), mensaje.autor));
            else acciones.appendChild(boton('ocultar', 'fa fa-eye-slash', fcT('Ocultar'), mensaje.autor));
            cuerpo.appendChild(acciones);
        }
        item.appendChild(avatar);
        item.appendChild(cuerpo);
        return item;
    }

    function lineaAutomatica(claseIcono, rotulo, texto, nota) {
        var linea = crear('div', 'cv-auto-linea');
        var cabeza = crear('span', 'cv-auto-rotulo');
        cabeza.appendChild(icono(claseIcono));
        cabeza.appendChild(crear('span', '', rotulo));
        linea.appendChild(cabeza);
        linea.appendChild(crear('p', 'cv-texto', texto));
        if (nota) linea.appendChild(crear('small', 'cv-auto-nota', nota));
        return linea;
    }

    function pintarAutomatica(auto) {
        var caja = crear('div', 'cv-auto');
        var cabecera = crear('div', 'cv-auto-cabecera');
        cabecera.appendChild(icono('fa fa-robot'));
        cabecera.appendChild(crear('span', 'cv-auto-titulo', fcF('Respuesta automática «%s»', auto.regla || '')));
        if (auto.via) cabecera.appendChild(crear('span', 'cv-auto-via', fcT(auto.via)));
        if (typeof auto.url_regla === 'string' && auto.url_regla.charAt(0) === '/') {
            var enlace = crear('a', 'cv-meta-enlace', fcT('Ver la regla'));
            enlace.href = auto.url_regla;
            cabecera.appendChild(enlace);
        }
        caja.appendChild(cabecera);
        if (auto.publica) caja.appendChild(lineaAutomatica('fa fa-comment', fcT('Respondió el comentario'), auto.publica));
        if (auto.privado) caja.appendChild(lineaAutomatica('fa fa-paper-plane', fcT('Le escribió por privado'), auto.privado, fcT(auto.espera || '')));
        if (!auto.publica && !auto.privado) caja.appendChild(crear('p', 'cv-auto-nota', fcT('No se envió nada: la regla solo puso una etiqueta o la red rechazó el envío.')));
        return caja;
    }

    function boton(accion, claseIcono, texto, autor, extra) {
        var nodo = crear('button', 'btn btn-sm btn-light cv-accion');
        nodo.type = 'button';
        nodo.setAttribute('data-cv-accion', accion);
        nodo.setAttribute('aria-label', texto + (extra || '') + fcF(': comentario de %s', autor));
        nodo.appendChild(icono(claseIcono));
        var rotulo = crear('span', '', texto);
        if (extra) rotulo.appendChild(crear('span', 'cv-accion-extra', extra));
        nodo.appendChild(rotulo);
        return nodo;
    }

    function nodoDe(id) {
        return partes.lista.querySelector('.cv-mensaje[data-id="' + Number(id) + '"]');
    }

    function pintarResumen() {
        if (!estado.total) {
            partes.resumen.textContent = fcT('Sin comentarios guardados');
            return;
        }
        var texto = plural(estado.total, 'comentario', 'comentarios');
        if (estado.nuevos) texto += ' · ' + plural(estado.nuevos, 'nuevo', 'nuevos');
        partes.resumen.textContent = texto;
    }

    function pintarPaginas() {
        ver(partes.anteriores, estado.paginaMax < estado.paginas);
        ver(partes.recientes, estado.paginaMin > 1);
        ver(partes.vacio, !estado.total);
    }

    function agregar(comentarios, alPrincipio) {
        var fragmento = document.createDocumentFragment();
        comentarios.forEach(function (mensaje) {
            if (estado.mensajes[mensaje.id]) return;
            estado.mensajes[mensaje.id] = mensaje;
            fragmento.appendChild(pintarMensaje(mensaje));
        });
        if (alPrincipio) partes.lista.insertBefore(fragmento, partes.lista.firstChild);
        else partes.lista.appendChild(fragmento);
    }

    function destinoInicial(datos) {
        var lista = datos.comentarios || [];
        if (datos.elegido && estado.mensajes[datos.elegido]) return datos.elegido;
        for (var i = lista.length - 1; i >= 0; i--) {
            if (lista[i].estado === 'nuevo') return lista[i].id;
        }
        return lista.length ? lista[lista.length - 1].id : null;
    }

    function elegir(id, modo, enfocar) {
        estado.destino = estado.mensajes[id] ? id : null;
        estado.modo = modo || 'responder';
        partes.lista.querySelectorAll('.cv-mensaje.is-destino').forEach(function (nodo) {
            nodo.classList.remove('is-destino');
        });
        var mensaje = estado.mensajes[estado.destino];
        var listo = Boolean(mensaje) && estado.acciones;
        campo.disabled = !listo;
        partes.enviar.disabled = !listo;
        formulario.elements.pk.value = mensaje ? mensaje.id : '';
        formulario.elements.action.value = estado.modo;
        if (!mensaje) {
            partes.destino.textContent = fcT('Elige un comentario para responder');
            partes.pista.textContent = '';
            return;
        }
        var nodo = nodoDe(mensaje.id);
        if (nodo) nodo.classList.add('is-destino');
        if (estado.modo === 'enviar_dm') {
            partes.destino.textContent = fcF('Mensaje directo a %s', mensaje.autor);
            campo.placeholder = fcT('Escribe un mensaje privado');
            partes['enviar-texto'].textContent = fcT('Enviar');
            partes.pista.textContent = fcF('Solo lo verá %1. %2 permite un mensaje por comentario y hasta 7 días después; si responde, la conversación sigue en Conversaciones.', mensaje.autor, estado.nombreRed);
        } else {
            partes.destino.textContent = fcF('Responder a %s', mensaje.autor);
            campo.placeholder = fcT('Escribe una respuesta pública');
            partes['enviar-texto'].textContent = fcT('Publicar');
            partes.pista.textContent = fcF('Se publicará en %s debajo de su comentario: la verá cualquiera que abra la publicación.', estado.nombreRed);
        }
        if (enfocar && listo) campo.focus();
    }

    function avisar(texto) {
        partes['aviso-texto'].textContent = texto || '';
        ver(partes.aviso, Boolean(texto));
    }

    function celebrar(texto) {
        clearTimeout(relojHecho);
        partes.hecho.textContent = texto || '';
        ver(partes.hecho, Boolean(texto));
        if (texto) relojHecho = setTimeout(function () { ver(partes.hecho, false); }, 6000);
    }

    function cerrarConfirmacion() {
        estado.pendiente = null;
        ver(partes.confirmar, false);
        ver(formulario, estado.acciones && estado.total > 0);
    }

    function confirmar(accion, id) {
        var mensaje = estado.mensajes[id];
        if (!mensaje) return;
        estado.pendiente = {accion: accion, id: id};
        var ocultar = accion === 'ocultar';
        partes['confirmar-texto'].textContent = ocultar
            ? fcF('El comentario de %1 dejará de verse en la publicación de %2. Puedes volver a mostrarlo cuando quieras.', mensaje.autor, estado.nombreRed)
            : fcF('El comentario de %1 volverá a verse en la publicación de %2.', mensaje.autor, estado.nombreRed);
        partes['confirmar-si'].textContent = ocultar ? fcT('Ocultar comentario') : fcT('Mostrar comentario');
        partes['confirmar-si'].className = 'btn ' + (ocultar ? 'btn-danger' : 'btn-primary');
        avisar('');
        ver(formulario, false);
        ver(partes.confirmar, true);
        partes['confirmar-si'].focus();
    }

    function ocupar(ocupado) {
        estado.ocupado = ocupado;
        raiz.classList.toggle('is-enviando', ocupado);
        partes.enviar.disabled = ocupado || !estado.destino || !estado.acciones;
        partes['confirmar-si'].disabled = ocupado;
        partes['confirmar-no'].disabled = ocupado;
    }

    function refrescar(id) {
        var miTurno = estado.turno;
        return pedir({comentario: id, solo_hilo: '1'}).then(function (datos) {
            if (!estado || estado.turno !== miTurno) return;
            estado.total = datos.pagina.total;
            estado.nuevos = datos.pagina.nuevos;
            pintarResumen();
            (datos.comentarios || []).forEach(function (mensaje) {
                if (mensaje.id !== id) return;
                estado.mensajes[id] = mensaje;
                var anterior = nodoDe(id);
                if (anterior) partes.lista.replaceChild(pintarMensaje(mensaje), anterior);
            });
        });
    }

    function siguienteNuevo(despuesDe) {
        var nodos = partes.lista.querySelectorAll('.cv-mensaje');
        for (var i = nodos.length - 1; i >= 0; i--) {
            var id = Number(nodos[i].getAttribute('data-id'));
            if (id !== despuesDe && estado.mensajes[id] && estado.mensajes[id].estado === 'nuevo') return id;
        }
        return despuesDe;
    }

    function enviar(accion, id, texto) {
        if (estado.ocupado) return;
        var datos = new FormData();
        datos.append('action', accion);
        datos.append('pk', id);
        if (texto !== null) datos.append('texto', texto);
        datos.append('csrfmiddlewaretoken', formulario.elements.csrfmiddlewaretoken.value);
        var miTurno = estado.turno;
        ocupar(true);
        avisar('');
        celebrar('');
        fetch(estado.url, {
            method: 'POST',
            body: datos,
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'}
        }).then(function (respuesta) {
            return leerJson(respuesta, SIN_ACCESO);
        }).then(function (resultado) {
            if (!estado || estado.turno !== miTurno) return;
            if (resultado.error) throw falla(resultado.message || SIN_RESPUESTA);
            estado.cambios = true;
            celebrar(resultado.message || 'Listo.');
            if (texto !== null) {
                campo.value = '';
                ajustarAlto();
            }
            cerrarConfirmacion();
            return refrescar(id).catch(function () {
                return null;
            }).then(function () {
                if (!estado || estado.turno !== miTurno) return;
                elegir(accion === 'responder' ? siguienteNuevo(id) : id, 'responder', false);
            });
        }).catch(function (error) {
            if (!estado || estado.turno !== miTurno) return;
            avisar(error.claro ? error.message : SIN_RESPUESTA);
        }).then(function () {
            if (!estado || estado.turno !== miTurno) return;
            ocupar(false);
            devolverFoco();
        });
    }

    function devolverFoco() {
        if (raiz.contains(document.activeElement) && document.activeElement !== raiz) return;
        var destino = partes.mensajes;
        if (!partes.confirmar.hidden) destino = partes['confirmar-si'];
        else if (!partes.aviso.hidden && !formulario.hidden && !campo.disabled) destino = campo;
        destino.focus({preventScroll: true});
    }

    function ajustarAlto() {
        campo.style.height = 'auto';
        campo.style.height = Math.min(campo.scrollHeight + 2, 132) + 'px';
    }

    function limpiar() {
        vaciar(partes.lista);
        vaciar(partes.medio);
        partes.medio.className = 'cv-medio cv-medio-vacio';
        vaciar(partes.red);
        vaciar(partes['plegar-miniatura']);
        partes['plegar-miniatura'].appendChild(icono('fa fa-image'));
        ['cuenta', 'fecha', 'texto', 'resumen', 'plegar-extracto'].forEach(function (nombre) {
            partes[nombre].textContent = '';
        });
        partes['plegar-cuenta'].textContent = fcT('Publicación');
        ['error', 'vacio', 'anteriores', 'recientes', 'aviso', 'hecho', 'confirmar', 'sin-acciones', 'aviso-publicacion', 'enlace'].forEach(function (nombre) {
            ver(partes[nombre], false);
        });
        ver(partes.cargando, true);
        ver(formulario, true);
        campo.value = '';
        campo.style.height = '';
        campo.disabled = true;
        partes.enviar.disabled = true;
        partes.destino.textContent = fcT('Elige un comentario para responder');
        partes.pista.textContent = '';
        seccion.classList.remove('is-abierta');
        partes.plegar.setAttribute('aria-expanded', 'false');
        partes['plegar-rotulo'].textContent = fcT('Ver publicación');
        raiz.classList.remove('is-enviando');
    }

    function cargar() {
        var miTurno = estado.turno;
        ver(partes.cargando, true);
        ver(partes.error, false);
        pedir({comentario: estado.comentario}).then(function (datos) {
            if (!estado || estado.turno !== miTurno) return;
            ver(partes.cargando, false);
            estado.acciones = Boolean(datos.acciones);
            estado.paginas = datos.pagina.paginas;
            estado.paginaMin = estado.paginaMax = datos.pagina.numero;
            estado.total = datos.pagina.total;
            estado.nuevos = datos.pagina.nuevos;
            if (datos.publicacion) pintarPublicacion(datos.publicacion);
            agregar(datos.comentarios || [], false);
            pintarResumen();
            pintarPaginas();
            ver(formulario, estado.acciones && estado.total > 0);
            partes['sin-acciones'].textContent = datos.sin_acciones || '';
            ver(partes['sin-acciones'], !estado.acciones && Boolean(datos.sin_acciones));
            elegir(destinoInicial(datos), 'responder', false);
            estado.ubicar = datos.elegido || 'final';
            ubicar();
        }).catch(function (error) {
            if (!estado || estado.turno !== miTurno) return;
            ver(partes.cargando, false);
            partes['error-texto'].textContent = error.claro ? error.message : SIN_CONEXION;
            ver(partes.error, true);
            ver(formulario, false);
        });
    }

    function ubicar() {
        if (!estado || !estado.ubicar || !raiz.classList.contains('show')) return;
        var elegido = estado.ubicar === 'final' ? null : nodoDe(estado.ubicar);
        if (elegido) elegido.scrollIntoView({block: 'center'});
        else partes.mensajes.scrollTop = partes.mensajes.scrollHeight;
        estado.ubicar = null;
    }

    function cargarPagina(numero, alPrincipio, disparador) {
        if (estado.ocupado) return;
        var miTurno = estado.turno;
        disparador.disabled = true;
        var altoAntes = partes.mensajes.scrollHeight;
        pedir({page: numero, solo_hilo: '1'}).then(function (datos) {
            if (!estado || estado.turno !== miTurno) return;
            agregar(datos.comentarios || [], alPrincipio);
            estado.paginas = datos.pagina.paginas;
            if (alPrincipio) {
                estado.paginaMax = numero;
                partes.mensajes.scrollTop += partes.mensajes.scrollHeight - altoAntes;
            } else {
                estado.paginaMin = numero;
            }
            pintarPaginas();
            var destino = nodoDe(estado.destino);
            if (destino) destino.classList.add('is-destino');
        }).catch(function (error) {
            if (!estado || estado.turno !== miTurno) return;
            avisar(error.claro ? error.message : SIN_CONEXION);
        }).then(function () {
            disparador.disabled = false;
        });
    }

    function abrir(origen) {
        estado = {
            url: origen.getAttribute('data-cv-url'),
            cuenta: origen.getAttribute('data-cv-cuenta') || '',
            publicacion: origen.getAttribute('data-cv-publicacion') || '',
            comentario: origen.getAttribute('data-cv-comentario') || '',
            mensajes: {}, destino: null, modo: 'responder', acciones: false, cambios: false, ocupado: false,
            pendiente: null, paginas: 1, paginaMin: 1, paginaMax: 1, total: 0, nuevos: 0, nombreRed: 'la red', ubicar: null,
            turno: ++turno
        };
        limpiar();
        porAtras = false;
        cerrarAlMostrar = false;
        if (!estadoPropio()) {
            window.history.pushState({cv: 1}, '');
            empujado = true;
        }
        modal.show();
        cargar();
    }

    window.addEventListener('popstate', function () {
        if (recargarAlVolver) {
            recargarAlVolver = false;
            window.location.reload();
            return;
        }
        if (!empujado || estadoPropio()) return;
        empujado = false;
        if (!estado) return;
        porAtras = true;
        cerrarAlMostrar = true;
        modal.hide();
    });

    document.addEventListener('click', function (evento) {
        var disparador = evento.target.closest('[data-cv-abrir]');
        if (!disparador || evento.defaultPrevented || evento.button !== 0) return;
        if (evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) return;
        var origen = disparador.closest('[data-cv-url]');
        if (!origen || !origen.getAttribute('data-cv-cuenta') || !mismaPagina(origen.getAttribute('data-cv-url'))) return;
        evento.preventDefault();
        abrir(origen);
    });

    partes.lista.addEventListener('click', function (evento) {
        var accion = evento.target.closest('[data-cv-accion]');
        if (!accion || !estado || estado.ocupado) return;
        var id = Number(accion.closest('.cv-mensaje').getAttribute('data-id'));
        var tipo = accion.getAttribute('data-cv-accion');
        if (tipo === 'ocultar' || tipo === 'mostrar') {
            confirmar(tipo, id);
            return;
        }
        cerrarConfirmacion();
        avisar('');
        elegir(id, tipo, true);
    });

    formulario.addEventListener('submit', function (evento) {
        evento.preventDefault();
        if (!estado || !estado.destino) return;
        var texto = campo.value.trim();
        if (!texto) {
            avisar(estado.modo === 'enviar_dm' ? fcT('Escribe el mensaje directo.') : fcT('Escribe la respuesta.'));
            campo.focus();
            return;
        }
        enviar(estado.modo, estado.destino, texto);
    });

    campo.addEventListener('input', ajustarAlto);
    campo.addEventListener('keydown', function (evento) {
        if (evento.key === 'Enter' && (evento.ctrlKey || evento.metaKey)) {
            evento.preventDefault();
            if (formulario.requestSubmit) formulario.requestSubmit();
            else partes.enviar.click();
        }
    });

    partes['confirmar-si'].addEventListener('click', function () {
        if (estado && estado.pendiente) enviar(estado.pendiente.accion, estado.pendiente.id, null);
    });
    partes['confirmar-no'].addEventListener('click', function () {
        if (!estado) return;
        cerrarConfirmacion();
        partes.mensajes.focus({preventScroll: true});
    });
    partes['aviso-cerrar'].addEventListener('click', function () {
        avisar('');
    });
    partes.reintentar.addEventListener('click', function () {
        if (estado) cargar();
    });
    partes.anteriores.addEventListener('click', function () {
        if (estado) cargarPagina(estado.paginaMax + 1, true, partes.anteriores);
    });
    partes.recientes.addEventListener('click', function () {
        if (estado) cargarPagina(estado.paginaMin - 1, false, partes.recientes);
    });
    partes.plegar.addEventListener('click', function () {
        var abierta = seccion.classList.toggle('is-abierta');
        partes.plegar.setAttribute('aria-expanded', abierta ? 'true' : 'false');
        partes['plegar-rotulo'].textContent = abierta ? fcT('Ocultar publicación') : fcT('Ver publicación');
    });

    document.addEventListener('keydown', function (evento) {
        if (evento.key !== 'Escape' || !estado || !raiz.classList.contains('show')) return;
        if (!raiz.contains(document.activeElement)) modal.hide();
    });

    raiz.addEventListener('shown.bs.modal', function () {
        if (cerrarAlMostrar) {
            cerrarAlMostrar = false;
            modal.hide();
            return;
        }
        ubicar();
    });

    raiz.addEventListener('hidden.bs.modal', function () {
        var video = partes.medio.querySelector('video');
        if (video) {
            video.pause();
            video.removeAttribute('src');
            video.load();
        }
        var recargar = estado && estado.cambios;
        estado = null;
        turno++;
        clearTimeout(relojHecho);
        var volver = empujado && !porAtras && estadoPropio();
        empujado = false;
        porAtras = false;
        if (volver) {
            recargarAlVolver = recargar;
            window.history.back();
            return;
        }
        if (recargar) window.location.reload();
    });
})();
