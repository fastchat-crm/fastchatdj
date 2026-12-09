(function () {
    function sinImagen(imagen) {
        imagen.parentNode.classList.add('ar-sin-imagen');
    }
    document.querySelectorAll('img[data-ar-mini]').forEach(function (imagen) {
        if (imagen.complete && !imagen.naturalWidth) {
            sinImagen(imagen);
            return;
        }
        imagen.addEventListener('error', function () {
            sinImagen(imagen);
        });
    });
})();
