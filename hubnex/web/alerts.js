// Smart notifications popup (⚙ Preferenze → Notifiche della casa): which rules, where they
// arrive, quiet hours, what each rule looks at. Every change is saved at once.
import { t } from "./i18n.js";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const RULES = [
  ["safety", () => t("Perdite, fumo, gas"), () => t("Sensori di acqua, fumo, gas e monossido: avviso immediato, anche nelle ore di silenzio.")],
  ["windows", () => t("Finestre aperte"), () => t("Con il riscaldamento o il condizionatore acceso, o quando piove.")],
  ["away", () => t("Casa vuota"), () => t("Porte, cancello o serrature aperti quando tutti sono fuori casa. Con il pulsante Chiudi.")],
  ["power", () => t("Consumo alto"), () => t("La potenza della casa resta sopra la soglia. Usa il sensore di potenza dell'Energia.")],
  ["night", () => t("Luci accese di notte"), () => t("Luci ancora accese nella fascia notturna. Con il pulsante Spegni.")],
  ["battery", () => t("Batterie scariche"), () => t("Sensori e dispositivi con la batteria sotto la soglia.")],
  ["offline", () => t("Dispositivi non raggiungibili"), () => t("Dispositivi che non rispondono a Home Assistant da un po'.")],
  ["stock", () => t("Scorte da riordinare"), () => t("Pellet e altre scorte sotto la soglia impostata nella loro card.")],
  ["panels", () => t("Pannelli solari sotto la media"), () => t("Un pannello produce molto meno degli altri dello stesso lato.")],
  ["surplus", () => t("Energia solare in eccesso"), () => t("Stai immettendo molta energia in rete: al massimo un avviso al giorno.")],
  ["appliance", () => t("Elettrodomestico finito"), () => t("Lavatrice, asciugatrice o lavastoviglie con un misuratore di potenza.")],
  ["waste", () => t("Raccolta rifiuti"), () => t("La sera prima della raccolta.")],
  ["meeting", () => t("Appuntamenti in arrivo"), () => t("Poco prima di un appuntamento delle agende scelte.")],
  ["mail", () => t("Email in attesa di risposta"), () => t("Nei giorni lavorativi, per le email importanti ancora senza risposta.")],
];

// Categories that go to the work devices unless devices are picked for them.
const WORK = new Set(["mail", "meeting", "work_messages"]);

function devicesOf(d, cat) {
  const all = d.phones.map((p) => p.service);
  const own = d.cfg.to[cat] ?? (WORK.has(cat) ? d.work : null) ?? d.cfg.phones ?? all;
  return all.filter((s) => own.includes(s));
}

export class AlertsView {
  constructor(api) {
    this.api = api;
    this.data = null;
    this.el = null;
    this.note = "";
    this.openList = new Set();
    addEventListener("keydown", (e) => { if (e.key === "Escape" && this.el) { e.stopImmediatePropagation(); this.close(); } }, true);
  }

  async open() {
    if (!this.el) {
      this.el = document.createElement("div");
      this.el.className = "casa-modal alerts-modal";
      this.el.setAttribute("role", "dialog");
      this.el.setAttribute("aria-label", t("Notifiche della casa"));
      this.el.addEventListener("click", (e) => this.onClick(e));
      this.el.addEventListener("change", (e) => this.onChange(e));
      document.body.appendChild(this.el);
      document.body.classList.add("casa-modal-open");
    }
    this.render();
    try {
      this.data = await (await this.api("/api/alerts")).json();
    } catch (e) {
      this.note = `⚠ ${e.message || e}`;
    }
    this.render();
  }

  close() {
    this.el?.remove();
    this.el = null;
    if (!document.querySelector(".casa-modal")) document.body.classList.remove("casa-modal-open");
  }

  async save() {
    try {
      this.data = await (await this.api("/api/alerts", { method: "PUT", body: JSON.stringify(this.data.cfg) })).json();
      this.note = t("Salvato");
    } catch (e) {
      this.note = `⚠ ${e.message || e}`;
    }
    this.render();
  }

