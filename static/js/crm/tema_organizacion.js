(function () {
    var raiz = document.getElementById('tema-organizacion');
    var datosEl = document.getElementById('tema-datos');
    var inicial = datosEl ? JSON.parse(datosEl.textContent) : null;
    if (!raiz || !inicial || !inicial.muestra_url) {
        return;
    }
    var muestra = document.getElementById('tema-muestra');
    var notaOriginal = document.getElementById('tema-original-nota');
    var aviso = document.getElementById('tema-aviso');
    var avisoLista = document.getElementById('tema-aviso-lista');
    var patron = /^#[0-9a-fA-F]{6}$/;
    var radios = Array.prototype.slice.call(raiz.querySelectorAll('.tema-paleta-radio'));
    var campos = ['primario', 'secundario'].map(function (clave) {
        var hex = document.getElementById('tema-' + clave + '-hex');
        return {hex: hex, selector: document.getElementById('tema-' + clave + '-selector'), envoltura: hex.parentNode};
    });
    var temporizador = null;
    var ultimaPeticion = 0;

    function ajustarAltura() {
        var documento = null;
        try {
            documento = muestra.contentDocument;
        } catch (error) {
            return;
        }
        if (documento && documento.body && documento.body.scrollHeight) {
            muestra.style.height = (documento.body.scrollHeight + muestra.offsetHeight - muestra.clientHeight) + 'px';
        }
    }

    function mostrarMuestra(url) {
        if (!/^\/crm\/tema\/muestra\/\?p=[0-9a-f]{6}&s=[0-9a-f]{6}$/.test(url)) {
            return;
        }
        if ((muestra.getAttribute('data-url') || muestra.getAttribute('src')) === url) {
            return;
        }
        muestra.setAttribute('data-url', url);
        try {
            muestra.contentWindow.location.replace(url);
        } catch (error) {
            muestra.setAttribute('src', url);
        }
    }

    function aplicar(tema) {
        mostrarMuestra(tema.muestra_url);
        notaOriginal.classList.toggle('d-none', !tema.es_defecto);
        Array.prototype.forEach.call(raiz.querySelectorAll('[data-contraste]'), function (destino) {
            var texto = tema.contrastes[destino.getAttribute('data-contraste')] || '';
            destino.textContent = texto;
            destino.parentNode.hidden = !texto;
        });
        while (avisoLista.firstChild) {
            avisoLista.removeChild(avisoLista.firstChild);
        }
        tema.ajustes.forEach(function (texto) {
            var item = document.createElement('li');
            item.textContent = texto;
            avisoLista.appendChild(item);
        });
        aviso.classList.toggle('d-none', tema.ajustes.length === 0);
    }

    function valor(campo) {
        return campo.hex.value.trim().toLowerCase();
    }

    function validar(campo) {
        var valido = patron.test(valor(campo));
        campo.hex.classList.toggle('is-invalid', !valido);
        campo.envoltura.classList.toggle('is-invalid', !valido);
        campo.hex.setAttribute('aria-invalid', valido ? 'false' : 'true');
        return valido;
    }

    function marcarPaleta() {
        radios.forEach(function (radio) {
            radio.checked = radio.dataset.primario === valor(campos[0]) && radio.dataset.secundario === valor(campos[1]);
        });
    }

    function derivar() {
        if (!campos.every(validar)) {
            return;
        }
        var numero = ++ultimaPeticion;
        var parametros = new URLSearchParams({action: 'derivar_tema', primario: valor(campos[0]), secundario: valor(campos[1])});
        fetch(raiz.dataset.url + '?' + parametros.toString(), {
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'}
        }).then(function (respuesta) {
            return respuesta.ok ? respuesta.json() : null;
        }).then(function (tema) {
            if (tema && tema.result && numero === ultimaPeticion) {
                aplicar(tema);
            }
        }).catch(function () {
            return null;
        });
    }

    function programar() {
        clearTimeout(temporizador);
        temporizador = setTimeout(derivar, 150);
    }

    campos.forEach(function (campo) {
        campo.selector.addEventListener('input', function () {
            campo.hex.value = campo.selector.value.toLowerCase();
            validar(campo);
            marcarPaleta();
            programar();
        });
        campo.hex.addEventListener('input', function () {
            if (validar(campo)) {
                campo.selector.value = valor(campo);
                marcarPaleta();
                programar();
            }
        });
    });

    radios.forEach(function (radio) {
        radio.addEventListener('change', function () {
            if (!radio.checked) {
                return;
            }
            [radio.dataset.primario, radio.dataset.secundario].forEach(function (color, indice) {
                campos[indice].hex.value = color;
                campos[indice].selector.value = color;
                validar(campos[indice]);
            });
            programar();
        });
    });

    muestra.addEventListener('load', ajustarAltura);
    window.addEventListener('resize', ajustarAltura);
    document.addEventListener('shown.bs.tab', ajustarAltura);
    aplicar(inicial);
    ajustarAltura();
})();
