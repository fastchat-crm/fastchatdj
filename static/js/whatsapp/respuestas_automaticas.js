(function () {
    const raiz = document.getElementById('ra');
    if (!raiz) return;
    const chips = raiz.querySelectorAll('.ra-chip');

    function filtrar(red) {
        raiz.querySelectorAll('.tab-pane').forEach(panel => {
            let visibles = 0;
            panel.querySelectorAll('.ra-fila').forEach(fila => {
                const ver = red === 'todas' || fila.dataset.red === red;
                fila.classList.toggle('d-none', !ver);
                if (ver) visibles += 1;
            });
            panel.querySelectorAll('.card').forEach(tarjeta => {
                const filas = tarjeta.querySelectorAll('.ra-fila');
                if (filas.length) tarjeta.classList.toggle('d-none', !tarjeta.querySelector('.ra-fila:not(.d-none)'));
            });
            const hayFilas = panel.querySelectorAll('.ra-fila').length > 0;
            panel.querySelector('.ra-vacia').classList.toggle('d-none', !(hayFilas && visibles === 0));
            const cuenta = raiz.querySelector('.ra-cuenta[data-panel="' + panel.id.replace('ra-panel-', '') + '"]');
            if (cuenta) cuenta.textContent = visibles;
        });
    }

    function elegir(red) {
        chips.forEach(c => {
            c.classList.toggle('activo', c.dataset.red === red);
            c.setAttribute('aria-pressed', c.dataset.red === red ? 'true' : 'false');
        });
        filtrar(red);
    }

    chips.forEach(chip => chip.addEventListener('click', () => elegir(chip.dataset.red)));
    elegir(raiz.dataset.redInicial || 'todas');

    const modalRegla = document.getElementById('modalRegla');
    if (modalRegla) {
        const cuenta = modalRegla.querySelector('select[name=sesion_id]');
        const ajustar = () => {
            const opcion = cuenta.options[cuenta.selectedIndex];
            const esInstagram = !opcion || opcion.dataset.canal === 'instagram';
            modalRegla.querySelectorAll('.solo-instagram').forEach(e => e.classList.toggle('d-none', !esInstagram));
            if (!esInstagram) {
                const seguir = modalRegla.querySelector('#chkReglaSeguir');
                const mencion = modalRegla.querySelector('#chkReglaPorMencion');
                if (seguir) seguir.checked = false;
                if (mencion) mencion.checked = false;
            }
        };
        cuenta.addEventListener('change', ajustar);
        modalRegla.addEventListener('shown.bs.modal', ajustar);
    }
})();
