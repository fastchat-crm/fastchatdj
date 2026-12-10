(function () {
    'use strict';

    function normalizar(texto) {
        return (texto || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
    }

    function filtrarIndice(campo) {
        var consulta = normalizar(campo.value);
        var lista = document.getElementById('dc-indice-lista');
        if (!lista) {
            return;
        }
        var visibles = 0;
        lista.querySelectorAll('[data-dc-grupo]').forEach(function (grupo) {
            var enGrupo = 0;
            grupo.querySelectorAll('[data-dc-item]').forEach(function (item) {
                var coincide = !consulta || normalizar(item.textContent).indexOf(consulta) !== -1;
                item.classList.toggle('d-none', !coincide);
                if (coincide) {
                    enGrupo += 1;
                }
            });
            grupo.classList.toggle('d-none', enGrupo === 0);
            visibles += enGrupo;
        });
        var vacio = lista.querySelector('[data-dc-vacio]');
        if (vacio) {
            vacio.classList.toggle('d-none', visibles !== 0);
        }
        if (consulta && !lista.classList.contains('show') && window.bootstrap && window.innerWidth < 992) {
            window.bootstrap.Collapse.getOrCreateInstance(lista, {toggle: false}).show();
        }
    }

    function marcarIndiceDePagina() {
        var enlaces = Array.prototype.slice.call(document.querySelectorAll('.dc-toc .dc-toc-lista a'));
        if (!enlaces.length || !('IntersectionObserver' in window)) {
            return;
        }
        var porId = {};
        enlaces.forEach(function (enlace) {
            porId[decodeURIComponent(enlace.getAttribute('href').slice(1))] = enlace;
        });
        var observador = new IntersectionObserver(function (entradas) {
            entradas.forEach(function (entrada) {
                if (entrada.isIntersecting && porId[entrada.target.id]) {
                    enlaces.forEach(function (e) { e.classList.remove('activo'); });
                    porId[entrada.target.id].classList.add('activo');
                }
            });
        }, {rootMargin: '-80px 0px -70% 0px'});
        Object.keys(porId).forEach(function (id) {
            var titulo = document.getElementById(id);
            if (titulo) {
                observador.observe(titulo);
            }
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        var campo = document.querySelector('[data-dc-filtro]');
        if (campo) {
            campo.addEventListener('input', function () { filtrarIndice(campo); });
        }
        var indice = document.querySelector('.dc-indice');
        var activo = indice ? indice.querySelector('.docs-sb-item.active') : null;
        if (activo && window.innerWidth >= 992) {
            var arriba = activo.getBoundingClientRect().top - indice.getBoundingClientRect().top + indice.scrollTop;
            indice.scrollTop = Math.max(0, arriba - indice.clientHeight / 2);
        }
        marcarIndiceDePagina();
    });
})();
