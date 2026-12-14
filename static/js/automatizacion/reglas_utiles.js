(function () {
    var etapas = JSON.parse((document.getElementById('autEtapasDatos') || {}).textContent || '[]');
    var menus = JSON.parse((document.getElementById('autMenusDatos') || {}).textContent || '[]');

    function opcionesDeEtapa(vacia) {
        var html = vacia ? '<option value="">' + autEsc(vacia) + '</option>' : '';
        etapas.forEach(function (etapa) {
            html += '<option value="' + autEsc(etapa.id) + '">' + autEsc(etapa.nombre) + '</option>';
        });
        return html;
    }

    if (window.AUT_CAMPOS) {
        AUT_CAMPOS.mover_negocio = function () {
            if (!etapas.length) {
                return '<p class="text-muted small mb-0 pt-3">Tu equipo todavía no tiene un embudo con etapas.</p>';
            }
            return '<label class="form-label small fw-semibold">Mover a</label>'
                + '<select class="form-select form-select-sm" data-param="etapa_id">' + opcionesDeEtapa('') + '</select>'
                + '<label class="form-label small fw-semibold mt-1">Solo si está en</label>'
                + '<select class="form-select form-select-sm" data-param="desde_etapa_id">'
                + opcionesDeEtapa('En cualquier etapa (o fuera del embudo)') + '</select>';
        };
        AUT_CAMPOS.pasar_a_humano = '<p class="text-muted small mb-0 pt-3">Asigna un asesor si la conversación no tiene'
            + ' uno y el bot deja de contestar. Si no hay asesores, no cambia nada.</p>';
        AUT_CAMPOS.devolver_al_bot = '<p class="text-muted small mb-0 pt-3">El bot vuelve a contestar y el menú'
            + ' empieza de nuevo.</p>';
        AUT_CAMPOS.iniciar_menu = function () {
            var opciones = '<option value="">' + autEsc('El menú de la cuenta') + '</option>';
            menus.forEach(function (menu) {
                opciones += '<option value="' + autEsc(menu.id) + '">' + autEsc(menu.nombre) + '</option>';
            });
            return '<label class="form-label small fw-semibold">Menú del chat</label>'
                + '<select class="form-select form-select-sm" data-param="departamento_id">' + opciones + '</select>'
                + '<div class="form-text">Si el bot está pausado o la cuenta no usa menús, no hace nada.</div>';
        };
        AUT_CAMPOS.pausar_asistente = '<label class="form-label small fw-semibold">¿Asignar un asesor?</label>'
            + '<select class="form-select form-select-sm" data-param="asignar">'
            + '<option value="">No, solo pausar</option><option value="1">Sí, si no tiene uno</option></select>';
    }

    var listas = document.getElementById('autListas');
    if (listas) {
        $.get(window.location.pathname, {action: 'reglas_listas'}).done(function (r) {
            listas.innerHTML = r.result ? r.html : '';
        }).fail(function () {
            listas.innerHTML = '';
        }).always(function () {
            listas.setAttribute('aria-busy', 'false');
        });
    }

    $(document).on('click', '[data-plantilla-encender]', function () {
        autPost({action: 'plantilla_encender', clave: $(this).data('plantillaEncender')}, function (r) {
            autRecargar(r.message);
        });
    });

    $(document).on('click', '[data-regla-apagar]', function () {
        autPost({action: 'toggle', pk: $(this).data('reglaApagar')}, function (r) {
            autRecargar(r.message);
        });
    });

    var enPrueba = null;
    var modal = document.getElementById('reglaProbarModal');
    var resultado = document.getElementById('reglaProbarResultado');

    $(document).on('click', '[data-regla-probar]', function () {
        enPrueba = {pk: $(this).data('pk') || '', clave: $(this).data('clave') || ''};
        document.getElementById('reglaProbarNombre').textContent = $(this).data('nombre') || '';
        resultado.classList.add('d-none');
        bootstrap.Modal.getOrCreateInstance(modal).show();
    });

    $('#reglaProbarEjecutar').on('click', function () {
        if (!enPrueba) {
            return;
        }
        autPost({action: 'regla_probar', pk: enPrueba.pk, clave: enPrueba.clave,
                 texto: $('#reglaProbarTexto').val()}, function (r) {
            document.getElementById('reglaProbarEstado').textContent = r.se_activa
                ? 'Con este ejemplo se activa. Esto es lo que pasaría:' : 'Con este ejemplo no se activa.';
            var lista = resultado.querySelector('ul');
            lista.innerHTML = '';
            (r.lineas || []).forEach(function (linea) {
                var item = document.createElement('li');
                item.textContent = linea;
                lista.appendChild(item);
            });
            resultado.classList.remove('d-none');
        });
    });
})();
