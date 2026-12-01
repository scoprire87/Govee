/*
 * Govee Plus – segment editor card
 *
 *   type: custom:govee-plus-segment-card
 *   entity: light.striscia_salotto
 *
 * Select segments (click, shift+click for a range, or drag), pick a color and
 * brightness, apply. Includes gradient, effect picker and "save as effect".
 */
const STYLE = `
  :host { display:block; }
  ha-card { padding:16px; }
  .header { display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:12px; }
  .title { font-size:1.15em; font-weight:500; }
  .muted { color: var(--secondary-text-color); font-size:.9em; }
  .strip { display:grid; grid-template-columns: repeat(auto-fill, minmax(34px, 1fr)); gap:6px; user-select:none; touch-action:none; }
  .seg { height:40px; border-radius:8px; border:2px solid var(--divider-color); cursor:pointer; position:relative;
         display:flex; align-items:flex-end; justify-content:center; font-size:.7em; color:#fff; text-shadow:0 0 3px #000; box-sizing:border-box; }
  .seg.unknown { background: repeating-linear-gradient(45deg, #444, #444 4px, #555 4px, #555 8px); }
  .seg.sel { border-color: var(--primary-color); box-shadow: 0 0 0 2px var(--primary-color); }
  .row { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-top:12px; }
  .row label { min-width:90px; }
  input[type=color] { width:48px; height:36px; border:none; padding:0; background:none; cursor:pointer; }
  input[type=range] { flex:1; min-width:120px; }
  button { background: var(--primary-color); color: var(--text-primary-color, #fff); border:none; border-radius:8px;
           padding:8px 12px; cursor:pointer; font-size:.9em; }
  button.flat { background: var(--secondary-background-color); color: var(--primary-text-color); }
  select, input[type=text] { flex:1; min-width:140px; padding:7px; border-radius:8px; border:1px solid var(--divider-color);
           background: var(--card-background-color); color: var(--primary-text-color); }
  .swatches { display:flex; gap:6px; flex-wrap:wrap; }
  .sw { width:26px; height:26px; border-radius:50%; cursor:pointer; border:2px solid var(--divider-color); }
  .err { color: var(--error-color); margin-top:8px; }
  .warn { color: var(--warning-color, #e69500); margin-top:8px; font-size:.9em; }
`;

const PRESETS = ["#ff0000", "#ff7f00", "#ffd000", "#00ff00", "#00ffd0", "#0080ff", "#0000ff", "#8000ff", "#ff00c8", "#ffffff"];

class GoveePlusSegmentCard extends HTMLElement {
  setConfig(config) {
    if (!config || !config.entity) throw new Error("Set 'entity' to a Govee Plus light");
    this._config = config;
    this._selected = new Set();
    this._color = "#ff0000";
    this._color2 = "#0000ff";
    this._bri = 100;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._built = false;
  }

  set hass(hass) {
    this._hass = hass;
    const st = hass.states[this._config.entity];
    const at = st ? st.attributes : {};
    const key = st ? JSON.stringify([st.state, at.segment_colors, at.effect, at.effect_list, at.lan_ip, at.cloud_rate_limited_for]) : "none";
    if (key === this._lastKey && this._built) return;
    this._lastKey = key;
    this._render();
  }

  getCardSize() { return 5; }
  static getStubConfig(hass) {
    const ent = Object.keys(hass.states).find((e) => e.startsWith("light.") && hass.states[e].attributes.segment_count > 0);
    return { entity: ent || "light.govee" };
  }

  _stateObj() { return this._hass && this._hass.states[this._config.entity]; }

  _call(service, data) {
    this._error = "";
    return this._hass
      .callService("govee_plus", service, data, { entity_id: this._config.entity })
      .catch((e) => { this._error = e.message || String(e); this._render(true); });
  }

  _hexToRgb(hex) {
    const h = hex.replace("#", "");
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }

  _segmentsSpec() {
    return [...this._selected].sort((a, b) => a - b).join(",");
  }

