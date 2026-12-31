"use strict";
const $ = (sel, root = document) => root.querySelector(sel);
const NAME = document.title; // the name is only set in the <title> of index.html
const view = $("#view"), dialog = $("#dialog");
let timer = 0, toastTimer = 0, lastNet = null, lastCpu = null, visit = 0;

// Build elements: text always ends up in the DOM as text, never as HTML
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k in el && k !== "list") el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat().filter((k) => k !== null && k !== undefined && k !== false));
  return el;
}

async function api(path, body) {
  const opt = body === undefined ? {} : {
    method: "POST", body: JSON.stringify(body),
    headers: { "Content-Type": "application/json", "X-Nasgui": "1" },
  };
  let res;
  try { res = await fetch("/api/" + path, opt); }
  catch { throw new Error(t("Die Box antwortet nicht.")); }
  const data = await res.json().catch(() => ({ error: t("Unerwartete Antwort der Box.") }));
  if (res.status === 401 && path !== "login") showLogin();
  if (!res.ok) throw new Error(data.error);
  return data;
}

function toast(text) {
  $("#toast").textContent = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("#toast").textContent = ""; }, 6000);
}

// Disable the button while the action runs, show errors
function act(fn) {
  return async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    try { await fn(); } catch (e) { toast(e.message); }
    btn.disabled = false;
  };
}

function bytes(n) {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1000 && i < 4) { n /= 1000; i++; }
  return n.toLocaleString(locale(), { maximumFractionDigits: n < 10 && i ? 1 : 0 }) + " " + units[i];
}
function duration(s) {
  const d = Math.floor(s / 86400), hr = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? t("{0} T {1} Std", d, hr) : hr ? t("{0} Std {1} Min", hr, m) : t("{0} Min", m);
}
const head = (title, ...buttons) =>
  h("div", { className: "head" }, h("h1", {}, title), h("div", { className: "actions" }, buttons));
// Usage or load in percent: blue, yellow from 80, red from 90
function bar(value, label) {
  const fill = h("span", { className: value >= 90 ? "bad" : value >= 80 ? "warn" : "" });
  fill.style.width = value + "%";
  return h("div", { className: "bar", role: "meter", ariaLabel: label, "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": value }, fill);
}
const gauge = (name, pct, value) =>
  h("div", {}, h("dt", {}, name), h("dd", {}, value, bar(pct || 0, name)));
const fact = (name, value) => h("div", {}, h("dt", {}, name), h("dd", {}, value));

// ---------------------------------------------------------------- Dialogs
function openDialog(content, wide) {
  dialog.className = wide ? "wide" : "";
  dialog.replaceChildren(content);
  if (!dialog.open) dialog.showModal();
}
function formDialog(title, fields, label, submit, danger) {
  const error = h("p", { className: "error", role: "alert" });
  const ok = h("button", { className: danger ? "danger" : "primary" }, label);
  const form = h("form", {
    onsubmit: async (ev) => {
      ev.preventDefault();
      ok.disabled = true;
      error.textContent = "";
      try { await submit(form); dialog.close(); } catch (e) { error.textContent = e.message; }
      ok.disabled = false;
    },
  }, h("h2", {}, title), fields, error, h("div", { className: "actions" },
    h("button", { type: "button", onclick: () => dialog.close() }, t("Abbrechen")), ok));
  openDialog(form);
  return form;
}
const confirmDialog = (title, text, label, fn) => formDialog(title, h("p", {}, text), label, fn, true);
const check = (name, label, checked) =>
  h("label", { className: "check" }, h("input", { type: "checkbox", name, checked }), h("span", {}, label));

