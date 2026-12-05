(function () {
    const modalEl = document.getElementById('modalAsistente');
    const fuente = document.getElementById('datosAsistente');
    if (!modalEl || !fuente) return;

    const datos = JSON.parse(fuente.textContent);
    const modal = new bootstrap.Modal(modalEl);
    const form = document.getElementById('formAsistente');
    const caja = {
        error: document.getElementById('asisError'),
        pasos: document.querySelectorAll('#asisPasos .asis-paso'),
        secciones: modalEl.querySelectorAll('.asis-seccion'),
        plantillas: document.getElementById('asisPlantillas'),
        cuenta: document.getElementById('asisCuenta'),
        cuentaUna: document.getElementById('asisCuentaUna'),
        publicaciones: document.getElementById('asisPublicaciones'),
        historias: document.getElementById('asisHistorias'),
        bloquePalabras: document.getElementById('asisBloquePalabras'),
        bloquePublica: document.getElementById('asisBloquePublica'),
        notaPaso2: document.getElementById('asisNotaPaso2'),
        notaMencion: document.getElementById('asisNotaMencion'),
        tarjetaSwitch: document.getElementById('asisTarjetaSwitch'),
        tarjetaCampos: document.getElementById('asisTarjetaCampos'),
        vistaImagen: document.getElementById('asisTarjetaVistaImagen'),
        vistaTitulo: document.getElementById('asisTarjetaVistaTitulo'),
        vistaSubtitulo: document.getElementById('asisTarjetaVistaSubtitulo'),
        vistaBoton: document.getElementById('asisTarjetaVistaBoton'),
        estado: document.getElementById('asisEstadoPublicaciones'),
        etiquetas: document.getElementById('asisEtiquetas'),
        resumen: document.getElementById('asisResumenLista'),
        contador: document.getElementById('asisContador'),
        listoTexto: document.getElementById('asisListoTexto'),
        atras: document.getElementById('asisAtras'),
        cancelar: document.getElementById('asisCancelar'),
        siguiente: document.getElementById('asisSiguiente'),
        activar: document.getElementById('asisActivar'),
        ver: document.getElementById('asisVer'),
        titulo: document.getElementById('tituloAsistente'),
        acepto: document.getElementById('asisAcepto')
    };
    const campo = n => form.elements[n];
    const estado = {paso: 1, plantilla: null, eleccion: null, tipo: '', textoPublicacion: '', enviando: false, creada: false, pedido: 0};

    function crear(etiqueta, clase, texto) {
        const nodo = document.createElement(etiqueta);
        if (clase) nodo.className = clase;
        if (texto !== undefined) nodo.textContent = texto;
        return nodo;
    }

    function mostrarError(texto) {
        caja.error.textContent = texto || '';
        caja.error.classList.toggle('d-none', !texto);
        if (texto) caja.error.scrollIntoView({block: 'nearest'});
    }

    function palabras() {
        return campo('keywords').value.split(',').map(p => p.trim()).filter(Boolean);
    }

    function pintarEtiquetas() {
        caja.etiquetas.replaceChildren(...palabras().map(p => crear('span', 'asis-etiqueta', p)));
    }

    function pintarPlantillas() {
        const opciones = datos.plantillas.concat([{clave: '', nombre: 'Empezar en blanco', icono: 'fa fa-pen', resumen: 'Escribes todo tú.'}]);
        caja.plantillas.replaceChildren(...opciones.map(p => {
            const col = crear('div', 'col-6 col-md-4');
            const boton = crear('button', 'asis-plantilla' + (p.clave === estado.plantilla ? ' elegida' : ''));
            boton.type = 'button';
            boton.dataset.clave = p.clave;
            boton.setAttribute('aria-pressed', p.clave === estado.plantilla ? 'true' : 'false');
            const icono = crear('i', 'asis-plantilla-icono ' + p.icono);
            icono.setAttribute('aria-hidden', 'true');
            boton.append(icono, crear('span', 'asis-plantilla-nombre', p.nombre), crear('span', 'asis-plantilla-resumen', p.resumen));
            col.append(boton);
            return col;
        }));
    }

    function aplicarPlantilla(clave) {
        estado.plantilla = clave;
        const p = datos.plantillas.find(x => x.clave === clave);
        if (p) {
            campo('keywords').value = p.palabras;
            campo('respuesta_publica').value = p.publica;
            campo('respuestas_publicas_extra').value = p.variantes;
            campo('mensaje_dm').value = p.mensaje;
            campo('link1_titulo').value = p.boton;
            const seguir = campo('exigir_seguir');
            if (seguir) seguir.checked = !!p.seguir;
        } else {
            ['keywords', 'respuesta_publica', 'respuestas_publicas_extra', 'mensaje_dm', 'link1_titulo', 'link1_url'].forEach(n => {
                campo(n).value = '';
            });
            const seguir = campo('exigir_seguir');
            if (seguir) seguir.checked = false;
        }
        pintarPlantillas();
        pintarEtiquetas();
        contar();
    }

    function contar() {
        caja.contador.textContent = campo('mensaje_dm').value.length;
    }

    function canalActual() {
        const cuenta = datos.cuentas.find(x => String(x.id) === String(caja.cuenta.value));
        return (cuenta && cuenta.canal) || datos.canal;
    }

    function ajustarPorCuenta() {
        const esInstagram = canalActual() === 'instagram';
        modalEl.querySelectorAll('.solo-instagram').forEach(e => e.classList.toggle('d-none', !esInstagram));
        if (!esInstagram) {
            const seguir = campo('exigir_seguir');
            if (seguir) seguir.checked = false;
        }
    }

    function sincronizarAcepto() {
        caja.activar.disabled = !caja.acepto.checked || estado.enviando;
    }

    function cuentaActual() {
        return caja.cuenta.value;
    }

    function nombreCuenta() {
        const c = datos.cuentas.find(x => String(x.id) === String(cuentaActual()));
        return c ? c.nombre : '';
    }

    function tarjetaPublicacion(valor, nombre, tipo) {
        const ancha = tipo === 'todas' || tipo === 'mencion';
        const col = crear('div', ancha ? 'col-12 col-md-4 align-self-start' : 'col-6 col-md-4');
        const etiqueta = crear('label', 'asis-publicacion');
        const radio = document.createElement('input');
        radio.type = 'radio';
        radio.name = 'asis_publicacion';
        radio.value = valor;
        radio.checked = estado.eleccion === valor;
        radio.addEventListener('change', () => {
            estado.eleccion = valor;
            estado.tipo = tipo;
            estado.textoPublicacion = nombre;
            mostrarError('');
        });
        etiqueta.append(radio);
        return {col, etiqueta, radio};
    }

    function pintarPublicaciones(lista) {
        const nodos = [];
        const todas = tarjetaPublicacion('todas', 'todas las publicaciones', 'todas');
        const cuerpoTodas = crear('span', 'asis-publicacion-tarjeta asis-todas');
        const icono = crear('i', 'fa fa-layer-group');
        icono.setAttribute('aria-hidden', 'true');
        cuerpoTodas.append(icono, crear('span', '', 'Todas las publicaciones'));
        todas.etiqueta.append(cuerpoTodas);
        todas.col.append(todas.etiqueta);
        nodos.push(todas.col);
        const conocidas = new Set(lista.map(p => p.id));
        const extra = (estado.eleccion && estado.tipo === 'publicacion' && !conocidas.has(estado.eleccion))
            ? [{id: estado.eleccion, imagen: '', texto: 'Publicación elegida desde su tarjeta', tipo: 'Publicación', icono: 'fa fa-image', fecha: ''}]
            : [];
        extra.concat(lista).forEach(p => {
            const nombre = p.texto || ('la publicación del ' + (p.fecha || 'sin fecha'));
            const t = tarjetaPublicacion(p.id, nombre, 'publicacion');
            if (estado.eleccion === p.id) estado.textoPublicacion = nombre;
            const cuerpo = crear('span', 'asis-publicacion-tarjeta');
            if (p.imagen) {
                const imagen = document.createElement('img');
                imagen.className = 'asis-publicacion-imagen';
                imagen.src = p.imagen;
                imagen.alt = '';
                imagen.loading = 'lazy';
                imagen.referrerPolicy = 'no-referrer';
                cuerpo.append(imagen);
            } else {
                const vacio = crear('span', 'asis-publicacion-imagen');
                const i = crear('i', p.icono || 'fa fa-image');
                i.setAttribute('aria-hidden', 'true');
                vacio.append(i);
                cuerpo.append(vacio);
            }
            const texto = crear('span', 'asis-publicacion-texto', p.texto || 'Sin texto');
            if (p.fecha) texto.append(crear('span', 'asis-publicacion-fecha', p.tipo + ' · ' + p.fecha));
            cuerpo.append(texto);
            t.etiqueta.append(cuerpo);
            t.col.append(t.etiqueta);
            nodos.push(t.col);
        });
        caja.publicaciones.replaceChildren(...nodos);
    }

    function pintarHistorias(lista) {
        if (!caja.historias) return;
        const nodos = [];
        const mencion = tarjetaPublicacion('mencion', 'las menciones en historias', 'mencion');
        const cuerpoMencion = crear('span', 'asis-publicacion-tarjeta asis-todas');
        const arroba = crear('i', 'fa fa-at');
        arroba.setAttribute('aria-hidden', 'true');
        cuerpoMencion.append(arroba, crear('span', '', 'Cuando me mencionen en una historia'));
        mencion.etiqueta.append(cuerpoMencion);
        mencion.col.append(mencion.etiqueta);
        nodos.push(mencion.col);
        lista.forEach(h => {
            const nombre = 'la ' + h.texto.charAt(0).toLowerCase() + h.texto.slice(1);
            const t = tarjetaPublicacion(h.id, nombre, 'historia');
            if (estado.eleccion === h.id) estado.textoPublicacion = nombre;
            const cuerpo = crear('span', 'asis-publicacion-tarjeta');
            if (h.imagen) {
                const imagen = document.createElement('img');
                imagen.className = 'asis-publicacion-imagen';
                imagen.src = h.imagen;
                imagen.alt = '';
                imagen.loading = 'lazy';
                imagen.referrerPolicy = 'no-referrer';
                cuerpo.append(imagen);
            } else {
                const vacio = crear('span', 'asis-publicacion-imagen');
                const i = crear('i', h.icono || 'fa fa-clock');
                i.setAttribute('aria-hidden', 'true');
                vacio.append(i);
                cuerpo.append(vacio);
            }
            const texto = crear('span', 'asis-publicacion-texto', h.texto);
            texto.append(crear('span', 'asis-publicacion-fecha', h.tipo + ' · ' + h.fecha));
            cuerpo.append(texto);
            t.etiqueta.append(cuerpo);
            t.col.append(t.etiqueta);
            nodos.push(t.col);
        });
        caja.historias.replaceChildren(...nodos);
    }

    function urlPublicaciones() {
        const parametros = new URLSearchParams({action: 'publicaciones', sesion_id: cuentaActual()});
        return datos.url + (datos.url.indexOf('?') === -1 ? '?' : '&') + parametros.toString();
    }

    async function cargarPublicaciones() {
        const pedido = ++estado.pedido;
        pintarPublicaciones([]);
        pintarHistorias([]);
        caja.estado.textContent = 'Buscando tus publicaciones recientes…';
        try {
            const respuesta = await fetch(urlPublicaciones(), {headers: {'X-Requested-With': 'XMLHttpRequest'}});
            const json = await respuesta.json();
            if (pedido !== estado.pedido) return;
            pintarHistorias(json.historias || []);
            if (json.error) {
                caja.estado.textContent = (json.message || 'No pudimos traer las publicaciones.') + ' Puedes elegir «Todas las publicaciones».';
                return;
            }
            pintarPublicaciones(json.publicaciones);
            caja.estado.textContent = json.publicaciones.length
                ? 'Mostramos las ' + json.publicaciones.length + ' más recientes.'
                : 'Esta cuenta aún no tiene publicaciones recientes. Puedes elegir «Todas las publicaciones».';
        } catch (e) {
            if (pedido !== estado.pedido) return;
            caja.estado.textContent = 'No pudimos traer las publicaciones. Puedes elegir «Todas las publicaciones».';
        }
    }

    function dondeTexto() {
        if (estado.tipo === 'todas') return 'cualquiera de tus publicaciones';
        if (estado.tipo === 'mencion') return 'las menciones en historias';
        return '«' + estado.textoPublicacion + '»';
    }

    function ajustarPaso2() {
        const mencion = estado.tipo === 'mencion';
        const historia = estado.tipo === 'historia';
        document.getElementById('asisTitulo2').textContent = historia ? '¿Qué palabra deben escribir? (opcional)' : '¿Qué palabra deben comentar?';
        caja.bloquePalabras.classList.toggle('d-none', mencion);
        caja.bloquePublica.classList.toggle('d-none', mencion || historia);
        caja.notaPaso2.classList.toggle('d-none', !(mencion || historia));
        caja.notaPaso2.textContent = mencion
            ? 'Las menciones no llevan palabra clave ni respuesta pública: sigue al mensaje privado.'
            : 'Las historias no tienen respuesta pública. Si dejas la palabra clave vacía, respondemos a cualquier respuesta que pida algo; no a emojis, risas ni saludos sueltos, ni si ya la atiende un asesor.';
    }

    function pintarResumen() {
        const lista = palabras();
        const boton = campo('link1_titulo').value.trim();
        const tarjeta = caja.tarjetaSwitch.checked;
        const seguir = campo('exigir_seguir') && campo('exigir_seguir').checked;
        const envio = seguir ? 'Le pedimos que siga la cuenta y toque un botón para recibir el mensaje.'
            : 'Le enviamos un mensaje privado' + (tarjeta ? ' con una tarjeta' : '') + (boton ? ' y el botón «' + boton + '».' : '.');
        if (estado.tipo === 'mencion') {
            caja.resumen.replaceChildren(...[
                'Alguien menciona a ' + nombreCuenta() + ' en su historia.',
                envio,
                'Si contesta o toca un botón, la conversación llega a tu bandeja.'
            ].map(t => crear('li', '', t)));
            return;
        }
        if (estado.tipo === 'historia') {
            const que = lista.length ? 'con ' + lista.slice(0, 3).map(p => '«' + p + '»').join(', ') + (lista.length > 3 ? ' u otras ' + (lista.length - 3) + ' palabras' : '') : 'con cualquier cosa que pida algo';
            caja.resumen.replaceChildren(...[
                'Alguien responde ' + dondeTexto() + ' de ' + nombreCuenta() + ' ' + que + '.',
                envio,
                'Si contesta o toca un botón, la conversación llega a tu bandeja.'
            ].map(t => crear('li', '', t)));
            return;
        }
        const primeras = lista.slice(0, 3).map(p => '«' + p + '»').join(', ');
        const quien = lista.length > 3 ? primeras + ' u otras ' + (lista.length - 3) + ' palabras' : (primeras || '«»');
        const publica = campo('respuesta_publica').value.trim() || campo('respuestas_publicas_extra').value.split('\n')[0] || '';
        const pasos = [
            'Alguien comenta ' + quien + ' en ' + dondeTexto() + ' de ' + nombreCuenta() + '.',
            'Respondemos bajo su comentario: «' + publica + '»',
            envio,
            'Si contesta o toca un botón, la conversación llega a tu bandeja.'
        ];
        caja.resumen.replaceChildren(...pasos.map(t => crear('li', '', t)));
    }

    function validar(paso) {
        if (paso === 1) {
            if (!cuentaActual()) return 'Elige la cuenta.';
            if (!estado.eleccion) return 'Elige una publicación, una historia, las menciones o «Todas las publicaciones».';
        }
        if (paso === 2 && estado.tipo !== 'mencion') {
            const sinPalabra = estado.tipo === 'historia' && !palabras().length;
            if (!sinPalabra && !palabras().some(p => p.length >= 2)) return 'Escribe al menos una palabra clave de 2 letras o más.';
            if (estado.tipo !== 'historia' && !campo('respuesta_publica').value.trim() && !campo('respuestas_publicas_extra').value.trim()) return 'Escribe la respuesta pública.';
        }
        if (paso === 3) {
            if (!caja.acepto.checked) return 'Marca la casilla para confirmar que entiendes lo que pasará.';
            const mensaje = campo('mensaje_dm').value.trim();
            if (!mensaje) return 'Escribe el mensaje privado.';
            if (mensaje.length > 640) return 'El mensaje privado admite hasta 640 caracteres.';
            const boton = campo('link1_titulo').value.trim();
            const url = campo('link1_url').value.trim();
            if (boton || url) {
                if (!boton || !url) return 'Al botón le falta el texto o la dirección.';
                if (!/^https:\/\/\S+\.\S+/i.test(url)) return 'La dirección del enlace debe empezar con https://';
            }
            if (caja.tarjetaSwitch.checked) {
                if (!campo('tarjeta_titulo').value.trim()) return 'La tarjeta necesita un título.';
                const archivo = campo('tarjeta_imagen').files[0];
                if (archivo && !/^image\/(jpeg|png)$/.test(archivo.type)) return 'La imagen debe ser JPG o PNG.';
                if (archivo && archivo.size > 3 * 1024 * 1024) return 'La imagen debe pesar hasta 3 MB.';
            }
        }
        return '';
    }

    function irPaso(paso) {
        estado.paso = paso;
        mostrarError('');
        caja.secciones.forEach(s => s.classList.toggle('d-none', s.dataset.paso !== String(paso)));
        caja.pasos.forEach(p => {
            const n = Number(p.dataset.paso);
            p.classList.toggle('activo', n === paso);
            p.classList.toggle('hecho', n < paso);
            if (n === paso) p.setAttribute('aria-current', 'step'); else p.removeAttribute('aria-current');
        });
        caja.atras.classList.toggle('d-none', paso === 1);
        caja.siguiente.classList.toggle('d-none', paso === 3);
        caja.activar.classList.toggle('d-none', paso !== 3);
        if (paso === 2) ajustarPaso2();
        if (paso === 3) {
            caja.notaMencion.classList.toggle('d-none', estado.tipo !== 'mencion');
            sincronizarAcepto();
            const bloqueSeguir = modalEl.querySelector('.asis-seguir');
            if (bloqueSeguir) {
                const sinSeguir = estado.tipo === 'mencion' || estado.tipo === 'historia' || canalActual() !== 'instagram';
                bloqueSeguir.classList.toggle('d-none', sinSeguir);
                if (sinSeguir) campo('exigir_seguir').checked = false;
            }
            pintarResumen();
        }
        modalEl.querySelector('.modal-body').scrollTop = 0;
    }

    function nombreRegla() {
        const p = datos.plantillas.find(x => x.clave === estado.plantilla);
        const primera = palabras()[0] || '';
        if (estado.tipo === 'mencion') return 'Menciones en historias';
        if (estado.tipo === 'historia') return ('Historia · ' + (primera || 'cualquier respuesta')).slice(0, 120);
        return ((p ? p.nombre : 'Respuesta automática') + ' · ' + primera).slice(0, 120);
    }

    async function enviar(ev) {
        ev.preventDefault();
        if (estado.enviando) return;
        for (const paso of [1, 2, 3]) {
            const falla = validar(paso);
            if (falla) {
                irPaso(paso);
                mostrarError(falla);
                return;
            }
        }
        campo('nombre').value = nombreRegla();
        campo('media_id').value = estado.tipo === 'todas' ? '' : (estado.tipo === 'mencion' ? 'solo_menciones' : estado.eleccion);
        if (estado.tipo === 'mencion') campo('keywords').value = '';
        if (estado.tipo === 'mencion' || estado.tipo === 'historia') {
            campo('respuesta_publica').value = '';
            campo('respuestas_publicas_extra').value = '';
        }
        if (!caja.tarjetaSwitch.checked) {
            campo('tarjeta_titulo').value = '';
            campo('tarjeta_subtitulo').value = '';
            campo('tarjeta_imagen').value = '';
        }
        estado.enviando = true;
        caja.activar.disabled = true;
        try {
            const respuesta = await fetch(datos.url, {
                method: 'POST', body: new FormData(form), headers: {'X-Requested-With': 'XMLHttpRequest'}
            });
            const json = await respuesta.json();
            if (json.error) {
                mostrarError(json.message || 'No pudimos guardar la respuesta. Revisa los datos.');
                return;
            }
            estado.creada = true;
            caja.secciones.forEach(s => s.classList.toggle('d-none', s.dataset.paso !== 'listo'));
            caja.listoTexto.textContent = 'Desde ahora responderemos a quien comente ' + palabras().map(p => '«' + p + '»').join(', ') + ' en ' + dondeTexto() + '.';
            document.getElementById('asisCabecera').classList.add('d-none');
            [caja.atras, caja.cancelar, caja.siguiente, caja.activar].forEach(b => b.classList.add('d-none'));
            caja.ver.classList.remove('d-none');
            caja.titulo.textContent = 'Listo';
        } catch (e) {
            mostrarError('No pudimos conectar con el servidor. Inténtalo de nuevo.');
        } finally {
            estado.enviando = false;
            sincronizarAcepto();
        }
    }

    function reiniciar(cuenta, publicacion) {
        form.reset();
        estado.plantilla = null;
        estado.creada = false;
        estado.eleccion = publicacion || null;
        estado.tipo = publicacion ? 'publicacion' : '';
        estado.textoPublicacion = publicacion ? 'la publicación elegida' : '';
        caja.tarjetaCampos.classList.add('d-none');
        pintarVistaTarjeta();
        document.getElementById('asisCabecera').classList.remove('d-none');
        caja.cancelar.classList.remove('d-none');
        caja.ver.classList.add('d-none');
        caja.titulo.textContent = 'Crear respuesta automática';
        if (cuenta) caja.cuenta.value = String(cuenta);
        ajustarPorCuenta();
        const una = datos.cuentas.length === 1;
        caja.cuenta.classList.toggle('d-none', una);
        caja.cuentaUna.classList.toggle('d-none', !una);
        caja.cuentaUna.textContent = una ? datos.cuentas[0].nombre : '';
        pintarPlantillas();
        pintarEtiquetas();
        contar();
        irPaso(1);
        cargarPublicaciones();
    }

    function pintarVistaTarjeta() {
        caja.vistaTitulo.textContent = campo('tarjeta_titulo').value.trim() || 'Tu título';
        caja.vistaSubtitulo.textContent = campo('tarjeta_subtitulo').value.trim();
        caja.vistaBoton.textContent = campo('link1_titulo').value.trim() || 'Botón';
        const archivo = campo('tarjeta_imagen').files[0];
        if (estado.urlVista) URL.revokeObjectURL(estado.urlVista);
        estado.urlVista = archivo && /^image\/(jpeg|png)$/.test(archivo.type) ? URL.createObjectURL(archivo) : '';
        caja.vistaImagen.style.backgroundImage = estado.urlVista ? 'url("' + estado.urlVista + '")' : '';
        caja.vistaImagen.classList.toggle('con-imagen', !!estado.urlVista);
    }

    caja.tarjetaSwitch.addEventListener('change', () => {
        caja.tarjetaCampos.classList.toggle('d-none', !caja.tarjetaSwitch.checked);
        pintarVistaTarjeta();
    });
    ['tarjeta_titulo', 'tarjeta_subtitulo', 'tarjeta_imagen', 'link1_titulo'].forEach(n => {
        campo(n).addEventListener('input', pintarVistaTarjeta);
        campo(n).addEventListener('change', pintarVistaTarjeta);
    });

    caja.plantillas.addEventListener('click', ev => {
        const boton = ev.target.closest('.asis-plantilla');
        if (boton) aplicarPlantilla(boton.dataset.clave);
    });
    caja.acepto.addEventListener('change', sincronizarAcepto);
    caja.cuenta.addEventListener('change', () => {
        ajustarPorCuenta();
        estado.eleccion = null;
        cargarPublicaciones();
    });
    campo('keywords').addEventListener('input', pintarEtiquetas);
    campo('mensaje_dm').addEventListener('input', contar);
    caja.siguiente.addEventListener('click', () => {
        const falla = validar(estado.paso);
        if (falla) {
            mostrarError(falla);
            return;
        }
        irPaso(estado.paso + 1);
    });
    caja.atras.addEventListener('click', () => irPaso(estado.paso - 1));
    caja.ver.addEventListener('click', () => location.assign(datos.url));
    form.addEventListener('submit', enviar);
    ['input', 'change'].forEach(tipo => form.addEventListener(tipo, () => {
        if (estado.paso === 3) pintarResumen();
    }));
    modalEl.addEventListener('hidden.bs.modal', () => {
        if (estado.creada) location.assign(datos.url);
    });

    document.querySelectorAll('[data-abrir-asistente]').forEach(boton => boton.addEventListener('click', () => {
        reiniciar(datos.cuentas.length ? datos.cuentas[0].id : null, null);
        modal.show();
    }));

    if (datos.abrir) {
        reiniciar(datos.cuenta || datos.cuentas[0].id, datos.publicacion || null);
        modal.show();
    }
})();
