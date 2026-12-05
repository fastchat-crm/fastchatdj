(function () {
    const fuente = document.getElementById('bvDatos');
    if (!fuente) return;
    const datos = JSON.parse(fuente.textContent);
    const lim = datos.limites;
    const textoEstado = {publicado: 'Publicado', borrador: 'Borrador: hay cambios sin publicar', error: 'Con error', sin_publicar: 'Sin publicar'};

    function crear(etiqueta, clase, texto) {
        const nodo = document.createElement(etiqueta);
        if (clase) nodo.className = clase;
        if (texto !== undefined) nodo.textContent = texto;
        return nodo;
    }

    let consecutivo = 0;

    function rotular(entrada, etiqueta) {
        consecutivo += 1;
        entrada.id = 'bvCampo' + consecutivo;
        const rotulo = crear('label', 'form-label bv-rotulo', etiqueta);
        rotulo.htmlFor = entrada.id;
        return rotulo;
    }

    function campo(tipo, nombre, etiqueta, maximo, valor, marcador) {
        const envoltura = crear('div', 'bv-campo');
        const entrada = crear(tipo === 'area' ? 'textarea' : 'input', 'form-control');
        if (tipo === 'area') entrada.rows = 2; else entrada.type = tipo === 'url' ? 'url' : 'text';
        entrada.maxLength = maximo || 2000;
        entrada.value = valor || '';
        entrada.placeholder = marcador || '';
        entrada.dataset.campo = nombre;
        envoltura.append(rotular(entrada, etiqueta), entrada);
        if (maximo) {
            const cuenta = crear('small', 'bv-cuenta', entrada.value.length + '/' + maximo);
            entrada.addEventListener('input', () => { cuenta.textContent = entrada.value.length + '/' + maximo; });
            envoltura.append(cuenta);
        }
        return {envoltura, entrada};
    }

    function filaPregunta(valor) {
        const fila = crear('div', 'bv-fila');
        fila.dataset.tipo = 'preguntas';
        const p = campo('texto', 'pregunta', 'Pregunta', lim.pregunta, valor.pregunta, 'Ej: ¿Cuánto cuesta?');
        const r = campo('area', 'respuesta', 'Respuesta', lim.respuesta, valor.respuesta, 'Lo que le respondemos');
        const b = campo('texto', 'boton_titulo', 'Texto del botón', lim.boton, valor.boton_titulo, 'Ej: Ver precios');
        const u = campo('url', 'boton_url', 'Dirección del botón', 0, valor.boton_url, 'https://tuempresa.com/precios');
        const grupo = crear('fieldset', 'bv-grupo');
        const leyenda = crear('legend', 'bv-leyenda', 'Botón de enlace (opcional)');
        const campos = crear('div', 'bv-grupo-campos');
        campos.append(b.envoltura, u.envoltura);
        grupo.append(leyenda, campos);
        fila.append(p.envoltura, r.envoltura, grupo);
        return fila;
    }

    function filaMenu(valor) {
        const fila = crear('div', 'bv-fila');
        fila.dataset.tipo = 'menu';
        const t = campo('texto', 'titulo', 'Título', lim.titulo, valor.titulo, 'Ej: Precios');
        const selector = crear('select', 'form-select');
        selector.dataset.campo = 'tipo';
        const que = crear('div', 'bv-campo');
        que.append(rotular(selector, 'Qué hace'), selector);
        [['enlace', 'Abre un enlace'], ['texto', 'Responde con un texto']].forEach(([v, n]) => {
            const o = crear('option', '', n);
            o.value = v;
            selector.append(o);
        });
        selector.value = valor.tipo || 'enlace';
        const u = campo('url', 'url', 'Dirección', 0, valor.url, 'https://tuempresa.com');
        const r = campo('area', 'respuesta', 'Respuesta', lim.respuesta, valor.respuesta, 'Lo que le respondemos');
        const alternar = () => {
            u.envoltura.classList.toggle('d-none', selector.value !== 'enlace');
            r.envoltura.classList.toggle('d-none', selector.value !== 'texto');
        };
        selector.addEventListener('change', alternar);
        alternar();
        fila.append(t.envoltura, que, u.envoltura, r.envoltura);
        return fila;
    }

    function datosDe(fila) {
        const fila_datos = {};
        fila.querySelectorAll('[data-campo]').forEach(e => { fila_datos[e.dataset.campo] = e.value; });
        return fila_datos;
    }

    function leer(lista) {
        return Array.from(lista.querySelectorAll('.bv-fila')).map(datosDe);
    }

    function pintarVista(tarjeta) {
        const vista = tarjeta.querySelector('[data-vista]');
        const filasPreguntas = Array.from(tarjeta.querySelectorAll('[data-lista=preguntas] .bv-fila')).filter(fila => datosDe(fila).pregunta.trim());
        const menu = leer(tarjeta.querySelector('[data-lista=menu]')).filter(f => f.titulo.trim());
        const nodos = [];
        const cabecera = crear('div', 'bv-vista-cabecera', 'Chat nuevo con la cuenta');
        nodos.push(cabecera);
        if (filasPreguntas.length) {
            const contenedor = crear('div', 'bv-vista-preguntas');
            const activa = filasPreguntas.includes(tarjeta.bvActiva) ? tarjeta.bvActiva : null;
            filasPreguntas.forEach(fila => {
                const pildora = crear('button', 'bv-vista-pildora' + (fila === activa ? ' bv-vista-pildora-activa' : ''), datosDe(fila).pregunta.trim());
                pildora.type = 'button';
                pildora.setAttribute('aria-pressed', fila === activa ? 'true' : 'false');
                pildora.addEventListener('click', () => { tarjeta.bvActiva = fila === activa ? null : fila; pintarVista(tarjeta); });
                contenedor.append(pildora);
            });
            const elegida = activa ? datosDe(activa) : null;
            if (elegida && elegida.respuesta.trim()) {
                const burbuja = crear('div', 'bv-vista-respuesta', elegida.respuesta.trim());
                if (elegida.boton_titulo.trim()) burbuja.append(crear('span', 'bv-vista-boton', elegida.boton_titulo.trim()));
                contenedor.append(burbuja);
            } else if (!activa) {
                contenedor.append(crear('small', 'bv-vista-pista', 'Toca una pregunta para ver su respuesta.'));
            }
            nodos.push(contenedor);
        } else {
            nodos.push(crear('div', 'bv-vista-vacia', 'Aún no hay preguntas de arranque.'));
        }
        if (menu.length) {
            const barra = crear('div', 'bv-vista-menu');
            menu.forEach(f => barra.append(crear('span', 'bv-vista-opcion', f.titulo.trim())));
            nodos.push(barra);
        }
        vista.replaceChildren(...nodos);
    }

    function mostrarEstado(tarjeta, estado) {
        tarjeta.dataset.estadoServidor = estado;
        const insignia = tarjeta.querySelector('[data-estado]');
        insignia.className = 'badge bv-estado bv-estado-' + estado;
        insignia.textContent = textoEstado[estado] || '';
    }

    function mostrarMensaje(tarjeta, texto, error) {
        const caja = tarjeta.querySelector('[data-mensaje]');
        caja.textContent = texto || '';
        caja.classList.toggle('text-danger', !!error);
        const alerta = tarjeta.querySelector('[data-error]');
        alerta.classList.toggle('d-none', !error);
        alerta.textContent = error ? texto : '';
    }

    function hayFilas(tarjeta) {
        return leer(tarjeta.querySelector('[data-lista=preguntas]')).some(f => f.pregunta.trim() || f.respuesta.trim())
            || leer(tarjeta.querySelector('[data-lista=menu]')).some(f => f.titulo.trim());
    }

    function sincronizarAcciones(tarjeta) {
        tarjeta.querySelector('[data-accion=publicar]').disabled = !hayFilas(tarjeta);
        tarjeta.querySelector('[data-accion=vaciar]').disabled = tarjeta.dataset.estadoServidor === 'sin_publicar';
    }

    function marcarCambio(tarjeta) {
        const insignia = tarjeta.querySelector('[data-estado]');
        if (tarjeta.dataset.estadoServidor === 'publicado' && insignia.classList.contains('bv-estado-publicado')) {
            insignia.className = 'badge bv-estado bv-estado-borrador';
            insignia.textContent = textoEstado.borrador;
        }
        sincronizarAcciones(tarjeta);
    }

    function citar(lista) {
        return lista.slice(0, 4).map(t => '«' + t + '»').join(', ');
    }

    function lineasPublicar(tarjeta, cuenta) {
        const preguntas = leer(tarjeta.querySelector('[data-lista=preguntas]')).map(f => f.pregunta.trim()).filter(Boolean);
        const menu = leer(tarjeta.querySelector('[data-lista=menu]')).map(f => f.titulo.trim()).filter(Boolean);
        const lineas = [];
        if (preguntas.length) {
            lineas.push('Quien abra un chat nuevo con ' + cuenta + ' verá estas preguntas: ' + citar(preguntas) + '.');
            lineas.push('Al tocar una, le respondemos con el texto que escribiste.');
        }
        if (menu.length) lineas.push('Abajo del chat verá el menú fijo: ' + citar(menu) + '.');
        lineas.push('Los chats que ya están abiertos no ven el cambio hasta que se vuelvan a abrir. No se muestra en Instagram de escritorio.');
        return lineas;
    }

    async function enviar(tarjeta, cuenta, accion) {
        const csrf = document.querySelector('[name=csrfmiddlewaretoken]');
        const fd = new FormData();
        fd.append('action', 'bienvenida_' + accion);
        fd.append('sesion_id', cuenta.id);
        fd.append('preguntas', JSON.stringify(leer(tarjeta.querySelector('[data-lista=preguntas]'))));
        fd.append('menu', JSON.stringify(leer(tarjeta.querySelector('[data-lista=menu]'))));
        fd.append('csrfmiddlewaretoken', csrf ? csrf.value : '');
        if (accion === 'publicar') {
            const aceptado = await window.pedirAceptacionRA(lineasPublicar(tarjeta, cuenta.cuenta), false, {
                titulo: 'Antes de publicar', boton: 'Publicar', icono: 'fa fa-bolt',
                casilla: 'Entiendo que esto cambiará lo que ven las personas al abrir un chat nuevo.'});
            if (!aceptado) return;
            fd.append('acepto', '1');
        }
        if (accion === 'vaciar') {
            const aceptado = await window.pedirAceptacionRA([
                'Se borran las preguntas de arranque y el menú fijo de ' + cuenta.cuenta + ', también el borrador.',
                'Si ya estaban publicados, se quitan de Instagram ahora mismo.',
                'Los chats que ya están abiertos los siguen viendo hasta que se vuelvan a abrir; al tocarlos ya no se responde nada.'
            ], false, {titulo: 'Antes de vaciar', boton: 'Vaciar', icono: 'fa fa-trash', peligro: true,
                casilla: 'Entiendo que esto quita el menú de bienvenida de esta cuenta.'});
            if (!aceptado) return;
            fd.append('acepto', '1');
        }
        const botones = tarjeta.querySelectorAll('[data-accion]');
        botones.forEach(b => { b.disabled = true; });
        try {
            const r = await fetch(location.pathname + location.search, {method: 'POST', body: fd, headers: {'X-Requested-With': 'XMLHttpRequest'}});
            const j = await r.json();
            mostrarMensaje(tarjeta, j.message || '', j.error);
            if (j.estado) mostrarEstado(tarjeta, j.estado);
            if (!j.error && accion === 'vaciar') {
                tarjeta.querySelector('[data-lista=preguntas]').replaceChildren();
                tarjeta.querySelector('[data-lista=menu]').replaceChildren();
                pintarVista(tarjeta);
            }
        } catch (e) {
            mostrarMensaje(tarjeta, 'No pudimos conectar con el servidor. Inténtalo de nuevo.', true);
        } finally {
            botones.forEach(b => { b.disabled = false; });
            sincronizarLimites(tarjeta);
            sincronizarAcciones(tarjeta);
        }
    }

    function sincronizarLimites(tarjeta) {
        [['preguntas', lim.preguntas], ['menu', lim.menu]].forEach(([nombre, maximo]) => {
            const lleno = tarjeta.querySelector('[data-lista=' + nombre + ']').children.length >= maximo;
            tarjeta.querySelector('[data-agregar=' + nombre + ']').disabled = lleno;
        });
    }

    function agregar(tarjeta, nombre, valor) {
        const lista = tarjeta.querySelector('[data-lista=' + nombre + ']');
        const fila = nombre === 'preguntas' ? filaPregunta(valor || {}) : filaMenu(valor || {});
        const quitar = crear('button', 'btn btn-light btn-sm bv-quitar');
        quitar.type = 'button';
        quitar.setAttribute('aria-label', 'Quitar');
        const icono = crear('i', 'fa fa-xmark');
        icono.setAttribute('aria-hidden', 'true');
        quitar.append(icono);
        quitar.addEventListener('click', () => { fila.remove(); pintarVista(tarjeta); sincronizarLimites(tarjeta); marcarCambio(tarjeta); });
        fila.append(quitar);
        fila.addEventListener('input', () => { pintarVista(tarjeta); marcarCambio(tarjeta); });
        fila.addEventListener('change', () => pintarVista(tarjeta));
        if (nombre === 'preguntas') {
            fila.addEventListener('focusin', () => {
                if (tarjeta.bvActiva !== fila) { tarjeta.bvActiva = fila; pintarVista(tarjeta); }
            });
        }
        lista.append(fila);
        pintarVista(tarjeta);
        sincronizarLimites(tarjeta);
        return fila;
    }

    datos.cuentas.forEach(cuenta => {
        const tarjeta = document.querySelector('.bv[data-cuenta="' + cuenta.id + '"]');
        if (!tarjeta) return;
        cuenta.preguntas.forEach(p => agregar(tarjeta, 'preguntas', p));
        cuenta.menu.forEach(m => agregar(tarjeta, 'menu', m));
        tarjeta.dataset.estadoServidor = cuenta.estado;
        tarjeta.querySelectorAll('[data-agregar]').forEach(b => b.addEventListener('click', () => { agregar(tarjeta, b.dataset.agregar); marcarCambio(tarjeta); }));
        tarjeta.querySelectorAll('[data-accion]').forEach(b => b.addEventListener('click', () => enviar(tarjeta, cuenta, b.dataset.accion)));
        pintarVista(tarjeta);
        sincronizarLimites(tarjeta);
        sincronizarAcciones(tarjeta);
    });
})();
