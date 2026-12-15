'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const number = value => typeof value === 'number' && Number.isFinite(value);
  const format = value => number(value) ? value.toFixed(1) : '—';
  const dateFormat = new Intl.DateTimeFormat(undefined, {dateStyle:'medium', timeStyle:'medium'});
  const date = value => dateFormat.format(new Date(value));
  let busy = false, chartKey;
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
  function plot(id, readings, key, label, unit) {
    const host = $(id);
    host.replaceChildren();
    if (!readings.length) {
      const p = document.createElement('p');
      p.className = 'empty';
      p.textContent = `No ${label.toLowerCase()} history yet.`;
      host.append(p);
      return;
    }
    const values = readings.map(r => r[key]);
    const low = Math.min(...values), high = Math.max(...values);
    const padding = Math.max((high - low) * 0.15, 0.5);
    const min = low - padding, max = high + padding;
    const first = Date.parse(readings[0].timestamp);
    const last = Date.parse(readings[readings.length - 1].timestamp);
    const width = Math.max(220, host.clientWidth);
    const right = width - 16;
    const x = r => last === first ? (52 + right) / 2 : 52 + (Date.parse(r.timestamp) - first) / (last - first) * (right - 52);
    const y = r => 142 - (r[key] - min) / (max - min) * 116;
    const svg = svgNode('svg', { viewBox: `0 0 ${width} 188`, role: 'img', 'aria-label': `${label} history: ${readings.length} recorded readings, ${format(low)} to ${format(high)} ${unit}. From ${date(first)} to ${date(last)}. Lines join stored samples; gaps are not measured.` });
    [min, (min + max) / 2, max].forEach(value => {
      const pos = 142 - (value - min) / (max - min) * 116;
      svg.append(svgNode('line', { x1: 52, x2: right, y1: pos, y2: pos, class: 'grid' }));
      svg.append(svgNode('text', { x: 42, y: pos + 4, 'text-anchor': 'end' }, format(value)));
    });
    svg.append(svgNode('text', { x: 12, y: 15 }, unit));
    svg.append(svgNode('polyline', { points: readings.map(r => `${x(r)},${y(r)}`).join(' '), class: 'trace' }));
    readings.forEach(r => svg.append(svgNode('circle', { cx: x(r), cy: y(r), r: 2.5, class: 'point' })));
    const timeLabel = timestamp => new Date(timestamp).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
    svg.append(svgNode('text', { x: 52, y: 172 }, timeLabel(first)));
    svg.append(svgNode('text', { x: right, y: 172, 'text-anchor': 'end' }, timeLabel(last)));
    host.append(svg);
  }
  async function get(url, signal) {
    const response = await fetch(url, { signal, cache: 'no-store', headers: { Accept: 'application/json' } });
    if (!response.ok) throw new Error('API request failed');
    return response.json();
  }
  function recordRows(records) {
    const rows = document.createDocumentFragment();
    for (const record of [...records].sort((a, b) => a.address - b.address)) {
      const tr = document.createElement('tr');
      for (const value of [record.address, format(record.temperature_c), format(record.humidity_rh)]) {
        const td = document.createElement('td');
        td.textContent = value;
        tr.append(td);
      }
      rows.append(tr);
    }
    return rows;
  }
  $('catchup-link').onclick = () => { $('catchup').open = true; };
  $('pending').querySelector('a').onclick = () => { $('reset-help').open = true; };
  function renderUsbSnapshot(snapshot) {
    const key = snapshot && JSON.stringify(snapshot);
    if (key === lastUsbKey) return;
    const observed = $('usb-observed-at');
    observed.hidden = !snapshot;
    $('usb-no-time').hidden = Boolean(snapshot);
    $('usb-snapshot').hidden = !snapshot;
    $('usb-readings').replaceChildren(recordRows(snapshot?.records || []));
    const batch = snapshot?.catchup_records || [];
    $('catchup').hidden = $('catchup-link').hidden = !batch.length;
    $('catchup-link').textContent = 'View earlier pages from this read (' + batch.length + ')';
    $('catchup-readings').replaceChildren(recordRows(batch));
    if (snapshot) {
      const { observed_at, records, metrics, page, provenance, transport_verified } = snapshot;
      observed.dateTime = observed_at;
      observed.textContent = new Date(observed_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'long' });
      $('usb-scope').textContent = `Selected storage page ${page} only · ${metrics.count} stored ${metrics.count === 1 ? 'sample' : 'samples'}`;
      const changed = snapshot.stored_records_changed_since_previous_capture;
      $('usb-comparison').textContent = changed === true ? 'Stored records differ from the previous capture. Individual sample times are unknown.'
        : changed === false ? 'Stored records unchanged from the previous capture.'
        : 'No comparison with a previous capture is available.';
      $('usb-provenance').textContent = provenance === 'native_usb_capture' && transport_verified === true
        ? 'Captured through the verified read-only USB path.'
        : 'Imported capture file; USB transport not verified by this import.';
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
      const message = snapshot === null ? 'No USB capture saved yet.'
        : snapshot.records.length === 0 ? 'The saved capture has no stored samples on its selected page.'
        : 'Showing the latest saved capture.';
      if (status.textContent !== message) status.textContent = message;
    } catch {
      status.dataset.error = 'true';
      const message = lastUsbSnapshot
        ? 'Could not refresh the USB capture. Showing the last loaded copy, which may be stale.'
        : 'Could not load a USB capture. Check the local server and try refreshing.';
      if (status.textContent !== message) status.textContent = message;
    }
  }
  let range = '6', manual = false, points = [], cursor = -1, bounds;
  let mark = () => {};
  const timeOf = r => Date.parse(r.estimated_at ?? r.first_observed_at);
  const localTime = r => date(timeOf(r));
  const pointLabel = r => (r.estimated_at ? 'Est. ' : 'PC ') + localTime(r);

  function selectRecord(index) {
    if (!points.length) return;
    cursor = Math.max(0, Math.min(points.length - 1, index));
    const r = points[cursor];
    $('point').selectedIndex = cursor;
    $('paired-temp').textContent = format(r.temperature_c) + ' °C';
    $('paired-rh').textContent = r.humidity_rh + ' % RH';
    $('window').textContent = range === 'page' ? 'Stored records have no verified sample times.' :
      (r.estimated_at
        ? 'Estimated: ' + localTime(r) + ' · Logger interval: ' + r.interval_seconds / 60 + ' min · '
        : 'No sample estimate · ') +
      'First seen by PC: ' + date(r.first_observed_at) + ' · PC capture window (UTC): ' +
      [r.observed_after, r.observed_before_or_at]
        .map(t => t.replace('T', ' ').replace(/(?:Z|\+00:00)$/, '')).join(' → ');
    mark(cursor);
  }

  function drawChart() {
    const host = $('trend'), width = host.clientWidth;
    if (!width || !points.length) return;
    const left = 44, right = width - 44, top = 20, bottom = host.clientHeight - 36;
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
    const ticks = byPage ? Math.min(points.length, capacity) : start === end ? 1 : capacity;
    for (let k = 0; k < ticks; k++) {
      const fraction = ticks === 1 ? 0.5 : k / (ticks - 1);
      const i = Math.round(fraction * (points.length - 1));
      const d = new Date(start + fraction * (end - start));
      const text = byPage ? '#' + points[i].address : bounds && k === ticks - 1 ? 'Now' : end - start > 86400000
        ? d.toLocaleDateString([], {month:'short', day:'numeric'})
        : d.toLocaleTimeString([], {hour:'2-digit', minute:'2-digit', hourCycle:'h23'});
      const x = byPage ? xs[i] : left + fraction * (right - left);
      add('text', {x, y:bottom+24, 'text-anchor':'middle'}, text);
    }
    const guide = add('line', {y1:top, y2:bottom, class:'guide'});
    const traces = ['temperature_c','humidity_rh'].map((field, j) => {
      const values = points.map(p => p[field]);
      const low = Math.min(...values), high = Math.max(...values);
      const key = j ? 'h' : 't', cls = j ? 'rh' : 'temp';
      $(key+'-min').textContent = format(low);
      $(key+'-mean').textContent = format(values.reduce((a,b) => a+b, 0) / values.length);
      $(key+'-max').textContent = format(high);
      const step = Math.max(j ? 1 : 0.2, Math.ceil((high-low) * 3) / 10);
      const base = Math.round(((low+high)/2 - step*2) * 10) / 10;
      const ys = values.map(v => bottom - (v-base) * (bottom-top) / (4*step));
      for (let k = 0; k <= 4; k++) {
        add('text', {x:j ? right+8 : left-8, y:bottom-k*(bottom-top)/4+4,
          'text-anchor':j ? 'start' : 'end', class:cls}, format(base+k*step));
      }
      const gap = i => !byPage && (axis[i] === axis[i-1] || axis[i] - axis[i-1] > 180000);
      const path = xs.map((x,i) => (!i || gap(i) ? 'M' : 'L') + x + ',' + ys[i]).join(' ');
      add('path', {d:path, class:'series '+cls});
      xs.forEach((x,i) => {
        if (xs.length < 45 || (!i || gap(i)) && (i === xs.length-1 || gap(i+1)))
          add('circle',{cx:x,cy:ys[i],r:2.7,class:cls});
      });
      return {ys, dot:add('circle', {r:5, class:'dot '+cls})};
    });
    mark = i => {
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
    host.replaceChildren(svg);
    selectRecord(cursor);
  }

  function renderChart() {
    const previous = cursor >= 0 && cursor < points.length - 1 ? points[cursor] : null;
    const page = lastUsbSnapshot;
    const now = Date.now();
    const last = observations.at(-1);
    const newerPage = page?.transport_verified && page.records.length && observations.length &&
      Date.parse(page.observed_at) - Date.parse(last.first_observed_at) > 600000;
    if (!manual) {
      range = !last || newerPage ? 'page' :
        timeOf(last) >= now - 6 * 3600000 && timeOf(last) <= now ? '6' : '0';
    }
    const byPage = range === 'page';
    bounds = Number(range) > 0 ? [now - Number(range) * 3600000, now] : null;
    for (const b of $('ranges').children) b.setAttribute('aria-pressed', String(b.dataset.range === range));
    points = byPage ? page?.records || [] : !bounds ? observations :
      observations.filter(r => timeOf(r) >= bounds[0] && timeOf(r) <= now);
    $('chart-body').hidden = !points.length;
    let basis, summary;
    if (byPage) {
      basis = page ? (page.transport_verified ? 'USB' : 'Imported') + ' page ' + page.page + ' · Storage address order, not time' : 'No saved USB page';
      summary = points.length ? points.length + (points.length === 1 ? ' stored record.' : ' stored records.')
        : page ? 'No records on this page. Choose Recent for confirmed additions.'
        : $('pending').hidden ? 'Connect the FreeTec to collect its first page.' : 'Waiting for the logger reset.';
    } else {
      const period = bounds ? 'Last ' + range + 'h' : 'Recent';
      const estimates = points.filter(r => r.estimated_at).length;
      basis = period + ' · Local time · ' + (estimates ? 'Est. = estimated from logger interval' : 'First seen by PC');
      if (estimates && estimates < points.length) basis += ' · PC = first seen';
      if (bounds) basis += ' · ' + bounds.map(date).join(' – ');
      else if (last) basis += ' · ' + localTime(points[0]) + ' – ' + localTime(last);
      if (points.length) {
        summary = points.length + (points.length === 1 ? ' confirmed addition.' : ' confirmed additions.');
        if (estimates) summary += ' Estimated times: ' + estimates + '.';
        if (points.length > 1 && timeOf(points[0]) === timeOf(points.at(-1))) summary += ' First seen together in one PC read.';
        else if (points.length === 1) summary += ' ' + pointLabel(points[0]) + '.';
        else if (bounds) summary += ' First to last: ' + localTime(points[0]) + ' – ' + localTime(points.at(-1)) + '.';
      } else {
        summary = last ? 'No additions in the last ' + range + 'h. Latest: ' + pointLabel(last) + '. Choose Recent to inspect.'
          : 'No confirmed additions yet. Choose USB page for stored records without timestamps.';
      }
      if (observations.length === observationLimit) summary += ' Limited to the latest 2,000 additions.';
    }
    $('basis').textContent = basis + ' · Exact sensor times unknown';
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
    const labels = points.map(r => (byPage ? 'Address ' : pointLabel(r) + ' · #') + r.address);
    const select = $('point');
    if (select.length !== labels.length || labels.some((label, i) => select.options[i].textContent !== label)) {
      select.replaceChildren(...labels.map((label,i) => new Option(label,i)));
    }
    drawChart();
  }
  $('ranges').onclick = e => {
    if (!e.target.dataset.range) return;
    manual = true;
    range = e.target.dataset.range;
    cursor = -1;
    renderChart();
  };
  $('point').onchange = e => selectRecord(e.target.selectedIndex);
  $('trend').onkeydown = e => {
    if (['ArrowLeft','ArrowRight','Home','End'].includes(e.key)) {
      e.preventDefault();
      selectRecord(e.key === 'Home' ? 0 : e.key === 'End' ? points.length-1 : cursor+(e.key === 'ArrowRight' ? 1 : -1));
    }
  };
  new ResizeObserver(drawChart).observe($('trend'));
  async function refreshObservations(signal) {
    try {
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
      return true;
    } catch {
      return false;
    }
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
  dialog.onclose = refresh;
  $('confirm-clear').onclick = async () => {
    if (busy || !dialog.open || !clearToken) return;
    busy = $('confirm-clear').disabled = $('cancel-clear').disabled = true;
    $('clear-error').textContent = '';
    $('confirm-clear').textContent = 'Deleting…';
    try {
      const response = await fetch('/api/clear-usb', {
        method:'POST', redirect:'error', signal:AbortSignal.timeout(30000),
        headers:{'Content-Type':'application/json', 'X-FreeTec-Token':clearToken},
        body:JSON.stringify({confirm:'CLEAR USB HISTORY'})
      });
      const result = await response.json();
      if (response.status !== 200 || result.device_erased !== false) {
        $('clear-error').textContent = result.error || 'Could not clear USB history. Cancel and refresh before retrying.';
        return;
      }
      observations = [];
      clearToken = null;
      $('clear-usb').disabled = true;
      renderUsbSnapshot(null);
      manual = false;
      chartKey = undefined;
      renderChart();
      $('usb-status').textContent = $('last-read').textContent = 'No saved capture';
      $('clear-result').textContent = 'PC USB history cleared. The logger’s memory was not erased.';
      dialog.close();
    } catch {
      $('clear-error').textContent = 'Deletion could not be verified. Cancel and refresh before trying again.';
    } finally {
      busy = $('confirm-clear').disabled = $('cancel-clear').disabled = false;
      $('confirm-clear').textContent = 'Delete PC history';
    }
  };
  async function refreshCollector(signal) {
    const node = $('collector');
    node.dataset.state = 'waiting';
    try {
      const {collection, clear_token, awaiting_reset} = await get('/api/status', signal);
      clearToken = typeof clear_token === 'string' ? clear_token : null;
      $('pending').hidden = awaiting_reset !== true;
      if (awaiting_reset) node.textContent = 'USB import paused · Awaiting reset';
      else if (!collection) node.textContent = 'Saved history · Browser view';
      else if (collection.state === 'checking') node.textContent = 'Checking USB…';
      else if (collection.state === 'waiting') node.textContent = collection.message === 'No unique matching FreeTec USB logger was available.'
        ? 'Connect one FreeTec via USB · Retrying every minute'
        : collection.message + ' Retrying every minute.';
      else if (collection.state === 'captured' && Date.now() >= Date.parse(collection.observed_at)
          && Date.now() - Date.parse(collection.observed_at) < 100000) {
        node.dataset.state = 'ok';
        node.textContent = 'USB read successful · Polling every minute';
      } else node.textContent = 'USB read overdue · Saved history';
    } catch {
      clearToken = null;
      node.textContent = 'Server unavailable · Saved history';
    }
  }
  async function refreshLive(signal) {
    $('connection').textContent = 'Refreshing the CSV archive…';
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
      $('recorded-at').textContent = latest ? date(latest.timestamp) : 'No timestamp available';
      $('source').textContent = `Source: ${latest && typeof latest.source === 'string' ? latest.source : 'unavailable'}`;
      ['temperature', 'humidity'].forEach(channel => {
        const metric = stats[channel === 'temperature' ? 'temperature_c' : 'humidity_pct'];
        ['min', 'mean', 'max'].forEach(key => {
          $(`${channel}-${key}`).textContent = format(metric?.[key]);
        });
      });
      plot('temperature-chart', readings, 'temperature_c', 'Temperature', '°C');
      plot('humidity-chart', readings, 'humidity_pct', 'Relative humidity', '% RH');
      $('coverage').textContent = `${stats.count} stored live ${stats.count === 1 ? 'reading' : 'readings'}. Charts: latest ${readings.length}. Statistics: all live records.`;
      const tbody = $('readings');
      tbody.replaceChildren();
      if (!readings.length) {
        const tr = document.createElement('tr');
        const td = document.createElement('td');
        td.colSpan = 4;
        td.className = 'table-empty';
        td.textContent = 'No timestamped live readings are stored in the separate CSV archive.';
        tr.append(td); tbody.append(tr);
      } else {
        readings.slice(-10).reverse().forEach(r => {
          const tr = document.createElement('tr');
          [date(r.timestamp), `${format(r.temperature_c)} °C`, `${format(r.humidity_pct)} % RH`, typeof r.source === 'string' ? r.source : 'Unavailable'].forEach(value => {
            const td = document.createElement('td'); td.textContent = value; tr.append(td);
          });
          tbody.append(tr);
        });
      }
      const older = latest && Date.now() - Date.parse(latest.timestamp) > 5 * 60 * 1000;
      $('data-notice').hidden = !older;
      $('data-notice').textContent = older ? 'The latest stored reading is more than 5 minutes old. These are historical records, not a current device measurement.' : '';
      $('connection').textContent = 'Local CSV archive available.';
      hasLiveSnapshot = true;
    } catch {
      $('connection').textContent = 'CSV archive unavailable or returned invalid data.';
      $('data-notice').hidden = false;
      $('data-notice').textContent = hasLiveSnapshot ? 'Refresh failed. Displayed readings are the last successful archive response, not current measurements. Check the local server and refresh.' : 'No records could be loaded. Start the local server, then refresh. No measurements have been generated.';
    }
  }
  async function refresh() {
    if (busy || dialog.open) return;
    busy = true;
    $('clear-usb').disabled = true;
    $('refresh').disabled = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const signal = controller.signal;
      const [, ok] = await Promise.all([refreshUsb(signal), refreshObservations(signal),
        refreshCollector(signal), $('csv').open && refreshLive(signal)]);
      const s = lastUsbSnapshot;
      $('last-read').textContent = s ? (s.transport_verified ? 'Last USB read: ' : 'Imported capture: ') + date(s.observed_at) : 'No saved capture';
      const key = JSON.stringify([observations, s?.observed_at, ok, $('usb-status').dataset.error, $('pending').hidden]);
      if (key !== chartKey || bounds) {
        renderChart();
        chartKey = key;
      }
      $('warning').hidden = ok && !$('usb-status').dataset.error;
    } finally {
      clearTimeout(timeout);
      busy = false;
      $('clear-usb').hidden = !clearToken;
      $('clear-usb').disabled = false;
      $('refresh').disabled = false;
    }
  }
  $('refresh').addEventListener('click', refresh);
  $('csv').ontoggle = () => { if ($('csv').open) refresh(); };
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  setInterval(() => { if (!document.hidden) refresh(); }, 15000);
  setTimeout(refresh, 2000);
  refresh();
})();
