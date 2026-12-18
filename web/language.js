'use strict';
// Translate only static markup before any user or device data is rendered.
(() => {
  const english = {
    "Einstellungen": "Settings",
    "Der lokale Server antwortet nicht.": "The local server isn’t responding.",
    "Die App versucht automatisch, die Verbindung wiederherzustellen. Angezeigte Werte können veraltet sein.": "The app is reconnecting automatically. Displayed readings may be out of date.",
    "Bleibt diese Meldung stehen, öffne „Temperatursensor“ erneut über die Windows-Verknüpfung.": "If this message stays on screen, open Temperatursensor again using the Windows shortcut.",
    "Jetzt verbinden": "Reconnect now",
    "Diagnoseprotokoll": "Diagnostics log",
    "Win+R drücken, Pfad einfügen und mit Enter öffnen.": "Press Win+R, paste the path and press Enter to open the log.",
    "Protokollpfad kopieren": "Copy log path",
    "Im Editor öffnen": "Open in Notepad",
    "Schließen": "Close",
    "Darstellung": "Appearance",
    "Zoom: Mausrad oder + / −. Für die volle Ansicht den Zeitraum erneut wählen oder 0 drücken.": "Zoom with the wheel or + / −. Select the period again or press 0 to reset.",
    "CSV-Archiv": "CSV archive",
    "CSV-Demo": "CSV demo",
    "Gesamter Zeitraum": "Full period",
    "CSV importieren …": "Import CSV…",
    "CSV importieren": "Import CSV",
    "USB-Export, FreeTec-Datei oder CSV-Archiv. Bis zu 128 MiB und 600.000 Messwerte. Der USB-Verlauf bleibt unverändert.": "Choose a USB export, FreeTec file or CSV archive. Up to 128 MiB and 600,000 readings. USB history stays unchanged.",
    "Datei wählen …": "Choose file…",
    "Zeitangaben in der FreeTec-Datei": "Times in the FreeTec file",
    "PC-Ortszeit mit Zeitumstellung": "PC local time with daylight saving",
    "Vorschau": "Preview",
    "Messwerte": "Readings",
    "Duplikate": "Duplicates",
    "Neu": "New",
    "Importieren": "Import",
    "Zurück zum Diagramm": "Back to chart",
    "Allgemein": "General",
    "USB-Abfrage am PC": "PC USB reads",
    "Jede Minute": "Every minute",
    "Alle 5 Minuten": "Every 5 minutes",
    "Beim Anschließen sucht der PC sofort nach neuen Werten. Wie oft der Logger selbst misst, bleibt unverändert.": "The PC checks for new readings when connected. This does not change how often the logger measures.",
    "Update-Hinweise": "Update notifications",
    "Im Hintergrund nur die Versionsnummer prüfen. Kein automatischer Download.": "Check the version number in the background without downloading the update.",
    "Ein Klick sucht nach einer neuen Version. Wenn eine verfügbar ist, prüft die App die Signatur, installiert das Update und startet neu.": "One click checks for a new version. If available, the app verifies the signature, installs the update and restarts.",
    "Das Update wird geprüft und installiert. Die App startet danach neu.": "The app will verify and install the update, then restart.",
    "In den Einstellungen kannst du die USB-Abfrage am PC auf 5 Minuten stellen. Das Messintervall des Loggers bleibt unverändert.": "In Settings, you can have the PC read every 5 minutes. The logger’s measurement interval stays unchanged.",
    "Daten und Gerät": "Data and logger",
    "PC-Archiv": "PC archive",
    "Dunkel": "Dark mode",
    "Zeitdetails": "Time details",
    "Anzeigekorrektur": "Display offsets",
    "Nur für das USB-Diagramm und seine Statistik. Originale, CSV und Gerät bleiben unverändert.": "Only the USB chart and its statistics change. Original records, CSV and logger are unaffected.",
    "Temperatur (°C)": "Temperature (°C)",
    "Feuchte (Prozentpunkte)": "Humidity (percentage points)",
    "Übernehmen": "Apply",
    "Auf null setzen": "Reset to zero",
    "USB-Gerät wird gesucht …": "Checking USB…",
    "Messwerte werden geladen …": "Looking for saved readings…",
    "Aktualisieren": "Refresh",
    "Warten auf Speicherseite 1": "Waiting for the logger to return to page 1",
    "Der Import pausiert, damit alte Messwerte nicht wieder im Archiv landen. Nach dem Zurücksetzen das Gerät erneut per USB verbinden. Hier steht,": "Saving is paused to keep old records out of the archive. If you already reset the logger, reconnect it via USB. Otherwise, see",
    "wie du den Gerätespeicher löschst": "how to erase the logger",
    "Temperatur und Luftfeuchtigkeit": "Temperature & humidity",
    "Verlauf": "Recent",
    "USB-Seite": "USB page",
    "Nicht alle Messwerte konnten aktualisiert werden. Der Verlauf ist möglicherweise veraltet.": "Some readings could not be refreshed. Displayed history may be stale.",
    "Temperatur": "Temperature",
    "Luftfeuchtigkeit": "Humidity",
    "Messwert auswählen": "Inspect record",
    "Auswahl": "Selection",
    "Min.": "Min",
    "Mittel": "Mean",
    "Max.": "Max",
    "% r. F.": "% RH",
    "Gerätespeicher löschen": "How to erase the logger",
    "Dabei gehen alle Aufzeichnungen auf dem Gerät verloren.": "This erases all recordings on the device.",
    "USB-Kabel abziehen und Batterie entfernen. Beim Wiedereinsetzen der Batterie": "Disconnect USB and remove the battery. Hold",
    "gedrückt halten. Danach das USB-Kabel wieder anschließen.": "while reinserting the battery. Reconnect USB to read the logger again.",
    "FreeTec-Hilfe zum Zurücksetzen · 2. März 2010": "FreeTec reset FAQ · 2 March 2010 (German)",
    "USB-Verlauf auf dem PC löschen …": "Clear PC USB history…",
    "USB-Verlauf auf diesem PC löschen?": "Clear USB history on this PC?",
    "Damit löschst du": "This permanently deletes",
    "alle USB-Aufzeichnungen": "all USB captures and observations",
    "aus der Datenbank dieser App, nicht nur den gewählten Zeitraum. Das lässt sich nicht rückgängig machen.": "from this app’s database, not just the selected range. You can’t undo this.",
    "Gerätespeicher, importierte CSV-Messwerte, exportierte Dateien und Rohdatensicherungen bleiben erhalten.": "The logger’s memory, imported CSV readings, exported files and raw backups stay intact.",
    "Abbrechen": "Cancel",
    "PC-Verlauf löschen": "Delete PC history",
    "Weitere Speicherseiten der letzten USB-Abfrage": "Earlier USB pages from the latest read",
    "Diese Messwerte wurden zusammen ausgelesen. Wenn das Messintervall zur Lücke passt, zeigt der Verlauf geschätzte Messzeiten.": "These records were retrieved together, possibly after time offline. See Recent for estimated times where the logger interval matches the gap.",
    "Weitere Daten von früheren Speicherseiten": "Additional records from earlier USB pages",
    "Adresse": "Storage address",
    "Feuchte (% r. F.)": "Humidity (% RH)",
    "Details zur USB-Abfrage": "USB capture details",
    "Gespeicherte USB-Daten · Keine Live-Messung": "Saved USB capture · Not live",
    "Gespeicherte Messwerte": "USB stored readings",
    "USB-Daten werden geladen …": "Loading the saved USB capture…",
    "Quelle": "Source",
    "FreeTec-Gerätespeicher": "FreeTec USB stored records",
    "USB-Abfrage": "USB read at",
    "Messzeitpunkt": "Sample recorded time",
    "Unbekannt": "Unknown",
    "Der PC speichert den Zeitpunkt der Abfrage. Wann das Gerät die Werte gemessen hat, ist nicht genau bekannt.": "The read time is when the PC captured the data, not when the samples were measured. Their age is unknown.",
    "Relative Luftfeuchtigkeit": "Relative humidity",
    "Einzelne Messwerte": "Stored sample details",
    "Nach Speicheradresse sortiert. Die Reihenfolge entspricht nicht unbedingt dem zeitlichen Verlauf.": "Sorted by storage address, not by recorded time. This order does not establish an active logging session’s chronology.",
    "USB-Messwerte nach Speicheradresse, Messzeiten unbekannt": "USB stored samples ordered by storage address; recorded times unknown",
    "Der FreeTec NC7004-675 wird nur ausgelesen. Geräteeinstellungen und Firmware bleiben unverändert.": "The FreeTec NC7004-675 is read only. Device settings and firmware remain unchanged.",
    "Importiertes CSV-Archiv": "Imported CSV archive",
    "CSV-Archiv mit Zeitangaben": "Timestamped CSV archive",
    "Nur importierte Messwerte. USB-Verlauf und Demodaten bleiben getrennt.": "Imported readings only. USB history and demo readings are separate.",
    "Letzter Messwert mit Zeitangabe": "Latest timestamped reading",
    "Keine Zeitangabe vorhanden": "No timestamp available",
    "Lokale Messwerte werden geladen …": "Loading local records…",
    "Noch keine Temperaturwerte.": "No temperature history yet.",
    "Noch keine Feuchtewerte.": "No humidity history yet.",
    "Nur importierte Messwerte.": "Live records only. No generated measurements.",
    "Quelle: unbekannt": "Source: unavailable",
    "Letzte Messwerte": "Recent readings",
    "Die letzten zehn Messwerte in der Zeitzone des Browsers.": "Latest 10 stored live records. Times are shown in your browser’s time zone.",
    "Letzte Messwerte, neueste zuerst": "Recent stored live measurements, newest first",
    "Zeitpunkt": "Recorded at",
    "Noch keine Messwerte im separaten CSV-Archiv.": "No timestamped live readings are stored in the separate CSV archive.",
    "Lokal gespeichert · USB-Daten und CSV-Archiv": "Local-only · USB capture and CSV archive",
    "„Geschätzt“ beruht auf dem Messintervall und den USB-Abfragen vor und nach einer Lücke. „PC“ steht für das erste Auslesen, nicht den Messzeitpunkt. Manche Lücken lassen sich nicht rekonstruieren.": "Est. marks times calculated from consecutive logger records and the USB reads before and after a gap. PC marks when a reading was first seen, not when it was measured. Some gaps cannot be reconstructed.",
    "Für die Anzeige der Messwerte ist JavaScript erforderlich.": "JavaScript is required to load stored readings. No measurements are displayed without it.",
    "Die untere Messgrenze liegt bei 10 % relativer Luftfeuchtigkeit. Werte in diesem Bereich sind nur ein Anhaltspunkt.": "The lower measuring limit is 10% relative humidity. Treat readings near this limit as indicative only.",
    "7 Tage": "7 days",
    "1 Monat": "1 month",
    "1 Jahr": "1 year",
    "Weitere Ansichten": "Other views",
    "Sprache": "Language",
    "Zeitraum": "Time range",
    "Mit den Pfeiltasten durch die Messwerte blättern.": "Use the arrow keys to inspect readings.",
    "Gespeicherte Messwerte aktualisieren": "Reload saved readings"
  };
  const selector = document.getElementById('language');
  let language = 'de';
  try { language = localStorage.getItem('language') === 'en' ? 'en' : 'de'; } catch {}
  if (location.hash === '#en' || location.hash === '#de') language = location.hash.slice(1);
  selector.value = document.documentElement.lang = language;
  selector.onchange = () => {
    try {
      localStorage.setItem('language', selector.value);
      if (!document.getElementById('settings').hidden) sessionStorage.setItem('return-settings','yes');
      const range = document.querySelector('[data-range][aria-pressed=true]');
      sessionStorage.setItem('switch-range', range?.dataset.range ?? document.getElementById('chart-source').value);
      history.replaceState(null, '', location.pathname);
    } catch { location.hash = selector.value; }
    location.reload();
  };
  if (language === 'de') return;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const key = node.data.trim();
    if (Object.hasOwn(english,key)) node.data = node.data.replace(key,english[key]);
  }
  for (const element of document.querySelectorAll('[title],[aria-label]')) {
    for (const name of ['title','aria-label']) {
      const key = element.getAttribute(name);
      if (Object.hasOwn(english,key)) element.setAttribute(name, english[key]);
    }
  }
})();