// ---------------------------------------------------------------- Overview
async function overview() {
  const s = await api("status");
  let speed = t("wird gemessen");
  const net = s.net[0];
  if (net && lastNet && lastNet.name === net.name && s.time > lastNet.time) {
    const dt = s.time - lastNet.time;
    // on 32-bit kernels the counters wrap around to zero after 4 GB
    const rate = (a, b) => bytes(Math.max(0, a - b) / dt) + "/s";
    speed = `↓ ${rate(net.rx, lastNet.rx)}  ↑ ${rate(net.tx, lastNet.tx)}`;
  }
  lastNet = net && { ...net, time: s.time };
  // The counters run since boot, the load is the difference between two requests
  let cpu = null;
  if (lastCpu && s.cpu.total > lastCpu.total) {
    cpu = Math.min(100, Math.max(0, Math.round((s.cpu.busy - lastCpu.busy) / (s.cpu.total - lastCpu.total) * 100)));
  }
  lastCpu = s.cpu;
  const mem = Math.round(s.mem_used / s.mem_total * 100);
  timer = setTimeout(refresh, cpu === null ? 1500 : 5000);
  return [
    head(t("Übersicht")),
    h("div", { className: "card" }, h("dl", { className: "facts" },
      fact(t("Laufzeit"), duration(s.uptime)),
      gauge(t("Prozessor ({0} Kerne)", s.cpus), cpu, cpu === null ? t("wird gemessen") : `${cpu} %`),
      gauge(t("Arbeitsspeicher ({0})", bytes(s.mem_total)), mem, `${mem} % (${bytes(s.mem_used)})`),
      fact(t("Netzwerk") + (net && net.speed > 0 ? ` (${net.speed} Mbit/s)` : ""), net ? speed : t("nicht verbunden")))),
    s.mounts.map((m) => {
      const pct = Math.round(m.used / (m.used + m.free) * 100);
      return h("div", { className: "card" },
        h("div", { className: "row" }, h("div", {}, h("h2", {}, m.mount === "/" ? t("Interner Flash") : m.mount)),
          h("span", {}, t("{0} frei von {1}", bytes(m.free), bytes(m.total)))),
        bar(pct, t("Belegung")),
        h("div", { className: "dim" }, t("{0} % belegt, {1}, {2}", pct, m.device, m.fs),
          m.also.length ? t(", auch eingehängt als {0}", m.also.join(", ")) : ""));
    }),
  ];
}

// ---------------------------------------------------------------- Shares
async function shares() {
  const data = await api("shares");
  return [
    head(t("Freigaben"), h("button", { className: "primary", onclick: act(() => editShare(null, data)) }, t("Neue Freigabe"))),
    data.skipped.length ? h("p", { className: "note" },
      t("Nicht berücksichtigt, weil der Dateiname erst zur Laufzeit feststeht: {0}", data.skipped.join(", "))) : null,
    data.shares.length ? null : h("p", {}, t("Es gibt noch keine Freigabe.")),
    data.shares.map((s) => h("div", { className: "card" }, h("div", { className: "row" },
      h("div", {}, h("h2", {}, s.name), h("div", { className: "path" }, s.path || t("ohne Pfad")),
        s.comment ? h("div", {}, s.comment) : null,
        h("div", { className: "dim" }, [
          s.read_only ? t("nur lesen") : t("lesen und schreiben"),
          s.guest_ok ? t("Gäste erlaubt") : s.valid_users.length ? t("nur {0}", s.valid_users.join(", ")) : t("alle Samba-Benutzer"),
          s.browseable ? null : t("versteckt"),
        ].filter(Boolean).join(", ")),
        s.editable ? null : h("div", { className: "note" }, t("Mehrfach definiert, bitte von Hand in der smb.conf bereinigen."))),
      s.editable ? h("div", { className: "actions" },
        h("button", { onclick: act(() => editShare(s, data)) }, t("Bearbeiten")),
        h("button", { className: "danger", onclick: () => confirmDialog(t("Freigabe „{0}“ entfernen?", s.name),
          t("Nur die Freigabe verschwindet. Der Ordner und alle Dateien bleiben auf der Platte."), t("Entfernen"),
          async () => { toast((await api("shares/delete", { name: s.name })).message); refresh(); }) }, t("Entfernen"))) : null))),
  ];
}

