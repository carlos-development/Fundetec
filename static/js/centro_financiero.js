// El servidor mantiene los filtros y el expediente. Los enlaces funcionan sin JS.
(() => {
  const simulation = document.querySelector('#simular');
  const confirmation = document.querySelector('#contabilizar');
  if (simulation && confirmation) {
    const invalidate = () => {
      confirmation.hidden = true;
      confirmation.querySelector('button[type=submit]').disabled = true;
      document.querySelector('#recalcular').hidden = false;
    };
    simulation.addEventListener('input', invalidate);
    simulation.addEventListener('change', invalidate);
  }
  const period = document.querySelector('.period');
  if (period) {
    const mobile = matchMedia('(max-width: 720px)');
    const sync = () => {
      period.open = !mobile.matches || !!document.querySelector('.errorlist');
    };
    sync();
    mobile.addEventListener('change', sync);
    period.closest('form').addEventListener('invalid', () => { period.open = true; }, true);
  }
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && location.hash === '#menu') location.hash = 'contenido';
  });
  const fila = document.getElementById(location.hash.slice(1));
  if (fila?.matches('tr[data-id]')) {
    const link = fila.offsetWidth ? fila.querySelector('a') : document.querySelector(
      '.movcard[data-id="' + fila.dataset.id + '"]'
    );
    // El navegador resuelve el ancla tras procesar los scripts defer.
    window.addEventListener('pageshow', () => requestAnimationFrame(() => link?.focus()));
  }
  const panel = document.querySelector('.drawer.open');
  const cerrar = panel?.querySelector('[aria-label="Cerrar"]');
  if (cerrar) {
    cerrar.focus();
    document.querySelector('.drawerbody').tabIndex = 0;
    document.querySelector('.drawer-back').addEventListener('click', () => cerrar.click());
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape') cerrar.click();
    });
  }
  document.querySelectorAll('tr[data-id]').forEach(row => {
    row.addEventListener('click', event => {
      if (!event.target.closest('a') && !getSelection().toString()) row.querySelector('a').click();
    });
  });
  document.addEventListener('submit', event => {
    if (event.defaultPrevented) return;
    event.target.setAttribute('aria-busy', 'true');
    if (event.target.closest('.shell')) {
      const aviso = document.querySelector('#consulta-estado');
      aviso.textContent = 'Consultando movimientos…';
    }
  });
  window.addEventListener('pageshow', () => {
    const aviso = document.querySelector('#consulta-estado');
    if (aviso) aviso.textContent = '';
    document.querySelectorAll('form[aria-busy]').forEach(form => form.removeAttribute('aria-busy'));
  });
})();
