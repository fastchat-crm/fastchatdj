if ($('head').children('meta[name=formsJsValidator]').length === 0) {
    $('head').append('<meta name="formsJsValidator" content="formsJsValidator" />');
    const _url = window.location.toString().split(window.location.host.toString())[1];
    const cargando = '<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>';
    const btnSubmit = $('#submit,#submit2,#submit3');
    const error_btn = btnSubmit.html();
    const method_req = "POST";
    const _enc = $('*[data-datoseguro=true]').toArray();
    var __enc = [];
    for (var i = 0; i < _enc.length; i++) {
        __enc.push($(_enc[i]).attr('name'));
    }
    const inputsEncrypted = __enc.join('|');
    const pk = $(this).find('input[name=pk]').length ? parseInt($(this).find('input[name=pk]').val()) : 0;
    const action = $(this).find('input[name=action]').length ? $(this).find('input[name=action]').val() : false;
    $(function () {
        loadAjaxFunction();
    });

    function loadAjaxFunction() {
        if ($('#submitAndAdd').length) {
            $('#submitAndAdd').click(function () {
                $('form').append('<input type="hidden" name="_add" value="_add" />');
            });
        }
        $('#submit').click(function () {
            $('input[name=_add]').remove();
        });
        $('form:not(#frmEliminar, #excluirFormAjax, #frmVisita, #frmVisible, #frmEliPrg, #frmRespuesta, #frmGestion, #frmReactivar, #frmEliminarConComentario, #frmQuitarBestseller, #frmHacerBestseller, #frmActivarProducto, #form-enviar-mensaje, .perfil-menu, [method=GET], [method=get])').submit(function (e) {
            var destinoForm = $(this).attr('action');
            if (destinoForm && new URL(destinoForm, window.location.href).pathname !== window.location.pathname) {
                return;
            }
            if ($(this).attr('id') !== "excluirFormAjax" && $(this).attr('method').toLowerCase() === "post") {
                e.preventDefault();
                if (typeof funcionAntesDeGuardar === 'function') {
                    funcionAntesDeGuardar();
                }
                $('input, textarea, select').removeClass('is-invalid');
                $('.invalidFeedback').html('');
                var _form = new FormData($(this)[0]);
                if (pk !== 0) {
                    if (_form.has('pk')) {
                        _form.set('pk', pk.toString());
                    } else {
                        _form.append('pk', pk.toString());
                    }

                }
                if (action !== false) {
                    if (_form.has('action')) {
                        _form.set('action', action);
                    } else {
                        _form.append('action', action);
                    }
                }
                const listInputsEnc = inputsEncrypted.split('|');
                for (var i = 0; i < listInputsEnc.length; i++) {
                    if (_form.has(listInputsEnc[i])) {
                        _form.set(listInputsEnc[i], doRSA(_form.get(listInputsEnc[i])));
                    }
                }

                try {
                    _form.append("lista_items1", JSON.stringify(lista_items1));
                } catch (err) {
                    console.log('asd');
                }

                var inputsNoValidos = [];
                $.ajax({
                    type: method_req,
                    url: _url,
                    data: _form,
                    dataType: "json",
                    enctype: $(this).attr('enctype'),
                    cache: false,
                    contentType: false,
                    processData: false,
                    beforeSend: function () {
                        btnSubmit.html(cargando);
                        btnSubmit.attr("disabled", true);
                        pantallaespera();
                    }
                }).done(function (data) {
                    if (!Array.isArray(data)) {
                        data = [data];
                    }
                    data.forEach(function (value, index) {
                        if (!value.error) {
                            if (value.reload) {
                                location.reload();
                            }
                            if (value.to) {
                                location = value.to;
                            }
                            if (value.function_js) {
                                eval(value.function_js);
                            }
                            if (typeof funcionDespuesDeGuardar === 'function') {
                                funcionDespuesDeGuardar();
                            }
                        } else {
                            if (value.input_id) {
                                $("#" + value.input_id).addClass("is-invalid");
                                $("#" + value.div_id).html(value.message);
                            } else if (value.form) {
                                value.form.forEach(function (val, indx) {
                                    var keys = Object.keys(val);
                                    keys.forEach(function (val1, indx1) {
                                        try {
                                            var h = $("#id_" + val1).height;
                                            inputsNoValidos.push(h);
                                        } catch (e) {

                                        }
                                        $("#id_" + val1).addClass("is-invalid");
                                        $("#errorMessage" + val1).html(val[val1]);
                                    });
                                });
                                try {
                                    if (HAY_UN_SMART_WIZARD && value.message) {
                                        Swal.fire(value.message, '', 'error');
                                    }
                                } catch (e) {
                                }
                            } else {
                                Swal.fire(value.message, '', 'error');
                            }
                        }
                    });
                    if (inputsNoValidos.length > 0) {
                        $([document.documentElement, document.body]).animate({
                            scrollTop: inputsNoValidos[inputsNoValidos.length - 1]
                        }, 500);
                    }
                    btnSubmit.html(error_btn);
                    btnSubmit.attr("disabled", false);
                    $.unblockUI();
                }).fail(function (jqXHR, textStatus, errorThrown) {
                    btnSubmit.html(error_btn);
                    btnSubmit.attr("disabled", false);
                    $.unblockUI();
                    if (typeof funcionSiFallaElPost === 'function') {
                        funcionSiFallaElPost(jqXHR, textStatus, errorThrown, _form, window.location.toString());
                    } else {
                        var respuesta = jqXHR && jqXHR.responseJSON;
                        if (Array.isArray(respuesta)) {
                            respuesta = respuesta[0];
                        }
                        var motivo = respuesta && typeof respuesta.message === 'string' ? respuesta.message : '';
                        if (motivo) {
                            Swal.fire('No se pudo guardar', motivo, 'error');
                        } else if (jqXHR && jqXHR.status === 0) {
                            Swal.fire('Error de conexión', 'Revisa tu internet e inténtalo de nuevo.', 'error');
                        } else {
                            Swal.fire('No se pudo guardar', 'El servidor respondió con un error (código ' + (jqXHR ? jqXHR.status : '') + '). Recarga la página e inténtalo de nuevo.', 'error');
                        }
                    }
                }).always(function () {

                });
            }
        });
    }
}
