// From the repo root: node tests/web_history.cjs [path-to-archived-sqlite3]
// Use --csv for real file imports. Use --updates or --recovery for update and outage checks on the synthetic day archive.
// Set FREETEC_TEST_PYTHON to the installed runtime to verify the packaged UI.
// Requires Playwright Chromium and Python. An optional archive is copied and
// used for read-only range checks instead of the synthetic deletion test.
'use strict';
const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const assert = require('node:assert/strict');

const server = String.raw`
import shutil, sys, tempfile, threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from filament_monitor.desktop import Poller
from filament_monitor.server import make_server
from filament_monitor.storage import Store
sys.path.insert(0, 'tests')
from test_usb_observations import snapshot

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / 'test.sqlite3'
    if sys.argv[1] and sys.argv[1] != '--day':
        shutil.copyfile(sys.argv[1], path)
    store = Store(path)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if sys.argv[1] == '--day':
        before = snapshot(67, [108] * 46)
        after = snapshot(90, [108] * 14)
        full = snapshot(67, [108] * 64)[64:320]
        store.add_usb_snapshot(before, observed_at=(now-timedelta(days=1)).isoformat(),
                               provenance='native_usb_capture')
        store.add_usb_snapshot(after[:64] + full * 23 + after[64:], observed_at=now.isoformat(),
                               provenance='native_usb_capture')
    if not sys.argv[1]:
        for i, minutes in enumerate([1600, 1500, 1440, 360, 60, 30]):
            store.add_usb_snapshot(snapshot(82, list(range(108, 109+i if i < 5 else 143))),
                observed_at=(now - timedelta(minutes=minutes)).isoformat(),
                provenance='native_usb_capture')
        store.add(timestamp=now.isoformat(), temperature_c=20, humidity_pct=50,
                  source='Fixture', kind='live')
    # Never start the poller or connect to a real logger.
    poller = Poller(path.parent)
    poller.status = {'state':'waiting', 'message':'No unique matching FreeTec USB logger was available.'}
    port = 0
    while True:
        with make_server(store, port=port, collection=None if sys.argv[1] else poller) as http:
            threading.Thread(target=http.serve_forever, daemon=True).start()
            port = http.server_port
            print(port, int(now.timestamp()*1000), flush=True)
            command = sys.stdin.readline().strip()
            http.shutdown()
        if command != 'stop' or sys.argv[1] != '--day':
            break
        print('stopped', flush=True)
        if sys.stdin.readline().strip() != 'start':
            break
`;

