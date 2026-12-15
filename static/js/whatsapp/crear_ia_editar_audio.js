(function () {
    'use strict';

    var A = window.CIEditar;
    if (!A) { return; }
    var estado = A.estado;
    var K = A.K;

    var reproductores = {};

    function estadoAudio(mensaje) { A.texto('[data-ed-estado-audio]', mensaje); }

    function largoDe(pista) {
        return pista.repetir ? Math.max(0.2, A.total() - pista.inicio) : pista.salida - pista.entrada;
    }

    function agregar(pista) {
        if (estado.audios.length >= K.MAX_PISTAS) {
            estadoAudio('Una edición lleva hasta ' + K.MAX_PISTAS + ' pistas de audio.');
            return false;
        }
        estado.audios.push(Object.assign({uid: A.uid(), tipo: 'audio', nombre: 'Audio', inicio: 0, entrada: 0, volumen: 1, fade_in: 0, fade_out: 0, repetir: false}, pista));
        estado.sel = {tipo: 'audio', i: estado.audios.length - 1};
        A.cambio();
        return true;
    }

    function subirAudio(archivo) {
        var derechos = A.$('[data-ed-derechos]');
        if (!derechos.checked) {
            estadoAudio('Marca que tienes los derechos de este audio antes de subirlo.');
            A.$('[data-ed-audio-archivo]').value = '';
            derechos.focus();
            return;
        }
        estadoAudio('Subiendo tu audio…');
        A.pedir({action: 'edicion_subir', archivo: archivo, derechos: '1'}).then(function (json) {
            if (json.error || json.tipo !== 'audio') { throw new Error(json.message || ''); }
            if (agregar({fuente: json.fuente, nombre: json.nombre, inicio: A.redondear(estado.t), salida: json.duracion, duracion: json.duracion, url: K.BASE + json.fuente})) {
                estadoAudio('Audio listo: arrástralo en la línea de tiempo para colocarlo.');
            }
        }).catch(function (fallo) {
            estadoAudio((fallo && fallo.message) || 'No se pudo subir el audio.');
        }).then(function () { A.$('[data-ed-audio-archivo]').value = ''; });
    }

    function musicaIA(boton) {
        var idea = A.$('[data-ed-musica-idea]');
        boton.disabled = true;
        estadoAudio('Creando tu música con IA… suele tardar menos de un minuto. No cierres esta página.');
        A.pedir({action: 'musica_ia', idea: idea ? idea.value : '', animo: A.$('[data-ed-musica-animo]').value}).then(function (json) {
            if (json.error || !json.musica) { throw new Error(json.message || ''); }
            var segundos = json.musica.segundos || 30;
            if (agregar({token: json.musica.token, tipo: 'musica', nombre: json.musica.nombre || 'Música con IA', inicio: 0, salida: segundos, duracion: segundos,
                volumen: 0.3, repetir: true, url: json.musica.url})) {
                estadoAudio('Música lista: suena en bucle hasta el final del video. Baja o sube su volumen en la pista.');
            }
        }).catch(function (fallo) {
            estadoAudio((fallo && fallo.message) || 'No se pudo crear la música.');
        }).then(function () { boton.disabled = false; });
    }

    function efectoIA(boton) {
        var texto = A.$('[data-ed-efecto-texto]');
        if (!texto.value.trim()) { estadoAudio('Describe el sonido que quieres, por ejemplo: aplausos de un público pequeño.'); texto.focus(); return; }
        var bucle = A.$('[data-ed-efecto-bucle]').checked;
        boton.disabled = true;
        estadoAudio('Creando tu efecto con IA… suele tardar menos de un minuto. No cierres esta página.');
        A.pedir({action: 'efecto_ia', descripcion: texto.value, segundos: A.$('[data-ed-efecto-segundos]').value, bucle: bucle ? '1' : '0'}).then(function (json) {
            if (json.error || !json.musica) { throw new Error(json.message || ''); }
            var segundos = json.musica.segundos || 5;
            if (agregar({token: json.musica.token, tipo: 'efecto', nombre: json.musica.nombre || 'Efecto de sonido', inicio: A.redondear(estado.t),
                salida: segundos, duracion: segundos, volumen: 1, repetir: bucle, url: json.musica.url})) {
                estadoAudio('Efecto listo: muévelo en la línea de tiempo hasta el momento justo.');
            }
        }).catch(function (fallo) {
            estadoAudio((fallo && fallo.message) || 'No se pudo crear el efecto.');
        }).then(function () { boton.disabled = false; });
    }

    function contarVoz() {
        var guion = A.$('[data-ed-voz-guion]');
        if (!guion) { return; }
        var n = guion.value.length;
        A.texto('[data-ed-voz-contador]', String(n));
        var nota = A.$('[data-ed-voz-pasara]');
        var bloques = Math.ceil(n / 10);
        nota.textContent = n ? 'Se crea con IA 1 voz en off que lee tu guion (' + n + ' caracteres, ' + bloques + ' bloques de 10). Puedes escucharla en la vista previa y moverla en la línea de tiempo. Cuenta para el tope de IA del mes.' : nota.dataset.edVozBase;
    }

    function vozIA(boton) {
        var guion = A.$('[data-ed-voz-guion]');
        if (!guion.value.trim()) { estadoAudio('Escribe el guion de la voz en off o pide uno a la IA.'); guion.focus(); return; }
        boton.disabled = true;
        estadoAudio('Creando tu voz en off con IA… suele tardar menos de un minuto. No cierres esta página.');
        A.pedir({action: 'voz_ia', guion: guion.value, voz: A.$('[data-ed-voz-voz]').value, velocidad: A.$('[data-ed-voz-velocidad]').value}).then(function (json) {
            if (json.error || !json.musica) { throw new Error(json.message || ''); }
            var segundos = json.musica.segundos || 5;
            if (agregar({token: json.musica.token, tipo: 'voz', nombre: json.musica.nombre || 'Voz en off', inicio: A.redondear(estado.t),
                salida: segundos, duracion: segundos, volumen: 1, repetir: false, url: json.musica.url})) {
                estadoAudio('Voz lista: muévela en la línea de tiempo hasta donde debe empezar.');
            }
        }).catch(function (fallo) {
            estadoAudio((fallo && fallo.message) || 'No se pudo crear la voz en off.');
        }).then(function () { boton.disabled = false; });
    }

    function pedirGuion(boton) {
        var guion = A.$('[data-ed-voz-guion]');
        var idea = A.$('[data-ed-musica-idea]');
        var tema = (idea && idea.value.trim()) || window.prompt('¿De qué trata tu video?', '') || '';
        if (!tema.trim()) { return; }
        if (guion.value.trim() && !window.confirm('Ya escribiste un guion. ¿Reemplazarlo por el de la IA?')) { return; }
        boton.disabled = true;
        estadoAudio('Escribiendo el guion…');
        A.pedir({action: 'guion_ia', idea: tema}).then(function (json) {
            if (json.error || !json.guion) { throw new Error(json.message || ''); }
            guion.value = json.guion;
            contarVoz();
            estadoAudio('Guion listo: léelo y corrígelo antes de crear la voz.');
        }).catch(function (fallo) {
            estadoAudio((fallo && fallo.message) || 'No se pudo escribir el guion.');
        }).then(function () { boton.disabled = false; });
    }

    function campoNumero(etiqueta, valor, minimo, alCambiar) {
        var rotulo = document.createElement('label');
        rotulo.textContent = etiqueta;
        var campo = document.createElement('input');
        campo.type = 'number';
        campo.className = 'form-control form-control-sm';
        campo.step = '0.1';
        campo.min = String(minimo);
        campo.value = String(A.redondear(valor));
        campo.addEventListener('change', function () { alCambiar(A.numero(campo.value, valor)); });
        rotulo.appendChild(campo);
        return rotulo;
    }

    function pintarPistas() {
        var lista = A.$('[data-ed-pistas]');
        lista.textContent = '';
        A.$('[data-ed-sin-pistas]').hidden = Boolean(estado.audios.length);
        estado.audios.forEach(function (pista, i) {
            var caja = document.createElement('div');
            caja.className = 'ed-item' + (estado.sel.tipo === 'audio' && estado.sel.i === i ? ' ed-item-elegido' : '');
            caja.dataset.edItem = 'audio';
            caja.dataset.edIndice = String(i);
            var cabecera = document.createElement('div');
            cabecera.className = 'ed-pista-cabecera';
            var nombre = document.createElement('span');
            nombre.className = 'ed-musica-nombre';
            var icono = document.createElement('i');
            icono.className = 'fa fa-music me-2';
            nombre.appendChild(icono);
            nombre.appendChild(document.createTextNode(pista.nombre || 'Audio'));
            cabecera.appendChild(nombre);
            var quitar = document.createElement('button');
            quitar.type = 'button';
            quitar.className = 'btn btn-danger btn-sm';
            quitar.setAttribute('aria-label', 'Quitar el audio');
            var papelera = document.createElement('i');
            papelera.className = 'fa fa-trash';
            quitar.appendChild(papelera);
            quitar.addEventListener('click', function () { estado.sel = {tipo: 'audio', i: -1}; estado.audios.splice(i, 1); A.cambio(); });
            cabecera.appendChild(quitar);
            caja.appendChild(cabecera);
            var volumen = document.createElement('label');
            volumen.className = 'ed-item-tamano';
            var valor = document.createElement('span');
            valor.className = 'ci-tenue ms-1';
            valor.textContent = Math.round(pista.volumen * 100) + ' %';
            volumen.appendChild(document.createTextNode('Volumen'));
            volumen.appendChild(valor);
            var deslizador = document.createElement('input');
            deslizador.type = 'range';
            deslizador.className = 'form-range';
            deslizador.min = '0';
            deslizador.max = '2';
            deslizador.step = '0.05';
            deslizador.value = String(pista.volumen);
            deslizador.addEventListener('input', function () {
                pista.volumen = A.entre(A.numero(deslizador.value, 1), 0, 2);
                valor.textContent = Math.round(pista.volumen * 100) + ' %';
                A.cambio(true);
            });
            volumen.appendChild(deslizador);
            caja.appendChild(volumen);
            var fila = document.createElement('div');
            fila.className = 'ed-item-fila';
            fila.appendChild(campoNumero('Empieza en (s)', pista.inicio, 0, function (v) { pista.inicio = A.redondear(A.entre(v, 0, K.MAX_SEGUNDOS)); A.cambio(true); }));
            fila.appendChild(campoNumero('Entra con fundido (s)', pista.fade_in, 0, function (v) { pista.fade_in = A.redondear(A.entre(v, 0, 10)); A.cambio(true); }));
            fila.appendChild(campoNumero('Sale con fundido (s)', pista.fade_out, 0, function (v) { pista.fade_out = A.redondear(A.entre(v, 0, 10)); A.cambio(true); }));
            caja.appendChild(fila);
            var bucle = document.createElement('label');
            bucle.className = 'form-check mt-2';
            var casilla = document.createElement('input');
            casilla.type = 'checkbox';
            casilla.className = 'form-check-input';
            casilla.checked = Boolean(pista.repetir);
            casilla.addEventListener('change', function () { pista.repetir = casilla.checked; A.cambio(true); });
            var rotulo = document.createElement('span');
            rotulo.className = 'form-check-label';
            rotulo.textContent = 'Repetir hasta el final del video';
            bucle.appendChild(casilla);
            bucle.appendChild(rotulo);
            caja.appendChild(bucle);
            caja.addEventListener('focusin', function () { if (estado.sel.tipo !== 'audio' || estado.sel.i !== i) { A.elegir('audio', i, false); } });
            lista.appendChild(caja);
        });
    }

    function marcarElegido() {
        A.$$('[data-ed-item="audio"]').forEach(function (nodo) {
            nodo.classList.toggle('ed-item-elegido', estado.sel.tipo === 'audio' && estado.sel.i === parseInt(nodo.dataset.edIndice, 10));
        });
    }

    function reproductor(pista) {
        if (!pista.url) { return null; }
        var existente = reproductores[pista.uid];
        if (existente && existente.getAttribute('src') !== pista.url) { existente.pause(); existente = null; }
        if (!existente) {
            existente = new Audio();
            existente.preload = 'auto';
            existente.src = pista.url;
            reproductores[pista.uid] = existente;
        }
        return existente;
    }

    function sincronizar() {
        var vivos = {};
        estado.audios.forEach(function (pista) {
            vivos[pista.uid] = true;
            var el = reproductor(pista);
            if (!el) { return; }
            var largo = largoDe(pista);
            var local = estado.t - pista.inicio;
            var dentro = estado.reproduciendo && local >= 0 && local < largo;
            if (!dentro) {
                if (!el.paused) { el.pause(); }
                return;
            }
            var trozo = Math.max(0.2, pista.salida - pista.entrada);
            var objetivo = pista.entrada + (pista.repetir ? local % trozo : local);
            var ganancia = 1;
            if (pista.fade_in > 0) { ganancia = Math.min(ganancia, local / pista.fade_in); }
            if (pista.fade_out > 0) { ganancia = Math.min(ganancia, (largo - local) / pista.fade_out); }
            el.volume = A.entre(pista.volumen * A.entre(ganancia, 0, 1), 0, 1);
            if (el.paused || Math.abs(el.currentTime - objetivo) > 0.35) {
                try { el.currentTime = objetivo; } catch (fallo) { return; }
            }
            if (el.paused) { el.play().catch(function () {}); }
        });
        Object.keys(reproductores).forEach(function (uid) {
            if (!vivos[uid]) { reproductores[uid].pause(); delete reproductores[uid]; }
        });
    }

    A.panel.addEventListener('click', function (evento) {
        var boton = evento.target.closest('button');
        if (boton && boton.hasAttribute('data-ed-musica-ia')) { musicaIA(boton); }
        else if (boton && boton.hasAttribute('data-ed-efecto-ia')) { efectoIA(boton); }
        else if (boton && boton.hasAttribute('data-ed-voz-ia')) { vozIA(boton); }
        else if (boton && boton.hasAttribute('data-ed-voz-pedir-guion')) { pedirGuion(boton); }
    });
    A.panel.addEventListener('input', function (evento) {
        if (evento.target.matches('[data-ed-voz-guion]')) { contarVoz(); }
        else if (evento.target.matches('[data-ed-voz-velocidad]')) { A.texto('[data-ed-voz-velocidad-valor]', String(A.numero(evento.target.value, 1)).replace('.', ',') + 'x'); }
    });
    A.panel.addEventListener('change', function (evento) {
        var campo = evento.target;
        if (campo.matches('[data-ed-audio-archivo]') && campo.files && campo.files[0]) { subirAudio(campo.files[0]); }
    });

    A.on('estructura', function () { pintarPistas(); sincronizar(); });
    A.on('ligero', sincronizar);
    A.on('seleccion', marcarElegido);
    A.on('reproducir', sincronizar);
    A.on('pausa', sincronizar);
    A.on('tiempo', function () { if (estado.reproduciendo) { sincronizar(); } });
})();