async function editShare(share, data) {
  const isNew = !share;
  const s = share || { name: "", path: "", comment: "", read_only: false, guest_ok: false, browseable: true, valid_users: [], force_user: "" };
  const { users, unix } = await api("users");
  const names = [...new Set([...users, ...s.valid_users])];
  const path = h("input", { name: "path", value: s.path, required: true, spellcheck: false });
  const folders = h("div", { className: "folders", hidden: true });
  const browse = async (to) => {
    const d = await api("browse?path=" + encodeURIComponent(to));
    if (d.selectable) path.value = d.path;
    folders.hidden = false;
    folders.replaceChildren(...[
      d.parent && h("button", { type: "button", onclick: act(() => browse(d.parent)) }, t("↑ Übergeordneter Ordner")),
      ...d.dirs.map((n) => h("button", { type: "button", onclick: act(() => browse(d.path + "/" + n)) }, n)),
      !d.dirs.length && h("p", { className: "dim" }, t("Keine Unterordner")),
    ].filter(Boolean));
  };
  formDialog(isNew ? t("Neue Freigabe") : t("Freigabe „{0}“", s.name), [
    isNew ? h("label", {}, "Name", h("input", { name: "name", required: true, maxLength: 60 })) : null,
    h("label", {}, t("Ordner"), path),
    h("p", {}, h("button", { type: "button", onclick: act(() => browse(path.value)) }, t("Ordner auswählen"))),
    folders,
    check("create", t("Ordner anlegen, falls es ihn nicht gibt"), false),
    h("label", {}, t("Beschreibung"), h("input", { name: "comment", value: s.comment, maxLength: 200 })),
    check("writable", t("Schreiben erlauben"), !s.read_only),
    check("browseable", t("Im Netzwerk sichtbar"), s.browseable),
    check("guest_ok", t("Gäste ohne Passwort zulassen"), s.guest_ok),
    data.guest_mapping.toLowerCase() === "never" ? h("p", { className: "note" },
      t("Gäste kommen erst durch, wenn in der smb.conf unter [global] „map to guest = Bad User“ steht.")) : null,
    h("fieldset", {}, h("legend", {}, t("Erlaubte Benutzer (keine Auswahl: alle)")),
      names.length ? names.map((n) => {
        const box = check("user", n, s.valid_users.includes(n));
        $("input", box).value = n;
        return box;
      }) : h("p", { className: "dim" }, t("Noch keine Samba-Benutzer"))),
    h("label", {}, t("Dateizugriff ausführen als"), h("select", { name: "force_user" },
      h("option", { value: "" }, t("angemeldeter Benutzer")),
      [...new Set([...unix, s.force_user])].filter(Boolean).map((u) => h("option", { value: u, selected: u === s.force_user }, u))),
      h("span", { className: "dim" }, t("Hilft, wenn Schreiben an den Rechten des Ordners scheitert."))),
  ], t("Speichern"), async (form) => {
    const f = new FormData(form);
    const res = await api("shares/save", {
      new: isNew, name: isNew ? f.get("name") : s.name, path: f.get("path"), comment: f.get("comment"),
      create: f.has("create"), read_only: !f.has("writable"), browseable: f.has("browseable"),
      guest_ok: f.has("guest_ok"), valid_users: f.getAll("user"), force_user: f.get("force_user"),
    });
    toast(res.message);
    refresh();
  });
}

