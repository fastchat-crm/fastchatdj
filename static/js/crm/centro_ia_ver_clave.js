(function () {
    var SEGUNDOS = 30;
    var reveladas = new WeakMap();

    function partes(caja) {
        return {
            campo: caja.querySelector('.input-group input'),
            ojo: caja.querySelector('[data-cia-ver-ojo]'),
            icono: caja.querySelector('[data-cia-ver-ojo] i'),
            copiar: caja.querySelector('[data-cia-ver-copiar]'),
            estado: caja.querySelector('[data-cia-ver-estado]')
        };
    }

    function avisar(caja, texto, error) {
        var estado = partes(caja).estado;
        estado.textContent = texto;
        estado.classList.toggle('text-danger', !!error);
    }

    function marcarOjo(caja, visible) {
        var p = partes(caja);
        p.icono.className = visible ? 'fa fa-eye-slash' : 'fa fa-eye';
        p.ojo.setAttribute('aria-label', visible ? 'Ocultar clave' : 'Mostrar clave');
        p.ojo.setAttribute('aria-pressed', visible ? 'true' : 'false');
    }

    function soltar(caja) {
        var datos = reveladas.get(caja);
        if (datos) { clearInterval(datos.reloj); }
        reveladas.delete(caja);
        partes(caja).copiar.classList.add('d-none');
    }

    function ocultar(caja) {
        var p = partes(caja);
        var datos = reveladas.get(caja);
        if (datos && p.campo.value === datos.valor) { p.campo.value = ''; }
        soltar(caja);
        p.campo.type = 'password';
        marcarOjo(caja, false);
        avisar(caja, '', false);
    }

    function mostrar(caja, clave) {
        var p = partes(caja);
        var quedan = SEGUNDOS;
        p.campo.value = clave;
        p.campo.type = 'text';
        p.copiar.classList.remove('d-none');
        marcarOjo(caja, true);
        avisar(caja, 'Se oculta en ' + quedan + ' s. Si no la cambias, guardar la conserva.', false);
        var reloj = setInterval(function () {
            quedan -= 1;
            if (quedan <= 0 || !caja.isConnected) { ocultar(caja); return; }
            avisar(caja, 'Se oculta en ' + quedan + ' s. Si no la cambias, guardar la conserva.', false);
        }, 1000);
        reveladas.set(caja, { valor: clave, reloj: reloj });
    }

    function pedir(caja) {
        var p = partes(caja);
        var datos = new FormData();
        datos.append('pk', caja.getAttribute('data-pk'));
        p.ojo.disabled = true;
        fetch(caja.getAttribute('data-url'), {
            method: 'POST', body: datos, credentials: 'same-origin', cache: 'no-store',
            headers: { 'X-CSRFToken': caja.getAttribute('data-csrf'), 'X-Requested-With': 'XMLHttpRequest' }
        }).then(function (r) {
            return r.json().catch(function () { return { error: true }; });
        }).then(function (r) {
            if (r.error || typeof r.clave !== 'string') {
                avisar(caja, r.message || 'No se pudo mostrar la clave.', true);
                return;
            }
            if (caja.isConnected && !p.campo.value) { mostrar(caja, r.clave); }
        }).catch(function () {
            avisar(caja, 'No se pudo contactar al servidor.', true);
        }).then(function () {
            p.ojo.disabled = false;
        });
    }

    function alternar(caja) {
        var p = partes(caja);
        if (reveladas.has(caja) || p.campo.type === 'text') { ocultar(caja); return; }
        if (p.campo.value) {
            p.campo.type = 'text';
            marcarOjo(caja, true);
            return;
        }
        pedir(caja);
    }

    function copiar(caja) {
        var p = partes(caja);
        var valor = p.campo.value;
        if (!valor) { return; }
        var listo = function () { avisar(caja, 'Clave copiada.', false); };
        if (navigator.clipboard && window.isSecureContext) {
            navigator.clipboard.writeText(valor).then(listo, function () { avisar(caja, 'No se pudo copiar.', true); });
            return;
        }
        p.campo.select();
        try { document.execCommand('copy'); listo(); } catch (e) { avisar(caja, 'No se pudo copiar.', true); }
    }

    document.addEventListener('click', function (evento) {
        var ojo = evento.target.closest('[data-cia-ver-ojo]');
        if (ojo) { alternar(ojo.closest('[data-cia-ver-clave]')); return; }
        var boton = evento.target.closest('[data-cia-ver-copiar]');
        if (boton) { copiar(boton.closest('[data-cia-ver-clave]')); }
    });

    document.addEventListener('input', function (evento) {
        var caja = evento.target.closest('[data-cia-ver-clave]');
        if (caja && reveladas.has(caja) && evento.target === partes(caja).campo) {
            soltar(caja);
            avisar(caja, 'Editaste la clave: al guardar se cambia por la que escribiste.', false);
        }
    });

    document.addEventListener('click', function (evento) {
        if (!evento.target.closest('#ciaGuardarKey')) { return; }
        document.querySelectorAll('#ciaFormKey [data-cia-ver-clave]').forEach(function (caja) {
            if (reveladas.has(caja)) { ocultar(caja); }
        });
    }, true);

    document.addEventListener('hidden.bs.modal', function (evento) {
        evento.target.querySelectorAll('[data-cia-ver-clave]').forEach(function (caja) {
            ocultar(caja);
            partes(caja).campo.value = '';
            if (evento.target.id === 'ciaModalKey') {
                var cuerpo = document.getElementById('ciaModalKeyCuerpo');
                if (cuerpo) { cuerpo.textContent = ''; }
            }
        });
    });
})();
