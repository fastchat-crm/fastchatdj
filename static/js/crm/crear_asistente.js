(function () {
    var modal = document.getElementById('modalCrearAsistente');
    if (!modal) {
        return;
    }
    var ruta = modal.dataset.ruta;
    var campos = {
        nombre: document.getElementById('caNombre'),
        negocio: document.getElementById('caNegocio'),
        nombreBot: document.getElementById('caNombreBot'),
        preset: document.getElementById('caPreset'),
        objetivo: document.getElementById('caObjetivo'),
        bienvenida: document.getElementById('caBienvenida')
    };
    var listaFaqs = document.getElementById('caFaqs');
    var quePasara = document.getElementById('caQuePasara');
    var error = document.getElementById('caError');
    var aviso = document.getElementById('caAviso');
    var botones = {
        proponer: document.getElementById('caProponer'),
        aMano: document.getElementById('caAMano'),
        atras: document.getElementById('caAtras'),
        crear: document.getElementById('caCrear'),
        agregar: document.getElementById('caAgregarFaq')
    };
    var esperaResumen = null;

    function csrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        if (campo && campo.value) {
            return campo.value;
        }
        var galleta = document.cookie.match(/csrftoken=([^;]+)/);
        return galleta ? galleta[1] : '';
    }

    function enviar(datos) {
        var cuerpo = new FormData();
        Object.keys(datos).forEach(function (clave) {
            cuerpo.append(clave, datos[clave]);
        });
        cuerpo.append('csrfmiddlewaretoken', csrf());
        return fetch(ruta, {method: 'POST', body: cuerpo, credentials: 'same-origin'}).then(function (respuesta) {
            return respuesta.json();
        }).then(function (resultado) {
            var r = Array.isArray(resultado) ? resultado[0] : resultado;
            if (!r || r.error) {
                throw new Error((r && r.message) || 'No se pudo completar. Inténtalo de nuevo.');
            }
            return r;
        });
    }

    function mostrarError(texto) {
        error.textContent = texto || '';
        error.classList.toggle('d-none', !texto);
    }

    function irAPaso(paso) {
        modal.querySelectorAll('[data-panel]').forEach(function (panel) {
            panel.classList.toggle('d-none', panel.dataset.panel !== String(paso));
        });
        modal.querySelectorAll('[data-pie]').forEach(function (pie) {
            pie.classList.toggle('d-none', pie.dataset.pie !== String(paso));
        });
        modal.querySelectorAll('.ca-paso').forEach(function (item) {
            item.classList.toggle('activo', item.dataset.paso === String(paso));
        });
        mostrarError('');
    }

    function filaFaq(pregunta, respuesta) {
        var fila = document.createElement('div');
        fila.className = 'ca-faq';
        var entradaPregunta = document.createElement('input');
        entradaPregunta.type = 'text';
        entradaPregunta.className = 'form-control ca-faq-pregunta';
        entradaPregunta.maxLength = 300;
        entradaPregunta.placeholder = 'Pregunta';
        entradaPregunta.setAttribute('aria-label', 'Pregunta');
        entradaPregunta.value = pregunta || '';
        var entradaRespuesta = document.createElement('textarea');
        entradaRespuesta.className = 'form-control ca-faq-respuesta';
        entradaRespuesta.rows = 2;
        entradaRespuesta.maxLength = 1200;
        entradaRespuesta.placeholder = 'Respuesta';
        entradaRespuesta.setAttribute('aria-label', 'Respuesta');
        entradaRespuesta.value = respuesta || '';
        var quitar = document.createElement('button');
        quitar.type = 'button';
        quitar.className = 'btn btn-sm btn-danger ca-faq-quitar';
        quitar.textContent = 'Quitar';
        quitar.addEventListener('click', function () {
            fila.remove();
            pedirResumen();
        });
        fila.appendChild(entradaPregunta);
        fila.appendChild(entradaRespuesta);
        fila.appendChild(quitar);
        listaFaqs.appendChild(fila);
        return fila;
    }

    function borradorActual() {
        var faqs = [];
        listaFaqs.querySelectorAll('.ca-faq').forEach(function (fila) {
            faqs.push({
                pregunta: fila.querySelector('.ca-faq-pregunta').value,
                respuesta: fila.querySelector('.ca-faq-respuesta').value
            });
        });
        return {
            nombre: campos.nombre.value,
            negocio: campos.negocio.value,
            nombre_bot: campos.nombreBot.value,
            personalidad_preset: campos.preset.value,
            objetivo: campos.objetivo.value,
            mensaje_bienvenida: campos.bienvenida.value,
            faqs: faqs
        };
    }

    function pintarQuePasara(lineas) {
        quePasara.innerHTML = '';
        (lineas || []).forEach(function (linea) {
            var item = document.createElement('li');
            item.textContent = linea;
            quePasara.appendChild(item);
        });
    }

    function pedirResumen() {
        clearTimeout(esperaResumen);
        esperaResumen = setTimeout(function () {
            enviar({action: 'resumen_asistente', borrador: JSON.stringify(borradorActual())}).then(function (r) {
                pintarQuePasara(r.que_pasara);
            }).catch(function () {
                return null;
            });
        }, 400);
    }

    function cargarBorrador(r) {
        var b = r.borrador || {};
        campos.nombreBot.value = b.nombre_bot || '';
        campos.preset.value = b.personalidad_preset || 'amable';
        campos.objetivo.value = b.objetivo || '';
        campos.bienvenida.value = b.mensaje_bienvenida || '';
        listaFaqs.innerHTML = '';
        (b.faqs || []).forEach(function (faq) {
            filaFaq(faq.pregunta, faq.respuesta);
        });
        aviso.textContent = r.aviso || '';
        aviso.classList.toggle('d-none', !r.aviso);
        pintarQuePasara(r.que_pasara);
        irAPaso(2);
    }

    function proponer(sinIa) {
        var boton = sinIa ? botones.aMano : botones.proponer;
        var texto = boton.textContent;
        botones.proponer.disabled = true;
        botones.aMano.disabled = true;
        if (!sinIa) {
            boton.textContent = 'La IA está proponiendo…';
        }
        enviar({action: 'borrador_asistente', nombre: campos.nombre.value, negocio: campos.negocio.value,
                sin_ia: sinIa ? '1' : '0'}).then(cargarBorrador).catch(function (fallo) {
            mostrarError(fallo.message);
        }).finally(function () {
            boton.textContent = texto;
            botones.proponer.disabled = false;
            botones.aMano.disabled = false;
        });
    }

    botones.proponer.addEventListener('click', function () {
        proponer(false);
    });
    botones.aMano.addEventListener('click', function () {
        proponer(true);
    });
    botones.atras.addEventListener('click', function () {
        irAPaso(1);
    });
    botones.agregar.addEventListener('click', function () {
        filaFaq('', '').querySelector('input').focus();
        pedirResumen();
    });
    modal.querySelector('[data-panel="2"]').addEventListener('input', pedirResumen);
    botones.crear.addEventListener('click', function () {
        botones.crear.disabled = true;
        botones.crear.textContent = 'Creando…';
        enviar({action: 'crear_asistente', borrador: JSON.stringify(borradorActual())}).then(function (r) {
            window.location.href = r.to;
        }).catch(function (fallo) {
            mostrarError(fallo.message);
            botones.crear.disabled = false;
            botones.crear.textContent = 'Crear asistente';
        });
    });
    modal.addEventListener('shown.bs.modal', function () {
        campos.nombre.focus();
    });
    if (modal.dataset.abrir === '1') {
        document.addEventListener('DOMContentLoaded', function () {
            bootstrap.Modal.getOrCreateInstance(modal).show();
        });
        if (document.readyState !== 'loading' && window.bootstrap) {
            bootstrap.Modal.getOrCreateInstance(modal).show();
        }
    }
})();
