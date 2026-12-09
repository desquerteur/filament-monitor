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
      await Promise.all([refreshUsb(controller.signal), refreshLive(controller.signal)]);
    } finally {
      clearTimeout(timeout);
      busy = false;
      $('refresh').disabled = false;
    }
  }
  $('refresh').addEventListener('click', refresh);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  setInterval(() => { if (!document.hidden) refresh(); }, 30000);
  refresh();
})();
