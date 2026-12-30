'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');

test('El panel comparte documento con la tabla y el cierre no pide datos', async t => {
  const {chromium} = require(process.env.EDU_PLAYWRIGHT_MODULE);
  const browser = await chromium.launch({headless: true, channel: 'msedge'});
  t.after(() => browser.close());
  const url = process.env.CENTRO_URL;
  const context = await browser.newContext({hasTouch: true});
  await context.route('**/*', r => new URL(r.request().url()).origin === new URL(url).origin ?
    r.continue() : r.abort());
  // La sesión de Django también cubre la ruta de soportes, fuera de /centro/.
  await context.addCookies([{name: 'sessionid', value: process.env.CENTRO_SESSION, url: new URL('/', url).href}]);
  const page = await context.newPage();
  page.setDefaultTimeout(7000);
  await page.goto(url);
  const requests = [];
  page.on('request', r => requests.push(r.resourceType()));
  await page.evaluate(() => { window.original = document.getElementById('contenido'); });
  const coords = () => page.evaluate(() =>
    ['.sidebar', '.sidebottom', '.sidebottom a', '.sidebar .user', '.mov-table', '.table-cards'].map(selector => {
      const box = document.querySelector(selector).getBoundingClientRect();
      return [box.top, box.left, box.bottom, box.right];
    }));
  for (const width of [390, 1440]) {
    await page.setViewportSize({width, height: 540});
    const row = page.locator(width === 390 ? '.movcard' : '.mov-table a.student').last();
    await row.evaluate(el => el.scrollIntoView({block: 'center'}));
    await row.focus();
    const y = await page.evaluate(() => scrollY);
    assert.ok(y > 0);
    const before = await coords();
    requests.length = 0;
    await page.keyboard.press('Enter');
    await page.locator('.drawerfooter').waitFor();
    assert.deepEqual(await coords(), before);
    assert.match(page.url(), /detalle=/);
    assert.equal(await page.evaluate(() => scrollY), y);
    await page.keyboard.press('Escape');
    await page.getByRole('dialog').waitFor({state: 'detached'});
    assert.ok(await row.evaluate(el => el === document.activeElement));
    assert.equal(await page.evaluate(() => scrollY), y);
    assert.deepEqual(requests, ['fetch']);
    await page.goForward();
    await page.locator('.drawerfooter').waitFor();
    await page.getByLabel('Cerrar', {exact: true}).click();
    await page.locator('.drawer').waitFor({state: 'detached'});
    assert.ok(await page.evaluate(() => window.original === document.getElementById('contenido')));
    assert.deepEqual(requests, ['fetch', 'fetch']);
    await page.goForward();
    await page.locator('.drawerfooter').waitFor();
    const link = page.locator('.drawer [data-soporte]');
    await link.focus();
    const inner = await page.locator('.drawerbody').evaluate(el => el.scrollTop);
    await page.keyboard.press('Enter');
    await page.locator('#visor canvas:visible, #visor [data-tool=reintentar]:visible').first().waitFor();
    assert.ok(await page.locator('#visor canvas').isVisible(), await page.locator('.visor-hoja [role=status]').innerText());
    await page.getByRole('button', {name: 'Girar'}).click();
    await page.keyboard.press('Escape');
    await page.locator('#visor').waitFor({state: 'hidden'});
    assert.equal(await page.locator('.drawerbody').evaluate(el => el.scrollTop), inner);
    assert.ok(await link.evaluate(el => document.activeElement === el));
    await page.keyboard.press('Escape');
    await page.locator('.drawer').waitFor({state: 'detached'});
    assert.deepEqual(await coords(), before);
    assert.deepEqual(requests, ['fetch', 'fetch', 'fetch', 'fetch']);
  }
  // Al volver desde un enlace con ancla, el navegador puede saltar al inicio del contenido.
  await page.setViewportSize({width: 320, height: 568});
  await page.locator('a[href="#menu"]').tap();
  await page.locator('#menu .menu-mobile').tap();
  const last = page.locator('.movcard').last();
  await last.evaluate(el => el.scrollIntoView({block: 'center'}));
  const offset = await page.evaluate(() => scrollY);
  assert.ok(offset > 0);
  await last.tap();
  await page.locator('.drawerfooter').waitFor();
  await page.locator('.drawer [aria-label="Cerrar"]').tap();
  await page.locator('.drawer').waitFor({state: 'detached'});
  await page.waitForFunction(y => window.scrollY === y, offset);
  assert.ok(await last.evaluate(el => el === document.activeElement));
});
