/**
 * Coffee Tracker frontend module.
 *
 * Ships six custom elements:
 *   - <coffee-tracker-card>            four statistics views for the ledger
 *   - <coffee-tracker-card-editor>     the visual editor for the card
 *   - <coffee-tracker-add-beans-card>  a field and button that add a bean type
 *   - <coffee-tracker-shots-card>      the shot history, with a bean drop-down per shot
 *   - <coffee-tracker-log-card>        a Log Cup tile that sends the browser's time zone
 *   - ll-strategy-dashboard-coffee-tracker  the generated dashboard
 *
 * Hand-written plain ES2020: no build step, no imports, no dependencies.
 */
(() => {
  const VERSION = "0.2.2";

  if (customElements.get('coffee-tracker-card')) return;

  const GREENS = ['#9be9a8', '#40c463', '#30a14e', '#216e39'];
  const EMPTY = 'rgba(128,128,128,0.16)';
  const PALETTE = ['#a9714b', '#6f4e37', '#c89f6d', '#8d6e63', '#4e342e', '#b08968'];
  const HOUR = 3600000;
  const DAY = 86400000;
  const REFRESH_MS = 5 * 60 * 1000;
  const LEDGER_EVENT = 'coffee-tracker-ledger-edited';
  const VIEWS = ['calendar', 'weekday', 'hourly', 'beans'];

  /* ------------------------------------------------------------------ card */

  class CoffeeTrackerCard extends HTMLElement {
    static getStubConfig() {
      return { entity: 'sensor.coffee_cups_total', view: 'calendar' };
    }

    static getConfigElement() {
      return document.createElement('coffee-tracker-card-editor');
    }

    setConfig(config) {
      if (!config.entity) throw new Error('Please define an entity');
      const view = config.view || 'calendar';
      if (VIEWS.indexOf(view) < 0) {
        throw new Error("view must be one of: calendar, weekday, hourly, beans");
      }
      const sh = config.start_hour === undefined ? 0 : config.start_hour;
      const eh = config.end_hour === undefined ? 23 : config.end_hour;
      if (!Number.isInteger(sh) || !Number.isInteger(eh) || sh < 0 || sh > 23 || eh < 0 || eh > 23) {
        throw new Error('start_hour and end_hour must be integers between 0 (12-1am) and 23 (11pm-midnight)');
      }
      if (sh > eh) throw new Error('start_hour must not be greater than end_hour');
      this._startHour = sh;
      this._endHour = eh;
      this._config = config;
      this._view = view;
      this._fetchedAt = 0;
      if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
    }

    connectedCallback() {
      this._visHandler = () => {
        if (!document.hidden && this._hass && this._config && Date.now() - this._fetchedAt > 60 * 1000) {
          this._fetch();
        }
      };
      document.addEventListener('visibilitychange', this._visHandler);
      // Retagging or re-timing a shot does not change any entity state.
      this._ledgerHandler = () => { if (this._hass && this._config) this._fetch(); };
      window.addEventListener(LEDGER_EVENT, this._ledgerHandler);
    }

    disconnectedCallback() {
      if (this._visHandler) document.removeEventListener('visibilitychange', this._visHandler);
      window.removeEventListener(LEDGER_EVENT, this._ledgerHandler);
    }

    set hass(hass) {
      this._hass = hass;
      if (!this._config) return;
      const ledger = this._ledgerId();
      if (ledger) {
        const st = hass.states[ledger];
        const s = st ? st.state : null;
        if (this._todoState !== undefined && s !== this._todoState) this._fetchedAt = 0;
        this._todoState = s;
      }
      if (Date.now() - this._fetchedAt > REFRESH_MS) this._fetch();
    }

    getCardSize() { return this._view === 'calendar' ? 4 : 3; }

    _ts(v) { return typeof v === 'number' ? v : Date.parse(v); }

    /** The shot ledger: the entity itself for beans, else its device's to-do list. */
    _ledgerId() {
      if (this._view === 'beans') return this._config.entity;
      const entities = (this._hass && this._hass.entities) || {};
      const own = entities[this._config.entity];
      if (!own || !own.device_id) return null;
      const hit = Object.values(entities).find((e) =>
        e.device_id === own.device_id &&
        e.platform === 'coffee_tracker' &&
        String(e.entity_id).indexOf('todo.') === 0);
      return hit ? hit.entity_id : null;
    }

    async _ledgerItems(entityId) {
      const resp = await this._hass.callWS({
        type: 'call_service',
        domain: 'todo',
        service: 'get_items',
        target: { entity_id: entityId },
        return_response: true,
      });
      const r = resp && resp.response;
      return (r && r[entityId] && r[entityId].items) || [];
    }

    _dayKey(y, m, d) { return y * 10000 + m * 100 + d; }

    /** Dates in the calendar grid are plain local dates; months are 1-based here. */
    _dateKey(d) { return this._dayKey(d.getFullYear(), d.getMonth() + 1, d.getDate()); }

    _point(y, m, d, hour, cups) {
      return {
        day: this._dayKey(y, m, d),
        weekday: (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7,
        hour: hour,
        cups: cups,
      };
    }

    /**
     * A shot, at the clock time where it was logged. The timestamp carries that
     * place's UTC offset, so its written date and hour are used as they stand:
     * going through Date would convert them to the viewer's time zone.
     */
    _shotPoint(due) {
      const m = /^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):/.exec(String(due || ''));
      return m ? this._point(+m[1], +m[2], +m[3], +m[4], 1) : null;
    }

    /** Statistics rows carry no place, so they are read in the server's zone. */
    _statPoints(rows) {
      const tz = this._hass.config && this._hass.config.time_zone;
      const fmt = new Intl.DateTimeFormat('en-US', {
        timeZone: tz || undefined, hourCycle: 'h23',
        year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric',
      });
      const out = [];
      for (const r of rows) {
        const cups = Math.max(0, r.change || 0);
        if (!cups) continue;
        const p = {};
        for (const part of fmt.formatToParts(new Date(this._ts(r.start)))) p[part.type] = +part.value;
        out.push(this._point(p.year, p.month, p.day, p.hour, cups));
      }
      return out;
    }

    _esc(s) {
      return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    _lang() {
      return (this._hass && this._hass.locale && this._hass.locale.language) || 'en';
    }

    _wdNames(style) {
      const f = new Intl.DateTimeFormat(this._lang(), { weekday: style || 'short', timeZone: 'UTC' });
      const names = [];
      for (let i = 0; i < 7; i++) names.push(f.format(new Date(Date.UTC(2024, 0, 1 + i, 12))));
      return names;
    }

    _hourLabel(h, compact) {
      const suffix = h < 12 ? (compact ? 'a' : 'am') : (compact ? 'p' : 'pm');
      const num = h < 12 ? h : (h === 12 ? 12 : h - 12);
      return num + suffix;
    }

    _cups(v) {
      const rv = Math.round(v);
      return rv + (rv === 1 ? ' cup' : ' cups');
    }

    /** Cups, plus their share of all the cups the view counted. */
    _cupsShare(v, total) {
      if (!(total > 0)) return this._cups(v);
      const pct = new Intl.NumberFormat(this._lang(), { style: 'percent', maximumFractionDigits: 1 });
      return this._cups(v) + ' (' + pct.format(v / total) + ')';
    }

    async _fetch() {
      this._fetchedAt = Date.now();
      if (this._view === 'beans') {
        try {
          this._rows = await this._ledgerItems(this._config.entity);
          this._renderBeans();
        } catch (e) {
          this._shell('<div class="msg">Shot ledger unavailable (' + this._config.entity + '): ' + (e && e.message ? e.message : e) + '</div>');
        }
        return;
      }
      const start = new Date();
      start.setHours(0, 0, 0, 0);
      if (this._view === 'calendar') {
        start.setMonth(start.getMonth() - (this._config.months || 12));
        start.setDate(start.getDate() + 1);
        start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
      } else {
        start.setDate(start.getDate() - (this._config.days || 365));
      }
      try {
        const ledger = this._ledgerId();
        const dues = ledger
          ? (await this._ledgerItems(ledger)).map((it) => it && it.due).filter((due) => this._shotPoint(due))
          : [];
        let points = dues.map((due) => this._shotPoint(due));
        // Statistics fill in only the history from before the ledger's first shot.
        const first = dues.reduce((min, due) => Math.min(min, Date.parse(due)), Infinity);
        const end = first === Infinity ? null : Math.floor(first / HOUR) * HOUR;
        if (end === null || end > start.getTime()) {
          const query = {
            type: 'recorder/statistics_during_period',
            start_time: start.toISOString(),
            statistic_ids: [this._config.entity],
            period: 'hour',
            types: ['change'],
          };
          if (end !== null) query.end_time = new Date(end).toISOString();
          const resp = await this._hass.callWS(query);
          points = points.concat(this._statPoints((resp && resp[this._config.entity]) || []));
        }
        const from = this._dateKey(start);
        this._points = points.filter((pt) => pt.day >= from);
        this._start = start;
        this._render();
      } catch (e) {
        this._shell('<div class="msg">Statistics unavailable for ' + this._config.entity + ': ' + (e && e.message ? e.message : e) + '</div>');
      }
    }

    _render() {
      if (this._view === 'calendar') this._renderCalendar();
      else if (this._view === 'weekday') this._renderWeekday();
      else if (this._view === 'hourly') this._renderHourly();
      else this._renderBeans();
    }

    _shell(body) {
      const title = this._config.title ? '<h1 class="card-header">' + this._esc(this._config.title) + '</h1>' : '';
      this.shadowRoot.innerHTML =
        '<style>' +
        ':host{display:block}' +
        'ha-card{position:relative;padding:4px 16px 16px}' +
        '.card-header{font-size:1.25rem;font-weight:400;line-height:1.6;padding:12px 0 8px;margin:0;color:var(--primary-text-color)}' +
        '.wrap{padding-bottom:4px}' +
        '.hscroll{overflow-x:auto}' +
        'svg{display:block}' +
        'text{fill:var(--secondary-text-color);font-family:inherit}' +
        '.cnt{fill:var(--primary-text-color);font-weight:500}' +
        '.msg{color:var(--secondary-text-color);padding:12px 0}' +
        '.tip{position:absolute;transform:translate(-50%,-100%);background:var(--secondary-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color);border-radius:6px;padding:3px 8px;font-size:11px;white-space:nowrap;pointer-events:none;box-shadow:0 2px 6px rgba(0,0,0,0.25);z-index:2}' +
        '</style>' +
        '<ha-card>' + title + body + '<div class="tip" hidden></div></ha-card>';
      this._attachTips();
    }

    _attachTips() {
      const sc = this.shadowRoot.querySelector('.wrap');
      const tip = this.shadowRoot.querySelector('.tip');
      const card = this.shadowRoot.querySelector('ha-card');
      if (!sc || !tip || !card) return;
      const show = (e) => {
        const t = e.target && e.target.closest ? e.target.closest('[data-tip]') : null;
        if (!t) { tip.hidden = true; return; }
        tip.textContent = t.getAttribute('data-tip');
        tip.hidden = false;
        const cr = card.getBoundingClientRect();
        const r = t.getBoundingClientRect();
        let x = r.left - cr.left + r.width / 2;
        const half = tip.offsetWidth / 2;
        x = Math.max(half, Math.min(x, cr.width - half));
        tip.style.left = x + 'px';
        tip.style.top = (r.top - cr.top - 6) + 'px';
      };
      sc.addEventListener('pointerover', show);
      sc.addEventListener('pointerdown', show);
      sc.addEventListener('pointerleave', () => { tip.hidden = true; });
    }

    _renderBeans() {
      const counts = new Map();
      for (const it of this._rows || []) {
        const name = ((it && it.summary) || 'Unknown').trim() || 'Unknown';
        counts.set(name, (counts.get(name) || 0) + 1);
      }
      const entries = Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
      if (!entries.length) {
        this._shell('<div class="msg">No shots logged yet</div>');
        return;
      }
      const W = 400, rowH = 34, top = 6, left = 4, nameW = 140, countW = 34;
      const barMax = W - nameW - countW - left * 2;
      const vmax = entries[0][1];
      const H = top * 2 + entries.length * rowH;
      let out = '';
      entries.forEach((en, i) => {
        const name = en[0], v = en[1];
        const y = top + i * rowH;
        const bw = Math.max(4, Math.round((v / vmax) * barMax));
        const label = name.length > 18 ? name.slice(0, 17) + '…' : name;
        const color = PALETTE[i % PALETTE.length];
        out += '<text x="' + (left + nameW - 8) + '" y="' + (y + rowH / 2 + 4) + '" font-size="12" text-anchor="end">' + this._esc(label) + '</text>';
        out += '<rect x="' + (left + nameW) + '" y="' + (y + rowH / 2 - 9) + '" width="' + bw + '" height="18" rx="4" fill="' + color + '"></rect>';
        out += '<text class="cnt" x="' + (left + nameW + bw + 8) + '" y="' + (y + rowH / 2 + 4) + '" font-size="12">' + Math.round(v) + '</text>';
        out += '<rect x="0" y="' + y + '" width="' + W + '" height="' + rowH + '" fill="none" pointer-events="all" data-tip="' + this._esc(name) + ': ' + this._cupsShare(v, this._rows.length) + '"></rect>';
      });
      this._shell('<div class="wrap"><svg viewBox="0 0 ' + W + ' ' + H + '" width="100%">' + out + '</svg></div>');
    }

    _renderCalendar() {
      const map = new Map();
      let max = 0;
      for (const pt of this._points) {
        const v = (map.get(pt.day) || 0) + pt.cups;
        map.set(pt.day, v);
        if (v > max) max = v;
      }
      const cell = 11, step = 14, left = 36, top = 20;
      const start = new Date(this._start);
      start.setHours(12, 0, 0, 0);
      const today = new Date();
      today.setHours(12, 0, 0, 0);
      const nDays = Math.round((today - start) / DAY) + 1;
      const nCols = Math.ceil(nDays / 7);
      const lang = this._lang();
      const monFmt = new Intl.DateTimeFormat(lang, { month: 'short' });
      const tipFmt = new Intl.DateTimeFormat(lang, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
      let cells = '', months = '', prevMonth = -1;
      for (let i = 0; i < nDays; i++) {
        const d = new Date(start.getTime() + i * DAY);
        d.setHours(12, 0, 0, 0);
        const colIdx = Math.floor(i / 7), row = i % 7;
        const x = left + colIdx * step, y = top + row * step;
        if (row === 0 && d.getMonth() !== prevMonth) {
          months += '<text x="' + x + '" y="12" font-size="10">' + monFmt.format(d) + '</text>';
          prevMonth = d.getMonth();
        }
        const v = map.get(this._dateKey(d)) || 0;
        let fill = EMPTY;
        if (v > 0 && max > 0) {
          const q = v / max;
          fill = GREENS[q >= 0.75 ? 3 : q >= 0.5 ? 2 : q >= 0.25 ? 1 : 0];
        }
        cells += '<rect x="' + x + '" y="' + y + '" width="' + cell + '" height="' + cell + '" rx="2" fill="' + fill + '" data-tip="' +
          this._cups(v) + ' · ' + tipFmt.format(d) + '"></rect>';
      }
      const wd = this._wdNames('short');
      let dayLabels = '';
      for (const row of [0, 2, 4]) {
        dayLabels += '<text x="0" y="' + (top + row * step + 9) + '" font-size="9">' + wd[row] + '</text>';
      }
      const W = left + nCols * step + 6;
      const legendY = top + 7 * step + 14;
      const cellsEnd = W - 34;
      let lx = cellsEnd - 5 * step;
      let legend = '<text x="' + (lx - 4) + '" y="' + (legendY + 9) + '" font-size="9" text-anchor="end">Less</text>';
      for (const c of [EMPTY].concat(GREENS)) {
        legend += '<rect x="' + lx + '" y="' + legendY + '" width="' + cell + '" height="' + cell + '" rx="2" fill="' + c + '"></rect>';
        lx += step;
      }
      legend += '<text x="' + (cellsEnd + 4) + '" y="' + (legendY + 9) + '" font-size="9">More</text>';
      const H = legendY + cell + 6;
      this._shell('<div class="wrap hscroll"><svg viewBox="0 0 ' + W + ' ' + H + '" width="100%" style="min-width:' + W + 'px">' + months + dayLabels + cells + legend + '</svg></div>');
      this._scrollToEnd();
    }

    _scrollToEnd() {
      const apply = () => {
        const sc = this.shadowRoot.querySelector('.hscroll');
        if (sc) sc.scrollLeft = sc.scrollWidth;
      };
      apply();
      requestAnimationFrame(apply);
      setTimeout(apply, 50);
    }

    _renderWeekday() {
      const totals = [0, 0, 0, 0, 0, 0, 0];
      for (const pt of this._points) totals[pt.weekday] += pt.cups;
      this._shell(this._bars(this._wdNames('short'), totals, this._config.color || '#a9714b'));
    }

    _renderHourly() {
      const totals = new Array(24).fill(0);
      for (const pt of this._points) totals[pt.hour] += pt.cups;
      const nShown = this._endHour - this._startHour + 1;
      const compact = nShown > 12;
      const labels = [], values = [];
      for (let h = this._startHour; h <= this._endHour; h++) {
        labels.push(this._hourLabel(h, compact));
        values.push(totals[h]);
      }
      this._shell(this._bars(labels, values, this._config.color || '#a9714b'));
    }

    _bars(labels, values, color) {
      // Not the sum of values: the hourly view can leave some hours out.
      const total = this._points.reduce((sum, pt) => sum + pt.cups, 0);
      const n = labels.length;
      const W = 620, H = 170;
      const left = 8, top = 14, bottom = 18;
      const plotH = H - top - bottom;
      const step = (W - left * 2) / n;
      const bw = step * 0.66;
      const vmax = Math.max.apply(null, values.concat([1]));
      let out = '<line x1="0" y1="' + (top + plotH) + '" x2="' + W + '" y2="' + (top + plotH) + '" stroke="var(--divider-color)" stroke-width="1"></line>';
      for (let i = 0; i < n; i++) {
        const v = values[i];
        const h = Math.round((v / vmax) * (plotH - 6));
        const cx = left + i * step + step / 2;
        const x = cx - bw / 2;
        const y = top + plotH - h;
        if (v > 0) {
          out += '<rect x="' + x.toFixed(1) + '" y="' + y + '" width="' + bw.toFixed(1) + '" height="' + Math.max(h, 2) + '" rx="3" fill="' + color + '"></rect>';
        }
        out += '<rect x="' + (left + i * step).toFixed(1) + '" y="' + top + '" width="' + step.toFixed(1) + '" height="' + plotH + '" fill="none" pointer-events="all" data-tip="' + labels[i] + ': ' + this._cupsShare(v, total) + '"></rect>';
        out += '<text x="' + cx.toFixed(1) + '" y="' + (H - 4) + '" font-size="' + (n > 10 ? 10 : 12) + '" text-anchor="middle">' + labels[i] + '</text>';
      }
      return '<div class="wrap"><svg viewBox="0 0 ' + W + ' ' + H + '" width="100%">' + out + '</svg></div>';
    }
  }

  /* -------------------------------------------------------------- log card */

  /**
   * Home Assistant's own tile for the Log Cup button, except that tapping it calls
   * coffee_tracker.log_cup with this browser's time zone. A plain button press
   * cannot say where it came from.
   */
  class CoffeeTrackerLogCard extends HTMLElement {
    static getStubConfig(hass) {
      const hit = Object.values((hass && hass.entities) || {}).find((e) =>
        e.platform === 'coffee_tracker' && /^button\..*log_cup$/.test(e.entity_id));
      return { entity: hit ? hit.entity_id : 'button.coffee_machine_log_cup' };
    }

    setConfig(config) {
      if (!config.entity) throw new Error('Please define the Log Cup button entity');
      this._config = config;
      this._applied = null;
      this.style.display = 'block';
      this.style.height = '100%';
      this._update();
    }

    set hass(hass) {
      this._hass = hass;
      this._update();
    }

    connectedCallback() {
      // A phone that has travelled resumes the same page in a new time zone.
      this._visHandler = () => { if (!document.hidden) this._update(); };
      document.addEventListener('visibilitychange', this._visHandler);
    }

    disconnectedCallback() {
      document.removeEventListener('visibilitychange', this._visHandler);
    }

    getCardSize() { return 1; }

    getGridOptions() { return { columns: 6, rows: 1, min_columns: 3 }; }

    _tileConfig(timeZone, deviceId) {
      const data = {};
      if (timeZone) data.time_zone = timeZone;
      if (deviceId) data.device_id = deviceId;
      const log = { action: 'perform-action', perform_action: 'coffee_tracker.log_cup', data: data };
      // The icon has its own action, which would otherwise press the plain button.
      return Object.assign({ color: 'brown' }, this._config, {
        type: 'tile', tap_action: log, icon_tap_action: log,
      });
    }

    _update() {
      if (!this._config || !this._hass) return;
      if (!this._helpers) {
        if (!this._loading) {
          this._loading = window.loadCardHelpers().then((helpers) => {
            this._helpers = helpers;
            this._update();
          });
        }
        return;
      }
      const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
      const entry = (this._hass.entities || {})[this._config.entity];
      const deviceId = entry && entry.device_id;
      const wanted = timeZone + '|' + deviceId;
      if (this._applied !== wanted) {
        this._applied = wanted;
        const config = this._tileConfig(timeZone, deviceId);
        if (this._tile) {
          this._tile.setConfig(config);
        } else {
          this._tile = this._helpers.createCardElement(config);
          this.replaceChildren(this._tile);
        }
      }
      this._tile.hass = this._hass;
    }
  }

  /* ------------------------------------------------------------ bean cards */

  const CONTROL_CSS =
    ':host{display:block;height:100%}' +
    'ha-card{height:100%;box-sizing:border-box;overflow:hidden;display:flex;flex-direction:column}' +
    'input,select,button{font:inherit;color:var(--primary-text-color);box-sizing:border-box}' +
    'input,select{background:var(--secondary-background-color);border:1px solid var(--divider-color);border-radius:8px;padding:0 10px;height:40px;min-width:0}' +
    'button{cursor:pointer;border:none;border-radius:8px;height:40px;padding:0 14px;background:none}' +
    'button:disabled{opacity:0.5;cursor:default}' +
    ':focus-visible{outline:2px solid var(--primary-color);outline-offset:1px}' +
    '.msg{color:var(--secondary-text-color);padding:12px 16px}';

  const el = (tag, props, children) => {
    const node = Object.assign(document.createElement(tag), props || {});
    (children || []).forEach((child) => node.appendChild(child));
    return node;
  };

  const deviceOf = (hass, entityId) => {
    const entry = ((hass && hass.entities) || {})[entityId];
    return (entry && entry.device_id) || null;
  };

  /** The coffee_tracker entity of one domain on the same device. */
  const siblingOf = (hass, entityId, domain) => {
    const device = deviceOf(hass, entityId);
    const hit = device && Object.values(hass.entities).find((e) =>
      e.device_id === device && e.platform === 'coffee_tracker' &&
      String(e.entity_id).indexOf(domain + '.') === 0);
    return hit ? hit.entity_id : null;
  };

  class CoffeeTrackerAddBeansCard extends HTMLElement {
    static getStubConfig(hass) {
      const hit = Object.values((hass && hass.entities) || {}).find((e) =>
        e.platform === 'coffee_tracker' && String(e.entity_id).indexOf('select.') === 0);
      return { entity: hit ? hit.entity_id : 'select.coffee_machine_beans' };
    }

    setConfig(config) {
      if (!config.entity) throw new Error('Please define the beans select entity');
      this._config = config;
      if (!this.shadowRoot) this._build();
    }

    set hass(hass) { this._hass = hass; }

    getCardSize() { return 1; }

    getGridOptions() { return { columns: 12, rows: 1, min_columns: 6 }; }

    _build() {
      this.attachShadow({ mode: 'open' });
      this._input = el('input', { type: 'text', name: 'beans', placeholder: 'New beans', autocomplete: 'off', enterKeyHint: 'done' });
      this._input.setAttribute('aria-label', 'New beans');
      this._button = el('button', { type: 'submit', className: 'add', textContent: 'Add beans', disabled: true });
      this._input.addEventListener('input', () => { this._button.disabled = !this._input.value.trim(); });
      const form = el('form', {}, [this._input, this._button]);
      form.addEventListener('submit', (ev) => { ev.preventDefault(); this._add(); });
      this.shadowRoot.append(
        el('style', { textContent: CONTROL_CSS +
          'form{display:flex;gap:8px;align-items:center;padding:0 10px;height:100%;min-height:56px}' +
          'input{flex:1}' +
          '.add{background:var(--primary-color);color:var(--text-primary-color,#fff);white-space:nowrap}' }),
        el('ha-card', {}, [form]));
    }

    async _add() {
      const name = this._input.value.trim();
      if (!name || !this._hass || this._busy) return;
      const data = { name: name };
      const device = deviceOf(this._hass, this._config.entity);
      if (device) data.device_id = device;
      this._busy = true;
      this._button.disabled = true;
      try {
        await this._hass.callService('coffee_tracker', 'add_bean_type', data);
        this._input.value = '';
      } catch (e) {
        // Home Assistant shows the error; keep the name so it can be retried.
      } finally {
        this._busy = false;
        this._button.disabled = !this._input.value.trim();
      }
    }
  }

  const SHOTS_PAGE = 50;

  class CoffeeTrackerShotsCard extends HTMLElement {
    static getStubConfig(hass) {
      const hit = Object.values((hass && hass.entities) || {}).find((e) =>
        e.platform === 'coffee_tracker' && String(e.entity_id).indexOf('todo.') === 0);
      return { entity: hit ? hit.entity_id : 'todo.coffee_machine_shot_log' };
    }

    setConfig(config) {
      if (!config.entity) throw new Error('Please define the shot log to-do entity');
      const moved = this._config && this._config.entity !== config.entity;
      this._config = config;
      this._limit = this._limit || SHOTS_PAGE;
      if (!this.shadowRoot) {
        this.attachShadow({ mode: 'open' });
        this._title = el('h1', { className: 'title' });
        this._list = el('div', { className: 'list' });
        this._list.addEventListener('focusout', () => {
          // Let focus settle: moving between two controls is not leaving the list.
          setTimeout(() => { if (this._stale) this._render(); }, 0);
        });
        this.shadowRoot.append(
          el('style', { textContent: CONTROL_CSS +
            '.title{font-size:1.25rem;font-weight:400;line-height:1.6;padding:16px 16px 8px;margin:0;color:var(--primary-text-color)}' +
            '.list{overflow-y:auto;flex:1;min-height:0;max-height:var(--coffee-tracker-shots-height,480px);padding:0 16px 8px}' +
            '.shot{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:8px 0;border-bottom:1px solid var(--divider-color)}' +
            '.shot:last-child{border-bottom:none}' +
            '.beans{flex:1 1 150px;text-overflow:ellipsis}' +
            '.when{flex:1 1 185px}' +
            '.del{flex:none;padding:0 8px;color:var(--secondary-text-color)}' +
            '.del.sure{color:var(--error-color)}' +
            '.more{width:100%;color:var(--primary-color)}' }),
          el('ha-card', {}, [this._title, this._list]));
      }
      this._title.textContent = config.title || '';
      this._title.hidden = !config.title;
      if (moved) {
        this._unsubscribe();
        this._subscribe();
      }
    }

    set hass(hass) {
      const reconnected = this._hass && this._hass.connection !== hass.connection;
      this._hass = hass;
      if (reconnected) this._unsubscribe();
      this._subscribe();
      const options = this._options();
      const key = JSON.stringify(options);
      if (key !== this._optionsKey) {
        this._optionsKey = key;
        this._render();
      }
    }

    connectedCallback() { this._subscribe(); }

    disconnectedCallback() { this._unsubscribe(); }

    getCardSize() { return 6; }

    getGridOptions() { return { columns: 12, rows: 6, min_columns: 6, min_rows: 3 }; }

    _options() {
      const id = siblingOf(this._hass, this._config.entity, 'select');
      const st = id && this._hass.states[id];
      return (st && st.attributes && st.attributes.options) || [];
    }

    _subscribe() {
      if (this._sub || !this._hass || !this._config || !this.isConnected) return;
      const sub = this._hass.connection.subscribeMessage(
        (msg) => {
          if (this._sub !== sub) return;
          this._items = msg.items || [];
          this._render();
        },
        { type: 'todo/item/subscribe', entity_id: this._config.entity });
      this._sub = sub;
      sub.catch((e) => {
        if (this._sub !== sub) return;
        this._items = null;
        this._list.replaceChildren(el('div', {
          className: 'msg',
          textContent: 'Shot history unavailable: ' + ((e && e.message) || e),
        }));
      });
    }

    _unsubscribe() {
      const sub = this._sub;
      this._sub = null;
      if (sub) sub.then((unsub) => unsub()).catch(() => {});
    }

    _render() {
      if (!this._items || !this._hass) return;
      const active = this.shadowRoot.activeElement;
      if (active && active.matches('select,input')) {
        // Rebuilding would close the picker being used; focusout catches up.
        this._stale = true;
        return;
      }
      this._stale = false;
      if (!this._items.length) {
        this._list.replaceChildren(el('div', { className: 'msg', textContent: 'No shots logged yet' }));
        return;
      }
      const options = this._options();
      const top = this._list.scrollTop;
      const rows = this._items.slice(0, this._limit).map((item) => this._row(item, options));
      if (this._items.length > this._limit) {
        const more = el('button', { type: 'button', className: 'more', textContent: 'Show older shots' });
        more.addEventListener('click', () => { this._limit += SHOTS_PAGE; this._render(); });
        rows.push(more);
      }
      this._list.replaceChildren(...rows);
      this._list.scrollTop = top;
    }

    _row(item, options) {
      const beans = el('select', { className: 'beans' });
      beans.setAttribute('aria-label', 'Beans');
      // A shot may carry beans that have since been removed from the list.
      const names = options.indexOf(item.summary) < 0 ? [item.summary].concat(options) : options;
      names.forEach((name) => beans.appendChild(el('option', { value: name, textContent: name })));
      beans.value = item.summary;
      beans.addEventListener('change', () => {
        const rename = beans.value;
        beans.blur();
        if (rename !== item.summary) this._call('update_item', { item: item.uid, rename: rename });
      });

      // The time as written, so a shot logged abroad shows its own local time.
      const wall = String(item.due || '').slice(0, 16);
      const when = el('input', { type: 'datetime-local', className: 'when', value: wall, required: true });
      when.setAttribute('aria-label', 'Logged at');
      when.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') when.blur(); });
      // Not on change, which fires for every digit typed.
      when.addEventListener('blur', () => {
        const value = when.value.slice(0, 16);
        if (!value) when.value = wall;
        else if (value !== wall) this._call('update_item', { item: item.uid, due_datetime: this._due(item.due, value) });
      });

      const del = el('button', { type: 'button', className: 'del', title: 'Delete shot' }, [el('ha-icon', { icon: 'mdi:delete-outline' })]);
      del.setAttribute('aria-label', 'Delete shot');
      del.addEventListener('click', () => {
        if (del.classList.contains('sure')) {
          del.disabled = true;
          this._call('remove_item', { item: [item.uid] });
          return;
        }
        del.classList.add('sure');
        del.textContent = 'Delete?';
        del.setAttribute('aria-label', 'Confirm delete');
        setTimeout(() => { if (del.isConnected && !del.disabled) del.replaceWith(this._row(item, options).lastChild); }, 4000);
      });
      return el('div', { className: 'shot' }, [beans, when, del]);
    }

    /**
     * A corrected time at the place the shot was logged. Shots from Home
     * Assistant's own zone are sent without an offset, so the server applies the
     * right one for the new date.
     */
    _due(due, wall) {
      const tz = (this._hass.config && this._hass.config.time_zone) || undefined;
      const parts = {};
      new Intl.DateTimeFormat('en-US', {
        timeZone: tz, hourCycle: 'h23', year: 'numeric', month: '2-digit',
        day: '2-digit', hour: '2-digit', minute: '2-digit',
      }).formatToParts(new Date(due)).forEach((p) => { parts[p.type] = p.value; });
      const home = parts.year + '-' + parts.month + '-' + parts.day + 'T' + parts.hour + ':' + parts.minute;
      const offset = /(Z|[+-]\d\d:\d\d)$/.exec(due);
      return wall + ':00' + (home === due.slice(0, 16) || !offset ? '' : offset[1]);
    }

    async _call(service, data) {
      try {
        await this._hass.callService('todo', service, data, { entity_id: this._config.entity });
        window.dispatchEvent(new CustomEvent(LEDGER_EVENT));
      } catch (e) {
        // Home Assistant shows the error; put the stored values back.
        this._render();
      }
    }
  }

  /* ---------------------------------------------------------------- editor */

  const EDITOR_SCHEMA = [
    { name: 'entity', selector: { entity: {} } },
    { name: 'view', selector: { select: { options: VIEWS, mode: 'dropdown' } } },
    { name: 'title', selector: { text: {} } },
    { name: 'months', selector: { number: { min: 1, max: 60, mode: 'box' } } },
    { name: 'days', selector: { number: { min: 1, max: 3650, mode: 'box' } } },
    { name: 'start_hour', selector: { number: { min: 0, max: 23, mode: 'box' } } },
    { name: 'end_hour', selector: { number: { min: 0, max: 23, mode: 'box' } } },
    { name: 'color', selector: { text: {} } },
  ];

  const EDITOR_LABELS = {
    entity: 'Entity',
    view: 'View',
    title: 'Title',
    months: 'Calendar months',
    days: 'Days of history',
    start_hour: 'First hour shown',
    end_hour: 'Last hour shown',
    color: 'Bar colour',
  };

  class CoffeeTrackerCardEditor extends HTMLElement {
    setConfig(config) {
      this._config = Object.assign({}, config);
      this._render();
    }

    set hass(hass) {
      this._hass = hass;
      if (this._form) this._form.hass = hass;
    }

    _render() {
      if (this._form) {
        this._form.data = this._config;
        return;
      }
      this.innerHTML = '';
      if (!customElements.get('ha-form')) {
        // Degrade gracefully rather than throwing inside the card editor.
        this.innerHTML =
          '<div style="padding:16px;color:var(--secondary-text-color)">' +
          'The visual editor is unavailable in this Home Assistant frontend. ' +
          'Please configure this card in YAML mode.</div>';
        return;
      }
      const form = document.createElement('ha-form');
      form.schema = EDITOR_SCHEMA;
      form.data = this._config;
      form.computeLabel = (schema) => EDITOR_LABELS[schema.name] || schema.name;
      if (this._hass) form.hass = this._hass;
      form.addEventListener('value-changed', (ev) => {
        this._config = ev.detail.value;
        this.dispatchEvent(new CustomEvent('config-changed', {
          detail: { config: this._config },
          bubbles: true,
          composed: true,
        }));
      });
      this.appendChild(form);
      this._form = form;
    }
  }

  /* -------------------------------------------------------------- strategy */

  const MAINTENANCE = [
    { type: 'filter', slug: 'filter_change', label: 'Water Filter', icon: 'mdi:air-filter', color: 'green', last: 'Last Changed', button: 'Log Filter Change', confirm: 'Log a water filter change now? This resets its cups/days counters.' },
    { type: 'clean', slug: 'clean', label: 'Cleaning', icon: 'mdi:spray-bottle', color: 'blue', last: 'Last Cleaned', button: 'Log Clean', confirm: 'Log a cleaning cycle now? This resets its cups/days counters.' },
    { type: 'descale', slug: 'descale', label: 'Descaling', icon: 'mdi:water-remove', color: 'orange', last: 'Last Descaled', button: 'Log Descale', confirm: 'Log a descale cycle now? This resets its cups/days counters.' },
  ];

  const tile = (entity, name, extra) => Object.assign(
    { type: 'tile', entity: entity, name: name },
    extra || {}
  );

  const missingCard = (heading, keys) => ({
    type: 'markdown',
    content:
      '### ' + heading + ' unavailable\n\n' +
      'Coffee Tracker could not find these entities on this device:\n\n' +
      keys.map((k) => '- `' + k + '`').join('\n') +
      '\n\nThey may be disabled or hidden in the entity registry.',
  });

  class CoffeeTrackerDashboardStrategy extends HTMLElement {
    static async generate(config, hass) {
      const cfg = config || {};
      const devices = CoffeeTrackerDashboardStrategy._devices(cfg, hass);
      if (!devices.length) {
        return {
          title: 'Coffee Tracker',
          views: [{
            title: 'Coffee Tracker',
            path: 'overview',
            cards: [{
              type: 'markdown',
              content:
                '### No coffee machines found\n\n' +
                'Add a Coffee Tracker config entry under **Settings > Devices & ' +
                'services**, then reload this dashboard.',
            }],
          }],
        };
      }
      return {
        title: 'Coffee Tracker',
        views: devices.map((device) =>
          CoffeeTrackerDashboardStrategy._view(device, hass)
        ),
      };
    }

    static _devices(cfg, hass) {
      const devices = Object.values((hass && hass.devices) || {});
      const entities = Object.values((hass && hass.entities) || {});
      let kept;
      if (cfg.entry_id) {
        kept = devices.filter(
          (d) => (d.config_entries || []).indexOf(cfg.entry_id) >= 0
        );
      } else {
        const owned = new Set(
          entities
            .filter((e) => e.platform === 'coffee_tracker' && e.device_id)
            .map((e) => e.device_id)
        );
        kept = devices.filter((d) => owned.has(d.id));
      }
      return kept.sort((a, b) =>
        String(a.name_by_user || a.name || '').localeCompare(
          String(b.name_by_user || b.name || '')
        )
      );
    }

    /** Index a device's entities by translation key, with an id-suffix fallback. */
    static _index(device, hass) {
      const entities = Object.values((hass && hass.entities) || {}).filter(
        (e) => e.device_id === device.id && e.platform === 'coffee_tracker'
      );
      return (domain, key) => {
        let hit = entities.find(
          (e) =>
            (e.translation_key || e.tk) === key &&
            String(e.entity_id).indexOf(domain + '.') === 0
        );
        if (!hit) {
          hit = entities.find(
            (e) =>
              String(e.entity_id).indexOf(domain + '.') === 0 &&
              String(e.entity_id).endsWith('_' + key)
          );
        }
        return hit ? hit.entity_id : null;
      };
    }

    static _view(device, hass) {
      const find = CoffeeTrackerDashboardStrategy._index(device, hass);
      const ids = {};
      const want = (domain, key) => {
        ids[key] = find(domain, key);
        return ids[key];
      };

      want('sensor', 'cups_total');
      want('sensor', 'cups_today');
      want('sensor', 'cups_this_week');
      want('sensor', 'cups_this_month');
      want('button', 'log_cup');
      want('button', 'undo_cup');
      want('select', 'beans');
      want('todo', 'shot_log');
      MAINTENANCE.forEach((m) => {
        want('datetime', 'last_' + m.slug);
        want('sensor', 'cups_since_' + m.slug);
        want('sensor', 'days_since_' + m.slug);
        want('button', 'log_' + m.slug);
      });

      const missing = (keys) => keys.filter((k) => !ids[k]);

      // Chart tunables are mirrored onto the total sensor by the coordinator.
      const totalState = ids.cups_total && hass.states
        ? hass.states[ids.cups_total]
        : null;
      const attrs = (totalState && totalState.attributes) || {};
      const startHour = attrs.chart_start_hour === undefined ? 0 : attrs.chart_start_hour;
      const endHour = attrs.chart_end_hour === undefined ? 23 : attrs.chart_end_hour;
      const months = attrs.calendar_months === undefined ? 12 : attrs.calendar_months;

      return {
        title: device.name_by_user || device.name || 'Coffee Tracker',
        path: 'overview',
        type: 'sections',
        max_columns: 3,
        sections: [
          CoffeeTrackerDashboardStrategy._cups(ids, missing),
          CoffeeTrackerDashboardStrategy._activity(ids, missing, months, startHour, endHour),
          CoffeeTrackerDashboardStrategy._beans(ids, missing),
          CoffeeTrackerDashboardStrategy._maintenance(ids, missing),
          CoffeeTrackerDashboardStrategy._trends(ids, missing),
        ],
      };
    }

    static _cups(ids, missing) {
      const heading = { type: 'heading', heading: 'Cups', icon: 'mdi:coffee-maker' };
      const keys = ['cups_today', 'cups_this_week', 'cups_this_month', 'cups_total', 'log_cup', 'undo_cup'];
      const gone = missing(keys);
      if (gone.length) return { type: 'grid', cards: [heading, missingCard('Cups', gone)] };
      return {
        type: 'grid',
        cards: [
          heading,
          tile(ids.cups_today, 'Today', { color: 'brown', grid_options: { columns: 6 } }),
          tile(ids.cups_this_week, 'This Week', { color: 'brown', grid_options: { columns: 6 } }),
          tile(ids.cups_this_month, 'This Month', { color: 'brown', grid_options: { columns: 6 } }),
          tile(ids.cups_total, 'All Time', { color: 'brown', grid_options: { columns: 6 } }),
          {
            type: 'custom:coffee-tracker-log-card',
            entity: ids.log_cup,
            name: 'Log Cup',
            grid_options: { columns: 6 },
          },
          tile(ids.undo_cup, 'Undo Cup', {
            color: 'grey',
            tap_action: { action: 'toggle' },
            grid_options: { columns: 6 },
          }),
        ],
      };
    }

    static _activity(ids, missing, months, startHour, endHour) {
      const heading = { type: 'heading', heading: 'Activity', icon: 'mdi:chart-box' };
      const gone = missing(['cups_total']);
      if (gone.length) {
        return { type: 'grid', column_span: 2, cards: [heading, missingCard('Activity', gone)] };
      }
      return {
        type: 'grid',
        column_span: 2,
        cards: [
          heading,
          {
            type: 'custom:coffee-tracker-card',
            view: 'calendar',
            entity: ids.cups_total,
            title: null,
            months: months,
            grid_options: { columns: 'full' },
          },
          {
            type: 'custom:coffee-tracker-card',
            view: 'weekday',
            entity: ids.cups_total,
            title: 'Cups by Day of Week',
            grid_options: { columns: 12 },
          },
          {
            type: 'custom:coffee-tracker-card',
            view: 'hourly',
            entity: ids.cups_total,
            title: 'Cups by Hour of Day',
            start_hour: startHour,
            end_hour: endHour,
            grid_options: { columns: 12 },
          },
        ],
      };
    }

    static _beans(ids, missing) {
      const heading = { type: 'heading', heading: 'Beans', icon: 'mdi:seed' };
      const gone = missing(['beans', 'shot_log']);
      if (gone.length) return { type: 'grid', cards: [heading, missingCard('Beans', gone)] };
      return {
        type: 'grid',
        cards: [
          heading,
          tile(ids.beans, 'Current Beans', {
            color: 'brown',
            features: [{ type: 'select-options' }],
            grid_options: { columns: 12 },
          }),
          {
            type: 'custom:coffee-tracker-add-beans-card',
            entity: ids.beans,
            grid_options: { columns: 12 },
          },
          {
            type: 'custom:coffee-tracker-card',
            view: 'beans',
            entity: ids.shot_log,
            title: 'Cups by Beans',
            grid_options: { columns: 12 },
          },
          {
            type: 'custom:coffee-tracker-shots-card',
            entity: ids.shot_log,
            title: 'Shot History',
            grid_options: { columns: 12, rows: 6 },
          },
        ],
      };
    }

    static _maintenance(ids, missing) {
      const heading = { type: 'heading', heading: 'Maintenance', icon: 'mdi:tools' };
      const cards = [heading];
      MAINTENANCE.forEach((m) => {
        const keys = ['last_' + m.slug, 'cups_since_' + m.slug, 'days_since_' + m.slug, 'log_' + m.slug];
        const gone = missing(keys);
        cards.push({
          type: 'heading',
          heading: m.label,
          icon: m.icon,
          heading_style: 'subtitle',
        });
        if (gone.length) {
          cards.push(missingCard(m.label, gone));
          return;
        }
        cards.push(tile(ids['last_' + m.slug], m.last, { grid_options: { columns: 12 } }));
        cards.push(tile(ids['cups_since_' + m.slug], 'Cups Since', { grid_options: { columns: 6 } }));
        cards.push(tile(ids['days_since_' + m.slug], 'Days Since', { grid_options: { columns: 6 } }));
        cards.push(tile(ids['log_' + m.slug], m.button, {
          color: m.color,
          tap_action: { action: 'toggle', confirmation: { text: m.confirm } },
          grid_options: { columns: 12 },
        }));
      });
      return { type: 'grid', cards: cards };
    }

    static _trends(ids, missing) {
      const heading = { type: 'heading', heading: 'Trends', icon: 'mdi:chart-line' };
      const gone = missing(['cups_total']);
      if (gone.length) {
        return { type: 'grid', column_span: 3, cards: [heading, missingCard('Trends', gone)] };
      }
      return {
        type: 'grid',
        column_span: 3,
        cards: [
          heading,
          {
            type: 'statistics-graph',
            title: 'Cups per Day — Last 30 Days',
            chart_type: 'bar',
            period: 'day',
            days_to_show: 30,
            stat_types: ['change'],
            hide_legend: true,
            entities: [{ entity: ids.cups_total, name: 'Cups', color: '#6f4e37' }],
            grid_options: { columns: 18, rows: 4 },
          },
          {
            type: 'statistics-graph',
            title: 'Cups per Week — Last 12 Weeks',
            chart_type: 'bar',
            period: 'week',
            days_to_show: 84,
            stat_types: ['change'],
            hide_legend: true,
            entities: [{ entity: ids.cups_total, name: 'Cups', color: '#a9714b' }],
            grid_options: { columns: 18, rows: 4 },
          },
        ],
      };
    }
  }

  /* ------------------------------------------------------------ definition */

  customElements.define('coffee-tracker-card', CoffeeTrackerCard);
  customElements.define('coffee-tracker-card-editor', CoffeeTrackerCardEditor);
  customElements.define('coffee-tracker-log-card', CoffeeTrackerLogCard);
  customElements.define('coffee-tracker-add-beans-card', CoffeeTrackerAddBeansCard);
  customElements.define('coffee-tracker-shots-card', CoffeeTrackerShotsCard);
  customElements.define(
    'll-strategy-dashboard-coffee-tracker',
    CoffeeTrackerDashboardStrategy
  );

  window.customCards = window.customCards || [];
  window.customCards.push({
    type: 'coffee-tracker-card',
    name: 'Coffee Tracker Card',
    description: 'GitHub-style activity calendar, weekday/hourly totals, and per-bean totals from the shot ledger',
    preview: false,
    documentationURL: 'https://github.com/tfranovic/ha-coffee-tracker',
  });

  window.customCards.push({
    type: 'coffee-tracker-log-card',
    name: 'Coffee Tracker Log Cup',
    description: 'Logs a cup at the local time of the device you tap it on',
    preview: false,
    documentationURL: 'https://github.com/tfranovic/ha-coffee-tracker',
  });

  window.customCards.push({
    type: 'coffee-tracker-add-beans-card',
    name: 'Coffee Tracker Add Beans',
    description: 'Adds a bean type and selects it',
    preview: false,
    documentationURL: 'https://github.com/tfranovic/ha-coffee-tracker',
  }, {
    type: 'coffee-tracker-shots-card',
    name: 'Coffee Tracker Shot History',
    description: 'The shot ledger, with a bean drop-down and an editable time per shot',
    preview: false,
    documentationURL: 'https://github.com/tfranovic/ha-coffee-tracker',
  });

  window.customStrategies = window.customStrategies || [];
  window.customStrategies.push({
    type: 'coffee-tracker',
    name: 'Coffee Tracker',
    description: 'Cups, beans, activity charts and maintenance for your coffee machine',
  });

  // eslint-disable-next-line no-console
  console.info('%c COFFEE-TRACKER %c ' + VERSION + ' ', 'color:#fff;background:#6f4e37;font-weight:700', 'color:#6f4e37;background:#f5f0eb');
})();
