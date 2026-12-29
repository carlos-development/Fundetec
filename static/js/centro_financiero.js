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
  // Las operaciones de escritura y sus confirmaciones mantienen navegación nativa.
  const host = document.querySelector('#panel-centro');
  if (!host || !window.fetch || !window.AbortController || !('inert' in HTMLElement.prototype)) return;

  const shell = document.querySelector('.shell');
  const mobile = matchMedia('(max-width: 720px)');
  function syncPeriod() {
    const period = shell.querySelector('.period');
    if (period) period.open = !mobile.matches || !!shell.querySelector('.errorlist');
  }
  syncPeriod();
  mobile.addEventListener('change', syncPeriod);
  shell.addEventListener('invalid', e => {
    const period = e.target.closest('.period');
    if (period) period.open = true;
  }, true);

  const hasPanel = url => url.searchParams.has('detalle') || url.searchParams.has('registrar');
  function listURL(url) {
    const list = new URL(url);
    for (const key of ['detalle', 'registrar', 'buscar', 'p']) list.searchParams.delete(key);
    return list;
  }
  let current = listURL(location.href);
  const page = performance.timeOrigin;
  let origin, pending;
  const focus = el => el?.focus({preventScroll: true});
  const status = () => document.getElementById('consulta-estado');
  function cancel() {
    pending?.abort();
    pending = null;
    shell.removeAttribute('aria-busy');
    status().replaceChildren();
  }

  function selectRow(url) {
    const id = url.searchParams.get('detalle');
    for (const row of shell.querySelectorAll('[data-id]')) {
      const selected = row.dataset.id === id;
      row.classList.toggle('selected', selected);
      if (selected && row.offsetWidth) origin = row.querySelector('a.student') || row;
    }
  }
  function unlock() {
    if (!shell.inert) return;
    host.replaceChildren();
    shell.inert = false;
    shell.querySelectorAll('.selected').forEach(el => el.classList.remove('selected'));
    focus(origin?.isConnected ? origin : document.getElementById('contenido'));
    origin = null;
  }
  function close() {
    cancel();
    if (history.state?.panel && history.state?.page === page) {
      history.back();
    } else {
      history.replaceState(null, '', current);
      unlock();
    }
  }

  function showError(node, code, url, retry) {
    const msg = {
      400: 'Revisa los filtros de la consulta.',
      401: 'La sesión venció. Vuelve a iniciar sesión.',
      403: 'No tienes permiso para esta consulta.',
      404: 'No se encontró el registro con estos filtros.',
      503: 'Servicio en mantenimiento. Inténtalo más tarde.',
    };
    node.textContent = (msg[code] || 'No se pudo completar la consulta.') + ' ';
    const action = document.createElement(code === 401 ? 'a' : 'button');
    action.className = 'btn';
    action.textContent = code === 401 ? 'Iniciar sesión' : 'Reintentar';
    if (code === 401) {
      action.href = url.href;
      action.dataset.salida = '';
    } else action.onclick = retry;
    node.append(action);
    focus(action);
  }

  async function request(url, part, render, fail) {
    const controller = new AbortController();
    pending = controller;
    const timeout = setTimeout(() => controller.abort(), 20000);
    try {
      const response = await fetch(url, {
        headers: {'X-Centro': part}, signal: controller.signal, cache: 'no-store',
        credentials: 'same-origin', mode: 'same-origin', redirect: 'manual',
      });
      if (response.type === 'opaqueredirect') throw 401;
      if (response.headers.get('X-Centro') !== part ||
          (!response.ok && !(part === 'contenido' && response.status === 400))) throw response.status;
      const fragment = document.createElement('template');
      fragment.innerHTML = await response.text();
      if (pending === controller) render(fragment.content);
    } catch (error) {
      if (pending === controller) fail(error);
    } finally {
      clearTimeout(timeout);
      if (pending === controller) {
        pending = null;
        shell.removeAttribute('aria-busy');
      }
    }
  }

  function panel(url, pop = false) {
    cancel();
    if (!shell.inert) origin = document.activeElement;
    selectRow(url);
    if (!pop && location.href !== url.href) {
      if (shell.inert) history.replaceState(history.state, '', url);
      else history.pushState({panel: true, page}, '', url);
    }
    host.replaceChildren(document.getElementById('panel-espera').content.cloneNode(true));
    shell.inert = true;
    focus(host.querySelector('[aria-label="Cerrar"]'));
    request(url, 'panel', fragment => {
      if (!fragment.querySelector('.drawer[role="dialog"]')) throw 502;
      host.replaceChildren(fragment);
      focus(host.querySelector('[aria-label="Cerrar"]'));
    }, error => {
      host.querySelector('h2').textContent = 'Consulta no disponible';
      showError(host.querySelector('.drawerbody'), error, url, () => panel(url));
    });
  }

  function content(url, pop = false) {
    cancel();
    unlock();
    shell.setAttribute('aria-busy', 'true');
    status().textContent = 'Consultando movimientos…';
    request(url, 'contenido', fragment => {
      const selectors = ['#contenido', '.nav[aria-label="Centro financiero"]',
        '.mobile-nav', '.nav[aria-label="Herramientas"]'];
      const next = fragment.querySelector('#contenido');
      if (!selectors.every(s => fragment.querySelector(s) && shell.querySelector(s))) throw 502;
      for (const s of selectors) shell.querySelector(s).replaceWith(fragment.querySelector(s));
      document.title = next.dataset.titulo + ' · Centro financiero · Aprobado';
      shell.querySelector('.crumb').lastChild.textContent =
        ' / ' + (next.dataset.vista === 'resumen' ? 'Resumen' : next.dataset.titulo);
      syncPeriod();
      current = url;
      if (!pop && location.href !== url.href) history.pushState(null, '', url);
      const anchor = document.getElementById(url.hash.slice(1)) || next;
      focus(anchor);
      if (anchor === next) window.scrollTo(0, 0);
      else anchor.scrollIntoView({block: 'start'});
    }, error => {
      if (pop) history.replaceState(null, '', current);
      showError(status(), error, url, () => content(url));
    });
  }

  document.addEventListener('click', event => {
    if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (event.target.closest('.drawer-back, .drawer [aria-label="Cerrar"]')) {
      event.preventDefault();
      close();
      return;
    }
    const row = event.target.closest('tr[data-id]');
    if (row && !event.target.closest('a') && !getSelection().toString()) {
      row.querySelector('.student').click();
      return;
    }
    const link = event.target.closest('a[href]');
    if (!link || link.matches('[target],[download],[data-salida],[href^="#"]')) return;
    const url = new URL(link.href);
    if (url.origin !== location.origin || url.pathname !== location.pathname || url.searchParams.has('csv')) return;
    event.preventDefault();
    if (hasPanel(url)) panel(url);
    else content(url);
  });
  document.addEventListener('submit', event => {
    const form = event.target;
    if (event.defaultPrevented || form.method !== 'get' || !form.matches('.toolbar,.tabletools')) return;
    event.preventDefault();
    const url = new URL(form.action);
    url.search = new URLSearchParams(new FormData(form));
    if (host.contains(form)) panel(url);
    else content(url);
  });

  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      if (shell.inert) {
        event.preventDefault();
        if (!event.repeat) close();
      } else if (location.hash === '#menu') location.hash = 'contenido';
    }
    if (!shell.inert || event.key !== 'Tab') return;
    const nodes = host.querySelectorAll('a[href], button, input:not([type=hidden]), [tabindex="0"]');
    const first = nodes[0], last = nodes[nodes.length - 1];
    if (document.activeElement === (event.shiftKey ? first : last)) {
      event.preventDefault();
      focus(event.shiftKey ? last : first);
    }
  });
  window.addEventListener('popstate', () => {
    const url = new URL(location.href);
    if (hasPanel(url)) panel(url, true);
    else {
      cancel();
      unlock();
      if (url.search !== current.search) content(url, true);
      else current = url;
    }
  });
  // Al regresar desde una confirmación, una instantánea de la caché podría tener saldos viejos.
  window.addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
  if (shell.inert) {
    selectRow(new URL(location.href));
    focus(host.querySelector('[aria-label="Cerrar"]'));
  }
})();
