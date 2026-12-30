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
  let origin, pending, panelScroll;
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
    if (!shell.inert) {
      origin = document.activeElement;
      panelScroll = window.scrollY;
    }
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
    if (document.getElementById('visor').open) return;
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
      const previous = shell.inert ? panelScroll : undefined;
      unlock();
      if (url.search !== current.search) content(url, true);
      else {
        current = url;
        // Volver a #movimientos o #contenido también puede activar el salto nativo al ancla.
        if (previous !== undefined) requestAnimationFrame(() => {
          if (!shell.inert && !pending && location.href === url.href) window.scrollTo(0, previous);
        });
      }
    }
  });
  // Al regresar desde una confirmación, una instantánea de la caché podría tener saldos viejos.
  window.addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
  if (shell.inert) {
    selectRow(new URL(location.href));
    focus(host.querySelector('[aria-label="Cerrar"]'));
  }
})();

// Los enlaces siguen abriendo el recurso protegido cuando no hay soporte para el visor.
(() => {
  const dialog = document.getElementById('visor');
  if (!dialog?.showModal || !window.createImageBitmap || !window.ResizeObserver || !window.AbortController) return;

  const sheet = dialog.querySelector('.visor-hoja');
  const canvas = sheet.querySelector('canvas');
  const message = sheet.querySelector('p');
  const pages = dialog.querySelector('[data-pages]');
  const button = action => dialog.querySelector('[data-tool="' + action + '"]');
  const scale = dialog.querySelector('output');
  let anchor, active, bitmap, rotation, zoom, number, count;

  function clear() {
    active?.abort();
    active = null;
    bitmap?.close();
    bitmap = null;
    canvas.hidden = true;
    canvas.width = canvas.height = 0;
    scale.value = '';
  }

  function draw() {
    if (!bitmap) return;
    const sideways = rotation % 2;
    const w = sideways ? bitmap.height : bitmap.width;
    const h = sideways ? bitmap.width : bitmap.height;
    const ratio = Math.min((sheet.clientWidth - 32) / w, (sheet.clientHeight - 32) / h);
    canvas.style.width = Math.max(1, Math.round(w * ratio * zoom)) + 'px';
    canvas.style.height = Math.max(1, Math.round(h * ratio * zoom)) + 'px';
    scale.value = Math.round(zoom * 100) + ' %';
    button('menos').disabled = zoom <= 0.5;
    button('mas').disabled = zoom >= 4;
  }

  function paint() {
    canvas.width = rotation % 2 ? bitmap.height : bitmap.width;
    canvas.height = rotation % 2 ? bitmap.width : bitmap.height;
    const ctx = canvas.getContext('2d');
    ctx.translate(canvas.width / 2, canvas.height / 2);
    ctx.rotate(rotation * Math.PI / 2);
    ctx.drawImage(bitmap, -bitmap.width / 2, -bitmap.height / 2);
    canvas.hidden = false;
    draw();
    sheet.scrollTo(0, 0);
  }

  async function load(page) {
    clear();
    const url = new URL(anchor.href);
    const pdf = anchor.hasAttribute('data-pdf');
    if (pdf) url.searchParams.set('pagina', page);
    const controller = new AbortController();
    active = controller;
    message.textContent = 'Cargando soporte…';
    number = page;
    rotation = 0;
    zoom = 1;
    button('reintentar').hidden = pages.hidden = true;
    button('girar').hidden = pdf;
    const timeout = setTimeout(() => controller.abort(), 18000);
    try {
      const response = await fetch(url, {mode: 'same-origin', redirect: 'manual',
        cache: 'no-store', signal: controller.signal});
      if (response.type === 'opaqueredirect') throw 401;
      if (!response.ok || !['image/png', 'image/jpeg'].includes(response.headers.get('Content-Type'))) {
        throw response.status;
      }
      const image = await createImageBitmap(await response.blob());
      if (active !== controller) return image.close();
      bitmap = image;
      count = Number(response.headers.get('X-Paginas')) || 1;
      pages.hidden = count <= 1;
      pages.querySelector('span').textContent = 'Página ' + page + ' de ' + count;
      button('anterior').disabled = page <= 1;
      button('siguiente').disabled = page >= count;
      message.textContent = '';
      canvas.setAttribute('aria-label', anchor.textContent.trim() + ', página ' + page);
      paint();
    } catch (error) {
      if (active !== controller) return;
      clear();
      message.textContent = ({
        401: 'Sesión vencida. Abre el original para iniciar sesión.',
        403: 'No tienes permiso para consultar este soporte.',
        404: 'Vista previa no disponible. Comprueba el estado del soporte.',
      })[error] || 'No se pudo mostrar la vista previa. Reintenta o abre el original.';
      button('reintentar').hidden = false;
    } finally {
      clearTimeout(timeout);
    }
  }

  document.addEventListener('click', event => {
    const link = event.target.closest('a[data-soporte]');
    if (!link || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey || link.origin !== location.origin) return;
    event.preventDefault();
    anchor = link;
    dialog.querySelector('h2').textContent = link.textContent.trim();
    dialog.querySelector('a.link').href = link.href;
    const download = new URL(link.href);
    download.searchParams.delete('ver');
    download.searchParams.set('download', '1');
    dialog.querySelector('[data-download]').href = download;
    button('pantalla').hidden = !document.fullscreenEnabled || !dialog.parentElement.requestFullscreen;
    dialog.showModal();
    load(1);
  });
  // Los diálogos nativos viven en la capa superior. El documento es el destino de pantalla completa.
  let fullscreen = false;
  document.addEventListener('fullscreenchange', () => {
    fullscreen = document.fullscreenElement === document.documentElement && dialog.open;
    button('pantalla').textContent = fullscreen ? 'Salir de pantalla completa' : 'Pantalla completa';
    draw();
  });
  dialog.addEventListener('click', async event => {
    const tool = event.target.closest('[data-tool]')?.dataset.tool;
    if (tool === 'cerrar') return dialog.close();
    if (tool === 'reintentar') return load(number);
    if (tool === 'pantalla') {
      try {
        if (fullscreen) await document.exitFullscreen();
        else await document.documentElement.requestFullscreen();
      } catch { button('pantalla').hidden = true; }
      return;
    }
    if (!bitmap) return;
    switch (tool) {
      case 'menos': zoom = Math.max(0.5, zoom - 0.25); break;
      case 'mas': zoom = Math.min(4, zoom + 0.25); break;
      case 'ajustar': zoom = 1; sheet.scrollTo(0, 0); break;
      case 'girar': rotation = (rotation + 1) % 4; return paint();
      case 'siguiente': if (number < count) await load(number + 1); break;
      case 'anterior': if (number > 1) await load(number - 1); break;
      default: return;
    }
    draw();
  });
  dialog.addEventListener('close', () => {
    clear();
    if (fullscreen) document.exitFullscreen().catch(() => {});
    anchor?.focus({preventScroll: true});
    anchor = null;
    dialog.querySelectorAll('a').forEach(link => link.removeAttribute('href'));
  });
  window.addEventListener('pagehide', () => { if (dialog.open) dialog.close(); });
  window.addEventListener('popstate', () => { if (dialog.open) dialog.close(); });
  new ResizeObserver(draw).observe(sheet);
})();
