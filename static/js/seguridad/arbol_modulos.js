(function () {
    var buscador = document.getElementById('am-buscar');
    var sinResultados = document.getElementById('am-sin-resultados');
    if (!buscador) return;

    if (window.matchMedia && window.matchMedia('(max-width: 767.98px)').matches) {
        document.querySelectorAll('.am-grupo-perfil').forEach(function (grupo) {
            grupo.open = false;
        });
    }

    function filtrar() {
        var texto = buscador.value.trim().toLowerCase();
        var algunaVisible = false;
        document.querySelectorAll('.am-grupo').forEach(function (grupo) {
            var filas = grupo.querySelectorAll('.am-fila[data-buscar]');
            var nombre = (grupo.querySelector('.am-grupo-nombre') || {}).textContent || '';
            var grupoCoincide = texto && nombre.toLowerCase().indexOf(texto) !== -1;
            var visibles = 0;
            filas.forEach(function (fila) {
                var coincide = !texto || grupoCoincide || fila.getAttribute('data-buscar').indexOf(texto) !== -1;
                fila.hidden = !coincide;
                if (coincide) visibles++;
            });
            var mostrar = !texto || grupoCoincide || visibles > 0;
            grupo.hidden = !mostrar;
            if (texto && mostrar) grupo.open = true;
            if (mostrar && grupo.closest('.tab-pane.active')) algunaVisible = true;
        });
        if (sinResultados) sinResultados.hidden = !texto || algunaVisible;
    }

    buscador.addEventListener('input', filtrar);
    document.querySelectorAll('.am-pestanas [data-bs-toggle="tab"]').forEach(function (boton) {
        boton.addEventListener('shown.bs.tab', filtrar);
    });
})();

