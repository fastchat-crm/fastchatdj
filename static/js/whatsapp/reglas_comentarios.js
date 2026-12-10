(function () {
    const modalEl = document.getElementById('modalRegla');
    const modal = new bootstrap.Modal(modalEl);
    const form = document.getElementById('formRegla');
    const csrf = form.querySelector('[name=csrfmiddlewaretoken]').value;
    const chkSeguir = form.querySelector('#chkReglaSeguir');
    const aceptarEl = document.getElementById('modalAceptar');
    const errorEl = form.querySelector('#reglaError');
    const resumenEl = form.querySelector('#rfResumen');
    const precedenciaEl = form.querySelector('#rfPrecedencia');
    const aceptoEl = form.querySelector('#rfAcepto');
    const aceptoCasilla = form.querySelector('#rfAceptoCasilla');
    const chkActiva = form.querySelector('#chkReglaActiva');
    const chkPorDm = form.querySelector('#chkReglaPorDm');
    const chkMencion = form.querySelector('#chkReglaPorMencion');
    const hacePublica = form.querySelector('#rfHacePublica');
    const haceDm = form.querySelector('#rfHaceDm');
    const cajaPublicacion = form.querySelector('#rfPublicacion');
    const cajaElegida = form.querySelector('#rfElegida');
    const cajaLista = form.querySelector('#rfLista');
    const listaEstado = form.querySelector('#rfListaEstado');
    const listaOpciones = form.querySelector('#rfListaOpciones');
    const PASOS = ['donde', 'cuando', 'que', 'mas'];
    const publicacionesPorCuenta = {};
    let elegida = null;
    let pasoActual = 'donde';

    function leerDatos(id) {
        const nodo = document.getElementById(id);
        if (!nodo) return null;
        try { return JSON.parse(nodo.textContent); } catch (e) { return null; }
    }

    const datosPublicacion = leerDatos('raPublicacion');

    function primera(texto, limite) {
        const limpio = (texto || '').replace(/\s+/g, ' ').trim();
        return limpio.length > limite ? limpio.slice(0, limite - 1) + '…' : limpio;
    }

    function esComentario(datos) {
        return datos.media !== 'solo_menciones' && datos.historia !== '1';
    }

    function lineasDe(datos) {
        const palabras = (datos.keywords || '').split(',').map(p => p.trim()).filter(Boolean).slice(0, 4).map(p => '«' + p + '»').join(', ');
        const mencion = datos.media === 'solo_menciones';
        const historia = !mencion && datos.historia === '1';
        const comentario = !mencion && !historia;
        const donde = datos.media ? (datos.enEsta ? ' en esta publicación' : ' en esa publicación') : ' en cualquiera de tus publicaciones';
        const intencion = primera(datos.intencion, 80);
        const lineas = [];
        if (mencion) lineas.push('Alguien menciona tu cuenta en su historia. Se responde una vez al día por persona.');
        else if (historia) lineas.push('Alguien responde a esa historia' + (palabras ? ' con ' + palabras : ' pidiendo algo (no a emojis ni saludos sueltos)') + '.');
        else if (!palabras && intencion) lineas.push('Alguien comenta algo que, según la IA, quiere decir «' + intencion + '»' + donde + '.');
        else lineas.push('Alguien comenta ' + (palabras || 'cualquier cosa') + donde + '.');
        if (comentario && palabras && intencion) lineas.push('Si ninguna palabra coincide, la IA revisa si quiere decir «' + intencion + '».');
        if (comentario && datos.pordm) lineas.push('También si te escribe por mensaje directo o responde una historia con ' + (palabras || 'esas palabras') + '.');
        if (!mencion && datos.pormencion) lineas.push('También si alguien menciona tu cuenta en su historia, una vez al día por persona.');
        const publica = datos.publica || (datos.variantes || '').split('\n')[0];
        if (comentario && publica) lineas.push('Respondemos bajo su comentario: «' + primera(publica, 90) + '»');
        if (datos.dm && datos.apertura && datos.boton) lineas.push('Le enviamos por privado «' + primera(datos.apertura, 90) + '» con el botón «' + primera(datos.boton, 20) + '». Al tocarlo recibe: «' + primera(datos.dm, 120) + '»');
        else if (datos.dm) lineas.push((comentario ? 'Le enviamos un mensaje privado: «' : 'Le respondemos por mensaje privado: «') + primera(datos.dm, 120) + '»');
        if (!(comentario && publica) && !datos.dm) lineas.push('No responde ni escribe: activa al menos una acción en «¿Qué hace?».');
        else lineas.push('Si contesta o toca un botón, la conversación llega a tu bandeja.');
        return lineas;
    }

    const TEXTOS_ACEPTACION = {titulo: 'Antes de activar', boton: 'Activar', icono: 'fa fa-bolt', peligro: false,
        casilla: 'Entiendo que esto se enviará solo, sin que yo lo apruebe cada vez.'};

    function pedirAceptacion(lineas, conLimites = true, propios = {}) {
        const textos = Object.assign({}, TEXTOS_ACEPTACION, propios);
        if (!aceptarEl) return Promise.resolve(confirm(lineas.join('\n') + '\n\n' + textos.casilla + ' ¿' + textos.boton + '?'));
        return new Promise(resolver => {
            const ventana = bootstrap.Modal.getOrCreateInstance(aceptarEl);
            const casilla = aceptarEl.querySelector('#aceptarCasilla');
            const boton = aceptarEl.querySelector('#aceptarActivar');
            const limites = aceptarEl.querySelector('.ra-limites');
            if (limites) limites.classList.toggle('d-none', !conLimites);
            aceptarEl.querySelector('#aceptarTitulo').textContent = textos.titulo;
            aceptarEl.querySelector('label[for=aceptarCasilla]').textContent = textos.casilla;
            const icono = document.createElement('i');
            icono.className = textos.icono;
            icono.setAttribute('aria-hidden', 'true');
            boton.replaceChildren(icono, ' ' + textos.boton);
            boton.classList.toggle('btn-danger', !!textos.peligro);
            boton.classList.toggle('btn-primary', !textos.peligro);
            aceptarEl.querySelector('#aceptarLista').replaceChildren(...lineas.map(t => {
                const li = document.createElement('li');
                li.textContent = t;
                return li;
            }));
            casilla.checked = false;
            boton.disabled = true;
            let aceptado = false;
            const alMarcar = () => { boton.disabled = !casilla.checked; };
            const alActivar = () => { aceptado = true; ventana.hide(); };
            const alCerrar = () => {
                casilla.removeEventListener('change', alMarcar);
                boton.removeEventListener('click', alActivar);
                aceptarEl.removeEventListener('hidden.bs.modal', alCerrar);
                resolver(aceptado);
            };
            casilla.addEventListener('change', alMarcar);
            boton.addEventListener('click', alActivar);
            aceptarEl.addEventListener('hidden.bs.modal', alCerrar);
            ventana.show();
        });
    }

    const tarjetaActual = form.querySelector('#reglaTarjetaActual');
    const tarjetaMiniatura = tarjetaActual.querySelector('img');

    function mostrarImagenActual(url) {
        tarjetaMiniatura.src = url || '';
        tarjetaActual.classList.toggle('d-none', !url);
        form.querySelector('#chkReglaQuitarImagen').checked = false;
    }

    function refrescarSeguir() {
        if (!chkSeguir) return;
        chkSeguir.closest('.regla-sub').classList.toggle('activo', chkSeguir.checked);
    }

    function radio(nombre) {
        const marcado = form.querySelector('input[name=' + nombre + ']:checked');
        return marcado ? marcado.value : '';
    }

    function marcar(nombre, valor) {
        const opcion = form.querySelector('input[name=' + nombre + '][value="' + valor + '"]');
        if (opcion) opcion.checked = true;
    }

    function cuentaElegida() {
        return form.sesion_id.value;
    }

    function mostrarError(texto, paso) {
        errorEl.textContent = texto;
        errorEl.classList.remove('d-none');
        if (paso) irA(paso);
        errorEl.scrollIntoView({block: 'nearest'});
    }

    function limpiarError() {
        errorEl.textContent = '';
        errorEl.classList.add('d-none');
    }

    function irA(paso) {
        const boton = form.querySelector('#rf-tab-' + paso);
        if (boton) bootstrap.Tab.getOrCreateInstance(boton).show();
    }

    function pintarPie() {
        const indice = PASOS.indexOf(pasoActual);
        form.querySelector('#rfAnterior').disabled = indice <= 0;
        form.querySelector('#rfSiguiente').disabled = indice >= PASOS.length - 1;
    }

    function activarCampos(contenedor, activo) {
        contenedor.querySelectorAll('input, textarea, select').forEach(campo => { campo.disabled = !activo; });
        contenedor.classList.toggle('rf-apagado', !activo);
    }

    function pintarElegida() {
        const img = cajaElegida.querySelector('.rf-elegida-imagen');
        const icono = cajaElegida.querySelector('.rf-elegida-icono');
        const extracto = cajaElegida.querySelector('.rf-elegida-extracto');
        if (!elegida) {
            cajaElegida.classList.add('d-none');
            return;
        }
        const conImagen = typeof elegida.imagen === 'string' && elegida.imagen.indexOf('https://') === 0;
        img.classList.toggle('d-none', !conImagen);
        icono.classList.toggle('d-none', conImagen);
        img.src = conImagen ? elegida.imagen : '';
        extracto.textContent = elegida.texto || elegida.tipo || ('Publicación ' + elegida.id);
        cajaElegida.classList.remove('d-none');
    }

    function elegir(publicacion) {
        elegida = publicacion;
        form.media_id.value = publicacion ? publicacion.id : '';
        pintarElegida();
        cajaLista.classList.toggle('d-none', !!publicacion);
        pintarResumen();
    }

    function pintarLista(lista) {
        listaOpciones.replaceChildren(...lista.map(p => {
            const boton = document.createElement('button');
            boton.type = 'button';
            boton.className = 'rf-pub-opcion';
            boton.setAttribute('aria-pressed', form.media_id.value === p.id ? 'true' : 'false');
            if (typeof p.imagen === 'string' && p.imagen.indexOf('https://') === 0) {
                const img = document.createElement('img');
                img.src = p.imagen;
                img.alt = '';
                img.width = 44;
                img.height = 44;
                img.loading = 'lazy';
                img.referrerPolicy = 'no-referrer';
                boton.appendChild(img);
            } else {
                const icono = document.createElement('span');
                icono.className = 'rf-pub-icono';
                const i = document.createElement('i');
                i.className = p.icono || 'fa fa-image';
                i.setAttribute('aria-hidden', 'true');
                icono.appendChild(i);
                boton.appendChild(icono);
            }
            const texto = document.createElement('span');
            texto.className = 'rf-pub-texto';
            texto.textContent = p.texto || p.tipo || 'Sin texto';
            const fecha = document.createElement('span');
            fecha.className = 'rf-pub-fecha';
            fecha.textContent = [p.tipo, p.fecha].filter(Boolean).join(' · ');
            texto.appendChild(fecha);
            boton.appendChild(texto);
            boton.addEventListener('click', () => elegir(p));
            return boton;
        }));
    }

    function cargarPublicaciones() {
        const cuenta = cuentaElegida();
        if (!cuenta) return Promise.resolve([]);
        if (publicacionesPorCuenta[cuenta]) return Promise.resolve(publicacionesPorCuenta[cuenta]);
        return fetch('?action=publicaciones&sesion_id=' + encodeURIComponent(cuenta), {headers: {'X-Requested-With': 'XMLHttpRequest'}})
            .then(r => r.json())
            .then(j => {
                if (j.error) throw new Error(j.message || 'No pudimos traer las publicaciones.');
                publicacionesPorCuenta[cuenta] = j.publicaciones || [];
                return publicacionesPorCuenta[cuenta];
            });
    }

    function abrirLista() {
        cajaLista.classList.remove('d-none');
        listaEstado.textContent = 'Cargando publicaciones…';
        listaOpciones.replaceChildren();
        cargarPublicaciones().then(lista => {
            listaEstado.textContent = lista.length ? 'Elige la publicación:' : 'Esta cuenta no tiene publicaciones recientes para elegir.';
            pintarLista(lista);
        }).catch(error => {
            listaEstado.textContent = error.message || 'No pudimos traer las publicaciones. Inténtalo de nuevo.';
        });
    }

    function completarElegida(mediaId) {
        if (datosPublicacion && datosPublicacion.media_id === mediaId) {
            elegir({id: mediaId, imagen: datosPublicacion.imagen, texto: datosPublicacion.texto, tipo: datosPublicacion.nombre_tipo});
            return;
        }
        elegir({id: mediaId, imagen: '', texto: '', tipo: ''});
        cargarPublicaciones().then(lista => {
            const encontrada = lista.find(p => p.id === mediaId);
            if (encontrada && form.media_id.value === mediaId) elegir(encontrada);
        }).catch(() => {});
    }

    function aplicarAlcance() {
        const alcance = radio('alcance');
        const enPublicacion = alcance === 'publicacion';
        cajaPublicacion.classList.toggle('d-none', !enPublicacion);
        if (alcance === 'cuenta') form.media_id.value = '';
        if (alcance === 'historia' || alcance === 'menciones') form.media_id.value = form.dataset.mediaOriginal || '';
        if (enPublicacion) {
            if (elegida) form.media_id.value = elegida.id;
            else abrirLista();
        }
        if (alcance === 'menciones') marcar('cuando', 'todos');
        form.querySelector('[data-rf-cuando-comentario]').classList.toggle('d-none', alcance === 'menciones');
        aplicarCuando();
    }

    function aplicarCuando() {
        const conPalabras = radio('cuando') === 'palabras' && radio('alcance') !== 'menciones';
        const cajaPalabras = form.querySelector('#rfPalabras');
        cajaPalabras.classList.toggle('d-none', !conPalabras);
        activarCampos(cajaPalabras, conPalabras);
        const deHistoria = radio('alcance') === 'historia';
        chkPorDm.disabled = !conPalabras && !deHistoria;
        if (chkPorDm.disabled) chkPorDm.checked = false;
        pintarResumen();
    }

    function aplicarAcciones() {
        [[hacePublica, 'publica'], [haceDm, 'dm']].forEach(([interruptor, clave]) => {
            const caja = form.querySelector('[data-rf-accion="' + clave + '"] .rf-accion-campos');
            activarCampos(caja, interruptor.checked);
            caja.classList.toggle('d-none', !interruptor.checked);
        });
        pintarResumen();
    }

    function quiereActivar() {
        return chkActiva.checked && (form.action.value === 'add' || form.dataset.estabaActiva === '0');
    }

    function datosDelFormulario() {
        const alcance = radio('alcance');
        const conPalabras = radio('cuando') === 'palabras' && alcance !== 'menciones';
        const media = form.media_id.value.trim();
        return {
            keywords: conPalabras ? form.keywords.value : '', intencion: conPalabras ? form.intencion.value : '', media: media,
            enEsta: !!(datosPublicacion && media && media === datosPublicacion.media_id),
            publica: hacePublica.checked ? form.respuesta_publica.value : '',
            variantes: hacePublica.checked ? form.respuestas_publicas_extra.value : '',
            dm: haceDm.checked ? form.mensaje_dm.value : '',
            apertura: haceDm.checked ? form.mensaje_apertura.value : '', boton: haceDm.checked ? form.boton_apertura.value : '',
            historia: alcance === 'historia' ? '1' : '0',
            pordm: chkPorDm.checked, pormencion: !!(chkMencion && chkMencion.checked && !chkMencion.closest('.d-none')),
        };
    }

    function textoPrecedencia(alcance) {
        if (alcance === 'publicacion') return 'En esa publicación va antes que las reglas generales de la cuenta: si coincide, las generales no se usan para ese comentario.';
        if (alcance === 'cuenta') return 'Se usa cuando la publicación no tiene una respuesta propia que coincida. Entre las generales, gana la de orden menor.';
        return '';
    }

    function pintarResumen() {
        const datos = datosDelFormulario();
        resumenEl.replaceChildren(...lineasDe(datos).map(t => {
            const li = document.createElement('li');
            li.textContent = t;
            return li;
        }));
        const alcance = radio('alcance');
        precedenciaEl.textContent = textoPrecedencia(alcance);
        precedenciaEl.classList.toggle('d-none', !precedenciaEl.textContent);
        if (!chkActiva.checked) {
            precedenciaEl.textContent = 'Queda pausada: no responde hasta que la actives.';
            precedenciaEl.classList.remove('d-none');
        }
        aceptoEl.classList.toggle('d-none', !quiereActivar());
    }

    function nombreSugerido(datos) {
        const palabra = (datos.keywords || '').split(',').map(p => p.trim()).filter(Boolean)[0];
        let nombre = palabra ? 'Comentarios con «' + palabra + '»' : (datos.intencion ? primera(datos.intencion, 60) : 'Todos los comentarios');
        if (datos.media === 'solo_menciones') nombre = 'Menciones en historias';
        else if (datos.historia === '1') nombre = 'Respuestas a una historia';
        else if (datos.media) nombre += ' · una publicación';
        return nombre.slice(0, 120);
    }

    function reiniciar() {
        form.reset();
        limpiarError();
        elegida = null;
        pintarElegida();
        cajaLista.classList.add('d-none');
        form.dataset.historia = '0';
        form.dataset.mediaOriginal = '';
        form.dataset.teniaImagen = '';
        form.pk.value = '';
        form.media_id.value = '';
        form.sesion_id.disabled = false;
        form.querySelectorAll('[data-rf-solo]').forEach(op => op.classList.add('d-none'));
        mostrarImagenActual('');
        refrescarSeguir();
        aceptoCasilla.checked = false;
    }

    function abrirNueva(publicacion) {
        reiniciar();
        form.action.value = 'add';
        form.dataset.estabaActiva = '0';
        chkActiva.checked = true;
        marcar('cuando', 'palabras');
        hacePublica.checked = true;
        haceDm.checked = true;
        if (publicacion) {
            form.sesion_id.value = String(publicacion.cuenta_id);
            form.sesion_id.disabled = true;
            marcar('alcance', 'publicacion');
            completarElegida(publicacion.media_id);
        } else {
            marcar('alcance', 'cuenta');
        }
        modalEl.querySelector('.modal-title').textContent = publicacion ? 'Nueva respuesta para esta publicación' : 'Nueva respuesta automática';
        aplicarAlcance();
        aplicarAcciones();
        irA('donde');
        modal.show();
    }

    if (chkSeguir) chkSeguir.addEventListener('change', refrescarSeguir);

    document.querySelectorAll('.btn-edit').forEach(btn => btn.addEventListener('click', () => {
        reiniciar();
        const d = btn.dataset;
        form.action.value = 'change';
        form.pk.value = d.id;
        form.dataset.estabaActiva = d.activa;
        form.dataset.historia = d.historia || '0';
        form.dataset.mediaOriginal = d.media || '';
        form.dataset.teniaImagen = d.tarjetaImagen ? '1' : '';
        form.nombre.value = d.nombre;
        form.sesion_id.value = d.sesion;
        form.sesion_id.disabled = true;
        form.keywords.value = d.keywords;
        form.intencion.value = d.intencion || '';
        form.respuesta_publica.value = d.publica;
        form.respuestas_publicas_extra.value = d.variantes || '';
        form.mensaje_dm.value = d.dm;
        form.mensaje_apertura.value = d.apertura || '';
        form.boton_apertura.value = d.boton || '';
        chkPorDm.checked = d.pordm === '1';
        if (chkMencion) chkMencion.checked = d.pormencion === '1';
        form.tarjeta_titulo.value = d.tarjetaTitulo || '';
        form.tarjeta_subtitulo.value = d.tarjetaSubtitulo || '';
        mostrarImagenActual(d.tarjetaImagen);
        form.mensaje_seguimiento.value = d.seguimiento || '';
        form.minutos_seguimiento.value = d.minutos || 60;
        [1, 2].forEach(n => {
            form['link' + n + '_titulo'].value = d['link' + n + 'Titulo'] || '';
            form['link' + n + '_url'].value = d['link' + n + 'Url'] || '';
        });
        if (chkSeguir) {
            chkSeguir.checked = d.seguir === '1';
            form.mensaje_no_sigue.value = d.nosigue || '';
        }
        refrescarSeguir();
        form.etiqueta_id.value = d.etiqueta;
        form.orden.value = d.orden;
        chkActiva.checked = d.activa === '1';
        let alcance = 'cuenta';
        if (d.media === 'solo_menciones') alcance = 'menciones';
        else if (d.historia === '1') alcance = 'historia';
        else if (d.media) alcance = 'publicacion';
        if (alcance === 'historia' || alcance === 'menciones') form.querySelector('[data-rf-solo="' + alcance + '"]').classList.remove('d-none');
        marcar('alcance', alcance);
        form.media_id.value = d.media || '';
        if (alcance === 'publicacion') completarElegida(d.media);
        marcar('cuando', d.keywords || d.intencion ? 'palabras' : 'todos');
        hacePublica.checked = !!(d.publica || d.variantes);
        haceDm.checked = !!(d.dm || d.apertura || d.tarjetaTitulo || d.seguir === '1');
        modalEl.querySelector('.modal-title').textContent = 'Editar respuesta automática';
        aplicarAlcance();
        aplicarAcciones();
        irA('donde');
        modal.show();
    }));

    document.querySelectorAll('[data-ra-nueva]').forEach(boton => boton.addEventListener('click', () => abrirNueva(null)));
    document.querySelectorAll('[data-ra-crear-pub]').forEach(boton => boton.addEventListener('click', () => abrirNueva(datosPublicacion)));

    form.querySelectorAll('input[name=alcance]').forEach(op => op.addEventListener('change', aplicarAlcance));
    form.querySelectorAll('input[name=cuando]').forEach(op => op.addEventListener('change', aplicarCuando));
    [hacePublica, haceDm].forEach(interruptor => interruptor.addEventListener('change', aplicarAcciones));
    form.sesion_id.addEventListener('change', () => {
        elegida = null;
        pintarElegida();
        if (radio('alcance') === 'publicacion') { form.media_id.value = ''; abrirLista(); }
        pintarResumen();
    });
    form.querySelector('#rfCambiarPublicacion').addEventListener('click', abrirLista);
    form.addEventListener('input', pintarResumen);
    form.addEventListener('change', pintarResumen);

    form.querySelectorAll('[data-rf-variable]').forEach(boton => boton.addEventListener('click', () => {
        const campo = form.querySelector('#' + boton.dataset.rfVariable);
        if (!campo || campo.disabled) return;
        const inicio = campo.selectionStart || campo.value.length;
        const fin = campo.selectionEnd || inicio;
        campo.value = campo.value.slice(0, inicio) + '{usuario}' + campo.value.slice(fin);
        campo.focus();
        campo.setSelectionRange(inicio + 9, inicio + 9);
        pintarResumen();
    }));

    form.querySelectorAll('.rf-pasos [data-bs-toggle="pill"]').forEach(boton => boton.addEventListener('shown.bs.tab', () => {
        pasoActual = boton.id.replace('rf-tab-', '');
        pintarPie();
    }));
    form.querySelector('#rfAnterior').addEventListener('click', () => irA(PASOS[Math.max(0, PASOS.indexOf(pasoActual) - 1)]));
    form.querySelector('#rfSiguiente').addEventListener('click', () => irA(PASOS[Math.min(PASOS.length - 1, PASOS.indexOf(pasoActual) + 1)]));
    pintarPie();

    function errorDelFormulario(datos) {
        const alcance = radio('alcance');
        if (alcance === 'publicacion' && !datos.media) return ['Elige la publicación o cambia a «En todas las publicaciones de la cuenta».', 'donde'];
        if (radio('cuando') === 'palabras' && alcance !== 'menciones' && alcance !== 'historia' && !datos.keywords.trim() && !datos.intencion.trim()) {
            return ['Escribe al menos una palabra clave o elige «Cualquier comentario».', 'cuando'];
        }
        if (hacePublica.checked && !datos.publica.trim() && !datos.variantes.trim()) return ['Escribe la respuesta pública o apaga «Responder en público».', 'que'];
        if (haceDm.checked && !datos.dm.trim()) return ['Escribe el mensaje privado o apaga «Enviar mensaje privado».', 'que'];
        if (!hacePublica.checked && !haceDm.checked && !form.etiqueta_id.value) return ['Elige qué hace: responder en público, enviar un mensaje privado o, al menos, poner una etiqueta.', 'que'];
        return null;
    }

    form.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        limpiarError();
        const datos = datosDelFormulario();
        const problema = errorDelFormulario(datos);
        if (problema) { mostrarError(problema[0], problema[1]); return; }
        if (!form.nombre.value.trim()) form.nombre.value = nombreSugerido(datos);
        const activar = quiereActivar();
        if (activar && !aceptoCasilla.checked) {
            mostrarError('Revisa «Esto es lo que pasará» y marca «Entiendo…» para activarla.');
            aceptoCasilla.focus();
            return;
        }
        const bloqueada = form.sesion_id.disabled;
        form.sesion_id.disabled = false;
        const fd = new FormData(form);
        form.sesion_id.disabled = bloqueada;
        if (activar) fd.append('acepto', '1');
        if (!haceDm.checked && form.dataset.teniaImagen === '1') fd.set('quitar_imagen', 'on');
        const guardar = form.querySelector('#rfGuardar');
        guardar.disabled = true;
        try {
            const r = await fetch('', {method: 'POST', body: fd, headers: {'X-Requested-With': 'XMLHttpRequest'}});
            const j = await r.json();
            if (j.error) { mostrarError(j.message || 'No se pudo guardar. Intenta de nuevo.'); return; }
            if (j.reload) location.reload();
        } catch (e) {
            mostrarError('No pudimos guardar. Revisa tu conexión y vuelve a intentarlo.');
        } finally {
            guardar.disabled = false;
        }
    });

    document.querySelectorAll('.btn-del').forEach(btn => btn.addEventListener('click', async () => {
        const aceptado = await pedirAceptacion(['Se elimina «' + btn.dataset.nombre + '». Dejará de responder a los comentarios nuevos.',
            'Los comentarios que ya atendió siguen igual.'], false,
            {titulo: 'Eliminar respuesta automática', boton: 'Eliminar', icono: 'fa fa-trash', peligro: true, casilla: 'Sí, quiero eliminarla.'});
        if (!aceptado) return;
        const fd = new FormData();
        fd.append('action', 'delete');
        fd.append('id', btn.dataset.id);
        fd.append('csrfmiddlewaretoken', csrf);
        const r = await fetch('', {method: 'POST', body: fd});
        const j = await r.json();
        if (!j.error) location.reload(); else alert(j.message || 'Error');
    }));

    document.querySelectorAll('.btn-toggle').forEach(btn => btn.addEventListener('click', async () => {
        const fd = new FormData();
        if (btn.dataset.activa === '0') {
            const editar = btn.closest('.ra-regla').querySelector('.btn-edit');
            const d = editar ? editar.dataset : {};
            const datos = {keywords: d.keywords, media: d.media, publica: d.publica, variantes: d.variantes, dm: d.dm, intencion: d.intencion,
                apertura: d.apertura, boton: d.boton, historia: d.historia, pordm: d.pordm === '1', pormencion: d.pormencion === '1',
                enEsta: !!(datosPublicacion && d.media && d.media === datosPublicacion.media_id)};
            const aceptado = await pedirAceptacion(lineasDe(datos), esComentario(datos));
            if (!aceptado) return;
            fd.append('acepto', '1');
        }
        fd.append('action', 'toggle_activa');
        fd.append('id', btn.dataset.id);
        fd.append('csrfmiddlewaretoken', csrf);
        const r = await fetch('', {method: 'POST', body: fd});
        const j = await r.json();
        if (!j.error) location.reload(); else alert(j.message || 'Error');
    }));

    document.querySelectorAll('.btn-cargar-base').forEach(btn => btn.addEventListener('click', async () => {
        const aceptado = await pedirAceptacion([
            'Se crean 9 reglas activas en «' + btn.dataset.nombre + '»: precio, agendar, comprar, información, disponibilidad, envíos, ubicación y horarios, reclamo y cortesía.',
            'Cada una responde sola, en público y por privado, a quien comente esas palabras.',
            'Las que ya existan con el mismo nombre no se tocan. Podrás editar o pausar cada una.'
        ]);
        if (!aceptado) return;
        btn.disabled = true;
        const fd = new FormData();
        fd.append('acepto', '1');
        fd.append('action', 'cargar_base');
        fd.append('sesion_id', btn.dataset.sesion);
        fd.append('csrfmiddlewaretoken', csrf);
        const r = await fetch('', {method: 'POST', body: fd});
        const j = await r.json();
        btn.disabled = false;
        if (j.error) { alert(j.message || 'Error'); return; }
        alert(j.message);
        location.reload();
    }));
    window.pedirAceptacionRA = (lineas, conLimites, textos) => pedirAceptacion(lineas, conLimites, textos);

    if (datosPublicacion && datosPublicacion.crear) abrirNueva(datosPublicacion);
})();