async function check(browser, url, now, archived) {
  const page = await browser.newPage({locale:'en-GB', timezoneId:'Europe/Berlin'});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(5000);
  await page.clock.setFixedTime(new Date(now));
  await page.goto(url);
  assert.equal(await page.title(), 'Temperatursensor');
  assert.equal(await page.textContent('h1'), 'Temperatursensor');
  assert.ok(await page.locator('.brand img').evaluate(img => img.naturalWidth > 0));
  const icon = await page.getAttribute('link[rel=icon]', 'href');
  assert.equal(icon, '/thermometer-red.ico');
  assert.deepEqual([...(await (await page.request.get(url + icon)).body()).subarray(0,6)], [0,0,1,0,10,0]);
  await page.waitForSelector('#refresh:enabled');
  assert.equal(await page.getAttribute('html','lang'), 'de');
  assert.equal(await page.getAttribute('[data-range][aria-pressed=true]', 'data-range'), '24');
  if (process.argv[2] === '--day') {
    for (const width of [1160,320]) {
      await page.setViewportSize({width,height:820});
      await page.waitForFunction(w => document.querySelector('#trend svg')?.clientWidth ===
        document.querySelector('#trend').clientWidth && innerWidth === w, width);
      assert.equal(await page.locator('#point option').count(),1440);
      assert.equal(await page.locator('#catchup-readings tr').count(),1426);
      const chart = page.locator('#trend');
      await chart.press('Home');
      const x = () => chart.locator('.guide').evaluate(g => Number(g.getAttribute('x1')));
      assert.ok(Math.abs((await x()) - 44) < 1);
      await chart.press('End');
      assert.ok(Math.abs((await x()) - await chart.evaluate(el => el.clientWidth - 44)) < 1);
      assert.equal(await page.locator('#point').evaluate(el => el.selectedIndex),1439);
      console.log(width, '24h: all 1440 readings, first and last positions verified');
    }
    assert.deepEqual(errors, []);
    return;
  }
  if (!archived) {
    await page.click('#settings-open');
    await page.waitForSelector('#poll');
    assert.equal(await page.inputValue('#poll'), '60');
    for (const seconds of ['300','60']) {
      const confirmed = page.waitForResponse(r => r.url().endsWith('/api/poll/' + seconds));
      await page.selectOption('#poll', seconds);
      assert.equal((await confirmed).status(), 200);
      await page.waitForFunction(() => document.querySelector('#poll-result').textContent.includes('gespeichert'));
      assert.equal((await (await page.request.get(url + '/api/status')).json()).poll_seconds, Number(seconds));
    }
    await page.click('#settings-close');
    const ticks = () => page.locator('#trend text.rh').allTextContents();
    assert.deepEqual(await ticks(), ['10,0','20,0','30,0','40,0','50,0']);
    assert.match(await page.textContent('#paired-temp'), /,./);
    // Zoom requests a new window, and display adjustments never enter USB CSV.
    const raw = await page.textContent('#paired-temp');
    assert.equal(await page.isVisible('#language'), false);
    await page.click('#settings-open');
    await page.selectOption('#language','en');
    await page.waitForSelector('html[lang=en] #settings:not([hidden])');
    assert.equal(await page.textContent('#settings-title'),'Settings');
    await page.selectOption('#language','de');
    await page.waitForSelector('html[lang=de] #settings:not([hidden])');
    await page.waitForSelector('#refresh:enabled', {state:'attached'});
    await page.click('#theme');
    await page.fill('#dt','1.5');
    await page.fill('#dh','-2');
    await page.click('#correction [type=submit]');
    await page.click('#settings-close');
    await page.waitForFunction(value => document.querySelector('#paired-temp').textContent !== value, raw);
    assert.notEqual(await page.textContent('#paired-temp'),raw);
    await page.reload();
    await page.waitForSelector('#refresh:enabled');
    assert.ok(await page.locator('html.dark').count());
    assert.equal(await page.inputValue('#dt'),'1.5');
    assert.notEqual(await page.textContent('#paired-temp'),raw);
    const exportUrl = () => page.getAttribute('#usb-export','href');
    const before = await exportUrl();
    const csv = async () => (await page.request.get(url + await exportUrl())).text();
    const original = await csv();
    assert.equal(original.trim().split('\n').length,34);
    assert.match(await page.textContent('#capacity'), /11 Tage 8 h/);
    const period = await page.textContent('#period');
    assert.ok(period.includes(' – '));
    const chart = page.locator('#trend');
    await chart.press('Home');
    const first = await page.textContent('#cursor-time');
    await chart.press('End');
    assert.notEqual(await page.textContent('#cursor-time'),first);
    await chart.hover();
    await page.mouse.wheel(0,-100);
    const zoomed = () => page.waitForFunction(()=>document.querySelector('#basis').textContent.startsWith('Zoom'));
    const reset = () => page.waitForFunction(()=>document.querySelector('#basis').textContent.startsWith('Letzte'));
    await zoomed();
    assert.equal(await page.locator('#closer,#wider,#unzoom').count(),0);
    assert.notEqual(await page.textContent('#period'),period);
    await page.waitForTimeout(220);
    await page.mouse.wheel(0,100);
    await reset();
    assert.equal(await page.textContent('#period'),period);
    await chart.press('End');
    await chart.press('+');
    await page.waitForSelector('#refresh:enabled');
    assert.notEqual(await exportUrl(),before);
    assert.equal((await csv()).trim().split('\n').length,33);
    assert.ok((await page.locator('.clock').allTextContents()).every(t=>t.endsWith(':00')));
    await chart.press('-');
    await reset();
    // Fine-grained touchpad deltas are not rounded away.
    await page.waitForTimeout(220);
    await page.mouse.wheel(0,-2);
    await zoomed();
    await page.click('[data-range="24"]');
    await reset();
    await chart.press('+');
    await zoomed();
    await chart.press('0');
    await reset();
    await page.waitForSelector('#refresh:enabled');
    assert.equal(await exportUrl(),before);
    await chart.press('End'); // Compare offsets at the original sample, not the last wheel position.
    await page.click('#settings-open');
    await page.click('#zero');
    await page.click('#theme');
    await page.keyboard.press('Escape');
    await page.waitForFunction(value => document.querySelector('#paired-temp').textContent === value, raw);
    assert.equal(await page.textContent('#paired-temp'),raw);
    assert.equal(await csv(),original);
    const retry = page.waitForResponse('**/api/retry-usb');
    await page.click('#refresh');
    assert.equal((await retry).status(), 202);
    await page.waitForSelector('#refresh:enabled');
    await page.route('**/api/usb-window*', async route => {
      const json = await (await route.fetch()).json();
      json.points.at(-1).humidity_rh = 9;
      json.points.at(-2).humidity_rh = 77;
      await route.fulfill({json});
    });
    await page.click('#refresh');
    await page.waitForSelector('#refresh:enabled');
    assert.deepEqual(await ticks(), ['0,0','20,0','40,0','60,0','80,0']);
    assert.ok(await page.isVisible('#limit-note'));
    await page.unroute('**/api/usb-window*');
    await page.click('#refresh');
    await page.waitForSelector('#refresh:enabled');
  }
  const read = async path => (await page.request.get(url + path)).json();
  const {observations} = await read('/api/usb-observations?limit=2000');
  const {snapshot} = await read('/api/usb-snapshot');
  assert.ok(observations.length && snapshot.records.length);
  const choose = async range => {
    const button = page.locator('[data-range="' + range + '"]');
    await button.click();
    await page.waitForSelector('#refresh:enabled');
    assert.equal(await button.getAttribute('aria-pressed'), 'true');
    assert.equal(await page.locator('[data-range][aria-pressed=true]').count(), 1);
  };
  const fits = async () => assert.ok(await page.evaluate(() =>
    document.documentElement.scrollWidth <= innerWidth &&
    ['#ranges', '#clear-dialog[open]', '.stats'].every(selector => {
      const el = document.querySelector(selector);
      return !el || el.scrollWidth <= el.clientWidth;
    })));
  for (const width of [1160, 320, 390, 781]) {
    await page.setViewportSize({width, height:820});
    const counts = [];
    for (const range of ['1','6','24','0','page']) {
      await choose(range);
      const expected = range === 'page' ? snapshot.records : range === '0' ? observations :
        observations.filter(r => {
          const age = now - Date.parse(r.estimated_at ?? r.first_observed_at);
          return age >= 0 && age <= Number(range)*3600000;
        });
      counts.push(expected.length);
      assert.equal(await page.locator('#point option').count(), expected.length);
      assert.equal(await page.isVisible('#chart-body'), !!expected.length);
      if (Number(range) > 0) {
        assert.match(await page.textContent('#basis'), new RegExp(range === '1' ? 'Letzte Stunde' : 'Letzte ' + range + ' Stunden'));
        if (expected.length) {
          // With a sparse archive, the final point must not stretch to "now".
          const [x,width] = await page.locator('#trend svg').evaluate(svg =>
            [+svg.querySelector('.guide').getAttribute('x1'), svg.clientWidth]);
          const age = now - Date.parse(expected.at(-1).estimated_at ?? expected.at(-1).first_observed_at);
          assert.ok(Math.abs(x - (width-44 - (width-88)*age/(Number(range)*3600000))) < 1);
        }
      }
      if (range === '0') {
        const i = expected.findIndex(r => r.estimated_at);
        if (!archived) assert.equal(expected.filter(r => r.estimated_at).length, 30);
        if (i !== -1) {
          await page.selectOption('#point', {index:i});
          assert.match(await page.textContent('#point option:checked'), /^Geschätzt /);
          assert.match(await page.textContent('#window'), /Geschätzt: .*Messintervall: .*Erstmals am PC:/);
          const format = new Intl.DateTimeFormat('de-DE', {
            dateStyle:'medium', timeStyle:'medium', timeZone:'Europe/Berlin'
          });
          const info = await page.textContent('#window');
          for (const t of [expected[i].estimated_at, expected[i].first_observed_at])
            assert.ok(info.includes(format.format(new Date(t))));
          const xs = await page.locator('#trend svg .guide').getAttribute('x1');
          await page.locator('#trend').press('ArrowRight');
          if (expected[i+1]?.estimated_at)
            assert.ok(Number(await page.locator('#trend svg .guide').getAttribute('x1')) > Number(xs));
        }
      }
      await fits();
    }
    if (!archived) assert.deepEqual(counts, [31,32,33,34,35]);
    console.log(width, '1h/6h/24h/Recent/page:', counts.join('/'));
  }
  await choose('1');
  if (!archived) {
    // At +15 minutes only half of the 30-minute batch is still in the hour.
    await page.clock.setFixedTime(new Date(now + 15*60000));
    await page.click('#refresh');
    await page.waitForSelector('#refresh:enabled');
    assert.equal(await page.locator('#point option').count(), 15);
  }
  await page.clock.setFixedTime(new Date(now + 31*60000));
  await page.click('#refresh');
  await page.waitForSelector('#refresh:enabled');
  if (!archived) assert.match(await page.textContent('#usb-observation-status'), /Keine neuen Werte/);
  if (!archived) {
    await page.setViewportSize({width:320,height:640});
    const snapshotResponse = await read('/api/usb-snapshot');
    snapshotResponse.latestpage_only = false;
    snapshotResponse.snapshot.catchup_records = [{...snapshot.records[0], address:256}];
    await page.route('**/api/usb-snapshot', route => route.fulfill({json:snapshotResponse}), {times:1});
    await page.click('#refresh');
    await page.waitForSelector('#refresh:enabled');
    await page.click('#catchup-link');
    assert.equal(await page.textContent('#catchup-readings td:first-child'), '256');
    await fits();
    await page.click('#settings-open');
    assert.ok(await page.locator('#settings').evaluate(el => el.scrollWidth <= el.clientWidth));
    let posts = 0;
    page.on('request', req => { if (req.method() === 'POST') posts++; });
    await page.click('#clear-usb');
    await fits();
    assert.equal(await page.evaluate(() => document.activeElement.id), 'cancel-clear');
    await page.keyboard.press('Escape');
    assert.equal(posts, 0);
    await page.route('**/api/clear-usb', route =>
      route.fulfill({status:409, json:{error:'Fixture failure'}}), {times:1});
    await page.click('#clear-usb');
    await page.click('#confirm-clear');
    await page.waitForSelector('#clear-error:not(:empty)');
    assert.match(await page.textContent('#clear-error'), /USB-Abfrage läuft/);
    await page.click('#confirm-clear');
    await page.waitForSelector('#clear-result:not(:empty)');
    await page.waitForSelector('#refresh:enabled', {state:'attached'});
    assert.equal(posts, 2);
    assert.equal((await read('/api/usb-snapshot')).snapshot, null);
    assert.equal((await read('/api/stats?kind=live')).count, 1);
    assert.equal(await page.locator('#point option').count(), 0);
    assert.equal(await page.textContent('#paired-temp'), '');
    assert.equal(await page.locator('#usb-readings tr, #catchup-readings tr').count(), 0);
    // The local token rotates on success. A stale token here would fail.
    await page.click('#clear-usb');
    const response = page.waitForResponse('**/api/clear-usb');
    await page.click('#confirm-clear');
    assert.equal((await response).status(), 200);
    await page.waitForSelector('#clear-dialog', {state:'hidden'});
    await page.waitForSelector('#refresh:enabled', {state:'attached'});
    await page.click('#settings-close');
    await page.route('**/api/status', route => route.fulfill({json:{mode:'local-only',device:{label_model:'FreeTec NC7004-675'},awaiting_reset:true}}));
    await page.click('#refresh');
    await page.waitForSelector('#pending');
    await page.waitForSelector('#refresh:enabled');
    assert.equal(await page.isVisible('#clear-usb'), false);
    await page.click('#pending a');
    assert.equal(await page.isVisible('#reset-help p'), true);
  } else {
    assert.equal(await page.isVisible('#clear-usb'), false);
  }
  assert.deepEqual(errors, []);
}

(async () => {
  const updates = process.argv[2] === '--updates';
  const recovery = process.argv[2] === '--recovery';
  const csv = process.argv[2] === '--csv';
  const archive = updates || recovery ? '--day' : csv ? '' : process.argv[2] || '';
  const child = spawn(process.env.FREETEC_TEST_PYTHON || 'python', ['-c', server, archive], {stdio:['pipe','pipe','inherit']});
  const lines = createInterface({input:child.stdout});
  let browser;
  try {
    const output = lines[Symbol.asyncIterator]();
    const {value} = await output.next();
    assert.ok(value, 'Temporary server did not start');
    const [port, now] = value.split(' ').map(Number);
    browser = await chromium.launch();
    assert.notEqual(port, 8766);
    const url = 'http://127.0.0.1:' + port;
    if (recovery) {
      await require('./web_recovery.cjs')(browser, url, now, async command => {
        child.stdin.write(command + '\n');
        assert.equal((await output.next()).value, command === 'stop' ? 'stopped' : value);
      });
    } else {
      const run = csv ? require('./web_csv.cjs') : updates ? require('./web_updates.cjs') : check;
      await run(browser, url, now, !!archive);
    }
  } finally {
    child.stdin.end();
    await browser?.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
