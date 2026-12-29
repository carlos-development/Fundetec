'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');

test('El panel comparte documento con la tabla y el cierre no pide datos', async t => {
  const {chromium} = require(process.env.EDU_PLAYWRIGHT_MODULE);
  const browser = await chromium.launch({headless: true, channel: 'msedge'});
  t.after(() => browser.close());
  const url = process.env.CENTRO_URL;
  const context = await browser.newContext();
  await context.route('**/*', r => new URL(r.request().url()).origin === new URL(url).origin ?
    r.continue() : r.abort());
  await context.addCookies([{name: 'sessionid', value: process.env.CENTRO_SESSION, url}]);
  const page = await context.newPage();
  page.setDefaultTimeout(7000);
  await page.goto(url);
  const requests = [];
  page.on('request', r => requests.push(r.resourceType()));
  await page.evaluate(() => { window.original = document.getElementById('contenido'); });
  for (const width of [390, 1440]) {
    await page.setViewportSize({width, height: 540});
    const row = page.locator(width === 390 ? '.movcard' : '.mov-table a.student').last();
    await row.evaluate(el => el.scrollIntoView({block: 'center'}));
    await row.focus();
    const y = await page.evaluate(() => scrollY);
    assert.ok(y > 0);
    requests.length = 0;
    await page.keyboard.press('Enter');
    await page.locator('.drawerfooter').waitFor();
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
  }
});