  async onClick(e) {
    if (e.target === this.el || e.target.closest("[data-al-close]")) return this.close();
    const cfg = this.data?.cfg;
    if (!cfg) return;
    const sw = e.target.closest("[data-al-on]");
    if (sw) { cfg.rules[sw.dataset.alOn].on = !cfg.rules[sw.dataset.alOn].on; return this.save(); }
    if (e.target.closest("[data-al-spk]")) { cfg.speaker.on = !cfg.speaker.on; return this.save(); }
    const ch = e.target.closest("[data-al-ch]");
    if (ch) { const [rule, c] = ch.dataset.alCh.split(":"); cfg.rules[rule][c] = !cfg.rules[rule][c]; return this.save(); }
    const list = e.target.closest("[data-al-list]");
    if (list) { const r = list.dataset.alList; this.openList.has(r) ? this.openList.delete(r) : this.openList.add(r); return this.render(); }
    const to = e.target.closest("[data-al-to]");
    if (to) {
      const [cat, service] = to.dataset.alTo.split(":");
      const now = new Set(devicesOf(this.data, cat));
      now.has(service) ? now.delete(service) : now.add(service);
      cfg.to[cat] = [...now];
      return this.save();
    }
    const auto = e.target.closest("[data-al-auto]");
    if (auto) { delete cfg.to[auto.dataset.alAuto]; return this.save(); }
    if (e.target.closest("[data-al-test]")) {
      this.note = t("Invio…");
      this.render();
      try {
        const { sent } = await (await this.api("/api/alerts/test", { method: "POST" })).json();
        this.note = sent.length ? t("Prova inviata a: {list}", { list: sent.join(", ") }) : t("Nessun canale attivo a cui inviarla");
      } catch (err) {
        this.note = `⚠ ${err.message || err}`;
      }
      this.render();
    }
  }

  onChange(e) {
    const cfg = this.data?.cfg;
    if (!cfg) return;
    const el = e.target;
    if (el.dataset.alNum) {
      const [rule, key] = el.dataset.alNum.split(":");
      cfg.rules[rule][key] = el.type === "time" ? el.value : Number(el.value);
    } else if (el.dataset.alQuiet) {
      cfg.quiet[el.dataset.alQuiet] = el.value;
    } else if (el.dataset.alPhone) {
      const all = this.data.phones.map((p) => p.service);
      const now = new Set(cfg.phones ?? all);
      el.checked ? now.add(el.dataset.alPhone) : now.delete(el.dataset.alPhone);
      cfg.phones = all.every((s) => now.has(s)) ? null : [...now];
    } else if (el.dataset.alWork) {
      const now = new Set(this.data.work ?? []);
      el.checked ? now.add(el.dataset.alWork) : now.delete(el.dataset.alWork);
      cfg.work = [...now];
    } else if (el.dataset.alPlayer) {
      const now = new Set(cfg.speaker.players);
      el.checked ? now.add(el.dataset.alPlayer) : now.delete(el.dataset.alPlayer);
      cfg.speaker.players = [...now];
    } else if (el.dataset.alTts !== undefined) {
      cfg.speaker.tts = el.value;
    } else if (el.dataset.alVol !== undefined) {
      cfg.speaker.volume = Math.max(0, Math.min(100, Number(el.value) || 0));
    } else if (el.dataset.alEnt) {
      const ex = new Set(cfg.exclude);
      el.checked ? ex.delete(el.dataset.alEnt) : ex.add(el.dataset.alEnt);
      cfg.exclude = [...ex];
    } else return;
    this.save();
  }

  render() {
    if (!this.el) return;
    const d = this.data;
    let body = `<p class="al-note">${t("Carico…")}</p>`;
    if (d) body = this.activeHTML(d) + this.whereHTML(d) + RULES.map((r) => this.ruleHTML(d, ...r)).join("");
    this.el.innerHTML = `<section class="panel casa-panel alerts">
      <h3>${t("Notifiche della casa")}<span class="costs-head">
        <button type="button" class="hc-link" data-al-test>${t("Invia una prova")}</button>
        <button class="casa-x" data-al-close aria-label="${t("Chiudi")}">×</button></span></h3>
      <p class="al-intro">${t("HubNEX controlla la casa da solo, senza usare Claude. Ti avvisa una volta e toglie l'avviso quando il problema è risolto. Agisce solo se premi un pulsante della notifica.")}</p>
      <p class="al-note" aria-live="polite">${esc(this.note)}</p>
      ${body}
    </section>`;
  }

  activeHTML(d) {
    if (!d.active.length) return "";
    return `<div class="al-active"><h4>${t("Adesso")}</h4>${d.active.map((a) => `
      <div class="al-act ${a.urgent ? "urgent" : ""}"><b>${esc(a.title)}</b><span>${esc(a.text)}</span>${a.sent ? "" : `<small>${t("in attesa")}</small>`}</div>`).join("")}</div>`;
  }

