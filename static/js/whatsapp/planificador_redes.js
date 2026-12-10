(function () {
    'use strict';

    var urlsPrevias = new WeakMap();

    function panel(elemento) {
        return elemento.closest('[data-pc-crear]');
    }

    function seccion(contenedor) {
        return contenedor.querySelector('[data-pc-redes]');
    }

    function tipoPieza(form) {
        var tipo = form.querySelector('input[name="tipo"]:checked');
        return tipo ? tipo.value : 'publicacion';
    }

    function leerJson(texto) {
        try {
            var datos = JSON.parse(texto || '{}');
            return datos && typeof datos === 'object' ? datos : {};
        } catch (error) {
            return {};
        }
    }

    function redesElegidas(form) {
        var redes = [];
        form.querySelectorAll('input[name="cuentas"]:checked').forEach(function (cuenta) {
            var red = cuenta.getAttribute('data-pl-red');
            if (red && redes.indexOf(red) === -1) { redes.push(red); }
        });
        return redes;
    }

    function opciones(zona, form) {
        var porTipo = leerJson(zona.getAttribute('data-pc-formatos'))[tipoPieza(form)] || [];
        var elegidas = redesElegidas(form);
        return porTipo.filter(function (red) { return elegidas.indexOf(red.red) !== -1; });
    }

    function elegidos(zona) {
        return leerJson(zona.querySelector('[data-pc-formatos-red]').value);
    }

    function guardarElegidos(zona) {
        var datos = {};
        zona.querySelectorAll('[data-pc-formato]:checked').forEach(function (radio) {
            datos[radio.getAttribute('data-pc-formato')] = radio.value;
        });
        zona.querySelector('[data-pc-formatos-red]').value = JSON.stringify(datos);
    }

    function nodo(etiqueta, clase, texto) {
        var elemento = document.createElement(etiqueta);
        if (clase) { elemento.className = clase; }
        if (texto) { elemento.textContent = texto; }
        return elemento;
    }

    function pintarRedes(contenedor) {
        var zona = seccion(contenedor);
        var form = contenedor.closest('form');
        var lista = zona.querySelector('[data-pc-redes-lista]');
        var redes = opciones(zona, form);
        var previos = elegidos(zona);
        lista.innerHTML = '';
        zona.querySelector('[data-pc-redes-vacio]').hidden = redes.length > 0;
        zona.querySelector('[data-pc-adaptar]').disabled = redes.length === 0;
        redes.forEach(function (red) {
            var grupo = nodo('fieldset', 'pc-red-formatos');
            grupo.appendChild(nodo('legend', 'pc-red-nombre', red.nombre));
            red.formatos.forEach(function (formato) {
                var id = 'pc-formato-' + red.red + '-' + formato.clave;
                var radio = nodo('input', 'btn-check');
                radio.type = 'radio';
                radio.name = 'pc-formato-' + red.red;
                radio.id = id;
                radio.value = formato.clave;
                radio.setAttribute('data-pc-formato', red.red);
                radio.checked = previos[red.red] ? previos[red.red] === formato.clave : formato.recomendado;
                var etiqueta = nodo('label', 'btn btn-light btn-sm pc-formato');
                etiqueta.htmlFor = id;
                etiqueta.appendChild(nodo('span', '', formato.nombre));
                etiqueta.appendChild(nodo('span', 'pl-tenue', ' ' + formato.medidas + (formato.recomendado ? ' · recomendado' : '')));
                grupo.appendChild(radio);
                grupo.appendChild(etiqueta);
            });
            lista.appendChild(grupo);
        });
        guardarElegidos(zona);
        pintarCopys(contenedor, redes);
    }

    function textoPieza(form) {
        var texto = form.querySelector('#pl-texto');
        return texto ? texto.value : '';
    }

    function guardarCopys(zona) {
        var datos = {};
        zona.querySelectorAll('[data-pc-copy-red]').forEach(function (caja) {
            datos[caja.getAttribute('data-pc-copy-red')] = caja.value;
        });
        zona.querySelector('[data-pc-textos-red]').value = JSON.stringify(datos);
    }

    function contar(caja) {
        var cuenta = caja.parentNode.querySelector('[data-pc-copy-cuenta]');
        if (cuenta) { cuenta.textContent = caja.value.length + ' caracteres'; }
    }

    function pintarCopys(contenedor, redes) {
        var zona = seccion(contenedor);
        var form = contenedor.closest('form');
        var caja = zona.querySelector('[data-pc-copy-redes]');
        var pestanas = zona.querySelector('[data-pc-copy-pestanas]');
        var paneles = zona.querySelector('[data-pc-copy-paneles]');
        var previos = leerJson(zona.querySelector('[data-pc-textos-red]').value);
        var historia = tipoPieza(form) === 'historia';
        pestanas.innerHTML = '';
        paneles.innerHTML = '';
        caja.hidden = historia || redes.length === 0;
        redes.forEach(function (red, indice) {
            var pestana = nodo('button', 'btn btn-sm ' + (indice === 0 ? 'btn-primary' : 'btn-light'), red.nombre);
            pestana.type = 'button';
            pestana.setAttribute('role', 'tab');
            pestana.setAttribute('aria-selected', indice === 0 ? 'true' : 'false');
            pestana.setAttribute('data-pc-copy-pestana', red.red);
            pestanas.appendChild(pestana);
            var envoltura = nodo('div', 'pc-copy-panel');
            envoltura.setAttribute('role', 'tabpanel');
            envoltura.hidden = indice !== 0;
            envoltura.setAttribute('data-pc-copy-panel', red.red);
            var area = nodo('textarea', 'form-control pl-control');
            area.rows = 6;
            area.maxLength = 5000;
            area.setAttribute('aria-label', 'Copy para ' + red.nombre);
            area.setAttribute('data-pc-copy-red', red.red);
            area.value = typeof previos[red.red] === 'string' && previos[red.red] ? previos[red.red] : textoPieza(form);
            envoltura.appendChild(area);
            envoltura.appendChild(nodo('span', 'pl-tenue', ''));
            envoltura.lastChild.setAttribute('data-pc-copy-cuenta', '');
            paneles.appendChild(envoltura);
            contar(area);
        });
        guardarCopys(zona);
    }

    function pedir(contenedor, red, formato, completo) {
        var form = contenedor.closest('form');
        var token = form.querySelector('[data-pl-ia-token]');
        var datos = new FormData();
        datos.append('action', 'arte_adaptar');
        datos.append('csrfmiddlewaretoken', form.querySelector('[name=csrfmiddlewaretoken]').value);
        datos.append('imagen_ia', token ? token.value : '');
        datos.append('tipo', tipoPieza(form));
        datos.append('datos_arte', contenedor.querySelector('[data-pc-arte]').value || '{}');
        datos.append('arte_diseno', contenedor.querySelector('[data-pc-diseno]').value);
        datos.append('red', red);
        datos.append('formato', formato);
        datos.append('completo', completo ? '1' : '0');
        return fetch(contenedor.dataset.pcUrl, {method: 'POST', body: datos, credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(function (respuesta) {
            if (!respuesta.ok) {
                return respuesta.json().then(function (json) { throw new Error(json.message || ''); });
            }
            return respuesta.blob();
        });
    }

    function limpiarPrevias(zona) {
        (urlsPrevias.get(zona) || []).forEach(function (url) { URL.revokeObjectURL(url); });
        urlsPrevias.set(zona, []);
    }

    function adaptar(contenedor) {
        var zona = seccion(contenedor);
        var form = contenedor.closest('form');
        var grilla = zona.querySelector('[data-pc-adaptados]');
        var estado = zona.querySelector('[data-pc-adaptar-estado]');
        var redes = opciones(zona, form);
        var formatos = elegidos(zona);
        limpiarPrevias(zona);
        grilla.innerHTML = '';
        estado.textContent = 'Adaptando tu arte…';
        var pendientes = redes.map(function (red) {
            var formato = red.formatos.filter(function (f) { return f.clave === formatos[red.red]; })[0] || red.formatos[0];
            var columna = nodo('div', 'col-6 col-md-4 col-xl-3');
            var tarjeta = nodo('figure', 'pc-adaptado');
            var imagen = nodo('img', 'pc-adaptado-img');
            imagen.alt = red.nombre + ' · ' + formato.nombre;
            var pie = nodo('figcaption', 'pc-adaptado-pie');
            pie.appendChild(nodo('strong', '', red.nombre + ' · ' + formato.nombre));
            pie.appendChild(nodo('span', 'pl-tenue d-block', formato.medidas));
            var descargar = nodo('button', 'btn btn-light btn-sm mt-1', 'Descargar');
            descargar.type = 'button';
            descargar.setAttribute('data-pc-descargar', red.red);
            descargar.setAttribute('data-pc-descargar-formato', formato.clave);
            pie.appendChild(descargar);
            tarjeta.appendChild(imagen);
            tarjeta.appendChild(pie);
            columna.appendChild(tarjeta);
            grilla.appendChild(columna);
            return pedir(contenedor, red.red, formato.clave, false).then(function (blob) {
                var url = URL.createObjectURL(blob);
                urlsPrevias.get(zona).push(url);
                imagen.src = url;
            }).catch(function (error) {
                pie.appendChild(nodo('span', 'text-danger d-block', error.message || 'No se pudo adaptar.'));
            });
        });
        Promise.all(pendientes).then(function () {
            estado.textContent = 'Listo: así sale en cada red. Se guarda al guardar la pieza.';
        });
    }

    function descargar(boton) {
        var contenedor = panel(boton);
        var red = boton.getAttribute('data-pc-descargar');
        var formato = boton.getAttribute('data-pc-descargar-formato');
        boton.disabled = true;
        pedir(contenedor, red, formato, true).then(function (blob) {
            var url = URL.createObjectURL(blob);
            var enlace = document.createElement('a');
            enlace.href = url;
            enlace.download = 'arte-' + red + '-' + formato + '.jpg';
            document.body.appendChild(enlace);
            enlace.click();
            enlace.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        }).catch(function () {}).then(function () { boton.disabled = false; });
    }

    function abrir(contenedor) {
        var zona = seccion(contenedor);
        if (!zona) { return; }
        zona.hidden = false;
        pintarRedes(contenedor);
        zona.scrollIntoView({block: 'start'});
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-pc-arte-listo], [data-pc-adaptar], [data-pc-descargar], [data-pc-copy-pestana]');
        if (!boton || !panel(boton)) { return; }
        var contenedor = panel(boton);
        if (boton.hasAttribute('data-pc-arte-listo')) {
            setTimeout(function () { abrir(contenedor); }, 0);
        } else if (boton.hasAttribute('data-pc-adaptar')) {
            adaptar(contenedor);
        } else if (boton.hasAttribute('data-pc-descargar')) {
            descargar(boton);
        } else {
            var zona = seccion(contenedor);
            var red = boton.getAttribute('data-pc-copy-pestana');
            zona.querySelectorAll('[data-pc-copy-pestana]').forEach(function (otra) {
                var activa = otra === boton;
                otra.classList.toggle('btn-primary', activa);
                otra.classList.toggle('btn-light', !activa);
                otra.setAttribute('aria-selected', activa ? 'true' : 'false');
            });
            zona.querySelectorAll('[data-pc-copy-panel]').forEach(function (cada) {
                cada.hidden = cada.getAttribute('data-pc-copy-panel') !== red;
            });
        }
    });

    document.addEventListener('change', function (evento) {
        var campo = evento.target;
        if (!campo.closest) { return; }
        if (campo.matches('[data-pc-formato]')) {
            guardarElegidos(seccion(panel(campo)));
            return;
        }
        if (campo.matches('input[name="cuentas"], input[name="tipo"]') && campo.form) {
            var contenedor = campo.form.querySelector('[data-pc-crear]');
            var zona = contenedor && seccion(contenedor);
            if (zona && !zona.hidden) { pintarRedes(contenedor); }
        }
    });

    document.addEventListener('input', function (evento) {
        var campo = evento.target;
        if (campo.matches && campo.matches('[data-pc-copy-red]')) {
            guardarCopys(seccion(panel(campo)));
            contar(campo);
        }
    });
})();
