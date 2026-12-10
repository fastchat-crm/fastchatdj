(function () {
    const raiz = document.getElementById('ra');
    if (!raiz) return;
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
