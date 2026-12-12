// From the repo root: node tests/web_history.cjs [path-to-archived-sqlite3]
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
    if sys.argv[1]:
        shutil.copyfile(sys.argv[1], path)
    store = Store(path)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if not sys.argv[1]:
        for i, minutes in enumerate([1600, 1500, 1440, 360, 60, 30]):
            store.add_usb_snapshot(snapshot(82, list(range(108, 109+i))),
                observed_at=(now - timedelta(minutes=minutes)).isoformat(),
                provenance='native_usb_capture')
        store.add(timestamp=now.isoformat(), temperature_c=20, humidity_pct=50,
                  source='Fixture', kind='live')
    # Never start the poller or connect to a real logger.
    with make_server(store, port=0, collection=None if sys.argv[1] else Poller()) as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        print(http.server_port, int(now.timestamp()*1000), flush=True)
        sys.stdin.readline()
        http.shutdown()
`;

async function check(browser, url, now, archived) {
  const page = await browser.newPage({locale:'en-GB', timezoneId:'Europe/Berlin'});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(5000);
  await page.clock.setFixedTime(new Date(now));
  await page.goto(url);
  await page.waitForSelector('#refresh:enabled');
  const read = async path => (await page.request.get(url + path)).json();
  const {observations} = await read('/api/usb-observations?limit=2000');
  const {snapshot} = await read('/api/usb-snapshot');
  assert.ok(observations.length && snapshot.records.length);
  const choose = async range => {
    const button = page.locator('[data-range="' + range + '"]');
    await button.click();
    assert.equal(await button.getAttribute('aria-pressed'), 'true');
    assert.equal(await page.locator('#ranges [aria-pressed=true]').count(), 1);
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
          const age = now - Date.parse(r.first_observed_at);
          return age >= 0 && age <= Number(range)*3600000;
        });
      counts.push(expected.length);
      assert.equal(await page.locator('#point option').count(), expected.length);
      assert.equal(await page.isVisible('#chart-body'), !!expected.length);
      if (Number(range) > 0) {
        assert.match(await page.textContent('#basis'), new RegExp('Last ' + range + 'h'));
        if (expected.length) {
          // With a sparse archive, the final point must not stretch to "now".
          const [x,width] = await page.locator('#trend svg').evaluate(svg =>
            [+svg.querySelector('.guide').getAttribute('x1'), svg.clientWidth]);
          const age = now - Date.parse(expected.at(-1).first_observed_at);
          assert.ok(Math.abs(x - (width-44 - (width-88)*age/(Number(range)*3600000))) < 1);
        }
      }
      await fits();
    }
    if (!archived) assert.deepEqual(counts, [2,3,4,5,6]);
    console.log(width, '1h/6h/24h/Recent/page:', counts.join('/'));
  }
  await choose('1');
  await page.clock.setFixedTime(new Date(now + 31*60000));
  await page.click('#refresh');
  await page.waitForSelector('#refresh:enabled');
  if (!archived) assert.match(await page.textContent('#usb-observation-status'), /No additions in the last 1h/);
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
    assert.equal(await page.textContent('#clear-error'), 'Fixture failure');
    await page.click('#confirm-clear');
    await page.waitForSelector('#clear-result:not(:empty)');
    await page.waitForSelector('#refresh:enabled');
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
    await page.waitForSelector('#refresh:enabled');
    await page.route('**/api/status', route => route.fulfill({json:{awaiting_reset:true}}));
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
  const archive = process.argv[2] || '';
  const child = spawn('python', ['-c', server, archive], {stdio:['pipe','pipe','inherit']});
  const lines = createInterface({input:child.stdout});
  let browser;
  try {
    const {value} = await lines[Symbol.asyncIterator]().next();
    assert.ok(value, 'Temporary server did not start');
    const [port, now] = value.split(' ').map(Number);
    browser = await chromium.launch();
    await check(browser, 'http://127.0.0.1:' + port, now, !!archive);
  } finally {
    child.stdin.end();
    await browser?.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
