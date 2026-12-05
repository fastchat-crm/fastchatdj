(function () {
    var raiz = document.getElementById('guias');
    if (!raiz || !window.history || !window.history.replaceState) {
        return;
    }
    raiz.addEventListener('shown.bs.tab', function (evento) {
        var url = evento.target.getAttribute('data-guia-url');
        if (url) {
            window.history.replaceState(null, '', url + window.location.search);
        }
    });
})();
