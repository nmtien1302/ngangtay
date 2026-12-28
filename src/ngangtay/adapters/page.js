// The part that lives inside the page. It turns the page into a short list of named controls,
// finds a control from a description at the moment it is needed, and reads state back.
(() => {
  if (window.__pc) return;
  const norm = s => (s == null ? '' : String(s)).normalize('NFC').replace(/[\u00a0\s]+/g, ' ').trim();
  const low = s => norm(s).toLowerCase();
  let seq = 0;
  const refs = new Map();
  const refOf = el => {
    if (!el.__pcref) { el.__pcref = 'e' + (++seq); refs.set(el.__pcref, new WeakRef(el)); }
    return el.__pcref;
  };
  const byRef = r => { const w = refs.get(r); const el = w && w.deref(); return el && el.isConnected ? el : null; };

  const FORM = new Set(['textbox', 'combobox', 'checkbox', 'radio', 'slider', 'file', 'switch', 'spinbutton', 'listbox', 'searchbox']);
  const ACTIVE = new Set([...FORM, 'button', 'link', 'tab', 'menuitem', 'option', 'menuitemcheckbox', 'menuitemradio']);
  const STATE = ['on', 'active', 'selected', 'checked', 'open', 'current', 'disabled', 'error', 'invalid', 'editing'];
  const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'HEAD', 'META', 'LINK', 'BR', 'HR']);

  function shown(el) {
    if (!el || !el.isConnected) return false;
    if (!el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false;
    const r = el.getBoundingClientRect();
    return r.width >= 1 && r.height >= 1;
  }
  // A frame from the same site is part of the page: a rich text editor often lives in one.
  const innerDoc = f => { try { const d = f.contentDocument; return d && d.body ? d : null; } catch (e) { return null; } };
  const frameOf = el => { const w = el.ownerDocument.defaultView; return w && w !== window ? w.frameElement : null; };
  const hostOf = el => { const r = el.getRootNode(); return r instanceof ShadowRoot || (r.host && r.mode) ? r.host : null; };
  const up = el => el.parentElement || hostOf(el) || frameOf(el);
  const holds = (a, b) => { for (let p = b; p; p = up(p)) if (p === a) return true; return false; };
  function all(root) {
    const out = [];
    const add = base => { for (const el of base.querySelectorAll('*')) { out.push(el); if (el.tagName === 'IFRAME' && shown(el)) { const d = innerDoc(el); if (d) add(d); } } };
    add(root);
    return out;
  }
  function query(root, css) {
    const out = [...root.querySelectorAll(css)];
    for (const f of root.querySelectorAll('iframe')) { const d = shown(f) && innerDoc(f); if (d) out.push(...query(d, css)); }
    return out;
  }
  // Where an element is in the top window, cut to the part of it that its frames let through.
  function box(el) {
    const r = el.getBoundingClientRect();
    let left = r.left, top = r.top, right = r.right, bottom = r.bottom;
    for (let w = el.ownerDocument.defaultView; w && w !== window && w.frameElement; w = w.parent) {
      left = Math.max(left, 0); top = Math.max(top, 0); right = Math.min(right, w.innerWidth); bottom = Math.min(bottom, w.innerHeight);
      const fr = w.frameElement.getBoundingClientRect(), dx = fr.left + w.frameElement.clientLeft, dy = fr.top + w.frameElement.clientTop;
      left += dx; right += dx; top += dy; bottom += dy;
    }
    return { left, top, right, bottom, width: Math.max(right - left, 0), height: Math.max(bottom - top, 0) };
  }
  function pointAt(x, y) {
    let el = document.elementFromPoint(x, y);
    for (;;) {
      let inner = null;
      if (el && el.shadowRoot) inner = el.shadowRoot.elementFromPoint(x, y);
      else if (el && el.tagName === 'IFRAME' && innerDoc(el)) {
        const fr = el.getBoundingClientRect();
        x -= fr.left + el.clientLeft; y -= fr.top + el.clientTop;
        inner = innerDoc(el).elementFromPoint(x, y);
      }
      if (!inner || inner === el) return el;
      el = inner;
    }
  }
  // A hidden native checkbox or radio is used through its visible label.
  function face(el) {
    if (shown(el)) return el;
    if (el.tagName === 'INPUT' && (el.type === 'checkbox' || el.type === 'radio')) {
      const label = (el.labels && [...el.labels].find(shown)) || null;
      if (label) return label;
    }
    return null;
  }
  const pointer = el => getComputedStyle(el).cursor === 'pointer';
  function clickable(el) {
    if (el.hasAttribute('onclick')) return true;
    if (el.closest('button, a[href], label, select, option, [role=button]') !== null && !el.matches('button, a[href], [role=button]')) return false;
    return pointer(el) && !(el.parentElement && pointer(el.parentElement));
  }
  const roleCache = new WeakMap();
  let stamp = 0;
  function role(el) {
    const hit = roleCache.get(el);
    if (hit && hit[0] === stamp) return hit[1];
    const r = role0(el);
    roleCache.set(el, [stamp, r]);
    return r;
  }
  function role0(el) {
    const given = el.getAttribute('role');
    if (given) return given.trim().split(/\s+/)[0];
    const tag = el.tagName;
    if (tag === 'BUTTON' || tag === 'SUMMARY') return 'button';
    if (tag === 'A') return el.hasAttribute('href') ? 'link' : (clickable(el) ? 'button' : null);
    if (tag === 'INPUT') {
      const t = (el.getAttribute('type') || 'text').toLowerCase();
      if (t === 'hidden') return null;
      if (['button', 'submit', 'reset', 'image'].includes(t)) return 'button';
      if (t === 'checkbox' || t === 'radio') return t;
      if (t === 'range') return 'slider';
      if (t === 'file') return 'file';
      return 'textbox';
    }
    if (tag === 'TEXTAREA') return 'textbox';
    if (tag === 'SELECT') return 'combobox';
    if (tag === 'OPTION') return 'option';
    if (el.isContentEditable && !(el.parentElement && el.parentElement.isContentEditable)) return 'textbox';
    if (/^H[1-6]$/.test(tag)) return 'heading';
    if (tag === 'DIALOG') return 'dialog';
    if (tag === 'IMG') return 'img';
    if (tag === 'LABEL') return null;
    if (clickable(el)) return 'button';
    return null;
  }
  const text = el => norm(el.innerText != null ? el.innerText : el.textContent);
  function labelText(label, control) {
    const copy = label.cloneNode(true);
    copy.querySelectorAll('input, select, textarea').forEach(n => n.remove());
    return norm(copy.textContent);
  }
  function nearText(el) {
    for (let p = el.previousSibling; p; p = p.previousSibling) {
      const t = norm(p.textContent);
      if (t) return t.length <= 60 && !(p.nodeType === 1 && role(p)) ? t : '';
    }
    const cell = el.closest('td');
    if (cell && cell.previousElementSibling) { const t = text(cell.previousElementSibling); if (t && t.length <= 60) return t; }
    return '';
  }
  function name(el) {
    const frame = el === el.ownerDocument.body ? frameOf(el) : null;
    if (frame) {  // An editor that fills a frame stands for a field of the page around it.
      const stands = frame.id && frame.ownerDocument.getElementById(frame.id.replace(/_ifr$/, ''));
      const label = stands && stands !== frame && stands.labels && stands.labels.length ? norm([...stands.labels].map(l => labelText(l, stands)).join(' ')) : '';
      const t = label || norm(frame.getAttribute('aria-label') || frame.getAttribute('title') || '');
      if (t) return t;
    }
    const a = el.getAttribute('aria-label');
    if (a) return norm(a);
    const by = el.getAttribute('aria-labelledby');
    if (by) { const t = norm(by.split(/\s+/).map(id => { const e = el.ownerDocument.getElementById(id); return e ? e.textContent : ''; }).join(' ')); if (t) return t; }
    const r = role(el);
    if (FORM.has(r)) {
      if (el.labels && el.labels.length) return norm([...el.labels].map(l => labelText(l, el)).join(' '));
      const ph = el.getAttribute('placeholder') || el.getAttribute('data-placeholder');
      if (ph) return norm(ph);
      const ti = el.getAttribute('title');
      if (ti) return norm(ti);
      return nearText(el) || norm(el.getAttribute('name') || '');
    }
    if (r === 'img') return norm(el.getAttribute('alt') || el.getAttribute('title') || '');
    let t = text(el);
    if (!t) { const img = el.querySelector('img[alt]'); const svg = el.querySelector('svg title'); t = norm(el.getAttribute('title') || el.getAttribute('value') || (img && img.alt) || (svg && svg.textContent) || ''); }
    else if (t.length <= 2 && el.getAttribute('title')) t = norm(el.getAttribute('title'));
    return t.length > 120 ? t.slice(0, 117) + '...' : t;
  }
  function flags(el) {
    const out = [];
    const r = role(el);
    if (el.tagName === 'INPUT' && (r === 'checkbox' || r === 'radio')) out.push(el.checked ? 'checked' : 'unchecked');
    const ac = el.getAttribute('aria-checked') || el.getAttribute('aria-pressed') || el.getAttribute('aria-selected');
    if (ac) out.push(ac === 'true' ? 'checked' : 'unchecked');
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') out.push('disabled');
    if (!FORM.has(r) || el.tagName !== 'INPUT') for (const c of el.classList) if (STATE.includes(c) && !out.includes(c)) out.push(c);
    return out;
  }
  function value(el) {
    if (el.tagName === 'SELECT') { const o = el.selectedOptions[0]; return o ? norm(o.textContent) : ''; }
    if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') return el.value;
    if (el.isContentEditable) return norm(el.innerText);
    return null;
  }

  // The thing that covers the page right now: a dialog, or any full-window layer on top.
  function topLayer() {
    const aria = [...document.querySelectorAll('[role=dialog],[role=alertdialog],dialog[open],[aria-modal=true]')].filter(shown);
    if (aria.length) {
      // The part marked as the dialog may sit inside a frame that also holds its title bar and close button.
      let el = aria[aria.length - 1];
      const size = e => { const r = e.getBoundingClientRect(); return [r.width, r.height]; };
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const [w, h] = size(p), [w0, h0] = size(el);
        if (!w || !h) continue;
        if (w * h > 1.7 * w0 * h0 || (w >= innerWidth * 0.9 && h >= innerHeight * 0.9)) break;
        el = p;
      }
      return el;
    }
    // Measure without the scroll bars: a point on a scroll bar belongs to no element.
    const w = document.documentElement.clientWidth, hgt = document.documentElement.clientHeight;
    const pts = [[w / 2, hgt / 2], [6, 6], [w - 6, 6]];
    let found = null;
    for (const [x, y] of pts) {
      let cover = null;
      for (let el = document.elementFromPoint(x, y); el && el !== document.body && el !== document.documentElement; el = el.parentElement) {
        if (getComputedStyle(el).position !== 'fixed') continue;
        const r = el.getBoundingClientRect();
        if (r.width >= w * 0.9 && r.height >= hgt * 0.9) cover = el;
      }
      if (!cover) return null;
      found = cover;
    }
    return found;
  }
  function layerInfo(layer) {
    const head = layer.querySelector('h1,h2,h3,h4,[role=heading]');
    const all = text(layer);
    const marked = layer.matches('[aria-label]') ? layer : layer.querySelector('[role=dialog][aria-label],[role=alertdialog][aria-label]');
    const title = norm((marked && marked.getAttribute('aria-label')) || (head && head.textContent) || all.slice(0, 50));
    const buttons = [...layer.querySelectorAll('*')].filter(e => role(e) === 'button' && shown(e)).map(name).filter(Boolean).slice(0, 8);
    return { ref: refOf(layer), title, text: all.slice(0, 300), buttons };
  }

  // ---------- finding ----------
  function grade(actual, wanted, exact) {
    const a = low(actual), w = low(wanted);
    if (!w) return 0;
    if (a === w) return 3;
    if (exact) return 0;
    if (a.startsWith(w)) return 2;
    return a.includes(w) ? 1 : 0;
  }
  // Containers that were found on this document, by how they were described, and since when one of them is missing.
  const met = new Set(), missing = new Map();
  // The one element that "within" names. When none or several fit, that is not a mistake in the description: the page
  // may not have drawn it yet. The error says so (container), and the caller waits. A ref that is gone stays gone (stale).
  function rootOf(t) {
    if (t.within == null) return document;
    const w = t.within, key = JSON.stringify(w);
    const ref = typeof w === 'string' ? (/^e\d+$/.test(w) ? w : null) : w && w.ref;
    const found = find(w, document, {});
    if (found.length === 1) { met.add(key); missing.delete(key); return found[0]; }
    if (!missing.has(key)) missing.set(key, performance.now());
    const e = new Error(found.length ? `"within" matched ${found.length} elements, it must match exactly one` : 'the container named in "within" is not on the page');
    e.absent = Math.round(performance.now() - missing.get(key));
    if (ref) e.stale = ref;
    else e.container = { within: w, count: found.length, met: met.has(key), candidates: found.slice(0, 8).map(brief) };
    throw e;
  }
  const unfit = e => e.stale ? { status: 'stale', ref: e.stale } : e.container ? { status: 'container', why: e.message, ...e.container } : { status: 'error', why: e.message };
  // All visible elements that fit the description, best kind of match only.
  function find(t, base, opt) {
    if (typeof t === 'string') t = /^e\d+$/.test(t) ? { ref: t } : { name: t };
    if (t.ref) { const el = byRef(t.ref); return el ? [el] : []; }
    const root = t.within != null ? rootOf(t) : base;
    const known = ['ref', 'css', 'role', 'name', 'label', 'text', 'within', 'nth', 'exact', 'has_text', 'self'];
    const odd = Object.keys(t).filter(k => !known.includes(k));
    if (odd.length) throw new Error(`unknown target keys ${JSON.stringify(odd)}; use ${known.join(', ')}`);
    if (t.self) return [root];
    let pool;
    if (t.css) {
      try { pool = query(root, t.css); } catch (e) { throw new Error(`bad css ${JSON.stringify(t.css)}`); }
      if (root !== document && root.matches && root.matches(t.css)) pool.unshift(root);
    } else pool = all(root);
    let best = 0, out = [];
    const wantName = t.label != null ? t.label : t.name;
    for (const el of pool) {
      if (SKIP.has(el.tagName)) continue;
      let g = 3;
      if (t.role || wantName != null) {
        const r = role(el);
        if (!r) continue;
        if (t.role && r !== t.role) continue;
        if (t.label != null && !FORM.has(r)) continue;
        if (wantName != null) { g = grade(name(el), wantName, t.exact); if (!g) continue; }
      }
      if (t.text != null) {
        const own = norm([...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(' '));
        const g2 = Math.max(grade(own, t.text, t.exact), el.children.length <= 3 ? grade(text(el), t.text, t.exact) : 0);
        if (!g2) continue;
        g = Math.min(g, g2);
      }
      if (t.has_text != null && !low(text(el)).includes(low(t.has_text))) continue;
      if (!opt.hidden && !face(el)) continue;
      if (g > best) { best = g; out = [el]; } else if (g === best) out.push(el);
    }
    if (t.text != null && !t.role && wantName == null) out = out.filter(el => !out.some(o => o !== el && el.contains(o)));
    else if (!t.css) out = out.filter(el => !out.some(o => o !== el && o.contains(el)));
    if (!opt.all && out.length > 1) {
      const layer = topLayer();
      if (layer) { const inside = out.filter(el => holds(layer, el)); if (inside.length) out = inside; }
    }
    if (t.nth != null) { const k = t.nth < 0 ? out.length + t.nth : t.nth - 1; return out[k] ? [out[k]] : []; }
    return out;
  }
  const brief = el => ({ ref: refOf(el), role: role(el) || el.tagName.toLowerCase(), name: name(el).slice(0, 60) });
  function near(t) {
    const want = typeof t === 'string' ? null : t.role;
    const layer = topLayer() || document;
    return [...layer.querySelectorAll('*')].filter(el => { const r = role(el); return r && ACTIVE.has(r) && (!want || r === want) && shown(el); }).slice(0, 12).map(brief);
  }
  // How long ago the element, or the part of the page it came in with, was put in.
  function age(el) {
    let least = Infinity;
    for (let e = el; e; e = frameOf(e)) { const w = e.ownerDocument.defaultView; const a = w && w.__pc ? w.__pc.ageHere(e) : Infinity; if (a < least) least = a; }
    return least === Infinity ? 1e9 : Math.round(least);
  }
  function locate(t) {
    stamp++;
    let els;
    const asked = typeof t === 'string' ? t : t && t.ref;
    if (asked && /^e\d+$/.test(asked) && !byRef(asked)) return { status: 'stale', ref: asked };
    try { els = find(t, document, {}); } catch (e) { return unfit(e); }
    if (!els.length) return { status: 'none', seen: near(t) };
    if (els.length > 1) return { status: 'many', count: els.length, candidates: els.slice(0, 8).map(brief) };
    const el = els[0], f = face(el) || el;
    const layer = topLayer();
    if (layer && !holds(layer, f)) return { status: 'blocked', by: layerInfo(layer) };
    // The point to press, and whether the element really is what is drawn there. An element can be inside the window
    // and still not be drawn: a list that scrolls inside a dialog cuts off what is below its edge.
    const at = () => {
      const r = box(f);
      const x = Math.min(Math.max(r.left + r.width / 2, 1), innerWidth - 1), y = Math.min(Math.max(r.top + r.height / 2, 1), innerHeight - 1);
      const top = pointAt(x, y);
      return { r, x, y, top, hit: !!top && (top === f || holds(f, top)) };
    };
    let p = at();
    if (!p.hit || p.r.top < 0 || p.r.left < 0 || p.r.bottom > innerHeight || p.r.right > innerWidth || !p.r.width || !p.r.height) {
      f.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
      p = at();
    }
    const { r, x, y, top, hit } = p;
    const moving = f.ownerDocument.getAnimations().some(a => a.playState === 'running');
    return {
      status: 'ok', ref: refOf(el), x, y, box: [r.left, r.top, r.width, r.height].map(Math.round), hit, moving,
      age: age(f), quiet: Math.round(still()),
      disabled: !!(el.disabled || el.getAttribute('aria-disabled') === 'true'), role: role(el), name: name(el).slice(0, 80), tag: el.tagName,
      layer: layer ? refOf(layer) : null, over: hit || !top ? null : brief(top),
    };
  }

  // ---------- small actions that are done inside the page ----------
  const TEXT = new Set(['text', 'search', 'email', 'url', 'tel', 'password', 'number', 'date', 'datetime-local', 'month', 'week', 'time']);
  const takesText = el => el.isContentEditable || ((el.tagName === 'TEXTAREA' || (el.tagName === 'INPUT' && TEXT.has(el.type))) && !el.readOnly && !el.disabled);
  function focusAll(ref) {
    const el = byRef(ref);
    if (!el) return { ok: false, why: 'gone' };
    if (!takesText(el)) return { ok: false, why: `this ${role(el) || el.tagName.toLowerCase()} is not a text field that can be written in` };
    const r = box(el);
    cursor(r.left + r.width / 2, r.top + r.height / 2);
    el.focus();
    if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA') { try { el.select(); } catch (e) { /* some input types can't select */ } }
    else if (el.isContentEditable) { const doc = el.ownerDocument; const range = doc.createRange(); range.selectNodeContents(el); const s = doc.defaultView.getSelection(); s.removeAllRanges(); s.addRange(range); }
    else return { ok: false, why: `a ${el.tagName.toLowerCase()} can't take text` };
    const active = el.ownerDocument.activeElement;
    return { ok: active === el || el.contains(active), empty: !value(el) };
  }
  // How to find this element again on another day: its role and name, and which one of its twins it is.
  function valueOf(ref) { const el = byRef(ref); return el ? value(el) : null; }
  function choose(ref, wanted) {
    const el = byRef(ref);
    if (!el || el.tagName !== 'SELECT') return { ok: false, why: 'not a native list; click it, then click the item' };
    let best = 0, pick = null;
    for (const o of el.options) { const g = Math.max(grade(o.textContent, wanted, false), low(o.value) === low(wanted) ? 3 : 0); if (g > best) { best = g; pick = o; } }
    if (!pick) return { ok: false, why: 'no such option', options: [...el.options].map(o => norm(o.textContent)).slice(0, 20) };
    // A person can't choose without the list having the focus first, and pages rely on that order of events.
    if (el.ownerDocument.activeElement !== el) el.focus();
    if (el.value !== pick.value) { el.value = pick.value; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); }
    return { ok: true, chosen: norm(pick.textContent) };
  }
  function checked(ref) {
    const el = byRef(ref);
    if (!el) return null;
    if (el.tagName === 'INPUT') return el.checked;
    const a = el.getAttribute('aria-checked') || el.getAttribute('aria-pressed') || el.getAttribute('aria-selected');
    if (a) return a === 'true';
    return STATE.slice(0, 4).some(c => el.classList.contains(c));
  }

  // The file input a description points at. Such inputs are often not drawn: a styled button stands in front.
  function fileBox(t) {
    stamp++;
    let els;
    try { els = find(t, document, { hidden: true, all: true }); } catch (e) { return unfit(e); }
    const isFile = e => e.tagName === 'INPUT' && e.type === 'file';
    let inputs = els.filter(isFile);
    if (!inputs.length && els.length === 1) inputs = all(els[0]).filter(isFile);
    const layer = topLayer();
    if (inputs.length > 1 && layer) { const inside = inputs.filter(e => holds(layer, e)); if (inside.length) inputs = inside; }
    if (inputs.length !== 1) return { status: inputs.length ? 'many' : 'none', count: inputs.length, file_inputs: all(document).filter(isFile).slice(0, 8).map(brief) };
    if (layer && !holds(layer, inputs[0])) return { status: 'blocked', by: layerInfo(layer) };
    return { status: 'ok', ref: refOf(inputs[0]), name: name(inputs[0]), many: inputs[0].multiple, accept: inputs[0].getAttribute('accept') || '' };
  }
  const fileNames = ref => { const el = byRef(ref); return el && el.files ? [...el.files].map(f => f.name) : null; };
  // ---------- what a press would really do, for the permission gate ----------
  const PRESS = new Set(['button', 'link', 'tab', 'menuitem', 'option', 'menuitemcheckbox', 'menuitemradio', 'switch', 'treeitem']);
  const DIALOG = '[role=dialog],[role=alertdialog],dialog,[aria-modal=true]';
  const page = [...crypto.getRandomValues(new Uint32Array(3))].join('-');  // Tells this document from the next one, where the refs start again.
  const site = () => /^https?:$/.test(location.protocol) ? location.origin : location.href.split(/[?#]/)[0];
  const opaque = el => el.tagName === 'IFRAME' && !innerDoc(el);
  // The control that a press on this element reaches: itself, or the one around it.
  function acting(el) {
    for (let p = el; p; p = up(p)) {
      const r = role(p);
      if (FORM.has(r) && r !== 'switch') return null;
      if (!PRESS.has(r)) continue;
      // A whole card that reacts to the mouse is not the control when it holds controls of its own.
      if (p === el || p.matches('button, a[href], summary, input, [role]') || !all(p).some(e => e !== el && ACTIVE.has(role(e)))) return p;
    }
    return null;
  }
  // What a row or a dialog says, without the names of the buttons and fields in it.
  function said(root) {
    const out = [];
    (function walk(n) {
      for (const c of n.childNodes) {
        if (c.nodeType === 3) { out.push(c.textContent); continue; }
        if (c.nodeType !== 1 || SKIP.has(c.tagName)) continue;
        const inner = c.tagName === 'IFRAME' ? innerDoc(c) : null;
        if (inner) { walk(inner.body); continue; }
        const r = role(c);
        if (FORM.has(r) || r === 'button') continue;
        if (getComputedStyle(c).display !== 'contents' && !c.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) continue;
        walk(c);
        out.push(' ');
      }
    })(root);
    return norm(out.join(''));
  }
  // What tells this control from its twins, for the person to read: the text of its row, or else of the closest part around
  // it that says anything. Many lists are made of plain boxes.
  function row(el) {
    const marked = el.parentElement && el.parentElement.closest('tr, li, article, [role=row], [role=listitem]');
    if (marked && said(marked)) return said(marked);
    for (let p = up(el), n = 0; p && n < 10 && p !== p.ownerDocument.documentElement; p = up(p), n++) {
      const t = said(p);
      if (t) return t.length <= 600 ? t : '';
    }
    return '';
  }
  function hint(el) {
    const cls = e => (e.getAttribute('class') || '').trim().split(/\s+/).slice(0, 2).join('.');
    const icon = [...el.querySelectorAll('[class]')].map(cls).find(Boolean) || '';
    return norm([el.tagName.toLowerCase(), el.getAttribute('data-testid') || cls(el), icon].filter(Boolean).join(' ')).slice(0, 60);
  }
  // Does pressing this hand a form in, reset it, or call the server by itself? A plain link in a form doesn't.
  function commits(el) {
    const native = el.matches('button, input'), plainLink = el.matches('a[href]');
    let form = el.form || null;
    for (let p = el; p && !form; p = up(p)) {
      if (p.tagName === 'FORM') form = p;
      if (/submit/i.test(p.getAttribute('onclick') || '')) return true;
    }
    if (form && !plainLink && !(native && el.type === 'button' && el.form === form)) return true;
    const does = [...el.attributes].map(a => a.name).filter(a => /^(data-)?(hx-(post|put|patch|delete|confirm)|(turbo-)?(method|confirm)|remote)$|^download$/.test(a));
    return does.length > 0 || /submit/i.test(el.getAttribute('onclick') || '');
  }
  // Is it in something that floats over the page and says something, such as a question that isn't marked as a dialog?
  // Bars along an edge, menus of nothing but buttons, and layers as large as the window are not that.
  function popup(el) {
    for (let p = el; p && p !== p.ownerDocument.documentElement; p = up(p)) {
      if (p.hasAttribute('popover') && said(p)) return true;
      const s = getComputedStyle(p), r = p.getBoundingClientRect(), wide = r.width >= innerWidth * 0.9, high = r.height >= innerHeight * 0.9;
      if (s.position === 'fixed' ? !wide && !high : s.position === 'absolute' && +s.zIndex >= 1 && !(wide && high) && p !== el && said(p)) return true;
    }
    return false;
  }
  // Is this one of the lettered answers of a numbered question? Then what the answer says, such as "Remove the disk", tells
  // nothing about what the press does. 'mark' when the letter is drawn by itself, 'text' when the button says "A. ...",
  // null for everything else. It holds only for a whole list: A, B, C and on, in this order, with no other control in it.
  const LETTERS = 'ABCDEFGH';
  const LETTERED = /^[A-H](?![\p{L}\p{N}_'’+#])/u, NUMBERED = /(^|[^\p{L}])(câu( hỏi)?|question)\s*\d+/iu;
  function letterOf(el) {
    const drawn = LETTERED.exec(text(el)), named = LETTERED.exec(name(el));  // A label that says something else counts too.
    return drawn && named && drawn[0] === named[0] ? drawn[0] : null;
  }
  const controls = root => [root, ...all(root)].filter(e => ACTIVE.has(role(e)) && shown(e));
  function choice(el) {
    if (!PRESS.has(role(el)) || opaque(el) || !letterOf(el)) return null;
    for (let list = up(el), n = 0; list && n < 6; list = up(list), n++) {
      const answers = [...list.children].map(controls).filter(found => found.length);
      if (answers.length < 2) continue;
      if (answers.length < 3 || answers.length > LETTERS.length) return null;
      if (!answers.every((found, i) => found[0].tagName === answers[0][0].tagName && found.every(e => letterOf(e) === LETTERS[i]))) return null;
      if (!numbered(list)) return null;
      return [el, ...all(el)].some(e => text(e) === letterOf(el)) ? 'mark' : 'text';
    }
    return null;
  }
  // The question that this list belongs to begins with its number, and has no other lettered list.
  function numbered(list) {
    for (let p = up(list), n = 0; p && p !== p.ownerDocument.documentElement && n < 8; p = up(p), n++) {
      if (NUMBERED.test(text(p).slice(0, 60))) return !controls(p).some(e => !holds(list, e) && letterOf(e) === 'A');
    }
    return false;
  }
  function inDialog(el) {
    for (let p = el; p; p = up(p)) if (p.matches(DIALOG)) return true;
    return false;
  }
  function describe(el) {
    const n = name(el), t = text(el).slice(0, 300), r = role(el), layer = topLayer(), inside = !!layer && holds(layer, el);
    const around = row(el), link = el.closest('a[href], area[href]'), form = el.form || null;
    let words = inside ? said(layer) : '';
    // A site may draw all of itself in one full-window layer. Only a short one is taken for a question.
    if (words.length > 600 && !layer.matches(DIALOG) && !layer.querySelector(DIALOG)) words = '';
    const leads = link ? link.href : '';
    return {
      ref: refOf(el), role: r, name: n, hint: hint(el), site: site(), layer: layer ? refOf(layer) : null, opaque: opaque(el), leads,
      // What is drawn on it, when its label says something else.
      text: FORM.has(r) || low(t).startsWith(low(n).replace(/\.\.\.$/, '')) ? (n ? '' : t) : t,
      near: (around || words).slice(0, 160), said: words.slice(0, 4000), row: around.slice(0, 2000),
      dialog: inside || inDialog(el), popup: popup(el), commits: commits(el), choice: choice(el),
      // Which control exactly. A yes fits only while all of this stays the same.
      target: JSON.stringify([page, refOf(el), location.href, leads, form ? form.action + '' : '', n, t, around.slice(0, 2000), words.slice(0, 2000)]),
    };
  }
  // The control that a click at this point reaches. It may be another one than the target: a button in the middle of
  // a row, or the button around an icon.
  function about(ref, x, y) {
    stamp++;
    const el = byRef(ref);
    if (!el) return null;
    const r = role(el);
    if (FORM.has(r) && r !== 'switch' && !el.shadowRoot) return describe(el);
    const top = pointAt(x, y);
    if (top && opaque(top)) return describe(top);
    const near = top && (top === el || holds(el, top) || holds(top, el)) ? top : el;
    const label = near.closest('label');  // Pressing a label presses its box.
    return describe(acting(near) || acting(el) || (label && label.control) || near);
  }
  function tell(ref) { stamp++; const el = byRef(ref); return el ? describe(el) : null; }
  // The button that sends the form of this field.
  const sender = el => el.form && [...el.getRootNode().querySelectorAll('button, input[type=submit], input[type=image]')]
    .find(b => b.form === el.form && !['button', 'reset'].includes((b.getAttribute('type') || 'submit').toLowerCase()));
  // What this key may do now, or null for a key that is free: one that types in a text field, or moves the view. Every other
  // key is a press, because a page can listen for any of them.
  function keyPresses(combo) {
    const keys = low(combo).split('+').map(k => k.trim()), key = keys.pop();
    stamp++;
    let el = document.activeElement || document.body;
    for (;;) {
      const inner = el.shadowRoot ? el.shadowRoot.activeElement : el.tagName === 'IFRAME' && innerDoc(el) ? innerDoc(el).activeElement || innerDoc(el).body : null;
      if (!inner) break;
      el = inner;
    }
    const only = (...allowed) => keys.every(k => allowed.includes(k)), named = `Key (phím) ${norm(combo)}`;
    if (opaque(el)) return { ...describe(el), does: `${named}, in a part of the page that belongs to another site` };
    if (key === 'tab' && only('shift')) return null;
    if (takesText(el)) {
      const lines = el.tagName !== 'INPUT';
      if (key !== 'enter') {
        if ([...key].length === 1 || key === 'space') { if (only('shift') || (key === 'a' && only('ctrl', 'control'))) return null; }
        else if (['backspace', 'delete', 'home', 'end', 'arrowleft', 'arrowright', 'arrowup', 'arrowdown', 'pageup', 'pagedown'].includes(key) && only('shift', 'ctrl', 'control')) return null;
        return { ...describe(el), does: `${named} in "${name(el).slice(0, 60)}"` };
      }
      if (lines && keys.length === 1 && keys[0] === 'shift') return null;
      const b = sender(el);
      if (b && !lines) return describe(b);
      // Enter in a box of its own is how a chat sends.
      const box = describe(el), bare = !b && !!el.form && !lines;  // A form without a button is sent by Enter alone.
      return { ...box, commits: true, role: 'button', name: `Enter in "${name(el).slice(0, 60) || 'a box without a name'}"`, text: b ? name(b) || 'a button without a name' : '', enter: !keys.length && !bare, target: box.target + (b ? refOf(b) : '') };
    }
    if (['pageup', 'pagedown', 'home', 'end'].includes(key) && !keys.length && el === el.ownerDocument.body) return null;
    if (key === 'delete' || key === 'backspace') {  // Outside a field these keys delete what is selected, as in a list of files.
      const marked = [...document.querySelectorAll('[aria-selected=true], [aria-checked=true], input:checked')].filter(shown).map(e => text(e.closest('tr, li, [role=row]') || e));
      const d = describe(el), what = norm(marked.join('; '));
      return { ...d, role: 'button', name: 'Delete (xóa)', text: '', opaque: false, choice: null, near: (what || (el === el.ownerDocument.body ? '' : text(el))).slice(0, 160), target: d.target + what };
    }
    if (key === 'enter' || key === 'space') {
      const button = acting(el) || (key === 'enter' && sender(el));
      if (button) return describe(button);
    }
    return { ...describe(el), does: el === el.ownerDocument.body ? named : `${named} on "${(name(el) || hint(el)).slice(0, 60)}"` };
  }

  // ---------- conditions ----------
  function test(c) {
    stamp++;
    try { return test0(c); } catch (e) { return { ok: false, why: e.message, bad: true }; }
  }
  // What a condition is about. A container that has not been on this document leaves the question open: what is not
  // there yet can't be told from what is gone, so neither the condition nor its opposite holds. A container that was
  // there and has left took what was in it along. The answer then says so (lost), with how long the page has been
  // still and how long the container has been seen missing: a list that is being drawn again is missing for a moment
  // too, and the caller takes "it left" as final only once the page has come to rest.
  function seek(t) {
    try { return { els: find(t, document, { all: true }) }; } catch (e) {
      if (e.stale || (e.container && e.container.met && !e.container.count)) return { els: [], lost: { lost: true, quiet: Math.round(still()), calm: calm(), absent: e.absent } };
      if (e.container) return { open: e.message };
      throw e;
    }
  }
  const open = (s, more = '') => ({ ok: false, why: s.open + more, open: true });
  function test0(c) {
    if (c.all) { for (const x of c.all) { const r = test0(x); if (!r.ok) return r; } return { ok: true }; }
    if (c.any) {
      let last = { ok: false, why: 'empty any' }, undecided = false;
      for (const x of c.any) { last = test0(x); if (last.ok) return last; undecided = undecided || !!last.open; }
      return undecided ? { ...last, open: true } : last;
    }
    if (c.not) { const r = test0(c.not); return r.open ? r : { ...r, ok: !r.ok, why: r.ok ? 'the opposite holds' : '' }; }
    if ('visible' in c) { const s = seek(c.visible); return s.open ? open(s) : { ok: s.els.length > 0, why: 'not visible', ...s.lost }; }
    if ('gone' in c) {
      const s = seek(c.gone);
      return s.open ? open(s, ', so "gone" can\'t be told from "not there yet"') : { ok: s.els.length === 0, why: `still ${s.els.length} on the page`, ...s.lost };
    }
    if ('count' in c) {
      const s = seek(c.count);
      if (s.open) return open(s);
      const n = s.els.length;
      const ok = (c.is == null || n === c.is) && (c.min == null || n >= c.min) && (c.max == null || n <= c.max);
      return { ok, why: `count is ${n}`, ...s.lost };
    }
    if ('page_has' in c) return { ok: low(document.body.innerText).includes(low(c.page_has)), why: 'that text is not on the page' };
    if ('page_lacks' in c) return { ok: !low(document.body.innerText).includes(low(c.page_lacks)), why: 'that text is on the page' };
    for (const kind of ['text', 'value', 'checked']) {
      if (!(kind in c)) continue;
      const s = seek(c[kind]);
      if (s.open) return open(s);
      const els = s.els;
      if (!els.length) return { ok: false, why: 'target not found', ...s.lost };
      const el = els[0];
      const got = kind === 'text' ? text(el) : kind === 'value' ? norm(value(el)) : checked(refOf(el));
      if (kind === 'checked') return { ok: got === (c.is !== false), why: `checked is ${got}` };
      const ok = c.is != null ? low(got) === low(c.is) : c.has != null ? low(got).includes(low(c.has)) : !!got;
      return { ok, why: `${kind} is ${JSON.stringify(String(got).slice(0, 80))}` };
    }
    throw new Error('unknown condition ' + JSON.stringify(Object.keys(c)) + '; use visible, gone, count, text, value, checked, page_has, page_lacks, all, any, not');
  }

  // ---------- reading state back as rows ----------
  function passes(el, w) {
    if (!w) return true;
    if (w.class && !el.classList.contains(w.class)) return false;
    if (w.checked != null && checked(refOf(el)) !== w.checked) return false;
    if (w.text_has != null && !(low(w.text_has) ? low(text(el)).includes(low(w.text_has)) : (el.innerText || '').includes(w.text_has))) return false;
    if (w.attr && el.getAttribute(w.attr[0]) !== w.attr[1]) return false;
    if (w.bold != null && (parseInt(getComputedStyle(el).fontWeight, 10) >= 600) !== w.bold) return false;
    return true;
  }
  function field(root, f) {
    if (typeof f === 'string') f = { css: f };
    const { get = 'text', where, strip, ...t } = f;
    const els = Object.keys(t).length ? find(t, root, { all: true }) : [root];
    const cut = s => { s = norm(s); if (strip) s = norm(s.replace(new RegExp(strip, 'u'), '')); return s; };
    const one = el => get === 'raw' ? (el.innerText != null ? el.innerText : el.textContent) : get === 'value' ? value(el) : get === 'checked' ? checked(refOf(el)) : get === 'ref' ? refOf(el) : get.startsWith('attr:') ? el.getAttribute(get.slice(5)) : cut(text(el));
    if (get === 'texts') return els.map(el => cut(text(el)));
    if (get === 'values') return els.map(value);
    if (get === 'count') return where ? els.filter(el => passes(el, where)).length : els.length;
    if (get === 'index') return els.findIndex(el => passes(el, where));
    if (get === 'exists') return els.some(el => passes(el, where));
    const pool = where ? els.filter(el => passes(el, where)) : els;
    return pool.length ? one(pool[0]) : null;
  }
  function read(spec) {
    stamp++;
    try {
      const rows = spec.rows ? find(spec.rows, document, { all: true }) : [document.body];
      return { ok: true, rows: rows.map(el => { const o = { _ref: refOf(el) }; for (const [k, f] of Object.entries(spec.fields || {})) o[k] = field(el, f); return o; }) };
    } catch (e) { return { ok: false, why: e.message, ...(e.stale ? { stale: e.stale } : e.container ? { container: e.container } : {}) }; }
  }

  // ---------- lists: is there more than what is shown, and what is selected ----------
  const PAGER = /(^|[\s_-])(pagination|paginator|paging|pager|page-numbers)([\s_-]|$)/i;
  const MORE = /^(show all|show more|load more|show \d+ per page|next page|xem thêm|tải thêm|hiện tất cả|hiển thị tất cả|trang sau|trang kế)/i;
  const RANGE = /\b\d+\s*[-–]\s*\d+\s*(of|trong số|trong|trên|\/)\s*\d+\b|\b(page|trang)\s*\d+\s*(of|\/|trên)\s*\d+\b/i;
  // A sign that the rows on screen are one page of a longer list, or null. It is looked for around the rows, not in them.
  // When the container of the list is not there, nothing can be said: that is {open: why}, never "no sign".
  function paged(t) {
    stamp++;
    let rows = [], scope = null;
    try { rows = find(t, document, { all: true }); } catch (e) { return e.container || e.stale ? { open: e.message } : null; }
    if (rows.length) scope = up(rows[0]);
    else { try { scope = t && t.within != null ? rootOf(t) : null; } catch (e) { return { open: e.message }; } }
    while (scope && rows.length && !holds(scope, rows[rows.length - 1])) scope = up(scope);
    if (!scope) return null;
    // Only what sits next to the list counts: in the same dialog (or outside any), and close above or below it.
    const layer = topLayer(), edge = layer || document.body, base = scope, frame = base.getBoundingClientRect();
    const side = el => !layer || holds(layer, el) === holds(layer, base);
    const close = el => { const r = el.getBoundingClientRect(); return r.right > frame.left && r.left < frame.right && r.top < frame.bottom + 300 && r.bottom > frame.top - 300; };
    const inRow = el => rows.some(r => holds(r, el));
    for (let depth = 0; scope && depth < 4; depth++) {
      for (const el of all(scope)) {
        if (!shown(el) || inRow(el) || !side(el) || !close(el)) continue;
        const cls = typeof el.className === 'string' ? el.className : '', label = el.getAttribute('aria-label') || '';
        if (PAGER.test(cls) || ((el.tagName === 'NAV' || el.getAttribute('role') === 'navigation') && /pag|trang/i.test(label))) return 'a page bar' + (label ? ` "${norm(label)}"` : '');
        if (ACTIVE.has(role(el))) { const n = name(el); if (n && MORE.test(n)) return `the control "${n.slice(0, 40)}"`; }
        if (!el.children.length) { const s = norm(el.textContent); if (s.length <= 60 && RANGE.test(s)) return `the text "${s}"`; }
      }
      if (scope === edge || scope === document.body) break;
      scope = up(scope);
    }
    return null;
  }
  // The boxes that are ticked where a control sits (its dialog, or the page): what a control "for the selected rows" would use.
  function ticked(ref) {
    const el = ref ? byRef(ref) : null, layer = topLayer();
    const root = layer && (!el || holds(layer, el)) ? layer : document;
    const out = [];
    for (const b of query(root, 'input[type=checkbox], [role=checkbox]')) {
      if (!face(b)) continue;
      if (checked(refOf(b))) out.push({ ref: refOf(b), name: name(b).slice(0, 60) });
    }
    return out;
  }
  const within = (a, b) => { const x = byRef(a), y = byRef(b); return !!(x && y && holds(x, y)); };

  // ---------- what the model is shown ----------
  function line(el) {
    const r = role(el), n = name(el), fl = flags(el);
    let s = `[${refOf(el)}] ${r} ${JSON.stringify(n)}`;
    if (r === 'combobox' && el.tagName === 'SELECT') {
      const opts = [...el.options].map(o => norm(o.textContent));
      s += ` = ${JSON.stringify(value(el))} (options: ${opts.slice(0, 10).join(' | ')}${opts.length > 10 ? ` | +${opts.length - 10}` : ''})`;
    } else if (r === 'textbox') s += ` = ${JSON.stringify(String(value(el) || '').slice(0, 80))}`;
    if (fl.length) s += ` (${fl.join(', ')})`;
    return s;
  }
  function snap(opt = {}) {
    stamp++;
    const max = opt.max || 140;
    const lines = [];
    let cut = false;
    const put = (depth, s) => { if (lines.length >= max) { cut = true; return; } lines.push('  '.repeat(depth) + s); };
    const busy = new Set();
    const mark = el => { for (let p = up(el); p && !busy.has(p); p = up(p)) busy.add(p); };
    const scope = opt.root || document.body;
    for (const el of all(scope)) { const r = role(el); if (r && (ACTIVE.has(r) || r === 'heading') && face(el)) mark(el); }
    function walk(el, depth) {
      const inner = el.tagName === 'IFRAME' ? innerDoc(el) : null;
      const kids = inner ? [inner.body] : [...el.children].filter(c => !SKIP.has(c.tagName));
      let i = 0;
      while (i < kids.length) {
        const key = k => k.tagName.toLowerCase() + (k.classList.length ? '.' + k.classList[0] : '');
        let j = i;
        while (j + 1 < kids.length && key(kids[j + 1]) === key(kids[i]) && busy.has(kids[j + 1]) === busy.has(kids[i])) j++;
        const run = j - i + 1;
        if (run >= 2 && busy.has(kids[i])) {
          // Items that are one control each, such as the entries of a menu, are short enough to list in full.
          const isControl = k => { const r = role(k); return !!(r && ACTIVE.has(r) && face(k)); };
          const plain = run <= 16 && kids.slice(i, j + 1).every(k => (isControl(k) || all(k).filter(isControl).length <= 1) && text(k).length <= 60);
          const show = run >= 6 && !plain ? [0, 1, run - 1] : [...Array(run).keys()];
          for (const k of show) {
            if (run >= 6 && !plain && k === run - 1) {
              const titles = kids.slice(i + 2, j).map(c => { const h = c.querySelector('h1,h2,h3,h4,h5,[role=heading],legend,summary'); return (h ? text(h) : text(c)).slice(0, 32); }).filter(Boolean);
              put(depth, `... ${run - 3} more "${key(kids[i])}" items like these (see {"within": ...} or read gets them): ${titles.slice(0, 24).map(x => JSON.stringify(x)).join(', ')}${titles.length > 24 ? ', ...' : ''}`);
            }
            if (isControl(kids[i + k])) { item(kids[i + k], depth); continue; }
            put(depth, `- ${key(kids[i])} ${k + 1}/${run}:`);
            item(kids[i + k], depth + 1);
          }
        } else if (run >= 8) {
          for (const k of [0, 1]) item(kids[i + k], depth);
          const hidden = kids.slice(i + 2, j).map(k => text(k).slice(0, 24)).filter(Boolean);
          put(depth, `... ${run - 3} more "${key(kids[i])}" like these: ${hidden.slice(0, 30).map(x => JSON.stringify(x)).join(', ')}${hidden.length > 30 ? ', ...' : ''}`);
          item(kids[j], depth);
        } else for (let k = i; k <= j; k++) item(kids[k], depth);
        i = j + 1;
      }
    }
    function item(c, depth) {
      if (c.tagName === 'LABEL' && (c.control || c.querySelector('input,select,textarea'))) { if (busy.has(c)) walk(c, depth); return; }
      const r = role(c);
      const f = r && (ACTIVE.has(r) || r === 'heading') ? face(c) : null;
      if (f && ACTIVE.has(r)) return put(depth, line(c));
      if (!shown(c)) return;
      if (r === 'heading') return put(depth, `heading ${JSON.stringify(text(c).slice(0, 120))}`);
      if (busy.has(c)) {
        const own = norm([...c.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(' '));
        if (own) put(depth, `text ${JSON.stringify(own.slice(0, 200))}`);
        return walk(c, depth);
      }
      const t = norm((c.innerText || '').trim().replace(/\n+/g, ' | '));
      if (!t) return;
      const bold = parseInt(getComputedStyle(c).fontWeight, 10) >= 600 && c.parentElement && parseInt(getComputedStyle(c.parentElement).fontWeight, 10) < 600;
      put(depth, `text ${JSON.stringify(t.length > 220 ? t.slice(0, 217) + '...' : t)}${bold ? ' (bold)' : ''}`);
    }
    const layer = opt.root ? null : topLayer();
    put(0, `page ${JSON.stringify(document.title)} ${location.pathname.split('/').pop()}`);
    if (layer) {
      const behind = [...document.querySelectorAll('*')].filter(e => { const r = role(e); return r && ACTIVE.has(r) && !layer.contains(e) && shown(e); }).length;
      put(0, `dialog ${JSON.stringify(layerInfo(layer).title)} covers the page (${behind} controls behind it can't be used now):`);
      walk(layer, 1);
      for (const s of document.querySelectorAll('[role=status],[role=alert]')) if (!layer.contains(s) && shown(s) && text(s)) put(0, `status ${JSON.stringify(text(s).slice(0, 160))}`);
    } else walk(scope, 0);
    for (const f of all(layer || scope)) if (f.tagName === 'INPUT' && f.type === 'file' && !face(f)) put(0, `${line(f)} (a file input that is not drawn; the "upload" step can give it a file)`);
    if (cut) lines.push(`... cut at ${max} lines; ask for a part with see {"within": target} ...`);
    return lines.join('\n');
  }
  function see(opt = {}) {
    try {
      if (opt.within != null) { const els = find(opt.within, document, {}); if (els.length !== 1) return `"within" matched ${els.length} elements`; return snap({ root: els[0], max: opt.max }); }
      return snap(opt);
    } catch (e) { return 'error: ' + e.message; }
  }
  function inspect(t, max = 2500) {
    stamp++;
    let els;
    try { els = find(t, document, { all: true }); } catch (e) { return 'error: ' + e.message; }
    if (!els.length) return 'not found';
    const live = [els[0], ...els[0].querySelectorAll('input, textarea')];
    for (const n of live) if (n.tagName === 'INPUT' || n.tagName === 'TEXTAREA') { n.setAttribute('data-now', n.type === 'checkbox' || n.type === 'radio' ? String(n.checked) : n.value); }
    const copy = els[0].cloneNode(true);
    for (const n of live) n.removeAttribute && n.removeAttribute('data-now');
    copy.querySelectorAll('script,style,svg path').forEach(n => n.remove());
    for (const n of [copy, ...copy.querySelectorAll('*')]) for (const a of [...n.attributes]) if (!/^(id|class|name|type|role|title|placeholder|value|href|for|checked|selected|disabled|contenteditable|data-|aria-)/.test(a.name)) n.removeAttribute(a.name);
    const html = copy.outerHTML.replace(/\s+/g, ' ');
    return (els.length > 1 ? `(${els.length} matches, showing the first)\n` : '') + (html.length > max ? html.slice(0, max) + ' ...(cut)' : html);
  }
  let changed = performance.now();
  const born = new WeakMap();  // When each part of the page was put in. A part that has just appeared may not be wired up yet.
  let arrowHost = null;  // The agent's own cursor. Drawing it is not a change of the page.
  function cursor(x, y) {
    if (!arrowHost || !arrowHost.isConnected) {
      arrowHost = document.createElement('div');
      arrowHost.style.cssText = 'all: initial; position: fixed; left: 0; top: 0; pointer-events: none; z-index: 2147483647';
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), arrow = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      svg.setAttribute('width', 26); svg.setAttribute('height', 30);
      arrow.setAttribute('d', 'M2 2 L2 23 L8 18 L12 27 L16 25 L12 16 L20 16 Z');
      arrow.setAttribute('fill', '#e8590c'); arrow.setAttribute('stroke', '#fff'); arrow.setAttribute('stroke-width', 2);
      svg.append(arrow); arrowHost.attachShadow({ mode: 'closed' }).append(svg);
      document.documentElement.append(arrowHost);
    } else arrowHost.style.transition = 'transform 0.07s';
    arrowHost.style.transform = `translate(${x - 2}px, ${y - 2}px)`;
  }
  const watch = () => new MutationObserver(all => {
    const list = all.filter(m => m.target !== arrowHost && ![...m.addedNodes].includes(arrowHost));
    if (!list.length) return;
    changed = performance.now();
    for (const m of list) for (const n of m.addedNodes) if (n.nodeType === 1) born.set(n, changed);
  }).observe(document.documentElement, { subtree: true, childList: true, attributes: true, characterData: true });
  const ageHere = el => { for (let p = el; p; p = p.parentElement) if (born.has(p)) return performance.now() - born.get(p); return Infinity; };
  if (document.documentElement) watch(); else document.addEventListener('DOMContentLoaded', watch);
  const own = () => performance.now() - changed;
  const still = () => { let t = own(); for (const f of document.querySelectorAll('iframe')) { const d = innerDoc(f), w = d && d.defaultView; if (w && w.__pc) t = Math.min(t, w.__pc.still()); } return t; };
  // How often has the mouse been felt here and in the frames that can be read? And is there a frame that can't be read?
  let moves = 0;
  window.addEventListener('mousemove', e => { if (e.isTrusted) moves += 1; }, true);
  const felt = () => {
    let sum = moves, sealed = false;
    for (const f of document.querySelectorAll('iframe')) {
      const d = innerDoc(f), w = d && d.defaultView;
      if (!d) sealed = true; else if (w && w.__pc) { const inner = w.__pc.felt(); sum += inner.sum; sealed = sealed || inner.sealed; }
    }
    return { sum, sealed };
  };
  // Has a timer of 120 ms (CALM), set after the last change here, run out? On a busy computer the timers of a page run late,
  // but in order: a script that draws the rest a shorter moment after that change has then had its turn.
  let timed = null, over = null;
  const calm = () => {
    const last = changed;
    if (timed !== last) { timed = last; setTimeout(() => { over = last; }, 120); }
    let all = over === last;
    for (const f of document.querySelectorAll('iframe')) { const d = innerDoc(f), w = d && d.defaultView; if (w && w.__pc && !w.__pc.calm()) all = false; }
    return all;
  };
  window.__pc = { cursor, still, calm, felt, ageHere, element: byRef, fileBox, fileNames, keyPresses, about, tell, locate, focusAll, valueOf, choose, checked, test, read, paged, ticked, within, see, inspect, layer: () => { const l = topLayer(); return l ? layerInfo(l) : null; } };
})();
