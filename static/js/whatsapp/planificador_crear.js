(function () {
    'use strict';

    var CAMPOS = ['titulo_arte', 'subtitulo', 'boton', 'precio', 'escena'];

    function panel(elemento) {
        return elemento.closest('[data-pc-crear]');
    }

    function formulario(contenedor) {
        return contenedor.closest('form');
    }

    function tipoPieza(form) {
        var tipo = form.querySelector('input[name="tipo"]:checked');
        return tipo ? tipo.value : 'publicacion';
    }

    function csrf(form) {
        var campo = form.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function marcado(contenedor, nombre) {
        var elegido = contenedor.querySelector('input[name="' + nombre + '"]:checked');
        return elegido ? elegido.value : '';
    }

    function enviar(contenedor, datos) {
        datos.append('csrfmiddlewaretoken', csrf(formulario(contenedor)));
        return fetch(contenedor.dataset.pcUrl, {method: 'POST', body: datos, credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}}).then(function (respuesta) { return respuesta.json(); });
    }

    function contarPalabras(contenedor) {
        var titulo = contenedor.querySelector('[data-pc-campo="titulo_arte"]');
        var cuenta = contenedor.querySelector('[data-pc-palabras]');
        if (!titulo || !cuenta) { return; }
        var n = titulo.value.trim() ? titulo.value.trim().split(/\s+/).length : 0;
        cuenta.textContent = n + ' de 6 palabras';
        cuenta.classList.toggle('text-danger', n > 6);
    }

    function guardarArte(contenedor) {
        var arte = {};
        CAMPOS.forEach(function (campo) {
            var control = contenedor.querySelector('[data-pc-campo="' + campo + '"]');
            arte[campo] = control ? control.value.trim() : '';
        });
        arte.posicion = marcado(contenedor, 'pc_posicion');
        arte.estilo = marcado(contenedor, 'pc_estilo');
        var usado = CAMPOS.some(function (campo) { return arte[campo]; });
        contenedor.querySelector('[data-pc-arte]').value = usado ? JSON.stringify(arte) : '';
    }

    function elegirRadio(contenedor, nombre, valor) {
        var opcion = contenedor.querySelector('input[name="' + nombre + '"][value="' + valor + '"]');
        if (opcion) { opcion.checked = true; }
    }

    function llenar(contenedor, datos) {
        CAMPOS.forEach(function (campo) {
            var control = contenedor.querySelector('[data-pc-campo="' + campo + '"]');
            if (control && typeof datos[campo] === 'string') { control.value = datos[campo]; }
        });
        if (datos.posicion) { elegirRadio(contenedor, 'pc_posicion', datos.posicion); }
        if (datos.estilo) { elegirRadio(contenedor, 'pc_estilo', datos.estilo); }
        contenedor.querySelector('[data-pc-piezas]').hidden = false;
        contarPalabras(contenedor);
    }

    function textoDelPost(datos) {
        var partes = [datos.copy || ''];
        if (datos.hashtags && datos.hashtags.length) { partes.push(datos.hashtags.join(' ')); }
        return partes.filter(function (parte) { return parte.trim(); }).join('\n\n');
    }

    function generarTextos(boton) {
        var contenedor = panel(boton);
        var form = formulario(contenedor);
        var estado = contenedor.querySelector('[data-pc-estado-textos]');
        var idea = contenedor.querySelector('[data-pc-idea]').value.trim();
        if (!idea) { estado.textContent = 'Describe tu post: de qué trata, a quién va y qué quieres lograr.'; return; }
        var datos = new FormData();
        datos.append('action', 'ia_textos');
        datos.append('idea', idea);
        datos.append('tipo', tipoPieza(form));
        boton.disabled = true;
        estado.textContent = 'Escribiendo los textos...';
        enviar(contenedor, datos).then(function (json) {
            if (json.error) { estado.textContent = json.message; return; }
            llenar(contenedor, json);
            var texto = form.querySelector('#pl-texto');
            var nuevo = textoDelPost(json);
            if (texto && nuevo && (!texto.value.trim() || texto.value === contenedor.dataset.pcTextoPuesto
                    || window.confirm('Esto reemplaza el texto que escribiste. ¿Continuar?'))) {
                texto.value = nuevo;
                contenedor.dataset.pcTextoPuesto = nuevo;
                texto.dispatchEvent(new Event('input', {bubbles: true}));
                var marca = form.querySelector('[data-pl-ia-texto]');
                if (marca) { marca.value = '1'; }
            }
            var titulo = form.querySelector('#pl-titulo');
            if (titulo && !titulo.value.trim() && json.titulo_arte) { titulo.value = json.titulo_arte; }
            guardarArte(contenedor);
            contenedor.querySelector('[data-pc-textos-nombre]').textContent = 'Volver a generar textos';
            estado.textContent = 'Listo: revisa y ajusta los textos. Nada se guarda hasta que guardes el borrador.';
        }).catch(function () {
            estado.textContent = 'No se pudieron generar los textos. Inténtalo de nuevo.';
        }).then(function () { boton.disabled = false; });
    }

    function pasara(contenedor) {
        var nota = contenedor.querySelector('[data-pc-pasara-texto]');
        var n = contenedor.querySelector('[data-pc-variantes]').value;
        var proporcion = tipoPieza(formulario(contenedor)) === 'historia' ? ' Será vertical 9:16, a pantalla completa.' : ' Será vertical 4:5, la del feed.';
        nota.textContent = contenedor.dataset.pcPasara.replace('{n}', n) + proporcion;
    }

    function elegir(contenedor, boton) {
        var form = formulario(contenedor);
        contenedor.querySelectorAll('.pc-variante').forEach(function (otra) {
            otra.setAttribute('aria-pressed', otra === boton ? 'true' : 'false');
        });
        var token = form.querySelector('[data-pl-ia-token]');
        var nota = form.querySelector('[data-pl-ia-elegida]');
        token.value = boton.dataset.pcToken;
        if (nota) { nota.hidden = false; }
        var archivo = form.querySelector('#pl-imagen');
        if (archivo && archivo.value) {
            archivo.value = '';
            archivo.dispatchEvent(new Event('change', {bubbles: true}));
            token.value = boton.dataset.pcToken;
            if (nota) { nota.hidden = false; }
        }
        var previa = form.querySelector('#pl-previa');
        var imagen = form.querySelector('#pl-previa-img');
        var texto = form.querySelector('#pl-previa-nota');
        if (previa && imagen && texto) {
            imagen.src = boton.dataset.pcUrl;
            texto.textContent = 'Imagen generada con IA. Se guarda cuando guardes el borrador.';
            previa.hidden = false;
        }
        contenedor.querySelector('[data-pc-estado-imagen]').textContent = 'Elegiste esta imagen: se guardará con el borrador.';
    }

    function pintarGaleria(contenedor, imagenes) {
        var galeria = contenedor.querySelector('[data-pc-galeria]');
        galeria.textContent = '';
        imagenes.forEach(function (imagen, indice) {
            var boton = document.createElement('button');
            boton.type = 'button';
            boton.className = 'pc-variante';
            boton.setAttribute('aria-pressed', 'false');
            boton.setAttribute('aria-label', 'Elegir la variante ' + (indice + 1));
            boton.dataset.pcToken = imagen.token;
            boton.dataset.pcUrl = imagen.url;
            var foto = document.createElement('img');
            foto.src = imagen.url;
            foto.alt = 'Variante ' + (indice + 1) + ' generada con IA (' + imagen.proporcion + ')';
            foto.width = 540;
            foto.height = imagen.proporcion.indexOf('9:16') !== -1 ? 960 : 675;
            var marca = document.createElement('span');
            marca.className = 'pc-variante-marca';
            marca.setAttribute('aria-hidden', 'true');
            marca.innerHTML = '<i class="fa fa-check"></i>';
            boton.appendChild(foto);
            boton.appendChild(marca);
            galeria.appendChild(boton);
        });
        galeria.hidden = !imagenes.length;
        if (imagenes.length) { elegir(contenedor, galeria.querySelector('.pc-variante')); }
    }

    function generarImagen(boton) {
        var contenedor = panel(boton);
        var form = formulario(contenedor);
        var estado = contenedor.querySelector('[data-pc-estado-imagen]');
        if (contenedor.dataset.pcSinImagen) { estado.textContent = contenedor.dataset.pcSinImagen; return; }
        var escena = contenedor.querySelector('[data-pc-campo="escena"]').value.trim();
        if (!escena) { estado.textContent = 'Cuenta qué debe mostrar la imagen.'; return; }
        var datos = new FormData();
        datos.append('action', 'ia_variantes');
        datos.append('escena', escena);
        datos.append('estilo', marcado(contenedor, 'pc_estilo'));
        datos.append('posicion', marcado(contenedor, 'pc_posicion'));
        datos.append('variantes', contenedor.querySelector('[data-pc-variantes]').value);
        datos.append('tipo', tipoPieza(form));
        boton.disabled = true;
        estado.textContent = 'Generando las imágenes. Puede tardar hasta un minuto...';
        guardarArte(contenedor);
        enviar(contenedor, datos).then(function (json) {
            if (json.error) { estado.textContent = json.message; return; }
            pintarGaleria(contenedor, json.imagenes || []);
        }).catch(function () {
            estado.textContent = 'No se pudo generar la imagen. Inténtalo de nuevo.';
        }).then(function () { boton.disabled = false; });
    }

    function segunTipo(form) {
        var tipo = tipoPieza(form);
        form.querySelectorAll('[data-pc-crear]').forEach(function (contenedor) {
            contenedor.hidden = (contenedor.dataset.pcTipos || '').split(' ').indexOf(tipo) === -1;
            if (!contenedor.hidden) {
                pasara(contenedor);
                var permitidas = (contenedor.dataset.pcHistoria || '').split(' ');
                if (tipo === 'historia' && permitidas.indexOf(marcado(contenedor, 'pc_posicion')) === -1) {
                    elegirRadio(contenedor, 'pc_posicion', 'arriba');
                    guardarArte(contenedor);
                }
            }
        });
        form.querySelectorAll('[data-pc-oculta-en]').forEach(function (caja) {
            caja.hidden = caja.dataset.pcOcultaEn.split(' ').indexOf(tipo) !== -1;
        });
    }

    function iniciar(contenedor) {
        if (contenedor.dataset.pcListo) { return; }
        contenedor.dataset.pcListo = '1';
        var arte = contenedor.querySelector('[data-pc-arte]').value;
        if (arte) {
            try { llenar(contenedor, JSON.parse(arte)); } catch (error) { contenedor.querySelector('[data-pc-arte]').value = ''; }
        }
        pasara(contenedor);
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-pc-textos], [data-pc-generar], [data-pc-ejemplo], [data-pc-ir-generar], .pc-variante');
        if (!boton || !panel(boton)) { return; }
        var contenedor = panel(boton);
        if (boton.hasAttribute('data-pc-textos')) {
            generarTextos(boton);
        } else if (boton.hasAttribute('data-pc-generar')) {
            generarImagen(boton);
        } else if (boton.hasAttribute('data-pc-ejemplo')) {
            var idea = contenedor.querySelector('[data-pc-idea]');
            idea.value = boton.textContent.trim();
            idea.focus();
        } else if (boton.hasAttribute('data-pc-ir-generar')) {
            contenedor.querySelector('[data-pc-campo="escena"]').focus();
        } else {
            elegir(contenedor, boton);
        }
    });

    document.addEventListener('input', function (evento) {
        var contenedor = evento.target.closest && evento.target.closest('[data-pc-crear]');
        if (!contenedor || !evento.target.matches('[data-pc-campo]')) { return; }
        contarPalabras(contenedor);
        guardarArte(contenedor);
    });

    document.addEventListener('change', function (evento) {
        var campo = evento.target;
        if (campo.matches && campo.matches('input[name="tipo"]') && campo.form) {
            segunTipo(campo.form);
            return;
        }
        var contenedor = campo.closest && campo.closest('[data-pc-crear]');
        if (!contenedor) { return; }
        if (campo.matches('[data-pc-variantes]')) { pasara(contenedor); }
        if (campo.matches('[data-pc-campo]')) { guardarArte(contenedor); }
    });

    document.addEventListener('shown.bs.modal', function (evento) {
        evento.target.querySelectorAll('[data-pc-crear]').forEach(iniciar);
        var form = evento.target.querySelector('[data-pc-crear]');
        if (form && form.closest('form')) { segunTipo(form.closest('form')); }
        var foco = evento.target.querySelector('[data-pc-crear][data-pc-foco]:not([hidden]) [data-pc-idea]');
        if (foco) {
            foco.scrollIntoView({block: 'center'});
            foco.focus();
        }
    });

    document.querySelectorAll('[data-pc-crear]').forEach(iniciar);
})();
