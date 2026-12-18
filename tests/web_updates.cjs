// Run with node tests/web_history.cjs --updates. No release or installer requests leave this fixture.
'use strict';
const assert = require('node:assert/strict');

module.exports = async function checkUpdates(browser, url, now) {
  const page = await browser.newPage({viewport:{width:1160,height:840}, timezoneId:'Europe/Berlin'});
  await page.clock.setFixedTime(new Date(now));
  page.setDefaultTimeout(6000);
  const errors = [], requests = [];
  page.on('pageerror', e => errors.push(e.message));
  let updates = {version:'1.0.10', enabled:true, state:'available', target:'1.0.11', installed:null, install_failed:false};
  const status = await (await page.request.get(url + '/api/status')).json();
  await page.route('**/api/status', route => route.fulfill({json:{
    ...status, poll_seconds:300, clear_token:'fixture', collection:{state:'captured', observed_at:new Date(now).toISOString()}, updates
  }}));
  // Vary both traces on the synthetic day, not the underlying readings database.
  await page.route('**/api/usb-window*', async route => {
    const json = await (await route.fetch()).json();
    json.points.forEach((point, i) => {
      point.temperature_c = Math.round(215 + 12*Math.sin(i/192) + 2*Math.sin(i/47) + Math.cos(i/17))/10;
      point.humidity_rh = Math.round(292 - 60*Math.sin(i/231) + 13*Math.cos(i/58) + 5*Math.cos(i/9))/10;
    });
    const mean = key => json.points.reduce((sum, p) => sum + p[key], 0) / json.points.length;
    json.mean_t = mean('temperature_c');
    json.mean_h = mean('humidity_rh');
    await route.fulfill({json});
  });
  let reject = false;
  await page.route('**/api/updates/*', async route => {
    const req = route.request(), mode = req.url().split('/').pop();
    requests.push(mode);
    assert.equal(req.method(), 'POST');
    assert.equal(req.headers()['x-freetec-token'], 'fixture');
    assert.deepEqual(req.postDataJSON(), mode === 'install' ? {action:'install'} : {updates:mode});
    if (reject) return route.fulfill({status:409, json:{error:'busy'}});
    if (mode === 'install') updates.state = 'searching';
    else {
      updates.enabled = mode === 'on';
      updates.state = updates.enabled ? 'checking' : 'off';
    }
    await route.fulfill({status:mode === 'install' ? 202 : 200, json:updates});
  });
  const state = text => page.waitForFunction(t => document.getElementById('update-state').textContent.includes(t), text);
  const fit = async width => {
    await page.setViewportSize({width,height:840});
    assert.ok(await page.evaluate(() => [document.documentElement, document.querySelector('#settings')]
      .every(el => el.scrollWidth <= el.clientWidth)), 'Horizontal overflow at ' + width);
  };
  await page.goto(url + '/#en');
  await page.waitForSelector('#refresh:enabled');
  await page.waitForSelector('#trend svg');
  await page.waitForSelector('#ready');
  assert.match(await page.textContent('#notice-title'), /Update available · Version 1.0.11/);
  const shot = async name => {
    if (process.env.FREETEC_TEST_SHOTS) {
      await page.mouse.move(1,1);
      await page.screenshot({path:process.env.FREETEC_TEST_SHOTS + '/' + name + '.png',fullPage:name === 'settings'});
    }
  };
  await shot('available');
  await page.click('#settings-open');
  assert.equal(await page.isVisible('#dashboard'), false);
  assert.equal(await page.textContent('#version'), 'Installed: 1.0.10');
  assert.equal(await page.isChecked('#notifications'), true);
  assert.equal(await page.inputValue('#poll'), '300');
  assert.equal(await page.locator('#poll option:checked').textContent(), 'Every 5 minutes');
  assert.match(await page.textContent('#collector'), /every 5 minutes/);
  await shot('settings');
  for (const width of [320,390,600,781,901,1160]) await fit(width);
  await page.fill('#dt','1.3');
  updates.state = 'unavailable';
  await state('Could not check');
  assert.equal(await page.inputValue('#dt'),'1.3');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'dt');
  assert.deepEqual(requests, []);
  await page.click('#notifications');
  await state('notifications off');
  assert.equal(await page.isChecked('#notifications'), false);
  await page.click('#update-install');
  await state('Checking for updates');
  assert.ok(await page.isDisabled('#update-install'));
  updates.state = 'current';
  await state('Up to date');
  await page.click('#notifications');
  await state('Checking version');
  updates.state = 'available';
  await state('Update available');
  await page.keyboard.press('Escape');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'settings-open');
  await page.click('#update-now');
  await state('Checking for updates');
  for (const [phase, text] of [['downloading','Downloading'], ['verifying','Verifying'], ['installing','restart'], ['failed','Update failed']]) {
    updates.state = phase;
    await state(text);
    assert.ok(await page.isVisible('#update-notice'));
  }
  assert.deepEqual(requests, ['off','install','on','install']);
  updates = {...updates, state:'current', target:null, installed:'1.0.11', version:'1.0.11'};
  await page.reload();
  await page.waitForSelector('#installed');
  assert.match(await page.textContent('#installed-title'), /Update installed · Version 1.0.11/);
  await page.click('#dismiss');
  await page.reload();
  await page.waitForSelector('#refresh:enabled');
  assert.equal(await page.isVisible('#installed'), false);
  if (process.env.FREETEC_TEST_SHOTS) {
    await page.setViewportSize({width:1160,height:940});
    await page.waitForSelector('#trend svg');
    await shot('dashboard');
    await page.setViewportSize({width:390,height:1280});
    await page.waitForFunction(() => document.querySelector('#trend svg').clientWidth === document.querySelector('#trend').clientWidth);
    await shot('mobile');
  }
  updates.install_failed = true;
  await page.goto(url + '/?test#de');
  await page.waitForSelector('#update-now');
  assert.equal(await page.textContent('#update-now'), 'Update erneut versuchen');
  await page.click('#settings-open');
  await page.click('#theme');
  await fit(320);
  reject = true;
  await page.click('#notifications');
  await page.waitForSelector('#notification-error:not(:empty)');
  assert.ok(await page.isChecked('#notifications'));
  await page.click('#update-install');
  await state('nicht bestätigt');
  assert.equal(await page.textContent('#update-install'), 'Update erneut versuchen');
  updates = null;
  await page.waitForSelector('#updates', {state:'hidden'});
  assert.deepEqual(errors, []);
  console.log('Update notices, settings, progress, retry, persistence, languages and layout passed.');
};