  whereHTML(d) {
    const cfg = d.cfg;
    const phones = d.phones.length
      ? d.phones.map((p) => `<label class="al-check"><input type="checkbox" data-al-phone="${esc(p.service)}" ${cfg.phones === null || cfg.phones.includes(p.service) ? "checked" : ""}>${esc(p.name)}</label>`).join("")
      : `<span class="al-muted">${t("Nessun telefono con l'app di Home Assistant: installala e accedi, poi riapri questa finestra.")}</span>`;
    return `<div class="al-where">
      <div class="al-row"><span>${t("Apparecchi di casa")}<small>${t("Ricevono gli avvisi della casa")}</small></span><div class="al-phones">${phones}</div></div>
      ${this.workHTML(d)}
      <div class="al-row"><span>${t("Telegram")}</span><span class="al-muted">${d.telegram ? t("Gruppo collegato") : t("Non configurato: le regole con Telegram usano solo gli altri canali")}</span></div>
      ${this.speakerHTML(d)}
      <div class="al-row"><span>${t("Ore di silenzio")}<small>${t("Tranne perdite, fumo e gas. Vuoto = sempre attive")}</small></span>
        <span class="al-times"><input type="time" data-al-quiet="from" value="${esc(cfg.quiet.from)}" aria-label="${t("Dalle")}"> – <input type="time" data-al-quiet="to" value="${esc(cfg.quiet.to)}" aria-label="${t("Alle")}"></span></div>
    </div>`;
  }

  workHTML(d) {
    if (!d.phones.length) return "";
    const boxes = d.phones.map((p) => `<label class="al-check"><input type="checkbox" data-al-work="${esc(p.service)}" ${d.work?.includes(p.service) ? "checked" : ""}>${esc(p.name)}</label>`).join("");
    const hint = d.work === null ? t("Nessuno scelto: il lavoro va agli apparecchi di casa") : d.work.length ? "" : t("Nessuno scelto: le notifiche di lavoro non arrivano su nessun telefono");
    const row = (cat, label) => `<div class="al-row"><span>${label}</span>${this.devicesHTML(d, cat)}</div>`;
    return `<div class="al-row"><span>${t("Apparecchi di lavoro")}<small>${t("Ricevono email, appuntamenti e messaggi di lavoro")}</small></span><div class="al-phones">${boxes}${hint ? `<span class="al-muted">${hint}</span>` : ""}</div></div>
      ${row("messages", t("Messaggi di Jarvis e degli agenti"))}
      ${row("work_messages", t("Messaggi di lavoro"))}`;
  }

  devicesHTML(d, cat) {
    const on = devicesOf(d, cat);
    const chips = d.phones.map((p) => `<button type="button" class="al-chip ${on.includes(p.service) ? "on" : ""}" data-al-to="${cat}:${esc(p.service)}" aria-pressed="${on.includes(p.service)}">${esc(p.name)}</button>`).join("");
    const auto = d.cfg.to[cat]
      ? `<button type="button" class="hc-link" data-al-auto="${cat}">${t("Torna ad automatico")}</button>`
      : `<span class="al-muted">${WORK.has(cat) && d.work !== null ? t("automatico: lavoro") : t("automatico: casa")}</span>`;
    return `<div class="al-chips al-to">${chips}${auto}</div>`;
  }

  speakerHTML(d) {
    const sp = d.cfg.speaker, so = d.speaker;
    const head = `<div class="al-row"><span>${t("Notifiche a voce")}<small>${t("Leggi gli avvisi ad alta voce sugli altoparlanti scelti (Sonos, Google…). Spento: nessun suono. Rispetta le ore di silenzio, tranne perdite, fumo e gas.")}</small></span>
        <button type="button" class="casa-switch ${sp.on ? "on" : ""}" data-al-spk role="switch" aria-checked="${sp.on}" aria-label="${t("Notifiche a voce")}"></button></div>`;
    if (!sp.on) return head;
    const players = so.players.length
      ? so.players.map((p) => `<label class="al-check"><input type="checkbox" data-al-player="${esc(p.e)}" ${sp.players.includes(p.e) ? "checked" : ""}>${esc(p.n)}<small>${esc(p.e)}</small></label>`).join("")
      : `<span class="al-muted">${t("Nessun altoparlante trovato in Home Assistant.")}</span>`;
    const hint = so.players.length && !sp.players.length ? `<span class="al-muted">${t("Scegli almeno un altoparlante")}</span>` : "";
    const engines = so.tts_choices.map((e) => `<option value="${esc(e)}" ${sp.tts === e ? "selected" : ""}>${esc(e)}</option>`).join("");
    const engine = so.tts_choices.length || so.tts
      ? `<select data-al-tts aria-label="${t("Motore vocale")}"><option value="" ${sp.tts ? "" : "selected"}>${t("Automatico")}${!sp.tts && so.tts ? ` (${esc(so.tts)})` : ""}</option>${engines}</select>`
      : `<span class="al-muted">${t("Nessun motore vocale: imposta «Voce da Home Assistant» nelle opzioni dell'add-on o aggiungi un'integrazione TTS.")}</span>`;
    return head + `
      <div class="al-row"><span>${t("Altoparlanti")}</span><div class="al-phones">${players}${hint}</div></div>
      <div class="al-row"><span>${t("Motore vocale")}</span>${engine}</div>
      <div class="al-row"><span>${t("Volume (0 = lascia com'è)")}</span><input type="number" class="al-num" data-al-vol value="${sp.volume}" min="0" max="100" step="5" aria-label="${t("Volume (0 = lascia com'è)")}"></div>`;
  }

