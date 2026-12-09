(function () {
    var cuerpo = document.body;
    var destino = cuerpo.getAttribute('data-destino') || '/whatsapp/sesiones/';
    var ventana = cuerpo.getAttribute('data-ventana') || '';
    var nombreCanal = cuerpo.getAttribute('data-canal') || 'fc-conectar-red';
    var mensaje = {tipo: 'fc-conectar-red', ventana: ventana, destino: destino};
    var terminado = false;
    var canal = null;

    function irAlDestino() {
        window.location.replace(destino);
    }

    function cerrar() {
        if (terminado) return;
        terminado = true;
        if (canal) canal.close();
        window.close();
        setTimeout(irAlDestino, 800);
    }

    function esRecibo(datos) {
        return datos && datos.tipo === 'fc-conectar-red-recibido' && datos.ventana === ventana;
    }

    try {
        canal = new BroadcastChannel(nombreCanal);
        canal.onmessage = function (e) {
            if (esRecibo(e.data)) cerrar();
        };
        canal.postMessage(mensaje);
    } catch (e) {
        canal = null;
    }
    window.addEventListener('message', function (e) {
        if (e.origin === window.location.origin && esRecibo(e.data)) cerrar();
    });
    try {
        if (window.opener && !window.opener.closed) window.opener.postMessage(mensaje, window.location.origin);
    } catch (e) {
    }
    setTimeout(function () {
        if (terminado) return;
        terminado = true;
        if (canal) canal.close();
        irAlDestino();
    }, 1500);
})();
