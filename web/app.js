'use strict';
(() => {
  // The fragment is private to this window. A delegated browser can have
  // a different process ID; show its launch label only until Windows marks it.
  let launch = /^#launch-([a-f0-9]{24})$/.exec(location.hash)?.[1];
  try {
    if (launch) {
      sessionStorage.setItem('window-id', launch);
      history.replaceState(null, '', location.pathname);
    } else launch = sessionStorage.getItem('window-id');
  } catch {}
  const $ = id => document.getElementById(id);
  const en = document.documentElement.lang === 'en';
  const locale = en ? 'en-GB' : 'de-DE';
  const tr = (de, english) => en ? english : de;
  const number = value => typeof value === 'number' && Number.isFinite(value);
  const format = value => number(value) ? value.toFixed(1).replace('.', en ? '.' : ',') : '—';
  const dateFormat = new Intl.DateTimeFormat(locale, {dateStyle:'medium', timeStyle:'medium'});
  const date = value => dateFormat.format(new Date(value));
  let busy = false, chartKey, offline = false;
  let hasLiveSnapshot = false;
  let lastUsbSnapshot = null;
  let lastUsbKey = null;
  const observationLimit = 2000;
  let observations = [];
  const svgNS = 'http://www.w3.org/2000/svg';
  function svgNode(name, attrs = {}, text) {
    const node = document.createElementNS(svgNS, name);
    Object.entries(attrs).forEach(([key, value]) => node.setAttribute(key, value));
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function humidityScale(low, high) {
    return [Math.min(10, Math.floor(low / 10) * 10), Math.max(50, Math.ceil(high / 10) * 10)];
  }
  function temperatureScale(low, high) {
    const step = Math.max(0.2, Math.ceil((high-low) * 3) / 10);
    const base = Math.round(((low+high)/2 - step*2) * 10) / 10;
    return [base, base + step*4];
  }
  function plot(id, readings, key, label, unit) {
    const host = $(id);
    host.replaceChildren();
    if (!readings.length) {
      const p = document.createElement('p');
      p.className = 'empty';
      p.textContent = tr('Noch keine Messwerte für ', 'No readings yet for ') + label + '.';
      host.append(p);
      return;
    }
    const values = readings.map(r => r[key]);
    const low = Math.min(...values), high = Math.max(...values);
    const padding = Math.max((high - low) * 0.15, 0.5);
    const [min, max] = key === 'humidity_pct' ? humidityScale(low, high) : [low - padding, high + padding];
    const first = Date.parse(readings[0].timestamp);
    const last = Date.parse(readings[readings.length - 1].timestamp);
    const width = Math.max(220, host.clientWidth);
    const right = width - 16;
    const x = r => last === first ? (52 + right) / 2 : 52 + (Date.parse(r.timestamp) - first) / (last - first) * (right - 52);
    const y = r => 142 - (r[key] - min) / (max - min) * 116;
    const svg = svgNode('svg', { viewBox: `0 0 ${width} 188`, role: 'img', 'aria-label': en ? `${label}: ${readings.length} readings, ${format(low)} to ${format(high)} ${unit}. From ${date(first)} to ${date(last)}. Lines connect stored samples; gaps are not measured.` : `${label}: ${readings.length} Messwerte, ${format(low)} bis ${format(high)} ${unit}. Von ${date(first)} bis ${date(last)}. Linien verbinden Messpunkte, Lücken sind keine Messungen.` });
    [min, (min + max) / 2, max].forEach(value => {
      const pos = 142 - (value - min) / (max - min) * 116;
      svg.append(svgNode('line', { x1: 52, x2: right, y1: pos, y2: pos, class: 'grid' }));
      svg.append(svgNode('text', { x: 42, y: pos + 4, 'text-anchor': 'end' }, format(value)));
    });
    svg.append(svgNode('text', { x: 12, y: 15 }, unit));
    svg.append(svgNode('polyline', { points: readings.map(r => `${x(r)},${y(r)}`).join(' '), class: 'trace' }));
    readings.forEach(r => svg.append(svgNode('circle', { cx: x(r), cy: y(r), r: 2.5, class: 'point' })));
    const timeLabel = timestamp => new Date(timestamp).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
    svg.append(svgNode('text', { x: 52, y: 172 }, timeLabel(first)));
    svg.append(svgNode('text', { x: right, y: 172, 'text-anchor': 'end' }, timeLabel(last)));
    host.append(svg);
  }
  async function get(url, signal) {
    const headers = { Accept: 'application/json' };
    const identify = launch && url === '/api/status';
    if (identify) headers['X-FreeTec-Window'] = launch;
    const response = await fetch(url, { signal, cache: 'no-store', headers });
    if (!response.ok) throw new Error('API request failed');
    const data = await response.json();
    if (identify) {
      const title = data.window_claimed === false ? 'Temperatursensor [' + launch + ']' : 'Temperatursensor';
      if (document.title !== title) {
        document.title = title;
        if (data.window_claimed === false) {
          // Remove the temporary title promptly, even before the next heartbeat.
          setTimeout(() => get('/api/status', AbortSignal.timeout(2000)).catch(() => {}), 480);
        }
      }
    }
    return data;
  }
  function recordRows(records) {
    const rows = document.createDocumentFragment();
    for (const record of [...records].sort((a, b) => a.address - b.address)) {
      const row = document.createElement('tr');
      for (const value of [record.address, format(record.temperature_c), format(record.humidity_rh)]) {
        const td = document.createElement('td');
        td.textContent = value;
        row.append(td);
      }
      rows.append(row);
    }
    return rows;
  }
  $('catchup-link').onclick = () => { $('catchup').open = true; };
  const settings = $('settings');
  function settingsView(open) {
    settings.hidden = $('settings-close').hidden = !open;
    $('dashboard').hidden = $('chart-controls').hidden = open;
    window.scrollTo(0, 0);
    $(open ? 'settings-title' : 'settings-open').focus({preventScroll:true});
  }
  $('settings-open').onclick = () => settingsView(true);
  $('settings-close').onclick = () => settingsView(false);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !settings.hidden && !$('clear-dialog').open) settingsView(false);
  });
  $('pending').querySelector('a').onclick = event => {
    event.preventDefault();
    settingsView(true);
    $('reset-help').open = true;
    $('reset-help').querySelector('summary').focus();
  };
  try {
    if (sessionStorage.getItem('return-settings') === 'yes') {
      sessionStorage.removeItem('return-settings');
      settingsView(true);
    }
  } catch {}

  function showCapacity(snapshot) {
    const seconds = snapshot?.configuration?.interval_seconds;
    const valid = snapshot?.transport_verified && Number.isInteger(seconds) &&
      seconds >= 60 && seconds <= 14400 && seconds % 60 === 0;
    $('poll-device').textContent = valid ? tr('Zuletzt gelesenes Messintervall: ', 'Last known logger interval: ') + seconds/60 + ' min' : '';
    $('capacity').hidden = !valid;
    if (!valid) return;
    // Addressable slots, not proven usable capacity or remaining space.
    const hours = 255 * 64 * seconds / 3600;
    const duration = Math.floor(hours/24) + tr(' Tage ', ' days ') + Math.floor(hours%24) + ' h';
    $('capacity').textContent = tr('Messintervall: ', 'Logger interval: ') + seconds/60 + ' min · ' +
      tr('Rechnerische Obergrenze ab leerem Speicher: ', 'Calculated upper bound from empty: ') +
      duration + tr('. Nutzbare Kapazität unbekannt. Auslesen gibt keinen Platz frei.',
        '. Usable capacity is unknown. Reading does not free space.');
  }
  function renderUsbSnapshot(snapshot) {
    const key = snapshot && JSON.stringify(snapshot);
    if (key === lastUsbKey) return;
    showCapacity(snapshot);
    const observed = $('usb-observed-at');
    observed.hidden = !snapshot;
    $('usb-no-time').hidden = Boolean(snapshot);
    $('usb-snapshot').hidden = !snapshot;
    $('usb-readings').replaceChildren(recordRows(snapshot?.records || []));
    const batch = snapshot?.catchup_records || [];
    $('catchup').hidden = $('catchup-link').hidden = !batch.length;
    $('catchup-link').textContent = tr('Weitere Speicherseiten dieser Abfrage (', 'Other pages from this read (') + batch.length + ')';
    $('catchup-readings').replaceChildren(recordRows(batch));
    if (snapshot) {
      const { observed_at, records, metrics, page, provenance, transport_verified } = snapshot;
      observed.dateTime = observed_at;
      observed.textContent = new Date(observed_at).toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'long' });
      $('usb-scope').textContent = tr('Nur Speicherseite ', 'Storage page ') + page + ' · ' + metrics.count + (metrics.count === 1 ? tr(' Messwert', ' reading') : tr(' Messwerte', ' readings'));
      const changed = snapshot.stored_records_changed_since_previous_capture;
      $('usb-comparison').textContent = changed === true ? tr('Messwerte seit der letzten Abfrage geändert. Genaue Messzeiten unbekannt.', 'Readings changed since the previous read. Exact sample times unknown.')
        : changed === false ? tr('Messwerte seit der letzten Abfrage unverändert.', 'Readings unchanged since the previous read.')
        : tr('Kein Vergleich mit einer früheren Abfrage möglich.', 'No previous read available for comparison.');
      $('usb-provenance').textContent = provenance === 'native_usb_capture' && transport_verified === true
        ? tr('Über USB ausgelesen. Das Gerät wurde nicht verändert.', 'Read via USB. No changes were made to the device.')
        : tr('Importierte Datei. USB-Verbindung beim Import nicht geprüft.', 'Imported file. USB transport not verified.');
      $('usb-metrics').hidden = records.length === 0;
      $('usb-records').hidden = records.length === 0;
      for (const [channel, metric] of [['temperature', metrics.temperature_c], ['humidity', metrics.humidity_rh]]) {
        for (const [id, field] of [['min', 'min'], ['mean', 'average'], ['max', 'max']]) {
          $(`usb-${channel}-${id}`).textContent = format(metric[field]);
        }
      }
    } else {
      observed.removeAttribute('datetime');
      observed.textContent = '';
    }
    lastUsbSnapshot = snapshot;
    lastUsbKey = key;
  }
  async function refreshUsb(signal) {
    const status = $('usb-status');
    try {
      const payload = await get('/api/usb-snapshot', signal);
      if (payload?.source !== 'FreeTec USB stored records'
          || !(payload.latestpage_only === true || (payload.latestpage_only === false && payload.snapshot?.catchup_records?.length))
          || payload.recorded_at_known !== false || payload.timestamp_basis !== 'host_capture_time_only'
          || !Object.hasOwn(payload, 'snapshot')) throw new Error('Unexpected USB snapshot envelope');
      const snapshot = payload.snapshot;
      if (snapshot !== null) {
        const humidity = value => number(value) && value >= 0 && value <= 100;
        const validMetric = (metric, valid) => metric && (snapshot.records.length === 0
          ? ['min', 'average', 'max'].every(key => metric[key] === null)
          : ['min', 'average', 'max'].every(key => valid(metric[key])) && metric.min <= metric.average && metric.average <= metric.max);
        if (!snapshot || typeof snapshot.observed_at !== 'string' || !Number.isFinite(Date.parse(snapshot.observed_at))
            || !Number.isSafeInteger(snapshot.page) || snapshot.page < 0
            || !['operator_imported_capture', 'native_usb_capture'].includes(snapshot.provenance)
            || typeof snapshot.transport_verified !== 'boolean'
            || ![null, true, false].includes(snapshot.stored_records_changed_since_previous_capture)
            || !Array.isArray(snapshot.records) || snapshot.metrics?.count !== snapshot.records.length
            || !Array.isArray(snapshot.catchup_records ?? [])
            || !snapshot.records.concat(snapshot.catchup_records ?? []).every(r => r && Number.isSafeInteger(r.address) && r.address >= 0
              && number(r.temperature_c) && humidity(r.humidity_rh) && r.recorded_at === null)
            || !validMetric(snapshot.metrics.temperature_c, number)
            || !validMetric(snapshot.metrics.humidity_rh, humidity)) throw new Error('Invalid USB snapshot');
      }
      renderUsbSnapshot(snapshot);
      status.removeAttribute('data-error');
      const message = snapshot === null ? tr('Noch keine USB-Daten gespeichert.', 'No USB records saved yet.')
        : snapshot.records.length === 0 ? tr('Die ausgewählte Speicherseite enthält keine Messwerte.', 'The selected page has no readings.')
        : tr('Letzte gespeicherte USB-Abfrage.', 'Latest saved USB read.');
      if (status.textContent !== message) status.textContent = message;
    } catch {
      status.dataset.error = 'true';
      const message = lastUsbSnapshot
        ? tr('Aktualisierung fehlgeschlagen. Die angezeigten USB-Daten sind möglicherweise veraltet.', 'Refresh failed. Displayed USB data may be out of date.')
        : tr('USB-Daten nicht verfügbar. Bitte den lokalen Server prüfen.', 'USB data unavailable. Check the local server.');
      if (status.textContent !== message) status.textContent = message;
    }
  }
  // The read-only TLS bridge does not expose the archive window endpoint.
  if (location.protocol !== 'http:') $('chart-source').parentElement.hidden = true;
  const imported = key => key === 'live' || key === 'demo';
  let range = '24', points = [], cursor = -1, bounds;
  try {
    const saved = sessionStorage.getItem('switch-range');
    sessionStorage.removeItem('switch-range');
    if (imported(saved) || [...document.querySelectorAll('[data-range]')].some(b => b.dataset.range === saved)) range = saved;
  } catch { /* Storage is optional. */ }
  let periodData = null;
  function periodStart(key, now) {
    if (key === 'week') return now - 7*86400000;
    if (key === 'month' || key === 'year') {
      // Preserve local wall time and clamp month ends and leap days.
      const d = new Date(now), day = d.getDate();
      d.setDate(1);
      d.setMonth(d.getMonth() - (key === 'month' ? 1 : 12));
      const last = new Date(d.getFullYear(), d.getMonth()+1, 0).getDate();
      d.setDate(Math.min(day,last));
      return d.getTime();
    }
    return now - Number(key)*3600000;
  }
  let mark = () => {};
  const timeOf = r => Date.parse(r.estimated_at ?? r.first_observed_at);
  const localTime = r => date(timeOf(r));
  const pointLabel = r => (imported(range) ? 'CSV ' : r.estimated_at ? tr('Geschätzt ', 'Est. ') : 'PC ') + localTime(r);

  const zooms = [];
  let nextWheel = 0;
  let deltaT = 0, deltaH = 0;
  function setDark(active) {
    document.documentElement.classList.toggle('dark', active);
    $('theme').setAttribute('aria-pressed', String(active));
    $('theme').textContent = active ? tr('Dunkel','Dark') : tr('Hell','Light');
    $('theme').setAttribute('aria-label', tr('Dunkelmodus','Dark mode'));
  }
  $('theme').onclick = () => {
    const active = !document.documentElement.classList.contains('dark');
    setDark(active);
    try { localStorage.setItem('dark', String(active)); } catch {}
  };
  function setOffsets(t, h) {
    if (!number(t) || !number(h) || Math.abs(t)>10 || Math.abs(h)>20) return;
    deltaT = $('dt').value = t;
    deltaH = $('dh').value = h;
    $('offset-state').hidden = imported(range) || (!t && !h);
    $('offset-state').textContent = tr('Anzeigekorrektur: ', 'Display offsets: ') +
      format(t) + ' °C · ' + format(h) + tr(' Prozentpunkte · CSV unverändert', ' percentage points · CSV unchanged');
    drawChart();
  }
  try {
    setDark(localStorage.getItem('dark') === 'true');
    setOffsets(...JSON.parse(localStorage.getItem('offsets') || '[0,0]'));
  } catch {}
  try {
    const draft = sessionStorage.getItem('offset-draft');
    if (draft) {
      sessionStorage.removeItem('offset-draft');
      [$('dt').value, $('dh').value] = JSON.parse(draft);
    }
  } catch {}
  $('correction').oninput = () => { $('offset-result').textContent = ''; };
  $('correction').onsubmit = e => {
    e.preventDefault();
    setOffsets($('dt').valueAsNumber, $('dh').valueAsNumber);
    $('offset-result').textContent = tr('Korrektur übernommen.', 'Offsets applied.');
    try { localStorage.setItem('offsets', JSON.stringify([deltaT, deltaH])); } catch {}
  };
  $('zero').onclick = () => {
    setOffsets(0, 0);
    $('offset-result').textContent = tr('Korrektur zurückgesetzt.', 'Offsets reset.');
    try { localStorage.removeItem('offsets'); } catch {}
  };

  // Requery instead of magnifying the reduced preview. Keep the chosen point
  // inside the new window even when it is at the very edge of the old one.
  async function zoom(direction) {
    if (offline || busy || !bounds || dialog.open) return;
    const previous = zooms.slice(), prior = periodData;
    if (direction > 0) {
      const [a,b] = bounds;
      const span = Math.max(900000, Math.floor((b-a)/2));
      if (span >= b-a || !points[cursor]) return;
      const start = Math.max(a, Math.min(b-span, timeOf(points[cursor]) - Math.floor(span/2)));
      zooms.push([start, start+span]);
    } else if (direction < 0) zooms.pop();
    else zooms.length = 0;
    await refresh();
    if (periodData === prior) {
      zooms.splice(0, zooms.length, ...previous);
      renderChart();
    }
  }
  function canZoom(inward) {
    return !offline && bounds && (inward ? points.length && bounds[1]-bounds[0] > 900000 : zooms.length);
  }

  function clockTicks(start, end, capacity) {
    const span = end-start;
    if (span < 300000) return [];
    const need = Math.max(span / capacity / 60000, span > 86400000 ? 1440 : 0);
    const step = [5,10,15,30,60,120,180,240,360,480,720,1440,2880,4320,10080,20160,43200,86400,129600,259200]
      .find(n => n >= need) || 525600 * Math.ceil(need/525600);
    const tick = new Date(start);
    tick.setHours(0,0,0,0);
    if (step >= 43200) tick.setDate(1);
    const ticks = [];
    while (tick.getTime() <= end) {
      if (tick.getTime() >= start) {
        ticks.push([tick.getTime(), step >= 1440
          ? tick.toLocaleDateString(locale, step >= 43200 ? {month:'short',year:'2-digit'} : {month:'short',day:'numeric'})
          : tick.toLocaleTimeString(locale, {hour:'2-digit', minute:'2-digit', hourCycle:'h23'})]);
      }
      if (step >= 43200) tick.setMonth(tick.getMonth() + Math.round(step/43200));
      else tick.setMinutes(tick.getMinutes()+step);
    }
    return ticks;
  }

  function selectRecord(index) {
    if (!points.length) return;
    cursor = Math.max(0, Math.min(points.length - 1, index));
    const r = points[cursor];
    $('point').selectedIndex = cursor;
    $('time-label').textContent = imported(range) ? tr('CSV-Zeit · Ortszeit','CSV timestamp · Local') : range === 'page' ? tr('Speicheradresse','Memory address') :
      r.estimated_at ? tr('Geschätzte Messzeit · Ortszeit','Estimated sample time · Local') :
      tr('Erstmals am PC · keine Messzeit','First seen by PC · not sample time');
    $('paired-temp').textContent = format(r.temperature_c + (imported(range) ? 0 : deltaT)) + ' °C';
    $('paired-rh').textContent = (imported(range) ? format(r.humidity_rh) : deltaH ? format(r.humidity_rh + deltaH) : r.humidity_rh) + tr(' % r. F.', ' % RH');
    $('window').textContent = imported(range) ? 'CSV · ' + new Date(timeOf(r)).toISOString() : range === 'page' ? tr('Messzeitpunkt unbekannt.', 'Sample time unknown.') :
      (r.estimated_at
        ? tr('Geschätzt: ', 'Estimated: ') + localTime(r) + tr(' · Messintervall: ', ' · Logger interval: ') + r.interval_seconds / 60 + ' min · '
        : tr('Keine Zeitschätzung · ', 'No time estimate · ')) +
      tr('Erstmals am PC: ', 'First seen by PC: ') + date(r.first_observed_at) + tr(' · USB-Abfragen: ', ' · USB reads: ') +
      [r.observed_after, r.first_observed_at].map(date).join(' → ');
    mark(cursor);
  }

  function drawChart() {
    const host = $('trend'), width = host.clientWidth;
    if (!width || !points.length) return;
    const left = 44, right = width - 44, top = range === 'page' ? 20 : 42, bottom = host.clientHeight - 36;
    const byPage = range === 'page';
    const axis = points.map((r, i) => byPage ? i : timeOf(r));
    const [start, end] = bounds || [axis[0], axis.at(-1)];
    const xs = axis.map(v => start === end ? width / 2 : left + (v - start) / (end - start) * (right - left));
    const svg = svgNode('svg', {width, height: host.clientHeight, 'aria-hidden': true});
    const add = (name, attrs, value) => {
      const node = svgNode(name, attrs, value);
      svg.append(node);
      return node;
    };
    for (let k = 0; k <= 4; k++) {
      const y = top + k * (bottom - top) / 4;
      add('line', {x1:left, x2:right, y1:y, y2:y, class:'grid'});
    }
    const capacity = Math.max(2, Math.floor((right-left) / 110) + 1);
    const ticks = byPage ? Math.min(points.length,capacity) : 0;
    for (let k=0; k<ticks; k++) {
      const i = ticks === 1 ? 0 : Math.round(k*(points.length-1)/(ticks-1));
      add('text', {x:xs[i], y:bottom+24, 'text-anchor':'middle'}, '#' + points[i].address);
    }
    if (!byPage) {
      for (const [t,label] of clockTicks(start, end, capacity)) {
        const x = left + (t-start)/(end-start)*(right-left);
        add('text', {x, y:bottom+24, 'text-anchor':'middle', class:'clock'}, label);
      }
    }
    const guide = add('line', {y1:top, y2:bottom, class:'guide'});
    const traces = ['temperature_c','humidity_rh'].map((field, j) => {
      const offset = imported(range) ? 0 : j ? deltaH : deltaT;
      const values = points.map(p => p[field] + offset);
      const low = Math.min(...values), high = Math.max(...values);
      const key = j ? 'h' : 't', cls = j ? 'rh' : 'temp';
      $(key+'-min').textContent = format(low);
      $(key+'-mean').textContent = format(periodData ? (j ? periodData.mean_h : periodData.mean_t) + offset :
        values.reduce((a,b) => a+b, 0) / values.length);
      $(key+'-max').textContent = format(high);
      const [base, ceiling] = j ? humidityScale(low, high) : temperatureScale(low, high);
      const step = (ceiling - base) / 4;
      const ys = values.map(v => bottom - (v-base) * (bottom-top) / (4*step));
      for (let k = 0; k <= 4; k++) {
        add('text', {x:j ? right+8 : left-8, y:bottom-k*(bottom-top)/4+4,
          'text-anchor':j ? 'start' : 'end', class:cls}, format(base+k*step));
      }
      const gap = i => !byPage && (periodData ? points[i].break_before : axis[i] === axis[i-1] || axis[i] - axis[i-1] > Math.max(180000, (points[i].interval_seconds || 0) * 1500));
      const path = xs.map((x,i) => (!i || gap(i) ? 'M' : 'L') + x + ',' + ys[i]).join(' ');
      add('path', {d:path, class:'series '+cls});
      xs.forEach((x,i) => {
        if (xs.length < 45 || (!i || gap(i)) && (i === xs.length-1 || gap(i+1)))
          add('circle',{cx:x,cy:ys[i],r:2.7,class:cls});
      });
      return {ys, dot:add('circle', {r:5, class:'dot '+cls})};
    });
    const cursorTime = byPage ? null : add('text', {id:'cursor-time', y:23, 'text-anchor':'middle'});
    mark = i => {
      if (cursorTime) {
        const d = new Date(axis[i]);
        const clock = d.toLocaleTimeString(locale, {hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
        const day = end-start >= 86400000 ? d.toLocaleDateString(locale,{day:'numeric',month:'short'}) + ' · ' : '';
        cursorTime.textContent = (imported(range) ? 'CSV ' : points[i].estimated_at ? tr('Ca. ','Est. ') : 'PC ') + day + clock;
        const pad = Math.min(width/2, cursorTime.getComputedTextLength()/2 + 4);
        cursorTime.setAttribute('x', Math.max(pad, Math.min(width-pad, xs[i])));
      }
      guide.setAttribute('x1',xs[i]);
      guide.setAttribute('x2',xs[i]);
      for (const {ys,dot} of traces) {
        dot.setAttribute('cx',xs[i]);
        dot.setAttribute('cy',ys[i]);
      }
    };
    const inspect = e => {
      const box = svg.getBoundingClientRect();
      let best = Infinity, at = 0;
      xs.forEach((x,i) => {
        const distance = Math.abs(x - (e.clientX-box.left)) +
          Math.min(...traces.map(t => Math.abs(t.ys[i] - (e.clientY-box.top)))) * 0.001;
        if (distance < best) { best = distance; at = i; }
      });
      selectRecord(at);
    };
    svg.onpointermove = inspect;
    svg.onpointerdown = inspect;
    svg.addEventListener('wheel', event => {
      // Keep native pinch/browser zoom, horizontal gestures and page scrolling at limits.
      if (!bounds || !event.deltaY || event.ctrlKey || event.metaKey || event.shiftKey ||
          Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
      const inward = event.deltaY < 0;
      if (!canZoom(inward)) return;
      event.preventDefault();
      if (busy || performance.now() < nextWheel) return;
      nextWheel = performance.now() + 180;
      inspect(event);
      zoom(inward ? 1 : -1);
    }, {passive:false});
    host.replaceChildren(svg);
    selectRecord(cursor);
  }

  function renderChart() {
    const previous = cursor >= 0 && cursor < points.length - 1 ? points[cursor] : null;
    const page = lastUsbSnapshot;
    const byPage = range === 'page';
    bounds = periodData ? [periodData.start, periodData.end] : null;
    for (const b of document.querySelectorAll('[data-range]')) {
      b.setAttribute('aria-pressed', String(b.dataset.range === range));
    }
    const csv = imported(range);
    $('chart-source').value = csv ? range : 'usb';
    $('archive-views').hidden = $('ranges').hidden = csv;
    $('csv-all').hidden = !csv;
    $('csv-all').setAttribute('aria-pressed', String(csv && !zooms.length));
    $('offset-state').hidden = csv || (!deltaT && !deltaH);
    $('last-read').hidden = csv;
    $('catchup-link').hidden = $('catchup').hidden = csv || !page?.catchup_records?.length;
    $('zoom-help').hidden = !bounds || (!zooms.length && bounds[1]-bounds[0] <= 900000);
    $('csv').hidden = range === 'demo';
    points = byPage ? page?.records || [] : periodData?.points ?? (csv ? [] : observations);
    $('chart-body').hidden = !points.length;
    let basis, summary;
    if (byPage) {
      basis = page ? (page.transport_verified ? 'USB' : 'Import') + tr(' · Seite ', ' · Page ') +
        page.page + tr(' · Nach Adresse sortiert', ' · Address order') :
        tr('Keine USB-Seite gespeichert', 'No saved USB page');
      summary = points.length ? tr('Messwerte: ', 'Readings: ') + points.length :
        tr('Keine Messwerte auf dieser Seite.', 'No readings on this page.');
    } else {
      const names = {'1':tr('Letzte Stunde','Last hour'), '6':tr('Letzte 6 Stunden','Last 6 hours'),
        '24':tr('Letzte 24 Stunden','Last 24 hours'), week:tr('Letzte 7 Tage','Last 7 days'),
        month:tr('Letzter Monat','Last month'), year:tr('Letztes Jahr','Last year'), '0':tr('Verlauf','Recent'),
        live:tr('Importiertes CSV-Archiv','Imported CSV archive'), demo:tr('Importierte CSV-Demo','Imported CSV demo')};
      const count = periodData?.count ?? points.length;
      const estimates = periodData?.estimates ?? points.filter(r => r.estimated_at).length;
      basis = names[range] + tr(' · Ortszeit',' · Local time');
      if (zooms.length) basis = (csv ? names[range] + ' · ' : '') + 'Zoom · ' + Math.round((bounds[1]-bounds[0])/60000).toLocaleString(locale) + ' min';
      if (points.length) {
        summary = tr('Messwerte: ', 'Readings: ') + count.toLocaleString(locale);
        if (estimates) summary += tr(' · Zeit geschätzt: ', ' · Estimated times: ') + estimates.toLocaleString(locale);
        if (count > points.length) summary += tr(' · Diagramm zeigt Stützpunkte und Extremwerte', ' · Chart shows selected points and extrema');
        if (periodData?.gaps) summary += tr(' · Lücken: ', ' · Gaps: ') + periodData.gaps.toLocaleString(locale);
      } else {
        summary = csv ? tr('Keine importierten Messwerte in dieser Auswahl.', 'No imported readings in this selection.') :
          tr('Keine neuen Werte im gewählten Zeitraum. Siehe Verlauf oder USB-Seite.',
          'No additions in this period. See Recent or USB page.');
      }
      if (!bounds && count === observationLimit) summary += tr(' · Letzte 2.000 Werte', ' · Latest 2,000 readings');
    }
    $('limit-note').hidden = csv || !points.some(r => r.humidity_rh <= 11);
    $('basis').textContent = basis;
    const interval = bounds || (!byPage && points.length ? [timeOf(points[0]), timeOf(points.at(-1))] : null);
    $('period').textContent = interval && (!csv || points.length) ? interval.map(t => new Date(t).toLocaleString(locale, {
      day:'numeric', month:'short', year:'numeric', hour:'2-digit', minute:'2-digit', hourCycle:'h23'
    })).join(' – ') : '';
    $('downloads').hidden = !bounds || !points.length || location.protocol !== 'http:';
    $('export-scope').textContent = csv ? tr('Gesamtes Archiv:', 'Entire archive:') : tr('USB-Auswahl:', 'USB selection:');
    for (const source of ['usb','csv']) {
      const plain = $(source+'-export'), excel = $(source+'-excel');
      plain.hidden = excel.hidden = $('downloads').hidden || (source === 'csv') !== csv;
      if (plain.hidden) {
        plain.removeAttribute('href');
        excel.removeAttribute('href');
      } else {
        plain.href = csv ? '/api/export.csv?kind=' + range : '/api/usb.csv?start=' + bounds[0] + '&end=' + bounds[1];
        excel.href = plain.getAttribute('href') + '&excel=de';
        if (csv) {
          plain.download = 'temperatursensor-' + range + '.csv';
          excel.download = 'temperatursensor-' + range + '-de.csv';
        }
      }
    }
    const status = $('usb-observation-status');
    if (status.textContent !== summary) status.textContent = summary;
    if (!points.length) {
      $('point').replaceChildren();
      $('trend').replaceChildren();
      for (const id of ['paired-temp','paired-rh','window','t-min','t-mean','t-max','h-min','h-mean','h-max']) {
        $(id).textContent = '';
      }
      mark = () => {};
      cursor = -1;
      return;
    }
    cursor = previous ? points.findIndex(p => p.address === previous.address && p.first_observed_at === previous.first_observed_at) : -1;
    if (cursor < 0) cursor = points.length-1;
    const labels = points.map((r,i) => {
      if (byPage) return tr('Adresse ', 'Address ') + r.address;
      const duplicate = [points[i-1], points[i+1]].some(p => p && timeOf(p) === timeOf(r));
      return pointLabel(r) + (duplicate ? csv ? ' · ' + (i+1) : ' · #' + r.address : '');
    });
    const select = $('point');
    if (select.length !== labels.length || labels.some((label, i) => select.options[i].textContent !== label)) {
      select.replaceChildren(...labels.map((label,i) => new Option(label,i)));
    }
    drawChart();
  }
  $('archive-views').onclick = $('ranges').onclick = async e => {
    const next = e.target.dataset.range;
    if (!next || busy || (next === range && !zooms.length)) return;
    if (next === range) return zoom(0);
    await refresh(next);
  };
  $('chart-source').onchange = e => {
    const next = e.target.value;
    e.target.value = imported(range) ? range : 'usb';
    $('csv-result').textContent = '';
    refresh(next === 'usb' ? '24' : next);
  };
  $('csv-all').onclick = () => { if (zooms.length) zoom(0); };
  $('point').onchange = e => selectRecord(e.target.selectedIndex);
  $('trend').onkeydown = e => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (['+','=','-','0'].includes(e.key)) {
      if (!canZoom(e.key === '+' || e.key === '=')) return;
      e.preventDefault();
      zoom(e.key === '0' ? 0 : e.key === '-' ? -1 : 1);
      return;
    }
    if (['ArrowLeft','ArrowRight','Home','End'].includes(e.key)) {
      e.preventDefault();
      selectRecord(e.key === 'Home' ? 0 : e.key === 'End' ? points.length-1 : cursor+(e.key === 'ArrowRight' ? 1 : -1));
    }
  };
  new ResizeObserver(drawChart).observe($('trend'));
  async function refreshObservations(signal, requested) {
    try {
      if (requested === 'page') {
        periodData = null;
        return true;
      }
      if (requested !== '0') {
        const now = Date.now();
        const csv = imported(requested);
        const extent = requested === range && zooms.length ? zooms.at(-1) : csv ? null : [periodStart(requested, now), now];
        const params = new URLSearchParams(csv ? {kind:requested} : {});
        if (extent) {
          params.set('start', extent[0]);
          params.set('end', extent[1]);
        }
        const data = await get((csv ? '/api/csv-window?' : '/api/usb-window?') + params, signal);
        const {start,end} = data;
        if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start >= end ||
            (extent && (start !== extent[0] || end !== extent[1])) || !Array.isArray(data.points) ||
            data.points.length > 2880 || !Number.isSafeInteger(data.count) ||
            data.count < data.points.length || (data.count > 0) !== !!data.points.length ||
            !Number.isSafeInteger(data.estimates) || data.estimates < 0 || data.estimates > data.count ||
            (data.count && (!number(data.mean_t) || !number(data.mean_h))) ||
            !data.points.every(r => r && Number.isSafeInteger(r.address) && number(r.temperature_c) &&
              number(r.humidity_rh) && r.humidity_rh >= 0 && r.humidity_rh <= 100 &&
              typeof r.break_before === 'boolean' && timeOf(r) >= start && timeOf(r) <= end &&
              Number.isFinite(Date.parse(r.first_observed_at)) && Number.isFinite(Date.parse(r.observed_after)))) {
          throw new Error('Invalid archive window');
        }
        periodData = data;
        return true;
      }
      const payload = await get(`/api/usb-observations?limit=${observationLimit}`, signal);
      const basis = 'pc_observed_new_record';
      const utc = value => typeof value === 'string' && /(?:Z|\+00:00)$/.test(value) && Number.isFinite(Date.parse(value));
      const records = payload?.observations;
      if (payload?.source !== 'FreeTec observed record additions' || payload.timestamp_basis !== basis
          || payload.recorded_at_known !== false || payload.incomplete_history !== true
          || !Array.isArray(records) || records.length > observationLimit
          || !records.every(r => r && r.timestamp_basis === basis && r.recorded_at === null
            && Number.isSafeInteger(r.address) && r.address >= 0
            && number(r.temperature_c) && number(r.humidity_rh) && r.humidity_rh >= 0 && r.humidity_rh <= 100
            && utc(r.first_observed_at) && utc(r.observed_after) && utc(r.observed_before_or_at)
            && ((r.estimated_at === undefined && r.estimate_basis === undefined)
              || (r.estimate_basis === 'device_interval' && utc(r.estimated_at)
                && Number.isInteger(r.interval_seconds) && r.interval_seconds >= 60 && r.interval_seconds <= 14400
                && Date.parse(r.estimated_at) >= Date.parse(r.observed_after)
                && Date.parse(r.estimated_at) <= Date.parse(r.first_observed_at)))
            && r.first_observed_at === r.observed_before_or_at && Date.parse(r.observed_after) < Date.parse(r.first_observed_at))) {
        throw new Error('Invalid USB observations');
      }
      observations = records;
      periodData = null;
      return true;
    } catch {
      return false;
    }
  }
  // Keep the bytes immutable between preview and confirmation.
  const csvDialog = $('csv-dialog');
  let csvBytes, preview, csvRequest, committing = false;
  const csvErrors = {
    format: tr('Unbekanntes Format. Bitte eine unveränderte Exportdatei wählen.', 'Unknown format. Choose an unmodified export file.'),
    row: tr('Spalten oder Messwerte sind ungültig.', 'Invalid columns or readings.'),
    time: tr('Zeitangabe ungültig. Datum und Format prüfen.', 'Invalid timestamp. Check the date and format.'),
    vendor_time: tr('Ortszeit ungültig oder mehrdeutig. Datum prüfen oder einen festen UTC-Versatz für die ganze Datei wählen.',
      'Invalid or ambiguous local time. Check the date or choose a fixed UTC offset for the whole file.'),
    size: tr('Maximal 128 MiB und 600.000 Messwerte pro Datei.', 'Limit: 128 MiB and 600,000 readings per file.'),
    empty: tr('Die Datei enthält keine Messwerte.', 'This file contains no readings.'),
    mixed: tr('Messwerte und Demodaten bitte getrennt importieren.', 'Import real and demo readings in separate files.'),
    preview: tr('Vorschau nicht mehr gültig. Bitte die Datei erneut wählen.', 'Preview expired. Choose the file again.'),
    busy: tr('Archiv belegt. Bitte die Datei gleich noch einmal wählen.', 'Archive busy. Choose the file again in a moment.')
  };
  for (let minutes = -720; minutes <= 840; minutes += 15) {
    const mm = n => String(n).padStart(2,'0');
    const offset = (minutes < 0 ? '-' : '+') + mm(Math.floor(Math.abs(minutes)/60)) + ':' + mm(Math.abs(minutes)%60);
    $('csv-offset').add(new Option('UTC' + offset + tr(' · fest',' · fixed'), offset));
  }
  function csvReady() {
    $('csv-choose').disabled = $('csv-offset').disabled = !!csvRequest;
    $('csv-cancel').disabled = committing;
    $('csv-confirm').disabled = !preview || !!csvRequest;
    $('csv-confirm').textContent = preview?.added === 0 ? tr('Archiv anzeigen','View archive') : tr('Importieren','Import');
  }
  $('csv-open').onclick = () => {
    if (!clearToken || offline || busy) return;
    for (const id of ['csv-error','csv-name','csv-progress','csv-result']) $(id).textContent = '';
    $('csv-zone').hidden = $('csv-preview').hidden = true;
    csvReady();
    csvDialog.showModal();
  };
  $('csv-choose').onclick = () => $('csv-file').click();
  $('csv-file').onchange = () => {
    const file = $('csv-file').files[0];
    if (!file) return;
    $('csv-file').value = $('csv-offset').value = '';
    $('csv-zone').hidden = true;
    $('csv-name').textContent = file.name;
    csvBytes = null;
    requestCsv(false, file);
  };
  $('csv-offset').onchange = () => requestCsv(false);
  $('csv-cancel').onclick = () => csvDialog.close();
  csvDialog.oncancel = event => { if (committing) event.preventDefault(); };
  csvDialog.onclose = () => {
    csvRequest?.abort();
    csvRequest = preview = csvBytes = null;
    $('csv-name').textContent = '';
  };
  async function showImport({added, duplicates, kind}) {
    csvDialog.close();
    $('csv-result').textContent = tr('Neu importiert: ','Imported: ') + added.toLocaleString(locale) +
      tr(' · Duplikate übersprungen: ',' · Duplicates skipped: ') + duplicates.toLocaleString(locale);
    zooms.length = 0;
    await refresh(kind);
    if (range !== kind || !$('warning').hidden) {
      $('csv-result').textContent += tr(' · Archivansicht nicht geladen. Bitte erneut auswählen.',
        ' · Archive view unavailable. Select it again.');
    } else if (document.activeElement === document.body && points.length) {
      $('trend').focus({preventScroll:true});
    }
  }
  $('csv-confirm').onclick = () => {
    if (preview && !csvRequest) {
      if (preview.added) requestCsv(true);
      else showImport(preview);
    }
  };
  async function requestCsv(commit, file) {
    if (!csvDialog.open || csvRequest || !clearToken) return;
    const controller = csvRequest = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 240000);
    committing = commit;
    statusRequest++; // Discard any heartbeat started before the upload.
    const headers = {'Content-Type':'application/octet-stream','X-FreeTec-Token':clearToken};
    if (commit) headers['X-CSV-Preview'] = preview.digest;
    if ($('csv-offset').value) headers['X-CSV-Offset'] = $('csv-offset').value;
    preview = null;
    $('csv-preview').hidden = !commit;
    $('csv-error').textContent = '';
    $('csv-progress').classList.remove('sr-only');
    $('csv-progress').textContent = commit ? tr('Import läuft …','Importing…') : tr('Datei wird geprüft …','Checking file…');
    csvReady();
    let saved;
    try {
      if (file) {
        if (!file.size || file.size > 128*1024*1024) {
          $('csv-error').textContent = file.size ? csvErrors.size : csvErrors.empty;
          return;
        }
        const bytes = await file.arrayBuffer();
        if (csvRequest !== controller || !csvDialog.open) return;
        csvBytes = bytes;
      }
      const response = await fetch(commit ? '/api/csv/import' : '/api/csv/preview', {
        method:'POST', redirect:'error', signal:controller.signal, headers, body:csvBytes
      });
      const result = await response.json();
      if (csvRequest !== controller || !csvDialog.open) return;
      if (!response.ok) {
        if (!Object.hasOwn(csvErrors, result.error)) throw new Error('CSV request failed');
        if (result.error === 'vendor_time') $('csv-zone').hidden = false;
        $('csv-error').textContent = (Number.isSafeInteger(result.line) ? tr('Zeile ','Line ') + result.line + ': ' : '') +
          csvErrors[result.error];
        return;
      }
      const {format, kind, rows, added, duplicates, first, last, digest} = result;
      if (!['usb','vendor','normalized'].includes(format) || !imported(kind) ||
          ![rows,added,duplicates].every(n => Number.isSafeInteger(n) && n >= 0) || !rows || rows !== added+duplicates ||
          !(Date.parse(first) <= Date.parse(last)) || !digest) throw new Error('Invalid import response');
      if (commit) saved = result;
      else {
        const formats = {usb:tr('USB-Export','USB export'), vendor:'FreeTec', normalized:tr('CSV mit Zeitangaben','Timestamped CSV')};
        $('csv-zone').hidden = format !== 'vendor';
        $('csv-format').textContent = formats[format] + ' → ' + (kind === 'demo' ? tr('CSV-Demo','CSV demo') : tr('CSV-Archiv','CSV archive'));
        $('csv-dates').textContent = tr('Ortszeit: ','Local time: ') + date(first) + ' – ' + date(last);
        $('csv-rows').textContent = rows.toLocaleString(locale);
        $('csv-added').textContent = added.toLocaleString(locale);
        $('csv-duplicates').textContent = duplicates.toLocaleString(locale);
        $('csv-note').textContent = added ? tr('Nur neue Messwerte werden gespeichert.', 'Only new readings will be saved.') :
          tr('Alle Messwerte sind bereits im Archiv.', 'All readings are already in the archive.');
        if (format === 'usb') $('csv-note').textContent += tr(' Zeitangabe: Schätzung, sonst erstes Auslesen am PC.',
          ' Times are estimates or, if unavailable, the first PC read.');
        $('csv-preview').hidden = false;
        preview = result;
      }
    } catch {
      if (csvRequest === controller) $('csv-error').textContent = commit
        ? tr('Import nicht bestätigt. Bitte das Archiv prüfen, bevor du es erneut versuchst.',
          'Import not confirmed. Check the archive before trying again.')
        : tr('Vorschau fehlgeschlagen. Verbindung prüfen und Datei erneut wählen.',
          'Preview failed. Check the connection and choose the file again.');
    } finally {
      clearTimeout(timeout);
      if (csvRequest === controller) {
        csvRequest = null;
        committing = false;
        $('csv-progress').classList.toggle('sr-only', !!preview);
        $('csv-progress').textContent = preview ? tr('Vorschau bereit. Neu: ','Preview ready. New: ') + preview.added.toLocaleString(locale) : '';
        csvReady();
      }
    }
    if (saved) await showImport(saved);
  }

  let clearToken;
  const dialog = $('clear-dialog');
  $('clear-usb').onclick = () => {
    if (!clearToken || busy) return;
    $('clear-error').textContent = $('clear-result').textContent = '';
    dialog.showModal();
  };
  $('cancel-clear').onclick = () => dialog.close();
  dialog.oncancel = event => { if (busy) event.preventDefault(); };
  dialog.onclose = () => refresh();
  $('confirm-clear').onclick = async () => {
    if (busy || !dialog.open || !clearToken) return;
    statusRequest++; // Ignore a heartbeat started before this mutation.
    busy = $('confirm-clear').disabled = $('cancel-clear').disabled = true;
    $('clear-error').textContent = '';
    $('confirm-clear').textContent = tr('Wird gelöscht …', 'Deleting…');
    try {
      const response = await fetch('/api/clear-usb', {
        method:'POST', redirect:'error', signal:AbortSignal.timeout(30000),
        headers:{'Content-Type':'application/json', 'X-FreeTec-Token':clearToken},
        body:JSON.stringify({confirm:'CLEAR USB HISTORY'})
      });
      const result = await response.json();
      if (response.status !== 200 || result.device_erased !== false) {
        $('clear-error').textContent = response.status === 409
          ? tr('USB-Abfrage läuft. Bitte nach Abschluss erneut versuchen.', 'USB read in progress. Try again when it finishes.')
          : tr('Löschen fehlgeschlagen. Bitte abbrechen und die Ansicht aktualisieren.', 'Could not delete history. Cancel and refresh.');
        return;
      }
      observations = [];
      periodData = null;
      clearToken = null;
      window.setDiagnosticsToken?.(null);
      $('clear-usb').disabled = true;
      renderUsbSnapshot(null);
      zooms.length = 0;
      range = '24';
      chartKey = undefined;
      renderChart();
      $('usb-status').textContent = $('last-read').textContent = tr('Keine gespeicherte Abfrage', 'No saved read');
      $('clear-result').textContent = tr('USB-Verlauf auf dem PC gelöscht. Der Gerätespeicher blieb unverändert.', 'PC USB history deleted. Logger memory was not erased.');
      dialog.close();
    } catch {
      $('clear-error').textContent = tr('Löschen nicht bestätigt. Bitte abbrechen und die Ansicht aktualisieren.', 'Deletion not confirmed. Cancel and refresh.');
    } finally {
      busy = $('confirm-clear').disabled = $('cancel-clear').disabled = false;
      $('confirm-clear').textContent = tr('PC-Verlauf löschen', 'Delete PC history');
    }
  };
  let canRetry = false, checkingStatus;
  let updateRevision = 0, submitting = false, lastUpdate, announced, manual = false;
  const running = state => ['searching', 'downloading', 'verifying', 'installing'].includes(state);
  function setText(id, value) {
    if ($(id).textContent !== value) $(id).textContent = value;
  }
  let requestError = '';
  function announceInstall(version) {
    if (!version || version === announced) return;
    announced = version;
    try {
      if (localStorage.getItem('installed') === version) return;
      localStorage.setItem('installed', version);
    } catch {}
    $('installed-title').textContent = tr('Update installiert · Version ', 'Update installed · Version ') + version;
    $('installed').hidden = false;
  }
  function showUpdates(info) {
    lastUpdate = info;
    $('updates').hidden = !info;
    const available = info?.state === 'available';
    $('ready').hidden = !available;
    const gear = $('settings-open');
    gear.title = available ? tr('Update verfügbar · Einstellungen', 'Update available · Settings')
      : tr('Einstellungen', 'Settings');
    gear.setAttribute('aria-label', gear.title);
    if (!info) {
      $('installed').hidden = $('update-notice').hidden = true;
      return;
    }
    const {state, version, target, installed} = info;
    const active = running(state);
    if (active) requestError = '';
    const failed = !active && (requestError || info.install_failed || state === 'failed');
    if (failed || active) $('installed').hidden = true;
    else announceInstall(installed);
    const message = failed ? requestError || tr('Update fehlgeschlagen. Bitte erneut versuchen.', 'Update failed. Please try again.') : {
      off: tr('Update-Hinweise aus', 'Update notifications off'),
      checking: tr('Versionsnummer wird geprüft …', 'Checking version…'),
      current: tr('Die App ist aktuell.', 'Up to date'),
      unavailable: tr('Versionsprüfung fehlgeschlagen.', 'Could not check the latest version.'),
      available: tr('Update verfügbar · Version ', 'Update available · Version ') + target,
      searching: tr('Update wird gesucht …', 'Checking for updates…'),
      downloading: tr('Update wird heruntergeladen …', 'Downloading update…'),
      verifying: tr('Signatur wird geprüft …', 'Verifying signature…'),
      installing: tr('Installation nach Abschluss der USB-Abfrage. Die App startet neu …',
        'Installing after any USB read finishes. The app will restart…')
    }[state];
    const label = active ? tr('Läuft …', 'Working…') : failed ? tr('Update erneut versuchen', 'Retry update')
      : available ? tr('Jetzt updaten', 'Update now') : tr('Suchen und installieren', 'Check & install');
    setText('version', tr('Installiert: ', 'Installed: ') + version);
    setText('update-state', message);
    setText('notice-title', message);
    $('update-notice').hidden = !(available || active || failed || (manual && state === 'current'));
    $('update-notice').classList.toggle('failed', failed);
    const done = !failed && state === 'current';
    $('notice-hint').hidden = $('update-now').hidden = active || done;
    $('dismiss-current').hidden = !done;
    $('notifications').checked = info.enabled;
    $('notifications').disabled = active || submitting;
    for (const id of ['update-now', 'update-install']) {
      setText(id, label);
      $(id).disabled = active || submitting;
    }
  }
  $('dismiss').onclick = () => {
    $('installed').hidden = true;
    $(settings.hidden ? 'settings-open' : 'settings-close').focus();
  };
  $('dismiss-current').onclick = () => {
    manual = false;
    $('update-notice').hidden = true;
    $('settings-open').focus();
  };
  async function changeUpdate(mode) {
    if (offline || submitting || !lastUpdate || running(lastUpdate.state)) return;
    const install = mode === 'install';
    submitting = true;
    requestError = '';
    // Ignore any status request that started before this change completed.
    updateRevision++;
    $('notification-error').textContent = '';
    for (const id of ['notifications','update-install','update-now']) $(id).disabled = true;
    let result;
    try {
      const response = await fetch('/api/updates/' + mode, {
        method:'POST', redirect:'error', signal:AbortSignal.timeout(5000),
        headers:{'Content-Type':'application/json','X-FreeTec-Token':clearToken},
        body:JSON.stringify(install ? {action:'install'} : {updates:mode})
      });
      const payload = await response.json();
      if (!response.ok && !(response.status === 409 && install && running(payload.state))) {
        throw new Error('Update request not accepted');
      }
      result = payload;
      manual = install;
    } catch {
      if (install) requestError = tr('Start des Updates nicht bestätigt. Bitte erneut versuchen.',
        'Could not confirm the update started. Please try again.');
      else $('notification-error').textContent = tr('Einstellung nicht bestätigt.', 'Setting not confirmed.');
    } finally {
      submitting = false;
      updateRevision++;
      if (!offline) showUpdates(result || lastUpdate);
    }
  }
  $('notifications').onchange = event => changeUpdate(event.target.checked ? 'on' : 'off');
  $('update-now').onclick = $('update-install').onclick = () => changeUpdate('install');
  let savedPoll = 60, savingPoll = false;
  $('poll').onchange = async () => {
    const field = $('poll'), seconds = Number(field.value);
    field.disabled = savingPoll = true;
    $('poll-result').textContent = '';
    try {
      const response = await fetch('/api/poll/' + seconds, {
        method:'POST', redirect:'error', signal:AbortSignal.timeout(5000),
        headers:{'Content-Type':'application/json','X-FreeTec-Token':clearToken},
        body:JSON.stringify({seconds})
      });
      if (!response.ok || (await response.json()).poll_seconds !== seconds) throw Error();
      savedPoll = seconds;
      $('poll-result').textContent = tr('Auf diesem PC gespeichert.', 'Saved on this PC.');
    } catch {
      field.value = String(savedPoll);
      $('poll-result').textContent = tr('Speichern nicht bestätigt.', 'Save not confirmed.');
    } finally {
      field.disabled = savingPoll = false;
    }
  };
  function showCollector({collection, clear_token, awaiting_reset, updates, poll_seconds}, revision) {
    if (!submitting && revision === updateRevision) showUpdates(updates);
    const node = $('collector'), button = $('refresh');
    clearToken = typeof clear_token === 'string' ? clear_token : null;
    window.setDiagnosticsToken?.(desktopSession && updates && clearToken);
    $('csv-open').hidden = !clearToken || location.protocol !== 'http:';
    canRetry = !!(collection && clearToken);
    $('poll-settings').hidden = !canRetry || ![60,300].includes(poll_seconds);
    if (!savingPoll && !$('poll-settings').hidden && savedPoll !== poll_seconds) {
      savedPoll = poll_seconds;
      $('poll').value = String(savedPoll);
    }
    $('pending').hidden = awaiting_reset !== true;
    const active = ['checking','reading'].includes(collection?.state);
    button.textContent = !canRetry ? tr('Aktualisieren', 'Refresh') : active ? tr('Läuft …', 'Working…') :
      collection.state === 'waiting' ? tr('Erneut versuchen', 'Retry') : tr('Jetzt auslesen', 'Read now');
    button.title = canRetry ? tr('Neue USB-Abfrage starten', 'Start a new USB read') : tr('Gespeicherte Messwerte aktualisieren', 'Reload saved readings');
    button.dataset.active = String(canRetry && active);
    button.disabled = busy || (canRetry && active);
    node.dataset.state = 'waiting';
    if (!collection) node.textContent = tr('Gespeicherter Verlauf · Browseransicht', 'Saved history · Browser view');
    else if (collection.state === 'checking') node.textContent = tr('USB-Gerät wird gesucht …', 'Searching for USB logger…');
    else if (collection.state === 'reading') node.textContent = tr('Messwerte werden ausgelesen …', 'Reading measurements…');
    else if (awaiting_reset) node.textContent = tr('USB-Import pausiert · Zurücksetzen ausstehend', 'USB import paused · Awaiting reset');
    else if (collection.state === 'waiting') {
      const message = collection.message || '';
      node.textContent = message.startsWith('No unique') ? tr('Kein eindeutiges USB-Gerät · Automatische Suche aktiv', 'Connect one USB logger · Searching automatically')
        : message.includes('timed out') ? tr('Zeitüberschreitung · Neuer Versuch folgt', 'Read timed out · Retrying automatically')
        : message.startsWith('History cleared') ? tr('Verlauf gelöscht · Warten auf neue Messwerte', 'History cleared · Waiting for new readings')
        : message.includes('save') || message.includes('previous native') ? tr('Lokale Daten nicht verfügbar · Neuer Versuch folgt', 'Local data unavailable · Retrying automatically')
        : tr('USB-Abfrage fehlgeschlagen · Neuer Versuch folgt', 'USB read failed · Retrying automatically');
    } else if (collection.state === 'captured' && Date.now() >= Date.parse(collection.observed_at)
        && Date.now() - Date.parse(collection.observed_at) < (poll_seconds === 300 ? 340000 : 100000)) {
      node.dataset.state = 'ok';
      node.textContent = poll_seconds === 300 ? tr('USB verbunden · Abfrage alle 5 Minuten', 'USB connected · Reading every 5 minutes')
        : tr('USB verbunden · Abfrage jede Minute', 'USB connected · Reading every minute');
    } else node.textContent = tr('USB-Abfrage überfällig · Gespeicherter Verlauf', 'USB read overdue · Saved history');
  }
  let desktopSession, statusRequest = 0;
  function setOffline(value) {
    if (offline === value) return;
    offline = value;
    if (offline) {
      clearToken = null;
      window.setDiagnosticsToken?.(null);
      canRetry = false;
      if (dialog.open) dialog.close();
      $('csv-open').hidden = true;
      if (csvDialog.open) csvDialog.close();
      showUpdates(null);
      $('collector').dataset.state = 'waiting';
      setText('collector', tr('Verbindung unterbrochen', 'Disconnected'));
    }
    if (!offline && $('offline').contains(document.activeElement)) {
      $(settings.hidden ? 'settings-open' : 'settings-title').focus({preventScroll:true});
    }
    $('offline').hidden = !offline;
    $('reconnect').disabled = busy;
    $('shortcut').hidden = !['127.0.0.1', 'localhost'].includes(location.hostname);
    $('recovery-status').textContent = offline ? '' : tr('Verbindung wiederhergestellt.', 'Reconnected.');
    // Language changes navigate away from the only copy of the cached plot.
    $('language').disabled = offline;
    $('refresh').hidden = offline;
    $('clear-usb').disabled = offline || busy;
    $('confirm-clear').disabled = offline;
    for (const id of ['notifications','update-install','update-now']) $(id).disabled = offline;
    for (const id of ['downloads','archive-downloads','chart-source','csv-all','ranges','archive-views']) $(id).inert = offline;
  }
  function reloadDesktop() {
    try {
      sessionStorage.setItem('switch-range', range);
      if (!settings.hidden) sessionStorage.setItem('return-settings', 'yes');
      sessionStorage.setItem('offset-draft', JSON.stringify([$('dt').value, $('dh').value]));
    } catch {}
    location.reload();
  }
  async function refreshCollector() {
    const request = ++statusRequest, revision = updateRevision;
    let status;
    try {
      status = await get('/api/status', AbortSignal.timeout(4000));
      if (status?.mode !== 'local-only' || status.device?.label_model !== 'FreeTec NC7004-675') {
        throw new Error('Unexpected local server');
      }
    } catch {
      if (request === statusRequest) setOffline(true);
      return;
    }
    // A later full refresh takes precedence over an old probe (e.g. on resume).
    if (request !== statusRequest) return;
    const session = status.desktop_session;
    if (session && (offline || desktopSession !== undefined) && session !== desktopSession) {
      reloadDesktop();
      return;
    }
    desktopSession = session ?? null;
    setOffline(false);
    showCollector(status, revision);
    return status;
  }
  // The heartbeat must outlive USB, update capabilities and the Settings view.
  async function watchCollector() {
    if (busy || csvRequest || document.hidden) return;
    if (checkingStatus) return checkingStatus;
    const recovering = offline;
    checkingStatus = refreshCollector();
    try {
      const status = await checkingStatus;
      if (status && (recovering || (!imported(range) && status.collection?.state === 'captured' &&
          status.collection.observed_at !== lastUsbSnapshot?.observed_at))) await refresh();
    } finally { checkingStatus = null; }
  }
  $('reconnect').onclick = async () => {
    if (busy || !offline) return;
    setText('reconnect', tr('Verbinden …', 'Connecting…'));
    try { await watchCollector(); }
    finally { setText('reconnect', tr('Jetzt verbinden', 'Reconnect now')); }
  };
  async function retry() {
    if (!canRetry) return refresh();
    if (busy || dialog.open) return;
    statusRequest++;
    busy = $('refresh').disabled = $('clear-usb').disabled = true;
    $('collector').textContent = tr('USB-Gerät wird gesucht …', 'Searching for USB logger…');
    $('collector').dataset.state = 'waiting';
    let accepted = false;
    try {
      const result = await fetch('/api/retry-usb', {
        method:'POST', redirect:'error', signal:AbortSignal.timeout(5000),
        headers:{'Content-Type':'application/json','X-FreeTec-Token':clearToken},
        body:JSON.stringify({action:'retry'})
      });
      accepted = result.status === 202;
      if (accepted) await new Promise(resolve => setTimeout(resolve, 350));
    } catch {
      // Reload the session before allowing another manual attempt.
    } finally {
      busy = false;
      await refresh();
      if (!accepted && !offline) $('collector').textContent = tr('Abfrage nicht gestartet · Bitte erneut versuchen', 'Read not started · Please try again');
    }
  }
  async function refreshLive(signal) {
    $('connection').textContent = tr('CSV-Archiv wird aktualisiert …', 'Refreshing CSV archive…');
    try {
      const [status, payload, stats] = await Promise.all([
        get('/api/status', signal),
        get('/api/readings?kind=live&limit=50', signal),
        get('/api/stats?kind=live', signal)
      ]);
      if (!status || !status.device || payload.kind !== 'live' || stats.kind !== 'live' || !Array.isArray(payload.readings) || !Number.isInteger(stats.count) || stats.count < 0) throw new Error('Unexpected API shape');
      const readings = payload.readings.filter(r => r && r.kind === 'live' && typeof r.timestamp === 'string' && Number.isFinite(Date.parse(r.timestamp)) && number(r.temperature_c) && number(r.humidity_pct) && r.humidity_pct >= 0 && r.humidity_pct <= 100).reverse().sort((a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp));
      if (readings.length !== payload.readings.length) throw new Error('Invalid live reading');
      const latest = readings[readings.length - 1];
      $('temperature').textContent = format(latest?.temperature_c);
      $('humidity').textContent = format(latest?.humidity_pct);
      $('recorded-at').textContent = latest ? date(latest.timestamp) : tr('Keine Zeitangabe vorhanden', 'No timestamp available');
      $('source').textContent = `${tr("Quelle", "Source")}: ${latest && typeof latest.source === 'string' ? latest.source : tr('unbekannt', 'unknown')}`;
      ['temperature', 'humidity'].forEach(channel => {
        const metric = stats[channel === 'temperature' ? 'temperature_c' : 'humidity_pct'];
        ['min', 'mean', 'max'].forEach(key => {
          $(`${channel}-${key}`).textContent = format(metric?.[key]);
        });
      });
      plot('temperature-chart', readings, 'temperature_c', tr('Temperatur', 'Temperature'), '°C');
      plot('humidity-chart', readings, 'humidity_pct', tr('Relative Luftfeuchtigkeit', 'Relative humidity'), tr('% r. F.', '% RH'));
      $('coverage').textContent = tr('Gespeicherte Messwerte: ', 'Stored readings: ') + stats.count + tr(' · Im Diagramm: ', ' · Plotted: ') + readings.length + tr(' · Statistik über das gesamte CSV-Archiv.', ' · Statistics cover the whole CSV archive.');
      const tbody = $('readings');
      tbody.replaceChildren();
      if (!readings.length) {
        const row = document.createElement('tr');
        const td = document.createElement('td');
        td.colSpan = 4;
        td.className = 'table-empty';
        td.textContent = tr('Noch keine Messwerte im separaten CSV-Archiv.', 'No readings in the separate CSV archive.');
        row.append(td); tbody.append(row);
      } else {
        readings.slice(-10).reverse().forEach(r => {
          const row = document.createElement('tr');
          [date(r.timestamp), `${format(r.temperature_c)} °C`, `${format(r.humidity_pct)} ${tr("% r. F.", "% RH")}`, typeof r.source === 'string' ? r.source : tr('Unbekannt', 'Unknown')].forEach(value => {
            const td = document.createElement('td'); td.textContent = value; row.append(td);
          });
          tbody.append(row);
        });
      }
      const older = latest && Date.now() - Date.parse(latest.timestamp) > 5 * 60 * 1000;
      $('data-notice').hidden = !older;
      $('data-notice').textContent = older ? tr('Der letzte Messwert ist älter als fünf Minuten. Die Anzeige zeigt keine aktuelle Messung.', 'Latest reading over five minutes old. These are historical data.') : '';
      $('connection').textContent = tr('Lokales CSV-Archiv verfügbar.', 'Local CSV archive available.');
      hasLiveSnapshot = true;
    } catch {
      $('connection').textContent = tr('CSV-Archiv nicht verfügbar oder ungültig.', 'CSV archive unavailable or invalid.');
      $('data-notice').hidden = false;
      $('data-notice').textContent = hasLiveSnapshot ? tr('Aktualisierung fehlgeschlagen. Angezeigt werden die zuletzt geladenen Archivdaten.', 'Refresh failed. Showing the last loaded archive.') : tr('Keine Messwerte geladen. Bitte den lokalen Server prüfen und die Ansicht aktualisieren.', 'No readings loaded. Check the local server and refresh.');
    }
  }
  async function refresh(requested = range) {
    if (offline || busy || dialog.open || csvDialog.open) return;
    busy = true;
    $('clear-usb').disabled = true;
    $('refresh').disabled = true;
    const buttons = document.querySelectorAll('[data-range],#csv-all,#chart-source,#csv-open');
    for (const button of buttons) button.disabled = true;
    if (requested !== range) $('usb-observation-status').textContent = tr('Verlauf wird geladen …', 'Loading history…');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), imported(requested) ? 60000 : 10000);
    try {
      const signal = controller.signal;
      const [, ok] = await Promise.all([refreshUsb(signal), refreshObservations(signal, requested),
        refreshCollector(), requested !== 'demo' && $('csv').open && refreshLive(signal)]);
      const s = lastUsbSnapshot;
      $('last-read').textContent = s ? (s.transport_verified ? tr('Letzte USB-Abfrage: ', 'Last USB read: ') : tr('Importiert: ', 'Imported: ')) + date(s.observed_at) : tr('Keine gespeicherte Abfrage', 'No saved read');
      if (ok && requested !== range) {
        zooms.length = 0;
        range = requested;
        cursor = -1;
      }
      const key = JSON.stringify([range, range === '0' ? observations : null, s?.observed_at, ok, $('usb-status').dataset.error, $('pending').hidden]);
      if (key !== chartKey || bounds || requested !== range || imported(range)) {
        renderChart();
        chartKey = key;
      }
      $('warning').hidden = offline || ok && (imported(range) || !$('usb-status').dataset.error);
    } finally {
      lastRefresh = Date.now();
      clearTimeout(timeout);
      for (const button of buttons) button.disabled = false;
      busy = false;
      $('deletion').hidden = $('clear-usb').hidden = !clearToken;
      $('reconnect').disabled = false;
      $('clear-usb').disabled = offline;
      $('refresh').disabled = canRetry && $('refresh').dataset.active === 'true';
    }
  }
  $('refresh').addEventListener('click', retry);
  setInterval(watchCollector, 2000);
  $('csv').ontoggle = () => { if ($('csv').open) refresh(); };
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) {
      if (offline) watchCollector();
      else refresh();
    }
  });
  let lastRefresh = 0;
  setInterval(() => {
    const interval = imported(range) ? 300000 : ['week','month','year'].includes(range) && !$('csv').open ? 60000 : 15000;
    if (!document.hidden && Date.now() - lastRefresh >= interval) refresh();
  }, 5000);

  refresh();
})();