  _render(force) {
    const root = this.shadowRoot;
    const st = this._stateObj();
    if (!st) {
      root.innerHTML = `<style>${STYLE}</style><ha-card><div class="err">Entity ${this._config.entity} not found</div></ha-card>`;
      return;
    }
    const a = st.attributes;
    const n = a.segment_count || 0;
    const colors = a.segment_colors || [];
    const name = this._config.name || a.friendly_name || this._config.entity;
    const effects = a.effect_list || [];
    const esc = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
    const SEP = " › ";
    const short = (e) => (e.includes(SEP) ? e.split(SEP).slice(1).join(SEP) : e);
    const groups = a.effect_categories || { Effetti: effects };
    const cats = Object.keys(groups);
    if (a.effect && a.effect.includes(SEP) && !this._categoryTouched) this._category = a.effect.split(SEP)[0];
    if (!this._category || !groups[this._category]) this._category = cats[0];
    const category = this._category;
    const segs = Array.from({ length: n }, (_, i) => {
      const c = colors[i];
      const sel = this._selected.has(i) ? " sel" : "";
      const style = c ? `background:${c}` : "";
      return `<div class="seg${c ? "" : " unknown"}${sel}" data-i="${i}" style="${style}">${i + 1}</div>`;
    }).join("");

    root.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        <div class="header">
          <div>
            <div class="title">${name}</div>
            <div class="muted">${st.state === "on" ? "On" : st.state === "off" ? "Off" : st.state}${a.effect ? " · " + a.effect : ""}${n ? ` · ${n} segmenti · ${this._selected.size} selezionati` : ""}</div>
          </div>
          <button class="flat" id="power">${st.state === "on" ? "Spegni" : "Accendi"}</button>
        </div>
        ${n ? `
        <div class="strip" id="strip">${segs}</div>
        <div class="row">
          <button class="flat" id="all">Tutti</button>
          <button class="flat" id="none">Nessuno</button>
          <button class="flat" id="invert">Inverti</button>
          <button class="flat" id="odd">Alterni</button>
        </div>
        <div class="row"><div class="swatches">${PRESETS.map((p) => `<div class="sw" data-c="${p}" style="background:${p}"></div>`).join("")}</div></div>
        <div class="row">
          <label>Colore</label><input type="color" id="color" value="${this._color}">
          <button id="apply">Applica ai selezionati</button>
        </div>
        <div class="row">
          <label>Luminosità</label><input type="range" id="bri" min="0" max="100" value="${this._bri}"><span id="briv">${this._bri}%</span>
          <button class="flat" id="applybri">Applica</button>
        </div>
        <div class="row">
          <label>Sfumatura</label><input type="color" id="g1" value="${this._color}"><input type="color" id="g2" value="${this._color2}">
          <button class="flat" id="grad">Applica sfumatura</button>
        </div>
        <div class="row">
          <input type="text" id="ename" placeholder="Nome nuovo effetto">
          <button class="flat" id="save">Salva come effetto</button>
        </div>` : `<div class="muted">Questo dispositivo non ha segmenti indirizzabili.</div>`}
        <div class="row">
          <select id="category">${cats.map((c) => `<option value="${esc(c)}" ${c === category ? "selected" : ""}>${esc(c)} (${groups[c].length})</option>`).join("")}</select>
        </div>
        <div class="row">
          <select id="effect"><option value="">— Effetto —</option>${(groups[category] || [])
            .map((e) => `<option value="${esc(e)}" ${e === a.effect ? "selected" : ""}>${esc(short(e))}</option>`).join("")}</select>
          <button class="flat" id="stop">Stop</button>
        </div>
        ${a.cloud_rate_limited_for > 0 ? `<div class="warn">Il cloud Govee sta rifiutando le richieste: riprova tra ${a.cloud_rate_limited_for} s.</div>` : ""}
        ${!a.lan_ip ? `<div class="warn">Controllo LAN non attivo: gli effetti animati non sono disponibili e i comandi passano dal cloud (lento, con limiti).</div>` : ""}
        ${this._error ? `<div class="err">${this._error}</div>` : ""}
      </ha-card>`;
    this._built = true;
    this._bind(n);
  }

  _bind(n) {
    const $ = (id) => this.shadowRoot.getElementById(id);
    $("power").onclick = () =>
      this._hass.callService("light", this._stateObj().state === "on" ? "turn_off" : "turn_on", { entity_id: this._config.entity });
    $("effect").onchange = (e) => {
      if (e.target.value) this._call("play_effect", { name: e.target.value });
    };
    $("stop").onclick = () => this._call("stop_effect", {});
    $("category").onchange = (e) => { this._category = e.target.value; this._categoryTouched = true; this._render(true); };
    if (!n) return;

    const strip = $("strip");
    let dragging = false, dragMode = true, last = null;
    const segAt = (ev) => {
      const el = (ev.composedPath ? ev.composedPath()[0] : ev.target);
      const target = this.shadowRoot.elementFromPoint ? this.shadowRoot.elementFromPoint(ev.clientX, ev.clientY) : el;
      const seg = (target && target.closest && target.closest(".seg")) || (el.closest && el.closest(".seg"));
      return seg ? Number(seg.dataset.i) : null;
    };
    const paint = () => strip.querySelectorAll(".seg").forEach((s) => s.classList.toggle("sel", this._selected.has(Number(s.dataset.i))));
    strip.onpointerdown = (ev) => {
      const i = segAt(ev);
      if (i === null) return;
      if (ev.shiftKey && last !== null) {
        const [a, b] = [Math.min(last, i), Math.max(last, i)];
        for (let k = a; k <= b; k++) this._selected.add(k);
      } else {
        dragMode = !this._selected.has(i);
        dragMode ? this._selected.add(i) : this._selected.delete(i);
        dragging = true;
      }
      last = i;
      paint();
    };
    strip.onpointermove = (ev) => {
      if (!dragging) return;
      const i = segAt(ev);
      if (i === null) return;
      dragMode ? this._selected.add(i) : this._selected.delete(i);
      paint();
    };
    const stopDrag = () => { if (dragging) { dragging = false; this._render(true); } };
    strip.onpointerup = stopDrag;
    strip.onpointerleave = stopDrag;

    $("all").onclick = () => { for (let i = 0; i < n; i++) this._selected.add(i); this._render(true); };
    $("none").onclick = () => { this._selected.clear(); this._render(true); };
    $("invert").onclick = () => {
      for (let i = 0; i < n; i++) this._selected.has(i) ? this._selected.delete(i) : this._selected.add(i);
      this._render(true);
    };
    $("odd").onclick = () => { this._selected.clear(); for (let i = 0; i < n; i += 2) this._selected.add(i); this._render(true); };
    this.shadowRoot.querySelectorAll(".sw").forEach((sw) => (sw.onclick = () => { this._color = sw.dataset.c; $("color").value = this._color; }));
    $("color").oninput = (e) => (this._color = e.target.value);
    $("bri").oninput = (e) => { this._bri = Number(e.target.value); $("briv").textContent = this._bri + "%"; };
    $("g1").oninput = (e) => (this._color = e.target.value);
    $("g2").oninput = (e) => (this._color2 = e.target.value);

    const needSel = () => {
      if (!this._selected.size) { this._error = "Seleziona almeno un segmento"; this._render(true); return false; }
      return true;
    };
    $("apply").onclick = () => needSel() && this._call("set_segment_color", { segments: this._segmentsSpec(), rgb_color: this._hexToRgb(this._color) });
    $("applybri").onclick = () => needSel() && this._call("set_segment_color", { segments: this._segmentsSpec(), brightness: this._bri });
    $("grad").onclick = () => {
      const sel = [...this._selected].sort((a, b) => a - b);
      if (!sel.length || sel.length === n) {
        this._call("set_segment_colors", { colors: [this._hexToRgb(this._color), this._hexToRgb(this._color2)], mode: "gradient" });
        return;
      }
      // gradient only across the selected segments
      const c1 = this._hexToRgb(this._color), c2 = this._hexToRgb(this._color2);
      const colors = Array(n).fill(null);
      sel.forEach((idx, k) => {
        const f = sel.length > 1 ? k / (sel.length - 1) : 0;
        colors[idx] = c1.map((v, j) => Math.round(v + (c2[j] - v) * f));
      });
      this._call("set_segment_colors", { colors, mode: "exact" });
    };
    $("save").onclick = () => {
      const name = $("ename").value.trim();
      if (!name) { this._error = "Scrivi un nome per l'effetto"; this._render(true); return; }
      this._call("save_segments_as_effect", { name });
    };
  }
}

if (!customElements.get("govee-plus-segment-card")) {
  customElements.define("govee-plus-segment-card", GoveePlusSegmentCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "govee-plus-segment-card",
    name: "Govee Plus – Segmenti",
    description: "Colora i singoli segmenti di una luce Govee come nell'app Govee Home",
    preview: false,
  });
}