// ---------------------------------------------------------------- Users
async function users() {
  const data = await api("users");
  return [
    head(t("Benutzer"), h("button", { className: "primary", onclick: () => editUser() }, t("Neuer Benutzer"))),
    h("p", { className: "dim" }, t("Diese Benutzer melden sich an den Freigaben an. Neue Benutzer bekommen keinen Zugang zur Konsole der Box.")),
    data.users.length ? h("div", { className: "card" }, data.users.map((u) => h("div", { className: "row" }, h("div", {}, u),
      h("div", { className: "actions" }, h("button", { onclick: () => editUser(u) }, t("Passwort ändern")),
        h("button", { className: "danger", onclick: () => confirmDialog(t("Samba-Zugang von „{0}“ entfernen?", u),
          t("Der Benutzer kann sich danach nicht mehr an Freigaben anmelden. Seine Dateien bleiben erhalten."), t("Entfernen"),
          async () => { toast((await api("users/delete", { name: u })).message); refresh(); }) }, t("Entfernen"))))))
      : h("p", {}, t("Es gibt noch keinen Samba-Benutzer.")),
  ];
}
function editUser(name) {
  formDialog(name ? t("Passwort für „{0}“", name) : t("Neuer Benutzer"), [
    name ? null : h("label", {}, "Name", h("input", { name: "name", required: true, maxLength: 31, autocapitalize: "none", autocomplete: "off" })),
    h("label", {}, t("Passwort"), h("input", { name: "password", type: "password", required: true, minLength: 4, autocomplete: "new-password" })),
    h("label", {}, t("Passwort wiederholen"), h("input", { name: "repeat", type: "password", required: true, autocomplete: "new-password" })),
  ], t("Speichern"), async (form) => {
    const f = new FormData(form);
    if (f.get("password") !== f.get("repeat")) throw new Error(t("Die Passwörter stimmen nicht überein."));
    toast((await api("users/save", { new: !name, name: name || f.get("name"), password: f.get("password") })).message);
    refresh();
  });
}

// ---------------------------------------------------------------- Disks
async function disks() {
  const data = await api("disks");
  const states = { active: [t("läuft"), "ok"], standby: [t("im Standby"), "warn"], unknown: [t("Zustand unbekannt"), ""] };
  return [
    head(t("Platten"), h("button", { onclick: act(refresh) }, t("Aktualisieren"))),
    data.disks.map((d) => h("div", { className: "card" }, h("div", { className: "row" },
      h("div", {}, h("h2", {}, d.model || d.name),
        h("div", { className: "dim" }, `/dev/${d.name}, ${bytes(d.size)}, ${d.usb ? "USB" : "SATA"}`),
        d.usb ? null : h("div", { className: "state " + states[d.state][1] }, states[d.state][0]),
        d.spindown ? h("div", {}, spindownText(d.spindown)) : null),
      h("div", { className: "actions" },
        h("button", { onclick: act(() => smart(d)) }, t("SMART-Werte")),
        d.spindown ? h("button", { onclick: () => editSpindown(d) }, "Spindown") : null,
        d.usb ? null : h("button", { onclick: act(async () => {
          toast((await api("disks/standby", { dev: d.name })).message);
          refresh();
        }) }, "Standby"))))),
  ];
}
const minutesText = (m) => (m ? t("nach {0} Minuten ohne Zugriff", m.toLocaleString(locale())) : t("nie"));
const spindownText = (s) => (s.minutes ? `Spindown ${minutesText(s.minutes)}` : t("Kein automatischer Spindown"))
  + (s.running ? "" : t(" (Skript läuft gerade nicht)"));
function editSpindown(d) {
  const now = d.spindown.minutes;
  const steps = [...new Set([5, 10, 15, 20, 30, 45, 60, 120, 240, ...(Number.isInteger(now) && now >= 5 ? [now] : [])])]
    .sort((a, b) => a - b);
  formDialog(`Spindown: ${d.model || d.name}`, [
    h("label", {}, t("Platte schlafen legen"), h("select", { name: "minutes" },
      [...steps, 0].map((m) => h("option", { value: m, selected: m === now }, minutesText(m))))),
    h("p", { className: "dim" }, t("Kurze Zeiten sparen Strom, lassen die Platte aber öfter neu anlaufen. Das nutzt sie stärker ab. Der erste Zugriff nach dem Schlafen dauert einige Sekunden.")),
  ], t("Speichern"), async (form) => {
    toast((await api("disks/spindown", { dev: d.name, minutes: Number(new FormData(form).get("minutes")) })).message);
    refresh();
  });
}
async function smart(d) {
  const s = await api("smart?dev=" + encodeURIComponent(d.name));
  if (s.standby) return toast(t("Die Platte schläft. Für die SMART-Werte wird sie nicht geweckt."));
  const good = /^(PASSED|OK)/.test(s.health);
  // Raw values that point to a dying disk even if the self-test passed
  const risky = s.attributes.filter((a) => [5, 187, 197, 198].includes(a.id) && parseInt(a.raw, 10) > 0);
  openDialog(h("div", {}, h("h2", {}, `SMART: ${d.model || d.name}`),
    h("p", { className: "state " + (good ? "ok" : "bad") }, t("Selbsttest: "), good ? t("bestanden") : s.health || t("keine Angabe")),
    risky.length ? h("p", { className: "state bad" }, t("Auffällig: {0}. Daten sichern!", risky.map((a) => `${a.name} = ${a.raw}`).join(", "))) : null,
    h("p", { className: "dim" }, s.info.map(([k, v]) => `${k}: ${v}`).join(", ")),
    h("div", { className: "scroll" }, h("table", {},
      h("thead", {}, h("tr", {}, [t("Nr."), t("Attribut"), t("Wert"), t("Schlechtester"), t("Grenze"), t("Rohwert")].map((name) => h("th", {}, name)))),
      h("tbody", {}, s.attributes.map((a) => h("tr", { className: a.failed ? "error" : "" },
        [a.id, a.name, a.value, a.worst, a.threshold, a.raw].map((v) => h("td", {}, String(v)))))))),
    h("div", { className: "actions" }, h("button", { onclick: () => dialog.close() }, t("Schließen")))), true);
}

