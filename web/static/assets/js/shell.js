/* =====================================================================
   SENSORHUB – Menü und Einstellungen (shell.js), nach der oxinon-Designvorlage
   Burger-Menü · Hell/Dunkel · Farbschema Blau/Rot · Sprache Deutsch/Englisch
   Am Ende von <body> einbinden. /ui.js im <head> setzt Theme und Farbschema
   schon vor dem ersten Zeichnen.

   Hell/Dunkel und Sprache merkt sich jeder Browser selbst (oxinonTheme, oxinonLang).
   Das Farbschema ist eine Einstellung des SensorHub (web.color_variant) und gilt
   für alle Geräte – der Umschalter im Menü speichert es auf dem Server (POST /api/web).
   ===================================================================== */
const STORE = 'oxinon';   // Präfix der im Browser gespeicherten Einstellungen: oxinonTheme, oxinonLang

/* ── Burger-Menü (Aufbau wie dc-monitor V2: Konto, Darstellung, Seiten, Diese Seite, Schnellzugriff, Info) ── */
function toggleMenu(force) {
    const panel = document.getElementById('menuPanel');
    const open = force != null ? force : !panel.classList.contains('open');
    if (open) buildThis();
    panel.classList.toggle('open', open);
    document.getElementById('menuOverlay').classList.toggle('open', open);
    document.querySelector('.menu-btn').setAttribute('aria-expanded', open ? 'true' : 'false');
}
function openMenu() { toggleMenu(true); }
function closeMenu() { toggleMenu(false); }
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeMenu(); });

/* „Diese Seite“: Sprungmarken zu den sichtbaren Panels bzw. den Reitern der Einstellungen */
const ICON_JUMP = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>';
function buildThis() {
    const box = document.getElementById('menuThis');
    if (!box) return;
    const esc2 = s => String(s).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
    const items = [];
    const tabs = document.querySelectorAll('#tabs button, #tabs a');
    if (tabs.length) {
        tabs.forEach((b, i) => items.push({ text: b.textContent.trim(), go: () => b.click(), active: b.classList.contains('active') || b.getAttribute('aria-selected') === 'true' }));
    } else {
        document.querySelectorAll('.wrap .card').forEach(c => {
            if (!c.offsetParent || c.closest('.card') !== c) return;
            const h = c.querySelector(':scope > h2, :scope > .cardhead h2');
            const tx = h && h.textContent.replace(/\s+/g, ' ').trim();
            if (tx) items.push({ text: tx, go: () => c.scrollIntoView({ behavior: 'smooth', block: 'start' }) });
        });
    }
    window.__thisItems = items;
    box.innerHTML = items.length
        ? items.map((it, i) => '<button type="button" class="settings-row' + (it.active ? ' active' : '') + '" onclick="closeMenu();window.__thisItems[' + i + '].go()">' +
            '<span class="settings-row-icon">' + ICON_JUMP + '</span><span class="settings-row-text">' + esc2(it.text) + '</span><span class="settings-row-arrow">›</span></button>').join('')
        : '<p class="s-note">' + (window.t ? t('Nothing to jump to on this page.') : 'Nothing to jump to on this page.') + '</p>';
}

/* ── Hell / Dunkel ────────────────────────────────────────────────── */
function setTheme(theme, notify) {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem(STORE + 'Theme', theme); } catch (e) { }
    markSettings();
    // Seiten mit Diagrammen zeichnen bei diesem Ereignis mit den neuen Farben neu
    if (notify !== false) window.dispatchEvent(new CustomEvent('themechange', { detail: theme }));
}
function toggleDarkMode() { setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'); }

/* ── Skalierung und Seitenbreite (je Browser gemerkt, /ui.js setzt sie vor dem ersten Zeichnen) ── */
function setZoom(z) {
    document.documentElement.style.setProperty('--ui-zoom', z);
    try { localStorage.setItem(STORE + 'Zoom', String(z)); } catch (e) { }
    markSettings();
    window.dispatchEvent(new Event('resize'));
}
function setWidth(w) {
    document.documentElement.dataset.width = w;
    try { localStorage.setItem(STORE + 'Width', w); } catch (e) { }
    markSettings();
    window.dispatchEvent(new Event('resize'));
}

/* ── Farbschema (global, Server-Einstellung web.color_variant) ────── */
async function setAccent(a) {
    const old = document.documentElement.dataset.accent;
    document.documentElement.dataset.accent = a;
    markSettings();
    window.dispatchEvent(new CustomEvent('themechange', { detail: document.documentElement.dataset.theme }));
    try {
        const r = await fetch('/api/web', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ color_variant: a }) });
        const d = await r.json(); if (!d.ok) throw new Error('save');
    } catch (e) { document.documentElement.dataset.accent = old; markSettings(); }
}

/* ── Sprache ──────────────────────────────────────────────────────── */
function setLang(l) {
    try { localStorage.setItem(STORE + 'Lang', l); } catch (e) { }
    location.reload();   // neu laden, damit Sprachpaket, Zahlenformat und Server-Texte sauber wechseln
}
function markSettings() {
    const d = document.documentElement;
    const press = (attr, val) => document.querySelectorAll('[' + attr + ']').forEach(b =>
        b.setAttribute('aria-pressed', b.getAttribute(attr) === val ? 'true' : 'false'));
    press('data-set-accent', d.dataset.accent || 'blue');
    press('data-set-theme', d.dataset.theme || 'dark');
    press('data-set-width', d.dataset.width || 'full');
    const z = parseFloat(getComputedStyle(d).getPropertyValue('--ui-zoom')) || 1;
    press('data-set-zoom', String(z));
    const ls = document.getElementById('langSel'); if (ls) ls.value = window.APP_LANG || 'de';
}
markSettings();

/* ── Uhr in der Kopfzeile ─────────────────────────────────────────── */
if (window.clockTick) { clockTick(); setInterval(clockTick, 10000); }