(function () {
    var fuente = document.getElementById('am-secciones');
    var modalEl = document.getElementById('am-modal-mover');
    var form = document.getElementById('am-form-mover');
    if (!fuente || !modalEl || !form || !window.bootstrap) return;

    var secciones = [];
    try {
        secciones = JSON.parse(fuente.textContent) || [];
    } catch (e) {
        return;
    }
    var porId = {};
    var modulos = {};
    secciones.forEach(function (seccion) {
        porId[seccion.id] = seccion;
        seccion.modulos.forEach(function (m) {
            if (!modulos[m.id]) modulos[m.id] = { id: m.id, nombre: m.nombre, nombreBase: m.nombre_base || '', orden: m.orden, secciones: [] };
            modulos[m.id].secciones.push(seccion.id);
        });
    });

    var modal = bootstrap.Modal.getOrCreateInstance(modalEl);
    var selSeccion = document.getElementById('am-mover-seccion');
    var selPosicion = document.getElementById('am-mover-posicion');
    var lista = document.getElementById('am-mover-pasara');
    var datos = document.getElementById('am-mover-datos');
    var aplicar = document.getElementById('am-mover-aplicar');
    var actual = null;
    var cambios = [];

    secciones.forEach(function (seccion) {
        var opcion = document.createElement('option');
        opcion.value = seccion.id;
        opcion.textContent = seccion.nombre;
        selSeccion.appendChild(opcion);
    });

    function nombresDe(ids) {
        return ids.map(function (id) { return porId[id].nombre; }).join(', ');
    }

    function etiqueta(m) {
        return m.nombreBase ? m.nombre + ' (en la base: ' + m.nombreBase + ')' : m.nombre;
    }

    function lugarActual(seccionId) {
        return porId[seccionId].modulos.map(function (m) { return m.id; }).indexOf(actual.id);
    }

    function otros(seccionId) {
        return porId[seccionId].modulos.filter(function (m) { return m.id !== actual.id; });
    }

    function llenarPosiciones(antesDe) {
        var seccionId = Number(selSeccion.value);
        var resto = otros(seccionId);
        selPosicion.innerHTML = '';
        var primera = document.createElement('option');
        primera.value = 0;
        primera.textContent = 'Al principio';
        selPosicion.appendChild(primera);
        var repetidos = {};
        resto.forEach(function (m) { repetidos[m.nombre] = (repetidos[m.nombre] || 0) + 1; });
        resto.forEach(function (m, i) {
            var opcion = document.createElement('option');
            opcion.value = i + 1;
            opcion.textContent = 'Después de ' + m.nombre + (repetidos[m.nombre] > 1 && m.url ? ' (' + m.url + ')' : '');
            selPosicion.appendChild(opcion);
        });
        var posicion = resto.length;
        var propia = lugarActual(seccionId);
        if (antesDe) {
            var i = resto.map(function (m) { return m.id; }).indexOf(antesDe);
            if (i !== -1) posicion = i;
        } else if (propia !== -1) {
            posicion = propia;
        }
        selPosicion.value = posicion;
    }

    function agregar(texto) {
        var li = document.createElement('li');
        li.textContent = texto;
        lista.appendChild(li);
    }

    function ordenado(lista, valor) {
        for (var i = 1; i < lista.length; i++) {
            var a = lista[i - 1].id === actual.id ? valor : lista[i - 1].orden;
            var b = lista[i].id === actual.id ? valor : lista[i].orden;
            if (a > b || (a === b && lista[i - 1].id > lista[i].id)) return false;
        }
        return true;
    }

    function calcular() {
        var seccionId = Number(selSeccion.value);
        var seccion = porId[seccionId];
        var resto = otros(seccionId);
        var posicion = Number(selPosicion.value);
        var nueva = resto.slice(0, posicion).concat([actual], resto.slice(posicion));
        var origen = actual.secciones;
        var mismaSeccion = origen.length === 1 && origen[0] === seccionId;
        cambios = [];
        lista.innerHTML = '';
        if (mismaSeccion && lugarActual(seccionId) === posicion) {
            agregar('No cambia nada: elige otra sección u otra posición.');
            aplicar.disabled = true;
            return;
        }
        var anterior = nueva[posicion - 1];
        var siguiente = nueva[posicion + 1];
        var candidatos = [actual.orden];
        if (anterior) candidatos.push(anterior.orden, anterior.orden + 1);
        if (siguiente) candidatos.push(siguiente.orden, siguiente.orden - 1);
        if (anterior && siguiente) candidatos.push(Math.floor((anterior.orden + siguiente.orden) / 2));
        var valor = null;
        candidatos.some(function (c) {
            if (c >= 0 && ordenado(nueva, c)) { valor = c; return true; }
            return false;
        });
        var renumerados = [];
        if (valor !== null) {
            cambios.push({ pk_destino: seccionId, pk_modulo: actual.id, orden: valor });
        } else {
            nueva.forEach(function (m, i) {
                var info = modulos[m.id];
                if (m.id === actual.id) {
                    cambios.push({ pk_destino: seccionId, pk_modulo: m.id, orden: i });
                } else if (info.orden !== i && info.secciones.length === 1) {
                    cambios.push({ pk_destino: seccionId, pk_modulo: m.id, orden: i });
                    renumerados.push(info.nombre);
                }
            });
        }
        if (mismaSeccion) {
            agregar('«' + actual.nombre + '» cambia de lugar dentro de ' + seccion.nombre + '.');
        } else {
            agregar('«' + actual.nombre + '» pasa de ' + (origen.length ? nombresDe(origen) : 'ninguna sección') + ' a ' + seccion.nombre + '.');
            var sale = origen.filter(function (id) { return id !== seccionId; });
            if (sale.length > 1) agregar('Sale de ' + nombresDe(sale) + ' y queda solo en ' + seccion.nombre + '.');
        }
        agregar('Queda en la posición ' + (posicion + 1) + ' de ' + nueva.length + ' de ' + seccion.nombre
            + (anterior ? ', después de «' + anterior.nombre + '».' : ', al principio.'));
        if (renumerados.length) {
            agregar('Para que el orden guardado siga el del árbol, también cambia el orden guardado de '
                + renumerados.length + (renumerados.length === 1 ? ' módulo: ' : ' módulos: ') + renumerados.join(', ') + '.');
        }
        aplicar.disabled = false;
    }

    function abrir(moduloId, destinoId, antesDe) {
        actual = modulos[moduloId];
        if (!actual) return;
        document.getElementById('am-mover-nombre').textContent = etiqueta(actual);
        var hoy = actual.secciones.length === 1
            ? actual.secciones[0] && porId[actual.secciones[0]].nombre + ', posición ' + (lugarActual(actual.secciones[0]) + 1) + ' de ' + porId[actual.secciones[0]].modulos.length
            : nombresDe(actual.secciones);
        document.getElementById('am-mover-actual').textContent = 'Hoy está en: ' + hoy + '.';
        selSeccion.value = destinoId && porId[destinoId] ? destinoId : actual.secciones[0];
        llenarPosiciones(antesDe);
        calcular();
        modal.show();
    }

    selSeccion.addEventListener('change', function () { llenarPosiciones(null); calcular(); });
    selPosicion.addEventListener('change', calcular);

    form.addEventListener('submit', function (evento) {
        if (!cambios.length) {
            evento.preventDefault();
            return;
        }
        datos.innerHTML = '';
        cambios.forEach(function (cambio) {
            var campo = document.createElement('input');
            campo.type = 'hidden';
            campo.name = 'c_modulos';
            campo.value = JSON.stringify(cambio);
            datos.appendChild(campo);
        });
        aplicar.disabled = true;
    });

    document.querySelectorAll('.am-mover').forEach(function (boton) {
        var id = Number(boton.getAttribute('data-modulo'));
        if (!modulos[id]) return;
        boton.hidden = false;
        boton.addEventListener('click', function () { abrir(id, null, null); });
    });

    var escritorio = window.matchMedia && window.matchMedia('(min-width: 768px) and (pointer: fine)').matches;
    if (!escritorio) return;
    var arrastrado = null;

    function limpiar() {
        document.querySelectorAll('.am-soltar').forEach(function (el) { el.classList.remove('am-soltar'); });
    }

    document.querySelectorAll('.am-grupo[data-seccion]').forEach(function (grupo) {
        var seccionId = Number(grupo.getAttribute('data-seccion'));
        if (!porId[seccionId]) return;
        grupo.querySelectorAll('.am-fila[data-modulo]').forEach(function (fila) {
            var id = Number(fila.getAttribute('data-modulo'));
            if (!modulos[id]) return;
            fila.draggable = true;
            fila.classList.add('am-arrastrable');
            fila.addEventListener('dragstart', function (evento) {
                arrastrado = id;
                evento.dataTransfer.effectAllowed = 'move';
                evento.dataTransfer.setData('text/plain', String(id));
            });
            fila.addEventListener('dragend', function () { arrastrado = null; limpiar(); });
        });
        grupo.addEventListener('dragover', function (evento) {
            if (!arrastrado) return;
            evento.preventDefault();
            limpiar();
            var fila = evento.target.closest('.am-fila[data-modulo]');
            (fila && grupo.contains(fila) ? fila : grupo).classList.add('am-soltar');
        });
        grupo.addEventListener('dragleave', function (evento) {
            if (!grupo.contains(evento.relatedTarget)) limpiar();
        });
        grupo.addEventListener('drop', function (evento) {
            if (!arrastrado) return;
            evento.preventDefault();
            var fila = evento.target.closest('.am-fila[data-modulo]');
            var antesDe = fila && grupo.contains(fila) ? Number(fila.getAttribute('data-modulo')) : null;
            var id = arrastrado;
            arrastrado = null;
            limpiar();
            if (antesDe === id) return;
            abrir(id, seccionId, antesDe);
        });
    });
})();
