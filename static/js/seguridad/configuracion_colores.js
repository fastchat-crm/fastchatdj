(function () {
    var raiz = document.querySelector('[data-cfg-colores]');
    if (!raiz) {
        return;
    }
    var patron = /^#[0-9a-fA-F]{6}$/;
    var hojaValida = /^\/crm\/tema\/[0-9a-f]{16}\.css$/;
    var muestraValida = /^\/crm\/tema\/muestra\/\?p=[0-9a-f]{6}&s=[0-9a-f]{6}$/;
    var temporizador = null;
    var ultimaPeticion = 0;
    var ultimaPestana = null;
    var NOMBRES = ['primario', 'secundario'];

    function caja(nombre) {
        return raiz.querySelector('[data-cfg-color="' + nombre + '"]');
    }

    function hex(nombre) {
        return caja(nombre).querySelector('[data-cfg-color-hex]');
    }

    function selector(nombre) {
        return caja(nombre).querySelector('[data-cfg-color-selector]');
    }

    function valor(nombre) {
        return hex(nombre).value.trim().toLowerCase();
    }

    function marco() {
        return raiz.querySelector('[data-cfg-colores-muestra]');
    }

    function validar(nombre) {
        var entrada = hex(nombre);
        var valido = patron.test(entrada.value.trim());
        var error = raiz.querySelector('[data-error-para="' + nombre + '"]');
        entrada.classList.toggle('is-invalid', !valido);
        entrada.setAttribute('aria-invalid', valido ? 'false' : 'true');
        if (error) {
            error.textContent = valido ? '' : 'Escríbelo como #RRGGBB, por ejemplo ' + entrada.getAttribute('data-ejemplo') + '.';
            error.classList.toggle('d-block', !valido);
        }
        return valido;
    }

    function marcarPaleta() {
        Array.prototype.forEach.call(raiz.querySelectorAll('.cfg-paleta-radio'), function (radio) {
            radio.checked = radio.getAttribute('data-primario') === valor('primario') &&
                radio.getAttribute('data-secundario') === valor('secundario');
        });
    }

    function ajustarAltura(elemento) {
        var documento = null;
        try {
            documento = elemento.contentDocument;
        } catch (error) {
            return;
        }
        if (documento && documento.body && documento.body.scrollHeight) {
            elemento.style.height = (documento.body.scrollHeight + elemento.offsetHeight - elemento.clientHeight) + 'px';
        }
    }

    function mostrarMuestra(url) {
        var elemento = marco();
        if (!elemento || !muestraValida.test(url)) {
            return;
        }
        if ((elemento.getAttribute('data-url') || elemento.getAttribute('src')) === url) {
            return;
        }
        elemento.setAttribute('data-url', url);
        try {
            elemento.contentWindow.location.replace(url);
        } catch (error) {
            elemento.setAttribute('src', url);
        }
    }

    function pintar(datos) {
        var lista = raiz.querySelector('[data-cfg-colores-avisos]');
        var cuenta = raiz.querySelector('[data-cfg-colores-cuenta]');
        var anuncio = raiz.querySelector('[data-cfg-colores-anuncio]');
        var antes = cuenta.hidden ? 0 : parseInt(cuenta.firstChild.nodeValue, 10) || 0;
        while (lista.firstChild) {
            lista.removeChild(lista.firstChild);
        }
        datos.ajustes.forEach(function (texto) {
            var item = document.createElement('li');
            item.textContent = texto;
            lista.appendChild(item);
        });
        raiz.querySelector('[data-cfg-colores-aviso]').hidden = datos.ajustes.length === 0;
        raiz.querySelector('[data-cfg-colores-original-nota]').hidden = !datos.es_defecto;
        cuenta.firstChild.nodeValue = String(datos.ajustes.length);
        cuenta.hidden = datos.ajustes.length === 0;
        if (anuncio && antes !== datos.ajustes.length) {
            anuncio.textContent = datos.ajustes.length ?
                datos.ajustes.length + (datos.ajustes.length === 1 ? ' aviso' : ' avisos') + ' de contraste: míralos en la pestaña Contraste.' :
                'Sin avisos de contraste.';
        }
        Array.prototype.forEach.call(raiz.querySelectorAll('[data-contraste]'), function (item) {
            var texto = datos.contrastes[item.getAttribute('data-contraste')] || '';
            item.querySelector('strong').textContent = texto;
            item.hidden = !texto;
        });
        mostrarMuestra(datos.muestra_url);
    }

    function derivar() {
        var validos = NOMBRES.map(validar);
        if (validos.indexOf(false) !== -1) {
            return;
        }
        var numero = ++ultimaPeticion;
        var parametros = new URLSearchParams({action: 'colores_derivar', primario: valor('primario'), secundario: valor('secundario')});
        fetch(window.location.pathname + '?' + parametros.toString(), {
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'}
        }).then(function (respuesta) {
            return respuesta.ok ? respuesta.json() : null;
        }).then(function (datos) {
            if (datos && datos.result && numero === ultimaPeticion) {
                pintar(datos);
            }
        }).catch(function () {
            return null;
        });
    }

    function programar() {
        clearTimeout(temporizador);
        temporizador = setTimeout(derivar, 150);
    }

    function avisarCambio(entrada) {
        entrada.dispatchEvent(new Event('input', {bubbles: true}));
    }

    function poner(primario, secundario) {
        [[NOMBRES[0], primario], [NOMBRES[1], secundario]].forEach(function (par) {
            var entrada = hex(par[0]);
            if (entrada.value.trim().toLowerCase() === par[1]) {
                return;
            }
            entrada.value = par[1];
            selector(par[0]).value = par[1];
            avisarCambio(entrada);
        });
        marcarPaleta();
    }

    function aplicarHoja(url) {
        var actual = document.querySelector('link[rel="stylesheet"][href^="/crm/tema/"]');
        if (!url) {
            if (actual) {
                actual.parentNode.removeChild(actual);
            }
            return;
        }
        if (!hojaValida.test(url)) {
            return;
        }
        if (actual) {
            actual.setAttribute('href', url);
            return;
        }
        var hoja = document.createElement('link');
        hoja.rel = 'stylesheet';
        hoja.href = url;
        var ancla = document.querySelector('link[rel="stylesheet"][href^="/static/css/core/tokens_compat.css"]');
        if (ancla) {
            ancla.insertAdjacentElement('afterend', hoja);
        } else {
            document.head.appendChild(hoja);
        }
    }

    function reajustar() {
        var elemento = marco();
        if (elemento) {
            ajustarAltura(elemento);
        }
    }

    raiz.addEventListener('input', function (evento) {
        var objetivo = evento.target;
        var contenedor = objetivo.closest('[data-cfg-color]');
        if (!contenedor) {
            return;
        }
        var nombre = contenedor.getAttribute('data-cfg-color');
        if (objetivo.matches('[data-cfg-color-selector]')) {
            hex(nombre).value = objetivo.value.toLowerCase();
            avisarCambio(hex(nombre));
            return;
        }
        if (validar(nombre)) {
            selector(nombre).value = valor(nombre);
        }
        marcarPaleta();
        programar();
    });

    raiz.addEventListener('change', function (evento) {
        var radio = evento.target;
        if (radio.matches('.cfg-paleta-radio') && radio.checked) {
            poner(radio.getAttribute('data-primario'), radio.getAttribute('data-secundario'));
        }
    });

    raiz.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-cfg-colores-original]');
        if (boton) {
            poner(boton.getAttribute('data-primario'), boton.getAttribute('data-secundario'));
        }
    });

    raiz.addEventListener('load', function (evento) {
        if (evento.target.matches && evento.target.matches('[data-cfg-colores-muestra]')) {
            ajustarAltura(evento.target);
        }
    }, true);

    raiz.addEventListener('shown.bs.tab', function (evento) {
        if (evento.target && evento.target.id && evento.target.closest('.cfg-colores-pestanas')) {
            ultimaPestana = evento.target.id;
        }
    });

    raiz.addEventListener('cfg-guardado', function (evento) {
        var respuesta = evento.detail || {};
        if (Object.prototype.hasOwnProperty.call(respuesta, 'tema_css_url')) {
            aplicarHoja(respuesta.tema_css_url);
        }
        var pestana = ultimaPestana ? document.getElementById(ultimaPestana) : null;
        if (pestana && window.bootstrap) {
            bootstrap.Tab.getOrCreateInstance(pestana).show();
        }
    });

    window.addEventListener('resize', reajustar);
    document.addEventListener('shown.bs.tab', function (evento) {
        if (evento.target && evento.target.getAttribute('data-cfg-tab') === 'colores') {
            reajustar();
        }
    });
    reajustar();
})();