// ---------------------------------------------------------------- Services, logs, system
async function services() {
  const data = await api("services");
  const go = (s, action) => act(async () => { toast((await api("services", { id: s.id, action })).message); refresh(); });
  return [
    head(t("Dienste")),
    data.services.length ? h("div", { className: "card" }, data.services.map((s) => h("div", { className: "row" },
      h("div", {}, s.label, h("div", { className: "state " + (s.running ? "ok" : "bad") }, s.running ? t("läuft") : t("gestoppt"))),
      h("div", { className: "actions" }, s.running
        ? [h("button", { onclick: go(s, "restart") }, t("Neu starten")), h("button", { onclick: go(s, "stop") }, t("Stoppen"))]
        : h("button", { onclick: go(s, "start") }, t("Starten"))))))
      : h("p", {}, t("Keine bekannten Startskripte gefunden.")),
    h("p", { className: "dim" }, t("Gestoppte Dienste starten beim nächsten Hochfahren wieder.")),
  ];
}
let logName = "";
async function logs() {
  const data = await api("logs?name=" + encodeURIComponent(logName));
  const pre = h("pre", { tabIndex: 0 }, data.text || t("Keine Einträge."));
  requestAnimationFrame(() => { pre.scrollTop = pre.scrollHeight; });
  return [
    head(t("Protokolle"), h("select", { ariaLabel: t("Protokoll"), onchange: (e) => { logName = e.target.value; refresh(); } },
      data.names.map((n) => h("option", { value: n, selected: n === data.name }, n))),
      h("button", { onclick: act(refresh) }, t("Aktualisieren"))), pre];
}
async function system() {
  const [s, up, panel] = await Promise.all([api("status"), api("update"), api("display")]);
  const file = h("input", { type: "file", accept: ".update", hidden: true, onchange: () => pickUpdate(file, up.version) });
  const power = (action, title, text, label) => h("button", { className: "danger",
    onclick: () => confirmDialog(title, text, label, async () => toast((await api("power", { action })).message)) }, label);
  return [
    head(t("System")),
    h("div", { className: "card" }, h("dl", { className: "facts" }, fact("Hostname", s.host), fact("Kernel", s.kernel), fact(NAME, `Version ${s.version} (${s.release})`))),
    h("div", { className: "card" },
      h("div", { className: "row" }, h("div", {}, t("Display an der Box"), panelState(panel)),
        panel.device && h("button", { onclick: () => editDisplay(panel.settings) }, t("Einstellen"))),
      h("div", { className: "row" }, h("div", {}, t("Update für {0}", NAME),
        up.last && h("div", { className: up.last.ok ? "dim" : "state bad" }, up.last.ok
          ? t("Version {0} eingespielt am {1}", up.last.version, new Date(up.last.time * 1000).toLocaleString(locale()))
          : t("Version {0} ist nicht gestartet. Die vorige Version wurde wiederhergestellt.", up.last.version))),
        file, h("button", { onclick: () => { file.value = ""; file.click(); } }, t("Update-Datei auswählen"))),
      h("div", { className: "row" }, h("div", {}, t("Sprache")),
        h("select", { ariaLabel: t("Sprache"), className: "inline", onchange: (e) => switchLanguage(e.target.value) },
          [["de", "Deutsch"], ["en", "English"]].map(([v, name]) => h("option", { value: v, selected: v === language, lang: v }, name)))),
      h("div", { className: "row" }, h("div", {}, t("Passwort dieser Oberfläche")),
        h("button", { onclick: changePassword }, t("Passwort ändern"))),
      h("div", { className: "row" }, h("div", {}, "Box"), h("div", { className: "actions" },
        power("reboot", t("Box neu starten?"), t("Laufende Übertragungen brechen ab. Die Box ist einige Minuten nicht erreichbar."), t("Neu starten")),
        power("poweroff", t("Box herunterfahren?"), t("Einschalten geht danach nur direkt am Gerät."), t("Herunterfahren"))))),
  ];
}
async function switchLanguage(code) {
  try {
    const res = await api("language", { language: code });
    setLanguage(code);
    toast(res.message);
  } catch (e) { toast(e.message); }
  refresh();
}
function panelState(p) {
  if (!p.device) return h("div", { className: "dim" }, t("Kein Display gefunden"));
  if (p.error) return h("div", { className: "state bad" }, t("Schreiben auf {0} scheitert: {1}", p.device, p.error));
  if (!p.settings.enabled) return h("div", { className: "dim" }, t("Abgeschaltet"));
  return h("div", { className: "dim" }, t("Zeigt gerade: "), h("span", { className: "path" }, p.current || t("nichts")));
}
function editDisplay(s) {
  const labels = { ip: t("IP-Adresse"), free: t("Freier Speicherplatz"), disk: t("Plattenzustand (aktiv oder Standby)"),
    cpu: t("Prozessorauslastung in Prozent"), ram: t("Arbeitsspeicher (belegt/gesamt)") };
  const select = (name, label, values, unit, now) => h("label", {}, label, h("select", { name },
    [...new Set([...values, now])].sort((a, b) => a - b).map((v) => h("option", { value: v, selected: v === now }, `${v} ${unit}`))));
  formDialog(t("Display an der Box"), [
    check("enabled", t("Anzeige einschalten"), s.enabled),
    h("fieldset", {}, h("legend", {}, t("Im Wechsel anzeigen")),
      Object.entries(labels).map(([k, label]) => check(k, label, s.items.includes(k)))),
    select("seconds", t("Wechsel alle"), [3, 5, 8, 10, 15, 30], t("Sekunden"), s.seconds),
    h("p", { className: "dim" }, t("Das Display hat 12 Zeichen. Eine längere IP-Adresse erscheint in zwei Schritten.")),
  ], t("Speichern"), async (form) => {
    const f = new FormData(form);
    toast((await api("display", {
      enabled: f.has("enabled"), items: Object.keys(labels).filter((k) => f.has(k)),
      seconds: Number(f.get("seconds")),
    })).message);
    setTimeout(refresh, 400); // give the display time to show the new text
  });
}
async function pickUpdate(input, current) {
  let pkg;
  try {
    if (input.files[0].size > 2 * 1024 * 1024) throw new Error();
    pkg = JSON.parse(await input.files[0].text());
    if (typeof pkg.version !== "string") throw new Error();
  } catch { return toast(t("Das ist keine Update-Datei.")); }
  formDialog(t("Version {0} einspielen?", pkg.version), h("p", {},
    t("Installiert ist Version {0}. Die Oberfläche startet danach neu und du meldest dich wieder an. Freigaben laufen weiter. Startet die neue Version nicht, kommt die jetzige zurück.", current)),
  t("Einspielen"), async () => {
    await api("update", pkg);
    waitForRestart();
  });
}
// Wait until the box answers again, then reload so that the interface is new as well
async function waitForRestart() {
  clearTimeout(timer);
  visit++;
  view.replaceChildren(head(t("Update läuft")), h("p", {}, t("Die Oberfläche startet neu. Das dauert meist unter einer Minute.")));
  const end = Date.now() + 180000;
  while (Date.now() < end) {
    await new Promise((r) => setTimeout(r, 2000));
    // The old session only becomes invalid after the restart
    const s = await fetch("/api/session").then((r) => r.json()).catch(() => null);
    if (s && !s.authed) return location.reload();
  }
  view.replaceChildren(head("Update"), h("p", { className: "error" }, t("Die Box antwortet nicht. Lade die Seite neu oder starte die Box neu.")));
}
function changePassword() {
  const field = (name, label, ac) => h("label", {}, label, h("input", { name, type: "password", required: true, autocomplete: ac }));
  formDialog(t("Passwort ändern"), [field("old", t("Bisheriges Passwort"), "current-password"),
    field("new", t("Neues Passwort (mindestens 8 Zeichen)"), "new-password"),
    field("repeat", t("Neues Passwort wiederholen"), "new-password")], t("Ändern"), async (form) => {
    const f = new FormData(form);
    if (f.get("new") !== f.get("repeat")) throw new Error(t("Die Passwörter stimmen nicht überein."));
    toast((await api("password", { old: f.get("old"), new: f.get("new") })).message);
    showLogin();
  });
}

