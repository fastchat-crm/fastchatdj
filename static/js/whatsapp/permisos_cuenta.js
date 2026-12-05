(function () {
    'use strict';

    var GENERAL = 'No se pudo verificar la cuenta.';

    function propio(texto) {
        var error = new Error(texto);
        error.propio = true;
        return error;
    }

    function token() {
        var campo = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (campo && campo.value) return campo.value;
        var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : '';
    }

    function avisar(texto) {
        if (typeof mensajeWarning === 'function') mensajeWarning(texto);
        else window.alert(texto);
    }

    function limpiar(nodo) {
        Array.prototype.slice.call(nodo.querySelectorAll('script, iframe, object, embed')).forEach(function (peligroso) {
            peligroso.remove();
        });
        [nodo].concat(Array.prototype.slice.call(nodo.querySelectorAll('*'))).forEach(function (elemento) {
            Array.prototype.slice.call(elemento.attributes).forEach(function (atributo) {
                var nombre = atributo.name.toLowerCase();
                var enlace = /^(href|src|action|formaction|xlink:href)$/.test(nombre);
                if (nombre.indexOf('on') === 0 || (enlace && /^\s*javascript:/i.test(atributo.value))) {
                    elemento.removeAttribute(atributo.name);
                }
            });
        });
        return nodo;
    }

    document.addEventListener('click', function (e) {
        var boton = e.target.closest('[data-verificar-permisos], [data-verificar-cuenta]');
        if (!boton || boton.disabled) return;
        var cuenta = boton.hasAttribute('data-verificar-cuenta');
        var bloque = boton.closest('[data-permisos-cuenta]');
        var cuerpo = new URLSearchParams();
        cuerpo.append('csrfmiddlewaretoken', token());
        cuerpo.append('action', cuenta ? 'verificar_cuenta' : 'verificar_permisos');
        cuerpo.append('id', boton.getAttribute(cuenta ? 'data-verificar-cuenta' : 'data-verificar-permisos'));
        var original = boton.innerHTML;
        boton.disabled = true;
        boton.setAttribute('aria-busy', 'true');
        boton.textContent = 'Verificando…';
        fetch(window.CONEX_URL || window.location.pathname, {
            method: 'POST',
            headers: {'X-CSRFToken': token(), 'X-Requested-With': 'XMLHttpRequest'},
            credentials: 'same-origin',
            body: cuerpo
        }).then(function (r) {
            var tipo = r.headers.get('content-type') || '';
            if (!r.ok || tipo.indexOf('application/json') === -1) return null;
            return r.json().catch(function () {
                return null;
            });
        }).then(function (datos) {
            if (!datos) throw propio(GENERAL);
            if (datos.error || !datos.html) throw propio(datos.message || GENERAL);
            var documento = new DOMParser().parseFromString(String(datos.html), 'text/html');
            var nuevo = documento.body.firstElementChild;
            if (!bloque || !nuevo || nuevo.tagName === 'SCRIPT') throw propio(GENERAL);
            nuevo = limpiar(document.adoptNode(nuevo));
            bloque.replaceWith(nuevo);
            var siguiente = nuevo.querySelector('[data-verificar-permisos], [data-verificar-cuenta]');
            if (siguiente) siguiente.focus();
        }).catch(function (error) {
            boton.disabled = false;
            boton.removeAttribute('aria-busy');
            boton.innerHTML = original;
            avisar(error && error.propio ? error.message : GENERAL);
        });
    });

    function revisarPedida() {
        var pedida = new URLSearchParams(window.location.search).get('revisar') || '';
        if (!/^\d{1,12}$/.test(pedida)) return;
        var tarjeta = document.getElementById('cuenta-' + pedida);
        if (!tarjeta) return;
        tarjeta.classList.add('pc-revisar');
        tarjeta.scrollIntoView({block: 'center'});
        var boton = tarjeta.querySelector('[data-verificar-permisos]');
        if (boton && !boton.disabled) boton.click();
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', revisarPedida);
    else revisarPedida();
})();
