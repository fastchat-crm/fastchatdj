(function () {
    function conexion(red, nombre, campoId, campoTexto) {
        return [
            {
                selector: '#conex-modal details.guia-inline',
                titulo: 'Paso 1 · Consigue el token',
                texto: 'Si es tu primera vez, abre esta guía: explica en pocos pasos cómo sacar el token desde Meta. Solo se hace una vez por cuenta.'
            },
            {
                selector: '#conex-modal [name=nombre]',
                titulo: 'Paso 2 · Ponle un nombre',
                texto: 'Solo lo ves tú, para reconocer la cuenta. Ej: "' + nombre + ' Ventas".'
            },
            {
                selector: '#conex-modal [name=access_token]',
                titulo: 'Paso 3 · Pega el token',
                texto: 'Pega aquí el token que copiaste de Meta.'
            },
            {
                selector: '#conex-modal #btnDetectar',
                titulo: 'Paso 4 · Deja que el sistema lo complete',
                texto: 'Toca "Detectar automáticamente": buscamos tus ' + (red === 'facebook' ? 'páginas' : 'cuentas') + ' y llenamos los datos técnicos. Si tienes varias, elige una en la lista.'
            },
            {
                selector: '#conex-modal [name=' + campoId + ']',
                titulo: 'Datos técnicos',
                texto: campoTexto + ' Si la detección funcionó ya están llenos y no hace falta tocarlos.'
            },
            {
                selector: '#conex-modal [type=submit]',
                titulo: 'Paso 5 · Guarda y conecta',
                texto: 'Probamos la conexión al instante. Después, en el menú ⋮ de la tarjeta, usa <b>Diagnóstico</b>: te dice si falta algún permiso y dónde activarlo.'
            }
        ];
    }

    function cuentas(nombre, urlReglas) {
        return [
            {
                titulo: 'Conecta ' + nombre + ' en 5 minutos',
                texto: 'Desde aquí conectas tus cuentas de ' + nombre + '. Los mensajes y comentarios llegan a tu bandeja y el agente IA los responde.'
            },
            {
                selector: '.guia-conexion',
                titulo: 'Antes de empezar',
                texto: 'Revisa estos requisitos. Es lo único que necesitas tener listo.'
            },
            {
                selector: '#btn-abrir-modal',
                titulo: 'Conecta una cuenta',
                texto: 'Toca aquí. Adentro, el botón <b>Guíame</b> te lleva campo por campo.'
            },
            {
                selector: '#conex-grid',
                titulo: 'Tus cuentas conectadas',
                texto: 'Cada tarjeta es una cuenta. El interruptor la pausa sin borrarla. En el menú ⋮ tienes Probar conexión y Diagnóstico.'
            },
            {
                titulo: 'Siguiente paso',
                texto: 'Con la cuenta conectada, crea <a href="' + urlReglas + '">reglas de comentarios</a> para responder solo y mandar un DM a quien comenta.'
            }
        ];
    }

    const TOURS = {
        tablero_canales: [
            {
                titulo: 'Todas tus redes en un solo lugar',
                texto: 'Aquí conectas tus redes y ves el estado de cada cuenta. Todo lo que te escriban llega a la misma bandeja y lo atiende tu agente IA o tu equipo.'
            },
            {
                selector: '#btn-abrir-modal',
                titulo: 'Conecta una red nueva',
                texto: 'Toca aquí y elige la red. Cada una trae su guía paso a paso.'
            },
            {
                selector: '.conex-filtros',
                titulo: 'Revisa el estado',
                texto: 'Filtra por En línea, Por configurar, Fuera de línea o Con incidencias. Si una cuenta tiene incidencias, ábrela y usa Diagnóstico.'
            },
            {
                selector: '#conex-grid',
                titulo: 'Tus cuentas',
                texto: 'Cada tarjeta es una cuenta. El interruptor la pausa sin borrarla y el menú ⋮ te lleva a sus conversaciones, comentarios y publicaciones.'
            }
        ],
        tablero_redes: [
            {
                titulo: '¿Qué red conecto?',
                texto: 'Cada tarjeta dice lo que podrás hacer con esa red: conversaciones, publicaciones, reels, historias o videos.'
            },
            {
                selector: '#conex-elegir .conex-red-capacidades',
                titulo: 'Lo que ya funciona y lo que viene',
                texto: 'Con el visto ya funciona en MensajerIA. Con el reloj, la red lo permite y lo estamos sumando.'
            },
            {
                selector: '#conex-elegir [data-elegir-red]',
                titulo: 'Conecta',
                texto: 'Toca la tarjeta y sigue los pasos de esa red. Con <b>Elegir otra red</b> vuelves a esta lista.'
            },
            {
                selector: '#conex-elegir .conex-red-inactiva',
                titulo: 'Próximamente o no disponible',
                texto: 'Las redes que llegan pronto dicen qué falta. Si una sale como no disponible, pide al responsable de tu equipo que la active.'
            }
        ],
        cuentas_instagram: cuentas('Instagram', '/instagram/reglas-comentarios/'),
        cuentas_facebook: cuentas('Facebook', '/facebook/reglas-comentarios/'),
        conectar_instagram: conexion('instagram', 'Instagram', 'ig_user_id',
            'El IG User ID identifica tu cuenta y el Page ID la página de Facebook vinculada.'),
        conectar_facebook: conexion('facebook', 'Facebook', 'page_id',
            'El Page ID identifica tu página de Facebook.'),
        reglas_comentarios: [
            {
                selector: '[data-tour=reglas-intro]',
                titulo: 'Convierte comentarios en clientes',
                texto: 'Cuando alguien comenta una palabra como <b>precio</b>, el sistema responde en público, le manda un DM y lo deja en tu bandeja como conversación.'
            },
            {
                selector: '[data-tour=reglas-base]',
                titulo: 'Empieza en un clic',
                texto: 'Carga 9 reglas listas (precio, agendar, envíos, reclamos…). Después solo cambias los textos para que suenen a tu negocio.'
            },
            {
                selector: '[data-tour=reglas-nueva]',
                titulo: 'O crea la tuya',
                texto: 'Define la palabra clave y qué responder. Adentro, el botón <b>Guíame</b> te explica cada campo.'
            },
            {
                selector: '[data-tour=reglas-tabla]',
                titulo: 'Tus reglas',
                texto: 'Se revisan de arriba hacia abajo y gana la primera que coincide. Si ninguna palabra coincide, la IA elige por intención. En Resultados ves usos, DMs, clics y cuántas eligió la IA.'
            },
            {
                titulo: 'No se pierde ningún comentario',
                texto: 'A veces Meta no avisa de un comentario. Cada 10 minutos el sistema revisa tus últimas publicaciones y responde los que faltaron.'
            }
        ],
        regla_form: [
            {
                selector: '#modalRegla [data-tour=regla-nombre]',
                titulo: 'Nombre y cuenta',
                texto: 'Un nombre para reconocerla y la cuenta donde aplica. El orden decide qué regla gana si dos coinciden.'
            },
            {
                selector: '#modalRegla [data-tour=regla-keywords]',
                titulo: 'Palabras clave',
                texto: 'Separadas por coma. No importan tildes ni mayúsculas: "precio" también detecta "Precio" o "PRECIOS". Si quieres, limítala a una sola publicación.'
            },
            {
                selector: '#modalRegla [data-tour=regla-intencion]',
                titulo: 'Intención con IA',
                texto: 'Describe con tus palabras qué quiere la persona (ej. "pregunta cuánto cuesta"). Si nadie escribe la palabra exacta, la IA entiende comentarios como "¿en cuánto sale?" y elige esta regla.'
            },
            {
                selector: '#modalRegla [data-tour=regla-publica]',
                titulo: '1 · Respuesta pública',
                texto: 'La ve todo el mundo bajo el comentario. Agrega variantes: el sistema rota entre ellas para que Meta no lo tome como spam.'
            },
            {
                selector: '#modalRegla [data-tour=regla-apertura]',
                titulo: '2 · DM con botón',
                texto: 'Recomendado. Primero llega un mensaje corto con un botón. Al tocarlo recibe tu Mensaje DM: se entrega mejor y la persona queda en tu bandeja.'
            },
            {
                selector: '#modalRegla [data-tour=regla-seguir]',
                titulo: 'Solo para seguidores',
                texto: 'Actívalo para ganar seguidores: le pedimos que siga la cuenta y le enviamos la info cuando toca el botón. Si todavía no sigue, se lo volvemos a pedir.'
            },
            {
                selector: '#modalRegla [data-tour=regla-dm]',
                titulo: '3 · Mensaje DM',
                texto: 'La info que pidió (precios, link, catálogo). Escribe <code>{usuario}</code> y lo reemplazamos por su nombre.'
            },
            {
                selector: '#modalRegla [data-tour=regla-links]',
                titulo: 'Botones con link',
                texto: 'Hasta 2 botones (catálogo, pago, web). Contamos cada clic: en la tabla verás los clics y el % de personas que abrieron el link.'
            },
            {
                selector: '#modalRegla [data-tour=regla-pordm]',
                titulo: 'También por DM e historias',
                texto: 'Si alguien te escribe la palabra por DM o responde una historia, recibe el mismo mensaje. Solo una vez al día por persona; después contesta el agente.'
            },
            {
                selector: '#modalRegla [data-tour=regla-seguimiento]',
                titulo: '4 · Seguimiento',
                texto: 'Un recordatorio unos minutos después, solo si la persona no te escribió. Funciona con el DM con botón.'
            },
            {
                selector: '#modalRegla [data-tour=regla-etiqueta]',
                titulo: 'Etiqueta y estado',
                texto: 'La etiqueta marca a la persona en tu CRM (ej. Interesado) para seguirla después.'
            }
        ]
    };

    let enCurso = false;
    const MOVIL = '(max-width: 767.98px)';

    function esMovil() {
        return !!window.matchMedia && window.matchMedia(MOVIL).matches;
    }

    function esVisible(el) {
        if (!el || !el.getClientRects().length) return false;
        const r = el.getBoundingClientRect();
        if (r.width < 1 || r.height < 1) return false;
        return getComputedStyle(el).visibility !== 'hidden';
    }

    function visto(nombre) {
        try {
            return localStorage.getItem('tour_visto_' + nombre) === '1';
        } catch (e) {
            return true;
        }
    }

    function marcarVisto(nombre) {
        try {
            localStorage.setItem('tour_visto_' + nombre, '1');
        } catch (e) {
        }
    }

    function pasos(nombre) {
        return (TOURS[nombre] || []).map(function (p) {
            const paso = {
                intro: '<div class="tour-titulo">' + fcT(p.titulo) + '</div><div class="tour-texto">' + fcT(p.texto) + '</div>',
                position: p.posicion || 'bottom'
            };
            if (!p.selector) return paso;
            const el = document.querySelector(p.selector);
            if (!esVisible(el)) return null;
            paso.element = el;
            return paso;
        }).filter(Boolean);
    }

    function esFlotante(el) {
        return !el || el === document.body || el.classList.contains('introjsFloatingElement');
    }

    function altoBarra() {
        const barra = document.querySelector('.topbar');
        if (!barra) return 0;
        const pos = getComputedStyle(barra).position;
        if (pos !== 'fixed' && pos !== 'sticky') return 0;
        return Math.max(0, barra.getBoundingClientRect().bottom);
    }

    function contenedorConScroll(el) {
        let p = el.parentElement;
        while (p && p !== document.body && p !== document.documentElement) {
            const s = getComputedStyle(p).overflowY;
            if ((s === 'auto' || s === 'scroll') && p.scrollHeight > p.clientHeight) return p;
            p = p.parentElement;
        }
        return null;
    }

    function dentroDeFijo(el) {
        let p = el.parentElement;
        while (p && p !== document.body) {
            if (getComputedStyle(p).position === 'fixed') return true;
            p = p.parentElement;
        }
        return false;
    }

    function acomodar(el) {
        if (esFlotante(el)) return;
        const arriba = altoBarra() + 12;
        const caja = contenedorConScroll(el);
        if (caja) {
            const tope = Math.max(caja.getBoundingClientRect().top, arriba);
            caja.scrollTop += el.getBoundingClientRect().top - tope;
        }
        if (dentroDeFijo(el)) return;
        const delta = el.getBoundingClientRect().top - arriba;
        if (Math.abs(delta) > 1) window.scrollBy(0, delta);
    }

    function elegirLado(el) {
        let lado = false;
        if (esMovil() && !esFlotante(el)) {
            const tip = document.querySelector('.introjs-tooltip.tour-guiado');
            const alto = Math.min(tip ? tip.offsetHeight : 0, window.innerHeight / 2) + 16;
            const r = el.getBoundingClientRect();
            lado = r.bottom > window.innerHeight - alto && r.top >= alto;
        }
        document.body.classList.toggle('tour-hoja-arriba', lado);
    }

    function ponerCerrar(intro) {
        const tip = document.querySelector('.introjs-tooltip.tour-guiado');
        if (!tip || tip.querySelector('.tour-cerrar')) return;
        const boton = document.createElement('button');
        boton.type = 'button';
        boton.className = 'tour-cerrar';
        boton.setAttribute('aria-label', fcT('Cerrar'));
        boton.innerHTML = '<i class="fa fa-xmark" aria-hidden="true"></i>';
        boton.addEventListener('click', function () {
            intro.exit();
        });
        tip.appendChild(boton);
    }

    function iniciar(nombre) {
        if (enCurso || typeof introJs !== 'function') return;
        const lista = pasos(nombre);
        if (!lista.length) return;
        enCurso = true;
        marcarVisto(nombre);
        const movil = esMovil();
        const cuerpo = document.body.classList;
        cuerpo.add('tour-en-curso');
        const intro = introJs();
        let espera = null;
        const actual = function () {
            const item = intro._introItems && intro._introItems[intro._currentStep];
            return item ? item.element : null;
        };
        const alCambiarTamano = function () {
            if (esMovil()) acomodar(actual());
            intro.refresh();
            elegirLado(actual());
        };
        const alTeclear = function (e) {
            if (e.key !== 'Escape' && e.key !== 'Esc') return;
            e.preventDefault();
            e.stopImmediatePropagation();
            intro.exit();
        };
        const terminar = function () {
            enCurso = false;
            clearTimeout(espera);
            cuerpo.remove('tour-en-curso', 'tour-paso-flotante', 'tour-hoja-arriba');
            window.removeEventListener('orientationchange', alCambiarTamano);
            window.removeEventListener('keydown', alTeclear, true);
        };
        window.addEventListener('orientationchange', alCambiarTamano);
        window.addEventListener('keydown', alTeclear, true);
        intro.setOptions({
            steps: lista,
            nextLabel: fcT('Siguiente'),
            prevLabel: fcT('Anterior'),
            skipLabel: fcT('Saltar'),
            doneLabel: fcT('Entendido'),
            showProgress: true,
            showBullets: false,
            showStepNumbers: false,
            hidePrev: true,
            hideNext: true,
            exitOnEsc: false,
            exitOnOverlayClick: movil,
            disableInteraction: true,
            scrollToElement: !movil,
            tooltipClass: 'tour-guiado'
        }).onbeforechange(function (el) {
            cuerpo.toggle('tour-paso-flotante', esFlotante(el));
            if (esMovil()) acomodar(el);
            elegirLado(el);
        }).onafterchange(function (el) {
            ponerCerrar(intro);
            clearTimeout(espera);
            espera = setTimeout(function () {
                elegirLado(el);
            }, 400);
        }).oncomplete(terminar).onexit(terminar).start();
    }

    function revisarAutomaticos() {
        if (enCurso) return;
        const botones = document.querySelectorAll('[data-tour-auto]');
        for (let i = 0; i < botones.length; i++) {
            const nombre = botones[i].dataset.tourAuto;
            if (esVisible(botones[i]) && !visto(nombre)) {
                iniciar(nombre);
                return;
            }
        }
    }

    document.addEventListener('click', function (e) {
        const boton = e.target.closest('[data-tour-iniciar]');
        if (boton) {
            e.preventDefault();
            iniciar(boton.dataset.tourIniciar);
            return;
        }
        if (e.target.closest('.introjs-tooltip')) return;
        setTimeout(revisarAutomaticos, 700);
    });

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () {
            setTimeout(revisarAutomaticos, 600);
        });
    } else {
        setTimeout(revisarAutomaticos, 600);
    }

    window.tourGuiado = {iniciar: iniciar};
})();