// ---------------------------------------------------------------- Page frame
const pages = {
  uebersicht: ["Übersicht", overview], freigaben: ["Freigaben", shares], benutzer: ["Benutzer", users],
  platten: ["Platten", disks], dienste: ["Dienste", services], protokolle: ["Protokolle", logs], system: ["System", system],
};
async function refresh() {
  clearTimeout(timer);
  const mine = ++visit;
  const key = pages[location.hash.slice(1)] ? location.hash.slice(1) : "uebersicht";
  for (const a of $("#nav").children) {
    if (a.hash === "#" + key) {
      if (!a.hasAttribute("aria-current")) a.scrollIntoView({ block: "nearest", inline: "center" });
      a.setAttribute("aria-current", "page");
    } else a.removeAttribute("aria-current");
  }
  try {
    const content = await pages[key][1]();
    if (mine === visit) view.replaceChildren(...content.flat().filter(Boolean));
  } catch (e) {
    if (mine !== visit) return;
    view.replaceChildren(h("p", { className: "error" }, e.message), h("button", { onclick: refresh }, t("Erneut versuchen")));
  }
  if (mine !== visit || $("#app").hidden) return;
  if (key !== "uebersicht") clearTimeout(timer);
}
function showLogin() {
  clearTimeout(timer);
  visit++;
  if (dialog.open) dialog.close();
  $("#app").hidden = true;
  $("#login").hidden = false;
  $("#login input").focus();
}
function showApp() {
  $("#login").hidden = true;
  $("#app").hidden = false;
  refresh();
}
function setLanguage(code) {
  language = code === "en" ? "en" : "de";
  document.documentElement.lang = language;
  for (const el of document.querySelectorAll("[data-t]")) el.textContent = t(el.dataset.t);
  $(".brand span").textContent = NAME;
  $("#nav").ariaLabel = t("Bereiche");
  $("#nav").replaceChildren(...Object.entries(pages).map(([k, [label]]) => h("a", { href: "#" + k }, t(label))));
}
$("#login").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const form = ev.target;
  $(".error", form).textContent = "";
  try {
    await api("login", { password: form.password.value });
    form.reset();
    showApp();
  } catch (e) { $(".error", form).textContent = e.message; }
});
$("#logout").addEventListener("click", async () => { await api("logout", {}).catch(() => {}); showLogin(); });
addEventListener("hashchange", () => { if (!$("#app").hidden) { view.replaceChildren(); refresh(); } });
api("session").then((s) => {
  setLanguage(s.language);
  if (s.authed) showApp(); else showLogin();
}).catch(() => { setLanguage(navigator.language.slice(0, 2)); showLogin(); });
