'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const number = value => typeof value === 'number' && Number.isFinite(value);
  const format = value => number(value) ? value.toFixed(1) : '—';
  const date = value => new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' });
  let busy = false;
  let hasSnapshot = false;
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
  async function refresh() {
    if (busy) return;
    busy = true;
    $('refresh').disabled = true;
    $('connection').textContent = 'Refreshing local records…';
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const [status, payload, stats] = await Promise.all([
        get('/api/status', controller.signal),
        get('/api/readings?kind=live&limit=50', controller.signal),
        get('/api/stats?kind=live', controller.signal)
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
        td.textContent = 'No live readings stored. USB acquisition must be verified before connecting a sensor.';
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
      $('connection').textContent = `Local API available. ${status.device.connected === true ? 'Acquisition reported by API; hardware verification remains separate.' : 'No device acquisition.'}`;
      hasSnapshot = true;
    } catch {
      controller.abort();
      $('connection').textContent = 'Local API unavailable or returned invalid data.';
      $('data-notice').hidden = false;
      $('data-notice').textContent = hasSnapshot ? 'Refresh failed. Displayed readings are the last successful snapshot, not current measurements. Check the local server and refresh.' : 'No records could be loaded. Start the local server, then refresh. No measurements have been generated.';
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
