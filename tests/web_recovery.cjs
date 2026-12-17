// node tests/web_history.cjs --recovery. Synthetic archive only; no USB worker.
'use strict';
const assert = require('node:assert/strict');

module.exports = async function checkRecovery(browser, url, now, server) {
  const page = await browser.newPage({viewport:{width:320,height:820}});
  const errors = [], writes = [];
  let charts = 0, loads = 0;
  page.on('pageerror', e => errors.push(e.message));
  page.on('request', request => {
    if (request.method() !== 'GET') writes.push(request.method());
    if (request.url().includes('/api/usb-window?')) charts++;
    if (request.isNavigationRequest()) loads++;
  });
  page.setDefaultTimeout(12000);
  await page.clock.setFixedTime(new Date(now));
  // Never touch the real clipboard or launch an editor.
  await page.addInitScript(() => {
    window.copies = [];
    Object.defineProperty(navigator, 'clipboard', {value:{
      async writeText(text) {
        if (window.denyCopy) throw new DOMException('Denied', 'NotAllowedError');
        window.copies.push(text);
      }
    }});
  });
  const log = '%LOCALAPPDATA%\\FilamentMonitor\\diagnostics.log';
  const copy = async (container, denied = false) => {
    const tools = page.locator(container + ' .log-tools');
    const button = tools.locator('.log-copy');
    const english = await page.getAttribute('html','lang') === 'en';
    assert.equal(await button.innerText(), english ? 'Copy log path' : 'Protokollpfad kopieren');
    assert.equal(await tools.locator('code').innerText(), log);
    assert.match(await tools.innerText(), /Win\+R/);
    await page.evaluate(value => { window.denyCopy = value; window.copies = []; }, denied);
    await button.press('Enter');
    const result = await tools.locator('[role=status]').innerText();
    if (denied) {
      assert.match(result, english ? /Ctrl\+C/ : /Strg\+C/);
      assert.equal(await page.evaluate(() => getSelection().toString()), log);
      assert.equal(await tools.locator('code:focus').count(), 1);
    } else assert.match(result, english ? /copied/ : /kopiert/);
    assert.deepEqual(await page.evaluate(() => window.copies), denied ? [] : [log]);
    assert.ok(await page.evaluate(() => [document.documentElement, ...document.querySelectorAll('.log-tools')]
      .every(el => el.scrollWidth <= el.clientWidth)), 'Overflow at 320px');
  };
  await page.goto(url);
  const ready = () => page.waitForSelector('#refresh:enabled', {state:'attached'});
  const online = () => page.waitForSelector('#offline', {state:'hidden'});
  const offline = () => page.waitForSelector('#offline [role=alert]');
  await ready();
  await page.waitForSelector('#trend svg');
  const count = () => page.locator('#point option').count();
  assert.equal(await count(), 1440);
  const last = await page.textContent('#paired-temp');
  // Real listener loss in the read-only view (no token, collector or updater).
  assert.equal(await page.isVisible('#csv-open'), false);
  await server('stop');
  await offline();
  assert.equal(await page.isVisible('#csv-open'), false);
  assert.match(await page.innerText('#offline'), /lokale Server.*nicht/);
  assert.match(await page.innerText('#shortcut'), /Windows-Verknüpfung/);
  await copy('#offline');
  assert.equal(await page.isVisible('#refresh'), false);
  assert.equal(await page.textContent('#paired-temp'), last);
  assert.equal(await count(), 1440);
  await page.locator('#trend').press('Home');
  assert.equal(await page.locator('#point').evaluate(el => el.selectedIndex), 0);
  await page.click('#settings-open');
  await offline();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.ok(await page.isDisabled('#language'));
  assert.equal(await page.isVisible('#log-open'), false);
  await copy('#settings', true);
  await page.fill('#dt','1.3');
  const before = charts;
  const nextChart = page.waitForRequest('**/api/usb-window*');
  await server('start');
  await online();
  await nextChart;
  await ready();
  assert.ok(charts > before);
  assert.match(await page.textContent('#recovery-status'), /wiederhergestellt/);
  assert.equal(await page.inputValue('#dt'),'1.3');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'dt');
  assert.equal(loads,1);

  const base = await (await page.request.get(url + '/api/status')).json();
  let session = 'one', failure = '';
  let release;
  const stall = new Promise(resolve => { release = resolve; });
  await page.route('**/api/status', async route => {
    if (failure === 'stall') {
      await stall;
      return route.abort();
    }
    if (failure === 'offline') return route.abort('connectionrefused');
    return route.fulfill({json:{...base, desktop_session:session, clear_token:'fixture',
      collection:{state:'waiting'}, updates:{version:'1.0.11', state:'current', enabled:true}}});
  });
  await page.evaluate(() => localStorage.setItem('language', 'en'));
  await page.reload();
  await page.waitForSelector('#trend svg');
  await page.click('[data-range="6"]');
  await page.waitForSelector('[data-range="6"][aria-pressed=true]:enabled');
  await page.click('#settings-open');
  let reject = true;
  await page.route('**/api/diagnostics/open', async route => {
    const req = route.request();
    assert.equal(req.method(), 'POST');
    assert.equal(req.headers()['x-freetec-token'], 'fixture');
    assert.deepEqual(req.postDataJSON(), {action:'open'});
    await route.fulfill({status:reject ? 503 : 200, json:{opened:!reject}});
  });
  const open = page.getByRole('button', {name:'Open in Notepad'});
  await open.click();
  await page.waitForSelector('#diagnostics [data-error]');
  assert.match(await page.innerText('#diagnostics [role=status]'), /Win\+R/);
  reject = false;
  await open.click();
  await page.waitForSelector('#log-open:enabled');
  assert.match(await page.innerText('#diagnostics [role=status]'), /Notepad started/);
  assert.deepEqual(writes.splice(0), ['POST','POST']);
  await page.click('#clear-usb');
  await page.waitForSelector('#clear-dialog[open]');
  failure = 'stall';
  await offline();
  assert.equal(await page.isVisible('#clear-dialog'), false);
  assert.match(await page.innerText('#offline'), /local server isn’t responding/);
  assert.equal(await page.isVisible('#log-open'), false);
  await copy('#settings');
  await copy('#offline', true);
  assert.doesNotMatch(await page.innerText('#collector'), /USB/);
  for (const id of ['clear-usb','confirm-clear','notifications','update-install','update-now']) {
    assert.ok(await page.isDisabled('#' + id), id);
  }
  failure = '';
  release();
  await page.getByRole('button', {name:'Reconnect now'}).click();
  await online();
  await page.waitForSelector('#clear-usb:enabled');
  await page.waitForSelector('#update-install:enabled');
  assert.ok(await page.isVisible('#log-open'));
  assert.equal(loads,2);
  await page.fill('#dt','2.3');
  failure = 'offline';
  await offline();
  session = 'two';
  failure = '';
  await page.waitForEvent('load');
  await page.waitForSelector('#settings');
  await page.waitForSelector('#update-install:enabled');
  assert.equal(await page.inputValue('#dt'),'2.3');
  await page.click('#settings-close');
  await page.waitForSelector('[data-range="6"][aria-pressed=true]:enabled');
  await page.waitForSelector('#trend svg');
  assert.equal(loads,3);
  // A fast handoff can finish entirely between heartbeats, without an error.
  session = 'three';
  await page.waitForEvent('load');
  await page.waitForSelector('[data-range="6"][aria-pressed=true]:enabled');
  assert.equal(loads,4);
  assert.deepEqual(errors, []);
  assert.deepEqual(writes, []);
  await page.close();
  console.log('Server stop, automatic recovery, timeout, manual reconnect and desktop restart verified.');
};
