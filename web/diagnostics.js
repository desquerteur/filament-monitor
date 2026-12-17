'use strict';
(() => {
  const local = location.protocol === 'http:' && ['127.0.0.1', 'localhost'].includes(location.hostname);
  const open = document.getElementById('log-open');
  let token;
  window.setDiagnosticsToken = value => {
    token = local && value;
    open.hidden = !token;
  };
  if (!local) return;

  const tr = (de, en) => document.documentElement.lang === 'en' ? en : de;
  function report(tools, text, error = false) {
    const result = tools.querySelector('[role=status]');
    result.toggleAttribute('data-error', error);
    result.textContent = text;
  }

  // Keep the path on the page even when the local process is gone.
  document.getElementById('diagnostics').hidden = false;
  for (const tools of document.querySelectorAll('.log-tools')) {
    tools.hidden = false;
    const path = tools.querySelector('code');
    path.textContent = '%LOCALAPPDATA%\\FilamentMonitor\\diagnostics.log';
    tools.querySelector('.log-copy').onclick = async () => {
      try {
        await navigator.clipboard.writeText(path.textContent);
        report(tools, tr('Protokollpfad kopiert.', 'Log path copied.'));
      } catch {
        if (!path.getClientRects().length) return;
        path.focus();
        getSelection().selectAllChildren(path);
        report(tools, tr('Pfad markiert. Zum Kopieren Strg+C drücken.',
          'Path selected. Press Ctrl+C to copy.'), true);
      }
    };
  }

  open.onclick = async () => {
    if (!token || open.disabled) return;
    open.disabled = true;
    const tools = open.closest('.log-tools');
    report(tools, tr('Protokoll wird geöffnet …', 'Opening log…'));
    try {
      const response = await fetch('/api/diagnostics/open', {
        method:'POST', redirect:'error', signal:AbortSignal.timeout(5000),
        headers:{'Content-Type':'application/json','X-FreeTec-Token':token},
        body:JSON.stringify({action:'open'})
      });
      if (!response.ok) throw new Error('Open failed');
      report(tools, tr('Editor gestartet.', 'Notepad started.'));
    } catch {
      report(tools, tr('Protokoll nicht geöffnet. Kopiere den Pfad und nutze Win+R.',
        'Could not open the log. Copy the path and use Win+R.'), true);
    } finally {
      open.disabled = false;
    }
  };
})();
