// node tests/web_history.cjs --csv: real picker, HTTP handlers and a disposable database.
'use strict';
const assert = require('node:assert/strict');

module.exports = async function checkCsv(browser, url, now) {
  const page = await browser.newPage({viewport:{width:1160,height:940}, timezoneId:'Europe/Berlin'});
  await page.clock.setFixedTime(new Date(now));
  page.setDefaultTimeout(10000);
  const errors = [], commits = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('request', req => { if (req.url().endsWith('/api/csv/import')) commits.push(req.method()); });
  const ready = () => page.waitForSelector('#csv-open:enabled');
  const state = async () => (await page.request.get(url + '/api/status')).json();
  const file = (buffer,name='measurements.csv') => ({name, mimeType:'text/csv', buffer});
  const preview = async (input, added) => {
    await page.click('#csv-open');
    const picker = page.waitForEvent('filechooser');
    await page.click('#csv-choose');
    await (await picker).setFiles(input);
    await page.waitForSelector('#csv-confirm:enabled');
    assert.equal(await page.textContent('#csv-added'),String(added));
  };
  const submit = async kind => {
    await page.click('#csv-confirm');
    await page.waitForSelector('#csv-dialog', {state:'hidden'});
    await ready();
    assert.equal(await page.inputValue('#chart-source'),kind);
    assert.equal(await page.isVisible('#warning'),false);
    assert.equal(await page.isVisible('#last-read'),false);
    assert.equal(await page.isVisible('#offset-state'),false);
    assert.match(await page.textContent('#point option:checked'),/^CSV /);
    assert.match(await page.textContent('#cursor-time'),/^CSV /);
  };
  const download = async id => {
    const target = await page.getAttribute('#' + id,'href');
    assert.ok(target);
    const response = await page.request.get(url + target);
    assert.ok(response.ok());
    const body = await response.body();
    if (id.endsWith('excel')) {
      assert.equal(body.toString('utf8',0,3),'\ufeff');
      assert.match(body.toString(),/;temperature_c;/);
      assert.match(body.toString(),/;\d+,\d+;/);
    }
    return body;
  };
  const fits = async width => {
    await page.setViewportSize({width,height:820});
    await page.waitForFunction(() => document.querySelector('#trend svg').clientWidth === document.querySelector('#trend').clientWidth);
    assert.ok(await page.evaluate(() => [document.documentElement, document.querySelector('.trends'),
      document.querySelector('dialog[open]')]
      .every(el => !el || el.scrollWidth <= el.clientWidth)), 'Horizontal overflow at ' + width);
  };

  await page.goto(url + '/#en');
  await ready();
  const usb = await download('usb-export'), excel = await download('usb-excel');
  const rows = usb.toString().trim().split('\n').length - 1;
  const before = (await state()).live_readings;
  const vendor = file(Buffer.from('\ufeffNummer\tAufzeichnungszeit\tTemperatur(°C)\tLuftfeuchtigkeit(%)\r\n' +
    '1\t2026-03-12 11:15:00\t21,5\t38,2\r\n2\t2026-03-12 11:16:00\t21,3\t37,8\r\n' +
    '3\t2026-03-12 11:16:00\t21,3\t37,8\r\n','utf16le'),'FreeTec.csv');
  await preview(vendor,2);
  assert.equal(await page.textContent('#csv-duplicates'),'1');
  assert.equal((await state()).live_readings,before);
  if (process.env.FREETEC_TEST_SHOTS) {
    await page.mouse.move(1,1);
    await page.screenshot({path:process.env.FREETEC_TEST_SHOTS + '/preview.png'});
  }
  for (const width of [320,390,781,1160]) await fits(width);
  await page.keyboard.press('Escape');
  assert.deepEqual(commits,[]);
  await page.click('#csv-open');
  await page.setInputFiles('#csv-file',file(Buffer.from('not a valid export')));
  await page.waitForSelector('#csv-error:not(:empty)');
  assert.match(await page.textContent('#csv-error'), /Line 1/);
  assert.ok(await page.isDisabled('#csv-confirm'));
  await page.click('#csv-cancel');
  await page.click('#settings-open');
  await page.fill('#dt','1.5');
  await page.click('#correction [type=submit]');
  await page.click('#settings-close');

  await preview(vendor,2);
  const revised = page.waitForResponse('**/api/csv/preview');
  await page.selectOption('#csv-offset','+02:00');
  const response = await revised;
  assert.equal(response.request().headers()['x-csv-offset'],'+02:00');
  assert.match((await response.json()).first,/T09:15:/);
  await submit('live');
  assert.equal((await state()).live_readings,before+2);
  await page.locator('#trend').press('Home');
  assert.equal(await page.textContent('#paired-temp'),'21.5 °C');
  await page.locator('#trend').press('+');
  await page.waitForFunction(()=>document.querySelector('#basis').textContent.includes('Zoom'));
  await page.click('#csv-all');
  await ready();
  assert.doesNotMatch(await page.textContent('#basis'),/Zoom/);
  await preview(file(usb),rows);
  await submit('live');
  assert.equal((await state()).live_readings,before+2+rows);
  for (const buffer of [excel,await download('csv-export'),await download('csv-excel')]) {
    await preview(file(buffer),0);
    assert.equal(await page.textContent('#csv-confirm'),'View archive');
    await submit('live');
  }
  assert.equal(commits.length,2);
  await preview(file(Buffer.from('timestamp,temperature_c,humidity_pct,source,kind\n2026-03-12T12:00:00Z,20,25,Sample,demo\n')),1);
  await submit('demo');
  assert.equal((await state()).demo_readings,1);
  assert.equal(await page.locator('#point option').count(),1);
  assert.match(await page.getAttribute('#csv-export','href'), /kind=demo/);
  await page.selectOption('#chart-source','usb');
  await ready();
  assert.deepEqual(await download('usb-export'),usb);
  assert.ok(await page.isVisible('#offset-state'));
  await page.selectOption('#chart-source','live');
  await ready();
  await fits(320);
  await page.click('#settings-open');
  await page.selectOption('#language','de');
  await page.waitForSelector('html[lang=de] #settings:not([hidden])');
  await page.click('#settings-close');
  await ready();
  assert.equal(await page.inputValue('#chart-source'),'live');
  await preview(file(excel),0);
  assert.equal(await page.textContent('#csv-confirm'),'Archiv anzeigen');
  await fits(320);
  await page.click('#csv-cancel');
  await page.route('**/api/status', route => route.abort());
  await page.waitForSelector('#offline');
  assert.equal(await page.isVisible('#csv-open'),false);
  assert.equal(await page.isVisible('#trend svg'),true);
  assert.equal(await page.locator('#chart-source').evaluate(el => el.inert),true);
  assert.deepEqual(errors,[]);
  console.log('CSV preview, cancel, validation, FreeTec offset, USB and archive round trips, chart sources and layouts passed.');
};
