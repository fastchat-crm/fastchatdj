(function () {
    function partes(caja) {
        return {
            ojo: caja.querySelector('[data-cia-ver-ojo]'),
            icono: caja.querySelector('[data-cia-ver-ojo] i'),
            vista: caja.querySelector('[data-cia-ver-caja]'),
            valor: caja.querySelector('[data-cia-ver-valor]'),
            copiar: caja.querySelector('[data-cia-ver-copiar]'),
            estado: caja.querySelector('[data-cia-ver-estado]')
        };
    }

    function ocultar(caja) {
        var p = partes(caja);
        p.valor.value = '';
        p.vista.classList.add('d-none');
        p.icono.className = 'fa fa-eye';
        p.ojo.setAttribute('aria-label', 'Mostrar clave');
        p.ojo.setAttribute('aria-pressed', 'false');
        p.estado.textContent = '';
        p.estado.classList.remove('text-danger');
    }

    function mostrar(caja, clave) {
        var p = partes(caja);
        p.valor.value = clave;
        p.vista.classList.remove('d-none');
        p.icono.className = 'fa fa-eye-slash';
        p.ojo.setAttribute('aria-label', 'Ocultar clave');
        p.ojo.setAttribute('aria-pressed', 'true');
        p.estado.textContent = '';
    }

    function avisar(caja, texto, error) {
        var estado = partes(caja).estado;
        estado.textContent = texto;
        estado.classList.toggle('text-danger', !!error);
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
            if (caja.isConnected) { mostrar(caja, r.clave); }
        }).catch(function () {
            avisar(caja, 'No se pudo contactar al servidor.', true);
        }).then(function () {
            p.ojo.disabled = false;
        });
    }

    document.addEventListener('click', function (evento) {
        var ojo = evento.target.closest('[data-cia-ver-ojo]');
        if (ojo) {
            var caja = ojo.closest('[data-cia-ver-clave]');
            if (ojo.getAttribute('aria-pressed') === 'true') { ocultar(caja); } else { pedir(caja); }
            return;
        }
        var copiar = evento.target.closest('[data-cia-ver-copiar]');
        if (copiar) {
            var contenedor = copiar.closest('[data-cia-ver-clave]');
            var valor = partes(contenedor).valor.value;
            if (!valor) { return; }
            var listo = function () { avisar(contenedor, 'Clave copiada.', false); };
            if (navigator.clipboard && window.isSecureContext) {
                navigator.clipboard.writeText(valor).then(listo, function () { avisar(contenedor, 'No se pudo copiar.', true); });
            } else {
                var campo = partes(contenedor).valor;
                campo.select();
                try { document.execCommand('copy'); listo(); } catch (e) { avisar(contenedor, 'No se pudo copiar.', true); }
            }
        }
    });

    document.addEventListener('hidden.bs.modal', function (evento) {
        evento.target.querySelectorAll('[data-cia-ver-clave]').forEach(function (caja) {
            ocultar(caja);
            if (evento.target.id === 'ciaModalKey') {
                var cuerpo = document.getElementById('ciaModalKeyCuerpo');
                if (cuerpo) { cuerpo.textContent = ''; }
            }
        });
    });
})();
