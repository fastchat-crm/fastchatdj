(function () {
    const modalEl = document.getElementById('modalRegla');
    const modal = new bootstrap.Modal(modalEl);
    const form = document.getElementById('formRegla');
    const csrf = form.querySelector('[name=csrfmiddlewaretoken]').value;
    const chkSeguir = form.querySelector('#chkReglaSeguir');
    const aceptarEl = document.getElementById('modalAceptar');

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
        const lineas = [];
        if (mencion) lineas.push('Alguien menciona tu cuenta en su historia. Se responde una vez al día por persona.');
        else if (historia) lineas.push('Alguien responde a esa historia' + (palabras ? ' con ' + palabras : ' pidiendo algo (no a emojis ni saludos sueltos)') + '.');
        else lineas.push('Alguien comenta ' + (palabras || 'cualquier cosa') + (datos.media ? ' en esa publicación' : ' en cualquiera de tus publicaciones') + '.');
        if (comentario && datos.pordm) lineas.push('También si te escribe por mensaje directo o responde una historia con ' + (palabras || 'esas palabras') + '.');
        if (!mencion && datos.pormencion) lineas.push('También si alguien menciona tu cuenta en su historia, una vez al día por persona.');
        const publica = datos.publica || (datos.variantes || '').split('\n')[0];
        if (comentario && publica) lineas.push('Respondemos bajo su comentario: «' + primera(publica, 90) + '»');
        if (datos.dm) lineas.push((comentario ? 'Le enviamos un mensaje privado: «' : 'Le respondemos por mensaje privado: «') + primera(datos.dm, 120) + '»');
        lineas.push('Si contesta o toca un botón, la conversación llega a tu bandeja.');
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
    const chkMencion = form.querySelector('#chkReglaPorMencion');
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

    if (chkSeguir) chkSeguir.addEventListener('change', refrescarSeguir);

    document.querySelectorAll('.btn-edit').forEach(btn => btn.addEventListener('click', () => {
        form.reset();
        form.action.value = 'change';
        form.pk.value = btn.dataset.id;
        form.dataset.estabaActiva = btn.dataset.activa;
        form.dataset.historia = btn.dataset.historia || '0';
        form.dataset.mediaOriginal = btn.dataset.media || '';
        form.nombre.value = btn.dataset.nombre;
        form.keywords.value = btn.dataset.keywords;
        form.media_id.value = btn.dataset.media;
        form.respuesta_publica.value = btn.dataset.publica;
        form.mensaje_dm.value = btn.dataset.dm;
        form.respuestas_publicas_extra.value = btn.dataset.variantes || '';
        form.mensaje_apertura.value = btn.dataset.apertura || '';
        form.boton_apertura.value = btn.dataset.boton || '';
        form.querySelector('#chkReglaPorDm').checked = btn.dataset.pordm === '1';
        if (chkMencion) chkMencion.checked = btn.dataset.pormencion === '1';
        form.tarjeta_titulo.value = btn.dataset.tarjetaTitulo || '';
        form.tarjeta_subtitulo.value = btn.dataset.tarjetaSubtitulo || '';
        mostrarImagenActual(btn.dataset.tarjetaImagen);
        form.intencion.value = btn.dataset.intencion || '';
        form.mensaje_seguimiento.value = btn.dataset.seguimiento || '';
        form.minutos_seguimiento.value = btn.dataset.minutos || 60;
        [1, 2].forEach(n => {
            form['link' + n + '_titulo'].value = btn.dataset['link' + n + 'Titulo'] || '';
            form['link' + n + '_url'].value = btn.dataset['link' + n + 'Url'] || '';
        });
        if (chkSeguir) {
            chkSeguir.checked = btn.dataset.seguir === '1';
            form.mensaje_no_sigue.value = btn.dataset.nosigue || '';
        }
        refrescarSeguir();
        form.etiqueta_id.value = btn.dataset.etiqueta;
        form.sesion_id.value = btn.dataset.sesion;
        form.sesion_id.disabled = true;
        form.orden.value = btn.dataset.orden;
        form.querySelector('#chkReglaActiva').checked = btn.dataset.activa === '1';
        modalEl.querySelector('.modal-title').textContent = 'Editar regla';
        modal.show();
    }));

    modalEl.addEventListener('show.bs.modal', (e) => {
        if (!e.relatedTarget) return;
        form.reset();
        form.action.value = 'add';
        form.dataset.estabaActiva = '0';
        form.dataset.historia = '0';
        form.dataset.mediaOriginal = '';
        form.pk.value = '';
        form.sesion_id.disabled = false;
        form.querySelector('#chkReglaActiva').checked = true;
        mostrarImagenActual('');
        refrescarSeguir();
        modalEl.querySelector('.modal-title').textContent = 'Nueva regla';
    });

    form.addEventListener('submit', async (ev) => {
        ev.preventDefault();
        form.sesion_id.disabled = false;
        const quiereActivar = form.querySelector('#chkReglaActiva').checked && (form.action.value === 'add' || form.dataset.estabaActiva === '0');
        if (quiereActivar) {
            const mismaMedia = form.media_id.value.trim() === (form.dataset.mediaOriginal || '');
            const datos = {keywords: form.keywords.value, media: form.media_id.value.trim(), publica: form.respuesta_publica.value,
                variantes: form.respuestas_publicas_extra.value, dm: form.mensaje_dm.value,
                historia: mismaMedia ? form.dataset.historia : '0',
                pordm: form.querySelector('#chkReglaPorDm').checked, pormencion: form.querySelector('#chkReglaPorMencion').checked};
            const aceptado = await pedirAceptacion(lineasDe(datos), esComentario(datos));
            if (!aceptado) return;
        }
        const fd = new FormData(form);
        if (quiereActivar) fd.append('acepto', '1');
        const r = await fetch('', {method: 'POST', body: fd, headers: {'X-Requested-With': 'XMLHttpRequest'}});
        const j = await r.json();
        if (j.error) {
            alert(j.message || 'Error');
            return;
        }
        if (j.reload) location.reload();
    });

    document.querySelectorAll('.btn-del').forEach(btn => btn.addEventListener('click', async () => {
        if (!confirm(`¿Eliminar la regla "${btn.dataset.nombre}"?`)) return;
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
            const editar = btn.closest('tr').querySelector('.btn-edit');
            const d = editar ? editar.dataset : {};
            const datos = {keywords: d.keywords, media: d.media, publica: d.publica, variantes: d.variantes, dm: d.dm,
                historia: d.historia, pordm: d.pordm === '1', pormencion: d.pormencion === '1'};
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
})();
