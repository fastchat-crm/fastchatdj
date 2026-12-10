(function () {
    var huella = '';
    var cambio = false;

    function seccion(el) { return el.closest('#ciaUsarPara'); }

    function avisar(caja, texto, error) {
        var aviso = caja.querySelector('[data-cia-usar-aviso]');
        aviso.textContent = texto;
        aviso.classList.toggle('text-danger', !!error);
    }

    function bloquear(caja, si) {
        caja.querySelectorAll('[data-cia-usar-fila] input, [data-cia-usar-fila] select').forEach(function (el) {
            if (si) {
                el.setAttribute('data-cia-usar-estaba', el.disabled ? '1' : '');
                el.disabled = true;
            } else if (el.hasAttribute('data-cia-usar-estaba')) {
                el.disabled = el.getAttribute('data-cia-usar-estaba') === '1';
                el.removeAttribute('data-cia-usar-estaba');
            }
        });
    }

    function mostrarModelo(fila) {
        var marcada = fila.querySelector('[data-cia-usar-switch]').checked;
        fila.querySelector('[data-cia-usar-caja-modelo]').classList.toggle('d-none', !marcada);
    }

    function restaurar(caja) {
        caja.querySelectorAll('[data-cia-usar-switch]').forEach(function (el) { el.checked = el.defaultChecked; });
        caja.querySelectorAll('[data-cia-usar-fila]').forEach(mostrarModelo);
        caja.querySelectorAll('[data-cia-usar-modelo]').forEach(function (el) {
            var original = Array.prototype.find.call(el.options, function (o) { return o.defaultSelected; });
            el.value = original ? original.value : (el.options[0] ? el.options[0].value : '');
        });
    }

    function cerrar(caja) {
        huella = '';
        caja.querySelector('[data-cia-usar-confirmar]').classList.add('d-none');
        caja.querySelector('[data-cia-usar-resumen]').textContent = '';
        restaurar(caja);
        bloquear(caja, false);
    }

    function enviar(caja, datos) {
        var cuerpo = new FormData();
        Object.keys(datos).forEach(function (k) { cuerpo.append(k, datos[k]); });
        cuerpo.append('csrfmiddlewaretoken', caja.getAttribute('data-csrf'));
        return fetch(caja.getAttribute('data-url'), {
            method: 'POST', body: cuerpo, credentials: 'same-origin',
            headers: { 'X-Requested-With': 'XMLHttpRequest' }
        }).then(function (r) {
            return r.json().catch(function () { return { error: true }; });
        }).catch(function () {
            return { error: true, message: 'No se pudo contactar al servidor.' };
        });
    }

    function simular(fila, encender) {
        var caja = seccion(fila);
        var modelo = fila.querySelector('[data-cia-usar-modelo]').value;
        bloquear(caja, true);
        avisar(caja, '', false);
        enviar(caja, {
            action: 'simular_usar_para', pk: caja.getAttribute('data-pk'), funcion: fila.getAttribute('data-funcion'),
            modelo: modelo, encender: encender ? '1' : ''
        }).then(function (r) {
            if (r.error) {
                cerrar(caja);
                avisar(caja, r.message || 'No se pudo revisar el cambio.', true);
                return;
            }
            huella = r.huella;
            caja.querySelector('[data-cia-usar-titulo]').textContent = r.titulo;
            $(caja.querySelector('[data-cia-usar-resumen]')).html(r.html);
            caja.querySelector('[data-cia-usar-confirmar]').classList.remove('d-none');
        });
    }

    function aceptar(caja) {
        var boton = caja.querySelector('[data-cia-usar-aceptar]');
        boton.disabled = true;
        enviar(caja, { action: 'confirmar_usar_para', huella: huella }).then(function (r) {
            boton.disabled = false;
            if (r.error) {
                cerrar(caja);
                avisar(caja, r.message || 'No se pudo aplicar el cambio.', true);
                return;
            }
            cambio = true;
            $(caja).replaceWith(r.html);
        });
    }

    document.addEventListener('change', function (evento) {
        var el = evento.target;
        var fila = el.closest('[data-cia-usar-fila]');
        if (!fila) { return; }
        if (el.matches('[data-cia-usar-switch]')) {
            mostrarModelo(fila);
            simular(fila, el.checked);
        } else if (el.matches('[data-cia-usar-modelo]') && fila.querySelector('[data-cia-usar-switch]').checked) {
            simular(fila, true);
        }
    });

    document.addEventListener('click', function (evento) {
        var caja = evento.target.closest('#ciaUsarPara');
        if (!caja) { return; }
        if (evento.target.closest('[data-cia-usar-cancelar]')) { cerrar(caja); }
        if (evento.target.closest('[data-cia-usar-aceptar]') && huella) { aceptar(caja); }
    });

    document.addEventListener('hidden.bs.modal', function (evento) {
        if (evento.target.id === 'ciaModalKey' && cambio) { location.reload(); }
    });
})();
