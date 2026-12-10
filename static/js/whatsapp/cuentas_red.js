(function () {
    function csrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        if (campo) return campo.value;
        var galleta = document.cookie.split('; ').filter(function (c) { return c.indexOf('csrftoken=') === 0; })[0];
        return galleta ? decodeURIComponent(galleta.split('=')[1]) : '';
    }

    function escHtml(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
        });
    }

    function pasosHtml(diag) {
        var html = '<div class="diag-wrap"><p class="diag-resumen">' + escHtml(diag.resumen) + '</p><ul class="diag-steps">';
        (diag.pasos || []).forEach(function (p) {
            var cuerpo = '<div class="diag-label">' + escHtml(p.label) + '</div>';
            if (p.detalle) cuerpo += '<div class="diag-detalle">' + escHtml(p.detalle) + '</div>';
            if (p.solucion && !p.ok) cuerpo += '<div class="diag-sol"><i class="fa fa-lightbulb"></i> ' + escHtml(p.solucion) + '</div>';
            html += '<li class="diag-step ' + (p.ok ? 'diag-ok' : 'diag-fail') + '"><span class="diag-ico"><i class="fa '
                + (p.ok ? 'fa-circle-check' : 'fa-circle-xmark') + '"></i></span><div class="diag-body">' + cuerpo + '</div></li>';
        });
        return html + '</ul></div>';
    }

    function aviso(texto) {
        if (typeof mensajeWarning === 'function') mensajeWarning(texto);
        else Swal.fire({title: texto, type: 'warning'});
    }

    function confirmar(boton, accion) {
        var texto = boton.getAttribute('data-confirmar');
        if (!texto) return accion();
        var opciones = {title: texto, type: 'warning', showCancelButton: true, confirmButtonText: 'Sí, continuar',
            cancelButtonText: 'Cancelar'};
        if (boton.classList.contains('kebab-danger')) {
            opciones.confirmButtonColor = '#dc2626';
        }
        Swal.fire(opciones).then(function (res) { if (res.value) accion(); });
    }

    function enviarJson(boton) {
        var datos = new FormData();
        datos.append('action', boton.getAttribute('data-red-accion'));
        datos.append('pk', boton.getAttribute('data-id'));
        datos.append('csrfmiddlewaretoken', csrf());
        boton.disabled = true;
        fetch(boton.getAttribute('data-red-url'), {method: 'POST', body: datos, credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}})
            .then(function (r) { return r.json(); })
            .then(function (j) {
                boton.disabled = false;
                if (j.error) return aviso(j.message || 'No se pudo completar la acción.');
                if (j.diagnostico) {
                    return Swal.fire({title: j.diagnostico.ok ? 'Conexión correcta' : 'Diagnóstico de conexión',
                        html: pasosHtml(j.diagnostico), type: j.diagnostico.ok ? 'success' : 'warning', width: 560,
                        confirmButtonText: 'Cerrar'});
                }
                if (j.message) Swal.fire({title: j.message, type: 'success', timer: 1800, showConfirmButton: false});
                setTimeout(function () { location.reload(); }, 900);
            })
            .catch(function () {
                boton.disabled = false;
                aviso('No se pudo completar la acción. Vuelve a intentarlo.');
            });
    }

    function enviarFormulario(boton) {
        var formulario = document.createElement('form');
        formulario.method = 'post';
        formulario.action = boton.getAttribute('data-red-url');
        [['csrfmiddlewaretoken', csrf()], ['action', boton.getAttribute('data-red-form')],
            ['cuenta', boton.getAttribute('data-id')]].forEach(function (par) {
            var campo = document.createElement('input');
            campo.type = 'hidden';
            campo.name = par[0];
            campo.value = par[1];
            formulario.appendChild(campo);
        });
        document.body.appendChild(formulario);
        boton.disabled = true;
        formulario.submit();
    }

    var CANAL_VENTANA = 'fc-conectar-red';
    var ventanasAbiertas = {};
    var yendo = false;

    function destinoValido(destino) {
        destino = String(destino || '');
        return destino.charAt(0) === '/' && destino.charAt(1) !== '/' && destino.indexOf('\\') === -1 ? destino : '';
    }

    function alVolverDeLaVentana(datos, responder) {
        if (!datos || datos.tipo !== 'fc-conectar-red' || !ventanasAbiertas[datos.ventana]) return;
        var destino = destinoValido(datos.destino);
        if (!destino) return;
        responder({tipo: 'fc-conectar-red-recibido', ventana: datos.ventana});
        if (yendo) return;
        yendo = true;
        window.location.assign(destino);
    }

    var canalVentana = null;
    try {
        canalVentana = new BroadcastChannel(CANAL_VENTANA);
        canalVentana.onmessage = function (e) {
            alVolverDeLaVentana(e.data, function (recibo) { canalVentana.postMessage(recibo); });
        };
    } catch (e) {
        canalVentana = null;
    }
    window.addEventListener('message', function (e) {
        if (e.origin !== window.location.origin) return;
        alVolverDeLaVentana(e.data, function (recibo) {
            if (e.source) e.source.postMessage(recibo, window.location.origin);
        });
    });

    function abrirEnVentana(enlace) {
        var href = enlace.getAttribute('href') || '';
        if (!destinoValido(href)) return false;
        var id = (Math.random().toString(36) + Math.random().toString(36)).replace(/[^a-z0-9]/g, '').slice(0, 16);
        if (id.length < 6) return false;
        var ancho = Math.min(620, window.screen.availWidth || 620);
        var alto = Math.min(760, window.screen.availHeight || 760);
        var x = (window.screenX !== undefined ? window.screenX : window.screenLeft) || 0;
        var y = (window.screenY !== undefined ? window.screenY : window.screenTop) || 0;
        var izquierda = Math.max(0, Math.round(x + ((window.outerWidth || ancho) - ancho) / 2));
        var arriba = Math.max(0, Math.round(y + ((window.outerHeight || alto) - alto) / 2));
        var url = href + (href.indexOf('?') === -1 ? '?' : '&') + 'ventana=' + id;
        var ventana = null;
        try {
            ventana = window.open(url, 'fc_conectar_' + id, 'popup=yes,width=' + ancho + ',height=' + alto
                + ',left=' + izquierda + ',top=' + arriba);
        } catch (e) {
            ventana = null;
        }
        if (!ventana) return false;
        ventanasAbiertas[id] = true;
        try { ventana.focus(); } catch (e) {}
        return true;
    }

    document.addEventListener('click', function (e) {
        var conectar = e.target.closest('[data-conectar-red]');
        if (conectar) {
            if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
            if (abrirEnVentana(conectar)) {
                e.preventDefault();
                return;
            }
            if (conectar.getAttribute('data-enviado')) {
                e.preventDefault();
                return;
            }
            conectar.setAttribute('data-enviado', '1');
            conectar.classList.add('disabled');
            conectar.setAttribute('aria-disabled', 'true');
            return;
        }
        var json = e.target.closest('[data-red-accion]');
        if (json) {
            e.preventDefault();
            confirmar(json, function () { enviarJson(json); });
            return;
        }
        var form = e.target.closest('[data-red-form]');
        if (form) {
            e.preventDefault();
            confirmar(form, function () { enviarFormulario(form); });
        }
    });
    window.addEventListener('pageshow', function () {
        document.querySelectorAll('[data-conectar-red][data-enviado]').forEach(function (enlace) {
            enlace.removeAttribute('data-enviado');
            enlace.classList.remove('disabled');
            enlace.removeAttribute('aria-disabled');
        });
    });
})();