  ruleHTML(d, id, title, desc) {
    const r = d.cfg.rules[id];
    const watched = d.watched[id] || [];
    const on = watched.filter((w) => !d.cfg.exclude.includes(w.e)).length;
    const chip = (c, label, disabled) => `<button type="button" class="al-chip ${r[c] ? "on" : ""}" data-al-ch="${id}:${c}" aria-pressed="${!!r[c]}" ${disabled ? "disabled" : ""}>${label}</button>`;
    const num = (key, min, max, step = 1) => `<input type="number" class="al-num" data-al-num="${id}:${key}" value="${r[key]}" min="${min}" max="${max}" step="${step}" aria-label="${key}">`;
    const params = [];
    if (id === "power") params.push(t("Sopra {v} W", { v: num("watts", 100, 100000, 100) }));
    if (id === "night") params.push(t("Dalle {a} alle {b}", { a: `<input type="time" data-al-num="night:at" value="${r.at}">`, b: `<input type="time" data-al-num="night:until" value="${r.until}">` }));
    if (id === "battery") params.push(t("Sotto il {v}%", { v: num("percent", 1, 99) }));
    const time = (key) => `<input type="time" data-al-num="${id}:${key}" value="${r[key]}">`;
    if (id === "panels") params.push(t("Sotto il {v}% degli altri", { v: num("percent", 1, 99) }), t("Solo se gli altri fanno almeno {v} W", { v: num("floor", 5, 1000, 5) }));
    if (id === "surplus") params.push(t("Sopra {v} W", { v: num("watts", 100, 100000, 100) }));
    if (id === "appliance") params.push(t("Fermo sotto {v} W", { v: num("idle", 1, 100) }));
    if (id === "waste") params.push(t("Dalle {a} alle {b}", { a: time("at"), b: time("until") }));
    if (id === "meeting") params.push(t("{v} minuti prima", { v: num("lead", 1, 60) }));
    if (id === "mail") params.push(t("Senza risposta da {v} ore", { v: num("hours", 1, 168) }), t("Promemoria alle {a} e alle {b}", { a: time("at"), b: time("again") }));
    if ("minutes" in r) params.push(t("Dopo {v} minuti", { v: num("minutes", 0, 1440) }));
    const list = this.openList.has(id)
      ? `<div class="al-ents">${watched.map((w) => `<label class="al-check"><input type="checkbox" data-al-ent="${esc(w.e)}" ${d.cfg.exclude.includes(w.e) ? "" : "checked"}>${esc(w.n)}<small>${esc(w.e)}</small></label>`).join("") || `<span class="al-muted">${t("Nessuna entità adatta in Home Assistant")}</span>`}</div>`
      : "";
    return `<div class="al-rule ${r.on ? "" : "off"}">
      <div class="al-head">
        <button type="button" class="casa-switch ${r.on ? "on" : ""}" data-al-on="${id}" role="switch" aria-checked="${r.on}" aria-label="${esc(title())}"></button>
        <div><b>${title()}</b><small>${desc()}</small></div>
      </div>
      <div class="al-body">
        <div class="al-chips">${chip("app", t("App"))}${chip("telegram", "Telegram", !d.telegram)}${chip("ha", t("Home Assistant"))}${chip("speaker", t("Altoparlante"), !d.cfg.speaker.on)}</div>
        ${r.app && d.phones.length ? `<div class="al-params"><span>${t("Invia a")}</span>${this.devicesHTML(d, id)}</div>` : ""}
        ${params.length ? `<div class="al-params">${params.map((x) => `<span>${x}</span>`).join("")}</div>` : ""}
        ${id === "mail" ? "" : `<button type="button" class="hc-link" data-al-list="${id}" aria-expanded="${this.openList.has(id)}">${id === "power" && !watched.length ? t("Nessun sensore di potenza: sceglilo in Energia → Configura") : t("Controlla {n} di {tot}", { n: on, tot: watched.length })}</button>`}
        ${list}
      </div>
    </div>`;
  }
}
