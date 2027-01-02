/*
 * Regenradar (DWD) – Dashboard-Karte.
 *
 *   type: custom:regenradar-card
 *   entity: image.regenradar_gesamtbild
 *
 * Legt die drei Ebenen der Integration übereinander: Karte (unten.svg) und Orte
 * (oben.svg) ändern sich nur mit den Optionen und werden per ETag nur einmal
 * übertragen, die Regenebene wird bei jedem neuen DWD-Produkt neu geladen.
 * Mit dem Farbschema „Automatisch“ folgt das Bild dem hellen/dunklen HA-Design
 * (Adressfragment #light bzw. #dark).
 */
const TEXT = {
  de: {
    name: "Regenradar (DWD)",
    description: "Animiertes Regenradar der Integration Regenradar (DWD)",
    noEntity: "Bitte eine Entität der Integration Regenradar (DWD) wählen.",
    missing: (id) => `Entität ${id} nicht gefunden.`,
    wrong: "Bitte die Entität „Gesamtbild“ der Integration Regenradar (DWD) wählen.",
    waiting: "Warte auf Radardaten …",
  },
  en: {
    name: "Rain radar (DWD)",
    description: "Animated rain radar of the Regenradar (DWD) integration",
    noEntity: "Please choose an entity of the Regenradar (DWD) integration.",
    missing: (id) => `Entity ${id} not found.`,
    wrong: "Please choose the “Complete image” entity of the Regenradar (DWD) integration.",
    waiting: "Waiting for radar data …",
  },
};

function text(hass) {
  const lang = (hass && hass.language) || navigator.language || "de";
  return lang.toLowerCase().startsWith("de") ? TEXT.de : TEXT.en;
}

class RegenradarCard extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [
        { name: "entity", required: true, selector: { entity: { domain: "image", integration: "regenradar" } } },
      ],
    };
  }

  static getStubConfig(hass) {
    const id = Object.keys(hass.states).find(
      (e) => e.startsWith("image.") && hass.states[e].attributes.url_regen,
    );
    return { entity: id || "" };
  }

  setConfig(config) {
    if (!config || typeof config !== "object") throw new Error("Ungültige Konfiguration");
    this._config = { ...config };
    this._build();
    this._update();
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  getCardSize() {
    return 8;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 4 };
  }

  _build() {
    if (this._els) return;
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        ha-card { overflow: hidden; }
        .stack { position: relative; line-height: 0; }
        .stack img { display: block; width: 100%; height: auto; }
        .stack img.over { position: absolute; inset: 0; height: 100%; }
        .msg { padding: 16px; }
        [hidden] { display: none !important; }
      </style>
      <ha-card>
        <div class="stack" hidden>
          <img class="unten" alt="">
          <img class="over regen" alt="">
          <img class="over oben" alt="">
        </div>
        <div class="msg" hidden></div>
      </ha-card>`;
    this._els = {
      stack: root.querySelector(".stack"),
      unten: root.querySelector(".unten"),
      regen: root.querySelector(".regen"),
      oben: root.querySelector(".oben"),
      msg: root.querySelector(".msg"),
    };
    this._src = {};
  }

  _message(msg) {
    this._els.stack.hidden = true;
    this._els.msg.hidden = false;
    this._els.msg.textContent = msg;
  }

  _set(key, url, preload) {
    if (this._src[key] === url) return;
    this._src[key] = url;
    const img = this._els[key];
    if (!preload || !img.getAttribute("src")) {
      img.src = url;
      return;
    }
    // Neue Regenebene erst vollständig laden, dann tauschen -> kein Flackern
    const next = new Image();
    next.onload = () => {
      if (this._src[key] === url) img.src = url;
    };
    next.src = url;
  }

  _update() {
    if (!this._els || !this._config || !this._hass) return;
    const t = text(this._hass);
    this._els.regen.alt = t.name;
    const id = this._config.entity;
    if (!id) return this._message(t.noEntity);
    const state = this._hass.states[id];
    if (!state) return this._message(t.missing(id));
    const a = state.attributes;
    if (!a.url_unten || !a.url_regen || !a.url_oben) return this._message(t.wrong);
    if (!a.produktzeit) return this._message(t.waiting);

    const themes = this._hass.themes;
    const frag = themes && themes.darkMode ? "#dark" : "#light";
    this._set("unten", a.url_unten + frag, false);
    this._set("oben", a.url_oben + frag, false);
    this._set("regen", `${a.url_regen}?v=${encodeURIComponent(a.produktzeit)}${frag}`, true);
    this._els.msg.hidden = true;
    this._els.stack.hidden = false;
  }
}

if (!customElements.get("regenradar-card")) {
  customElements.define("regenradar-card", RegenradarCard);
  const t = text(null);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "regenradar-card",
    name: t.name,
    description: t.description,
    preview: true,
    documentationURL: "https://github.com/tck/ha-regenradar#dashboard",
  });
}
