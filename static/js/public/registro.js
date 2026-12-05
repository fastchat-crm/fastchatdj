(function ($) {
    'use strict';

    var DUPLICADO = 'Ya existe una cuenta con este correo. Si es tuya, inicia sesión o recupera tu contraseña.';
    var CORREO = /^([a-zA-Z0-9_\.\-])+\@(([a-zA-Z0-9\-])+\.)+([a-zA-Z0-9]{2,4})+$/;
    var acceso = window.FcAcceso;

    document.querySelectorAll('.valnum').forEach(function (campo) {
        campo.addEventListener('keypress', function (evento) {
            if (evento.key && evento.key.length === 1 && !/[0-9]/.test(evento.key)) {
                evento.preventDefault();
            }
        });
    });

    var correo = document.getElementById('id_email');
    if (correo) {
        correo.addEventListener('input', function () {
            correo.setCustomValidity('');
        });
        correo.addEventListener('change', function () {
            var valor = correo.value.trim();
            if (!CORREO.test(valor)) {
                return;
            }
            fetch('/ajaxrequest/duplicado-mail?mail=' + encodeURIComponent(valor), {
                credentials: 'same-origin',
                headers: {'X-Requested-With': 'XMLHttpRequest'}
            }).then(function (respuesta) {
                return respuesta.ok ? respuesta.text() : '';
            }).then(function (texto) {
                if (!texto || correo.value.trim() !== valor) {
                    return;
                }
                if (JSON.parse(texto).respuesta) {
                    correo.setCustomValidity(DUPLICADO);
                    if (acceso) {
                        acceso.marcarCampo(correo, DUPLICADO);
                    }
                }
            }).catch(function () {
            });
        });
    }

    if (!$ || !$.fn.select2) {
        return;
    }

    var $ciudad = $('#id_ciudad');
    var $prefijo = $('#prefijotel');

    function avisarCambio() {
        $ciudad[0].dispatchEvent(new Event('change', {bubbles: true}));
    }

    function opcion(ciudad) {
        if (ciudad.loading) {
            return ciudad.text;
        }
        var $opcion = $('<span></span>');
        $('<b></b>').text(ciudad.name).appendTo($opcion);
        $opcion.append(document.createTextNode(', ' + ciudad.provincia + ', ' + ciudad.pais));
        return $opcion;
    }

    function elegida(ciudad) {
        if (!ciudad.name) {
            return ciudad.text || 'Busca tu ciudad';
        }
        return ciudad.name + ', ' + ciudad.provincia + ', ' + ciudad.pais;
    }

    $ciudad.select2({
        width: '100%',
        placeholder: 'Busca tu ciudad',
        allowClear: true,
        ajax: {
            url: '/consultas?action=buscarlocalidad',
            dataType: 'json',
            delay: 250,
            data: function (parametros) {
                return {
                    q: parametros.term,
                    page: parametros.page
                };
            },
            processResults: function (datos, parametros) {
                parametros.page = parametros.page || 1;
                return {
                    results: datos.results,
                    pagination: {
                        more: (parametros.page * 30) < datos.total_count
                    }
                };
            },
            cache: true
        },
        minimumInputLength: 1,
        dropdownCssClass: 'acceso-desplegable',
        templateResult: opcion,
        templateSelection: elegida
    }).on('select2:select', function (evento) {
        $prefijo.text('(+' + evento.params.data.prefijo + ')');
        avisarCambio();
    }).on('select2:clear', function () {
        $prefijo.text('(+)');
        avisarCambio();
    }).on('select2:open', function () {
        var busqueda = document.querySelector('.select2-container--open .select2-search__field');
        if (busqueda) {
            busqueda.focus();
        }
    });

    var seleccion = $ciudad.next('.select2').find('.select2-selection')[0];
    if (seleccion) {
        seleccion.setAttribute('aria-labelledby', 'etiqueta-ciudad ' + (seleccion.getAttribute('aria-labelledby') || ''));
        seleccion.setAttribute('aria-describedby', 'ayuda-ciudad');
    }

    $('label[for="id_ciudad"]').on('click', function (evento) {
        evento.preventDefault();
        $ciudad.select2('open');
    });
})(window.jQuery);
