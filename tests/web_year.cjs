// Run with the synthetic database produced by tests.year_archive, never a user archive.
'use strict';
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const server = `
import sys,threading
from pathlib import Path
from filament_monitor.storage import Store
from filament_monitor.server import make_server
path = Path(sys.argv[1])
assert path.name == "year.sqlite3" and path.is_file()
with make_server(Store(path),port=0) as http:
    threading.Thread(target=http.serve_forever,daemon=True).start()
    print(http.server_port,flush=True)
    sys.stdin.readline()
    http.shutdown()
`;
(async () => {
  const child = spawn(process.env.FREETEC_TEST_PYTHON || 'python',
    ['-c',server, process.argv[2]], {stdio:['pipe','pipe','inherit']});
  let browser;
  try {
    const {value} = await createInterface({input:child.stdout})[Symbol.asyncIterator]().next();
    assert.ok(value);
    browser = await chromium.launch();
    const page = await browser.newPage({locale:'en-GB', timezoneId:'Europe/Berlin',viewport:{width:1160,height:900}});
    const errors = [];
    page.on('pageerror', err => errors.push(err.message));
    await page.clock.setFixedTime(new Date('2026-12-15T15:00:00Z'));
    const ready = async key => {
      await page.waitForSelector('[data-range="'+key+'"][aria-pressed=true]:enabled');
      await page.waitForSelector('#trend svg');
      assert.ok(await page.isHidden('#warning'));
    };
    await page.goto('http://127.0.0.1:'+value+'/');
    await ready('24');
    assert.equal(await page.getAttribute('html','lang'),'de');
    for (const [key,count] of [['1',60],['6',360],['24',1440],['week',10080],['month',43200],['year',525600]]) {
      await page.click('[data-range="'+key+'"]');
      await ready(key);
      const summary = await page.textContent('#usb-observation-status');
      assert.ok(summary.startsWith('Messwerte: '+count.toLocaleString('de-DE')+' '),summary);
      assert.equal(await page.locator('#point option').count() <= 2880,true);
      console.log(key,summary);
    }
    assert.equal(await page.textContent('#t-max'),'37,5');
    assert.equal(await page.textContent('#h-max'),'85,0');
    assert.equal(await page.textContent('#t-mean'),'21,0');
    await page.selectOption('#language','en');
    await page.waitForSelector('html[lang=en]');
    await ready('year');
    assert.equal(await page.textContent('#t-max'),'37.5');
    assert.match(await page.textContent('#usb-observation-status'),/Readings: 525,600/);
    assert.deepEqual(await page.locator('#ranges button').allTextContents(),['1 h','6 h','24 h','7 days','1 month','1 year']);
    assert.equal(await page.textContent('#confirm-clear'),'Delete PC history');
    assert.match(await page.textContent('#window'),/First seen by PC/);
    for (const width of [1160,990,780,390,320]) {
      await page.setViewportSize({width,height:900});
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth &&
        ['#ranges','.controls','.stats'].every(s => document.querySelector(s).scrollWidth <= document.querySelector(s).clientWidth)));
    }
    await page.reload();
    await ready('24');
    assert.equal(await page.getAttribute('html','lang'),'en');
    await page.selectOption('#language','de');
    await page.waitForSelector('html[lang=de]');
    await ready('24');
    assert.deepEqual(errors,[]);
  } finally {
    child.stdin.end();
    await browser?.close();
  }
})().catch(err => {console.error(err); process.exitCode = 1;});
