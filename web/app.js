'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const number = value => typeof value === 'number' && Number.isFinite(value);
  const format = value => number(value) ? value.toFixed(1) : '—';
  const date = value => new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' });
  let busy = false;
  let hasLiveSnapshot = false;
  let lastUsbSnapshot = null;
  let lastUsbKey = null;
  const observationLimit = 500;
  let observations = [];
  let observationKey = null;
  let observationSelection = -1;
  let observationMarks = [];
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
  function renderUsbSnapshot(snapshot) {
    const key = snapshot && JSON.stringify(snapshot);
    if (key === lastUsbKey) return;
    const observed = $('usb-observed-at');
    observed.hidden = !snapshot;
    $('usb-no-time').hidden = Boolean(snapshot);
    $('usb-snapshot').hidden = !snapshot;
    $('usb-readings').replaceChildren();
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
      $('usb-readings').append(rows);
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
      if (payload?.source !== 'FreeTec USB stored records' || payload.latestpage_only !== true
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
            || !snapshot.records.every(r => r && Number.isSafeInteger(r.address) && r.address >= 0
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
  function observationPlot(channel, key, label, unit) {
    const width = 392, height = 150;
    const left = 44, right = width - 18, top = 26, bottom = 118;
    const values = observations.map(record => record[key]);
    const low = Math.min(...values), high = Math.max(...values);
    const padding = Math.max((high - low) * 0.1, 0.5);
    const min = low - padding, max = high + padding;
    const times = observations.map(record => Date.parse(record.first_observed_at));
    const first = times[0], last = times[times.length - 1];
    const x = time => first === last ? (left + right) / 2 : left + (time - first) / (last - first) * (right - left);
    const y = value => bottom - (value - min) / (max - min) * (bottom - top);
    const svg = svgNode('svg', { viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': `${label} by PC first-observation time in UTC. Use Inspect a record for exact values and times.` });
    for (const value of [min, (min + max) / 2, max]) {
      svg.append(svgNode('line', { x1: left, x2: right, y1: y(value), y2: y(value), class: 'grid' }));
      svg.append(svgNode('text', { x: left - 6, y: y(value) + 4, 'text-anchor': 'end' }, format(value)));
    }
    svg.append(svgNode('text', { x: 8, y: 14 }, unit));
    const tick = time => new Date(time).toISOString().slice(5, 16).replace('T', ' ');
    svg.append(svgNode('text', { x: x(first), y: 140, 'text-anchor': first === last ? 'middle' : 'start' }, tick(first)));
    if (first !== last) svg.append(svgNode('text', { x: right, y: 140, 'text-anchor': 'end' }, tick(last)));
    const marks = observations.map((record, i) => svgNode('circle', { cx: x(times[i]), cy: y(record[key]), r: 3.5, class: 'point' }));
    svg.append(...marks);
    function inspect(event) {
      const bounds = svg.getBoundingClientRect();
      const px = (event.clientX - bounds.left) * width / bounds.width;
      const py = (event.clientY - bounds.top) * height / bounds.height;
      if (px < left - 10 || px > right + 10 || py < top - 10 || py > bottom + 10) return;
      // Start on the selected record so identical marks retain the keyboard selection.
      let nearest = observationSelection >= 0 ? observationSelection : 0;
      const distance = i => (x(times[i]) - px) ** 2 + (y(values[i]) - py) ** 2;
      for (let i = 0; i < times.length; i++) if (distance(i) < distance(nearest)) nearest = i;
      showObservation(nearest);
    }
    svg.addEventListener('pointermove', event => { if (event.pointerType === 'mouse') inspect(event); });
    svg.addEventListener('click', inspect);
    $(`observation-${channel}-chart`).replaceChildren(svg);
    return marks;
  }
  function showObservation(index) {
    if (!observations[index] || index === observationSelection) return;
    for (const marks of observationMarks) {
      const previous = marks[observationSelection];
      previous?.classList.remove('selected');
      previous?.setAttribute('r', 3.5);
      const current = marks[index];
      current.classList.add('selected');
      current.setAttribute('r', 6);
      current.parentNode.append(current);
    }
    observationSelection = index;
    const record = observations[index];
    $('usb-observation-pick').value = String(index);
    $('usb-observation-values').textContent = `${record.temperature_c} °C · ${record.humidity_rh} % RH`;
    for (const [id, value] of [['first', record.first_observed_at], ['after', record.observed_after], ['before', record.observed_before_or_at]]) {
      const time = $(`usb-observation-${id}`);
      time.dateTime = value;
      time.textContent = value.replace('T', ' ').replace(/(?:Z|\+00:00)$/, '');
    }
  }
  async function refreshObservations(signal) {
    const status = $('usb-observation-status');
    let message;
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
            && r.first_observed_at === r.observed_before_or_at && Date.parse(r.observed_after) < Date.parse(r.first_observed_at))) {
        throw new Error('Invalid USB observations');
      }
      const key = JSON.stringify(records);
      if (key !== observationKey) {
        const selected = JSON.stringify(observations[observationSelection]);
        observations = [...records].sort((a, b) => Date.parse(a.first_observed_at) - Date.parse(b.first_observed_at));
        observationSelection = -1;
        if (observations.length) {
          $('usb-observation-pick').replaceChildren(...observations.map((record, i) => new Option(
            `${i + 1} · ${record.temperature_c} °C · ${record.humidity_rh} % RH · ${record.first_observed_at} · Address ${record.address}`, i)));
          observationMarks = [
            observationPlot('temperature', 'temperature_c', 'Temperature', '°C'),
            observationPlot('humidity', 'humidity_rh', 'Relative humidity', '% RH')
          ];
          const index = observations.findIndex(record => JSON.stringify(record) === selected);
          showObservation(index < 0 ? observations.length - 1 : index);
        }
        $('usb-observation-data').hidden = !observations.length;
        observationKey = key;
      }
      status.removeAttribute('data-error');
      message = records.length
        ? `${records.length} confirmed ${records.length === 1 ? 'addition' : 'additions'} shown (up to ${observationLimit} most recent).`
        : 'No confirmed new records to plot yet. Existing stored samples are listed above without guessed timestamps.';
    } catch {
      status.dataset.error = 'true';
      message = observations.length
        ? 'Could not refresh USB observations. The charts show the last loaded data and may be stale.'
        : 'Could not load USB observations. Check the local server and try refreshing.';
    }
    if (status.textContent !== message) status.textContent = message;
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
    if (busy) return;
    busy = true;
    $('refresh').disabled = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      await Promise.all([refreshUsb(controller.signal), refreshObservations(controller.signal), refreshLive(controller.signal)]);
    } finally {
      clearTimeout(timeout);
      busy = false;
      $('refresh').disabled = false;
    }
  }
  $('refresh').addEventListener('click', refresh);
  $('usb-observation-pick').addEventListener('change', event => showObservation(Number(event.target.value)));
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  setInterval(() => { if (!document.hidden) refresh(); }, 30000);
  refresh();
})();
