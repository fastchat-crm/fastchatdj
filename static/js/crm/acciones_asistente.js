(function () {
    var seccion = document.getElementById('iaAcciones');
    function abrirPestana() {
        var pestana = document.querySelector('[data-bs-target="#at-herramientas"]');
        if (pestana && window.bootstrap) {
            bootstrap.Tab.getOrCreateInstance(pestana).show();
        }
    }
    if (new URLSearchParams(window.location.search).get('pestana') === 'acciones') {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', abrirPestana);
        } else {
            abrirPestana();
        }
    }
    if (!seccion) {
        return;
    }
    var ruta = seccion.dataset.ruta;
    var agente = seccion.dataset.agente;
    var datos = JSON.parse(document.getElementById('iaAccionesDatos').textContent || '[]');
    var aviso = document.getElementById('iaAccionesAviso');
    var formulario = {
        id: document.getElementById('accionId'),
        tipo: document.getElementById('accionTipo'),
        nombre: document.getElementById('accionNombre'),
        cuando: document.getElementById('accionCuando'),
        frases: document.getElementById('accionFrases'),
        sistema: document.getElementById('accionSistema'),
        ruta: document.getElementById('accionRuta'),
        campos: document.getElementById('accionCampos'),
        etiqueta: document.getElementById('accionEtiqueta'),
        etapa: document.getElementById('accionEtapa'),
        error: document.getElementById('accionError')
    };
    var probar = {
        campos: document.getElementById('probarCampos'),
        resultado: document.getElementById('probarResultado'),
        respuesta: document.getElementById('probarRespuesta'),
        deVerdadCaja: document.getElementById('probarDeVerdadCaja'),
        deVerdad: document.getElementById('probarDeVerdad'),
        error: document.getElementById('probarError'),
        boton: document.getElementById('probarEjecutar')
    };
    var enPrueba = null;

    function csrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function enviar(campos) {
        var cuerpo = new FormData();
        Object.keys(campos).forEach(function (clave) {
            cuerpo.append(clave, campos[clave]);
        });
        cuerpo.append('agente', agente);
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

    function mostrar(elemento, texto) {
        elemento.textContent = texto || '';
        elemento.classList.toggle('d-none', !texto);
    }

    function accion(id) {
        return datos.find(function (a) {
            return String(a.id) === String(id);
        });
    }

    function mostrarCamposDelTipo() {
        document.querySelectorAll('#modalAccion [data-campo-tipo]').forEach(function (bloque) {
            bloque.classList.toggle('d-none', bloque.dataset.campoTipo.split(' ').indexOf(formulario.tipo.value) === -1);
        });
    }

    function abrirFormulario(a) {
        formulario.id.value = a ? a.id : '';
        formulario.tipo.value = a ? a.tipo : formulario.tipo.options[0].value;
        formulario.tipo.disabled = !!a;
        formulario.nombre.value = a ? a.nombre : '';
        formulario.cuando.value = a ? a.cuando : '';
        if (formulario.frases) {
            formulario.frases.value = a ? a.frases : '';
        }
        if (formulario.sistema && a && a.sistema_id) {
            formulario.sistema.value = a.sistema_id;
        }
        if (formulario.ruta) {
            formulario.ruta.value = a ? a.ruta : '';
        }
        if (formulario.campos) {
            formulario.campos.value = a ? a.campos : '';
        }
        if (a && a.etiqueta_id) {
            formulario.etiqueta.value = a.etiqueta_id;
        }
        if (a && a.etapa_id) {
            formulario.etapa.value = a.etapa_id;
        }
        mostrar(formulario.error, '');
        mostrarCamposDelTipo();
        bootstrap.Modal.getOrCreateInstance(document.getElementById('modalAccion')).show();
    }

    function irAAcciones(r) {
        window.location.href = r.to;
    }

    formulario.tipo.addEventListener('change', mostrarCamposDelTipo);

    seccion.querySelector('[data-accion-nueva]').addEventListener('click', function () {
        abrirFormulario(null);
    });

    document.getElementById('accionGuardar').addEventListener('click', function () {
        var campos = {
            action: 'accion_guardar', id: formulario.id.value, tipo: formulario.tipo.value,
            nombre: formulario.nombre.value, cuando: formulario.cuando.value,
            frases: formulario.frases ? formulario.frases.value : '',
            etiqueta_id: formulario.etiqueta.value, etapa_id: formulario.etapa.value
        };
        if (formulario.sistema) {
            campos.sistema_id = formulario.sistema.value;
            campos.campos = formulario.campos.value;
        }
        if (formulario.ruta) {
            campos.ruta = formulario.ruta.value;
        }
        enviar(campos).then(irAAcciones).catch(function (fallo) {
            mostrar(formulario.error, fallo.message);
        });
    });

    seccion.querySelectorAll('[data-accion]').forEach(function (tarjeta) {
        var id = tarjeta.dataset.accion;
        var editar = tarjeta.querySelector('[data-accion-editar]');
        var estado = tarjeta.querySelector('[data-accion-estado]');
        var quitar = tarjeta.querySelector('[data-accion-quitar]');
        tarjeta.querySelector('[data-accion-probar]').addEventListener('click', function () {
            abrirPrueba(accion(id));
        });
        if (editar) {
            editar.addEventListener('click', function () {
                abrirFormulario(accion(id));
            });
        }
        if (estado) {
            estado.addEventListener('click', function () {
                enviar({action: 'accion_estado', id: id, activa: estado.dataset.accionEstado}).then(irAAcciones)
                    .catch(function (fallo) {
                        mostrar(aviso, fallo.message);
                    });
            });
        }
        if (quitar) {
            quitar.addEventListener('click', function () {
                if (!window.confirm('El asistente dejará de usar esta acción. ¿Quitarla?')) {
                    return;
                }
                enviar({action: 'accion_quitar', id: id}).then(irAAcciones).catch(function (fallo) {
                    mostrar(aviso, fallo.message);
                });
            });
        }
    });

    function abrirPrueba(a) {
        enPrueba = a;
        probar.campos.innerHTML = '';
        (a.parametros || []).forEach(function (nombre) {
            var grupo = document.createElement('div');
            grupo.className = 'mb-2';
            var etiqueta = document.createElement('label');
            etiqueta.className = 'form-label';
            etiqueta.htmlFor = 'probar_' + nombre;
            etiqueta.textContent = (a.etiquetas && a.etiquetas[nombre]) || nombre.replace(/_/g, ' ');
            var entrada = document.createElement('input');
            entrada.type = 'text';
            entrada.className = 'form-control';
            entrada.id = 'probar_' + nombre;
            entrada.dataset.parametro = nombre;
            grupo.appendChild(etiqueta);
            grupo.appendChild(entrada);
            probar.campos.appendChild(grupo);
        });
        probar.resultado.classList.add('d-none');
        probar.respuesta.classList.add('d-none');
        if (probar.deVerdad) {
            probar.deVerdad.checked = false;
            probar.deVerdadCaja.classList.toggle('d-none', a.tipo !== 'consultar_sistema');
        }
        mostrar(probar.error, '');
        bootstrap.Modal.getOrCreateInstance(document.getElementById('modalProbarAccion')).show();
    }

    probar.boton.addEventListener('click', function () {
        if (!enPrueba) {
            return;
        }
        var valores = {};
        probar.campos.querySelectorAll('[data-parametro]').forEach(function (entrada) {
            valores[entrada.dataset.parametro] = entrada.value;
        });
        probar.boton.disabled = true;
        enviar({action: 'accion_probar', id: enPrueba.id, valores: JSON.stringify(valores),
                de_verdad: probar.deVerdad && probar.deVerdad.checked ? '1' : '0'}).then(function (r) {
            var lista = probar.resultado.querySelector('ul');
            lista.innerHTML = '';
            (r.que_pasaria || []).forEach(function (linea) {
                var item = document.createElement('li');
                item.textContent = linea;
                lista.appendChild(item);
            });
            probar.respuesta.textContent = r.resultado || '';
            probar.respuesta.classList.toggle('d-none', !r.resultado);
            probar.resultado.classList.remove('d-none');
            mostrar(probar.error, '');
        }).catch(function (fallo) {
            mostrar(probar.error, fallo.message);
        }).finally(function () {
            probar.boton.disabled = false;
        });
    });
})();
