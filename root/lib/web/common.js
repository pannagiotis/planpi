// What the scripts of a page and those of a worker both have: events, addresses, timers, requests and messages. The browser
// puts this in front of page.js or worker.js, and they are one function: $ has the functions of src/python/webjs.c. What
// a script wants from outside, $.host() asks the browser for (scripts.py, workers.py), and that decides. This runs with the
// scripts and has no more rights than they. Node, Element, FarWindow, document, other() and wronged() are of the other half.
(function ($) {
"use strict";
const G = globalThis, ID = Symbol("id"), ON = Symbol("listeners");
const host = $.host, now = $.now, begun = now();
const say = (kind, ...what) => host("console", kind, what.map(show).join(" "));
function show(v, deep) {
    if (typeof v === "string") return v;
    if (v instanceof Error) return `${v.name}: ${v.message}\n${v.stack || ""}`;
    if (v instanceof Node) return v.nodeType === 1 ? `<${v.localName}>` : v.nodeName;
    if (typeof v === "object" && v !== null) { try { return JSON.stringify(v).slice(0, 2000); } catch (e) { return "[object]"; } }
    return String(v);
}
const quiet = (f, self, ...args) => { try { return f.apply(self, args); } catch (e) { complain(e); } };
function complain(e) {
    const f = G.onerror;
    let dealt = false;
    if (typeof f === "function" && !complain.busy) { complain.busy = true; try { dealt = f.call(G, String(e), here.href, 0, 0, e) === true; } catch (x) { } complain.busy = false; }
    say("error", e);
    if (!dealt) wronged(e);
}
const define = (o, name, get, set) => Object.defineProperty(o, name, { get, set, configurable: true, enumerable: true });
const hide = (o, all) => { for (const k of Object.keys(all)) Object.defineProperty(o, k, { value: all[k], writable: true, configurable: true }); return o; };

// ---- events ----
class Event {
    constructor(type, init = {}) {
        this.type = String(type);
        this.bubbles = !!init.bubbles; this.cancelable = !!init.cancelable; this.composed = !!init.composed;
        this.defaultPrevented = false; this.target = this.currentTarget = null; this.eventPhase = 0;
        this.timeStamp = now() - begun; this.isTrusted = false;
        hide(this, { _stop: 0, _path: [] });
    }
    preventDefault() { if (this.cancelable && !this._passive) this.defaultPrevented = true; }
    stopPropagation() { this._stop = Math.max(this._stop, 1); }
    stopImmediatePropagation() { this._stop = 2; }
    composedPath() { return this._path.slice(); }
    initEvent(type, bubbles, cancelable) { this.type = type; this.bubbles = !!bubbles; this.cancelable = !!cancelable; }
    get srcElement() { return this.target; }
    get returnValue() { return !this.defaultPrevented; }
    set returnValue(v) { if (!v) this.preventDefault(); }
    get cancelBubble() { return this._stop > 0; }
    set cancelBubble(v) { if (v) this.stopPropagation(); }
}
Object.assign(Event, { NONE: 0, CAPTURING_PHASE: 1, AT_TARGET: 2, BUBBLING_PHASE: 3 });
const kinds = { Event };
function kind(name, base, fields) {
    kinds[name] = { [name]: class extends base {
        constructor(type, init = {}) { super(type, init); for (const k in fields) this[k] = init[k] !== undefined ? init[k] : fields[k]; }
    } }[name];
    return kinds[name];
}
const CustomEvent = kind("CustomEvent", Event, { detail: null });
CustomEvent.prototype.initCustomEvent = function (type, b, c, detail) { this.initEvent(type, b, c); this.detail = detail; };
const UIEvent = kind("UIEvent", Event, { view: null, detail: 0 });
const keys = { ctrlKey: false, shiftKey: false, altKey: false, metaKey: false };
const MouseEvent = kind("MouseEvent", UIEvent, { ...keys, button: 0, buttons: 0, clientX: 0, clientY: 0, pageX: 0, pageY: 0, screenX: 0, screenY: 0, offsetX: 0, offsetY: 0, relatedTarget: null });
const PointerEvent = kind("PointerEvent", MouseEvent, { pointerId: 1, pointerType: "mouse", isPrimary: true, width: 1, height: 1, pressure: 0.5 });
const KeyboardEvent = kind("KeyboardEvent", UIEvent, { ...keys, key: "", code: "", keyCode: 0, which: 0, charCode: 0, repeat: false, isComposing: false });
kind("FocusEvent", UIEvent, { relatedTarget: null }); kind("InputEvent", UIEvent, { data: null, inputType: "", isComposing: false });
kind("SubmitEvent", Event, { submitter: null }); kind("MessageEvent", Event, { data: null, origin: "", source: null, ports: [] });
kind("PopStateEvent", Event, { state: null }); kind("HashChangeEvent", Event, { oldURL: "", newURL: "" });
kind("ErrorEvent", Event, { message: "", filename: "", lineno: 0, colno: 0, error: null }); kind("PromiseRejectionEvent", Event, { promise: null, reason: null });
kind("ProgressEvent", Event, { lengthComputable: false, loaded: 0, total: 0 }); kind("StorageEvent", Event, { key: null, oldValue: null, newValue: null, url: "" });
kind("WheelEvent", MouseEvent, { deltaX: 0, deltaY: 0, deltaMode: 0 }); kind("AnimationEvent", Event, { animationName: "" }); kind("TransitionEvent", Event, { propertyName: "" });
kind("ToggleEvent", Event, { oldState: "", newState: "" }); kind("PageTransitionEvent", Event, { persisted: false }); kind("BeforeUnloadEvent", Event, {});

class EventTarget {
    addEventListener(type, f, options) {
        if (!f) return;
        const o = typeof options === "object" && options ? options : { capture: !!options }, all = this[ON] || Object.defineProperty(this, ON, { value: new Map() })[ON];
        const list = all.get(type) || all.set(type, []).get(type);
        if (o.signal && o.signal.aborted || list.some(l => l.f === f && l.capture === !!o.capture)) return;
        list.push({ f, capture: !!o.capture, once: !!o.once, passive: !!o.passive });
        if (o.signal) o.signal.addEventListener("abort", () => this.removeEventListener(type, f, options));
        if (type === "click" && this[ID] > 0 && this[ID] !== BODY) $.clicks(this[ID]);
    }
    removeEventListener(type, f, options) {
        const list = this[ON] && this[ON].get(type), capture = !!(typeof options === "object" && options ? options.capture : options);
        const i = list ? list.findIndex(l => l.f === f && l.capture === capture) : -1;
        if (i >= 0) { list[i].gone = true; this[ON].set(type, list.filter(l => !l.gone)); }
    }
    dispatchEvent(e) {
        if (!(e instanceof Event)) throw new TypeError("an Event is needed");
        const path = [this];
        if (this instanceof Node) { for (let n = this.parentNode; n; n = n.parentNode) path.push(n); if (path[path.length - 1] === document && e.type !== "load") path.push(G); }
        e.target = this; e._path = path; e._stop = 0; e.defaultPrevented = false;
        const run = (t, phase) => { e.currentTarget = t; e.eventPhase = phase; listeners(t, e, phase); };
        for (let i = path.length - 1; i > 0 && !e._stop; i--) run(path[i], 1);
        if (!e._stop) run(this, 2);
        for (let i = 1; i < path.length && e.bubbles && !e._stop; i++) run(path[i], 3);
        e.currentTarget = null; e.eventPhase = 0;
        return !e.defaultPrevented;
    }
}
const made = new Map();
function inline(t, type) {                      // onclick="..."
    const code = t[ID] !== undefined && $.kind(t[ID]) === 1 ? $.get(t[ID], "on" + type) : null;
    if (!code) return null;
    if (!made.has(code)) { let f = null; try { f = new Function("event", code); } catch (e) { complain(e); } made.set(code, f); }
    return made.get(code);
}
function listeners(t, e, phase) {
    const list = t[ON] && t[ON].get(e.type);
    if (phase !== 1) {
        let f = t["on" + e.type];
        if (typeof f !== "function") f = t instanceof Element ? inline(t, e.type) : t === G && typeof f !== "function" ? inline(document.body, e.type === "load" || e.type === "resize" || e.type === "scroll" ? e.type : "-") : null;
        if (f && !(t === G && e.type === "error") && quiet(f, t, e) === false) e.preventDefault();
    }
    if (list) for (const l of list.slice()) {
        if (l.gone || e._stop === 2 || phase === 1 && !l.capture || phase === 3 && l.capture) continue;
        if (l.once) t.removeEventListener(e.type, l.f, l.capture);
        e._passive = l.passive;
        if (typeof l.f === "function") quiet(l.f, t, e); else if (typeof l.f.handleEvent === "function") quiet(l.f.handleEvent, l.f, e);
        e._passive = false;
    }
}
const fire = (t, type, init, K = Event) => { const e = new K(type, init); e.isTrusted = true; return t.dispatchEvent(e); };

// ---- addresses ----
class DOMException extends Error { constructor(message = "", name = "Error") { super(message); Object.defineProperty(this, "name", { value: name }); this.code = { NotFoundError: 8, SyntaxError: 12, SecurityError: 18, AbortError: 20 }[name] || 0; } }
const ports = { "http:": "80", "https:": "443", "ws:": "80", "wss:": "443", "ftp:": "21" };
const tidy = (s, keep) => s.replace(keep, c => { try { return encodeURIComponent(c); } catch (e) { return "%EF%BF%BD"; } });
function parts(s) {
    const m = /^([a-z][a-z0-9+.\-]*:)([^]*)$/i.exec(s);
    if (!m) return null;
    const protocol = m[1].toLowerCase(), special = protocol in ports;
    let rest = special ? m[2].replace(/^[\/\\]*/, "//").replace(/^[^?#]*/, x => x.replace(/\\/g, "/")) : m[2];
    const r = /^(?:\/\/(?:([^\/?#]*)@)?(\[[^\]\/?#]*\]|[^\/?#:]*)(?::(\d*))?)?([^?#]*)(\?[^#]*)?(#[^]*)?$/.exec(rest);
    if (!r || special && !r[2]) return null;
    const [username = "", password = ""] = (r[1] || "").split(":");
    let path = r[4] || "";
    if (special || path[0] === "/") {
        const out = [];
        const all = path.split("/").slice(1);
        all.forEach((p, i) => { if (p === ".." || /^(%2e|\.)(%2e|\.)$/i.test(p)) { out.pop(); if (i === all.length - 1) out.push(""); } else if (p !== "." && !/^%2e$/i.test(p)) out.push(p); else if (i === all.length - 1) out.push(""); });
        path = "/" + out.join("/");
    }
    return { protocol, slashes: rest.startsWith("//"), username, password, hostname: special ? (r[2] || "").toLowerCase() : r[2] || "", port: r[3] && r[3] !== ports[protocol] ? String(+r[3]) : "",
        pathname: special ? tidy(path, /[\s"<>`{}\u0080-\uffff]/gu) : path, search: r[5] && r[5] !== "?" ? tidy(r[5], /[\s"<>'\u0080-\uffff]/gu) : "", hash: r[6] && r[6] !== "#" ? tidy(r[6], /[\s"<>`\u0080-\uffff]/gu) : "" };
}
const glue = p => p.protocol + (p.slashes ? "//" + (p.username ? p.username + (p.password ? ":" + p.password : "") + "@" : "") + p.hostname + (p.port ? ":" + p.port : "") : "") + p.pathname + p.search + p.hash;
function join(s, base) {
    s = String(s).replace(/^[\0- ]+|[\0- ]+$|[\t\n\r]/g, "");
    const own = /^([a-z][a-z0-9+.\-]*:)/i.exec(s);
    if (own && !(own[1].toLowerCase() in ports && base && base.protocol === own[1].toLowerCase() && !/^[a-z+.\-0-9]+:[\/\\]/i.test(s))) return parts(s);
    if (!base) return null;
    if (own) s = s.slice(own[1].length);
    const start = base.protocol + (base.slashes ? "//" + base.hostname + (base.port ? ":" + base.port : "") : "");
    if (/^[\/\\]{2}/.test(s)) return parts(base.protocol + s);
    if (/^[\/\\]/.test(s)) return parts(start + s);
    if (s === "") return { ...base, hash: "" };
    if (s[0] === "#") return parts(start + base.pathname + base.search + s);
    if (s[0] === "?") return parts(start + base.pathname + s);
    return parts(start + base.pathname.replace(/[^\/]*$/, "") + s);
}
const decode = s => { s = s.replace(/\+/g, " "); try { return decodeURIComponent(s); } catch (e) { return s.replace(/%[0-9a-f]{2}/gi, c => { try { return decodeURIComponent(c); } catch (e) { return "\ufffd"; } }); } };
const encode = s => encodeURIComponent(String(s).replace(/[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g, "\ufffd")).replace(/%20/g, "+").replace(/[!'()~]/g, c => "%" + c.charCodeAt(0).toString(16).toUpperCase());
class URLSearchParams {
    constructor(init = "") {
        let all = [];
        if (init && typeof init === "object") all = typeof init[Symbol.iterator] === "function" ? [...init].map(([k, v]) => [String(k), String(v)]) : Object.keys(init).map(k => [k, String(init[k])]);
        else for (const one of String(init).replace(/^\?/, "").split("&")) if (one) { const i = one.indexOf("="); all.push(i < 0 ? [decode(one), ""] : [decode(one.slice(0, i)), decode(one.slice(i + 1))]); }
        hide(this, { _all: all, _then: null });
    }
    _did() { if (this._then) this._then(this.toString()); }
    append(k, v) { this._all.push([String(k), String(v)]); this._did(); }
    set(k, v) { k = String(k); const i = this._all.findIndex(e => e[0] === k); if (i < 0) this._all.push([k, String(v)]); else { this._all[i][1] = String(v); this._all = this._all.filter((e, n) => n <= i || e[0] !== k); } this._did(); }
    delete(k) { this._all = this._all.filter(e => e[0] !== String(k)); this._did(); }
    get(k) { const e = this._all.find(e => e[0] === String(k)); return e ? e[1] : null; } getAll(k) { return this._all.filter(e => e[0] === String(k)).map(e => e[1]); } has(k) { return this._all.some(e => e[0] === String(k)); }
    sort() { this._all.sort((a, b) => a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0); this._did(); } get size() { return this._all.length; }
    forEach(f, self) { for (const [k, v] of this._all) f.call(self, v, k, this); }
    *keys() { for (const e of this._all) yield e[0]; } *values() { for (const e of this._all) yield e[1]; } *entries() { for (const e of this._all) yield [e[0], e[1]]; } [Symbol.iterator]() { return this.entries(); }
    toString() { return this._all.map(([k, v]) => encode(k) + "=" + encode(v)).join("&"); }
}
class URL {
    constructor(s, base) {
        const p = join(s, base === undefined ? null : join(base, null));
        if (!p) throw new TypeError("Invalid URL: " + s);
        hide(this, { _p: p });
    }
    static canParse(s, base) { try { new URL(s, base); return true; } catch (e) { return false; } }
    static parse(s, base) { try { return new URL(s, base); } catch (e) { return null; } }
    static createObjectURL(b) { return b instanceof Blob && host("blob", b.type, b._bytes()) || "data:,"; } static revokeObjectURL(u) { host("unblob", String(u)); }      // the browser keeps them: workers and pictures want them, too
    get href() { return glue(this._p); } set href(v) { const p = join(v, null); if (!p) throw new TypeError("Invalid URL"); this._p = p; this._q = undefined; }
    get origin() { return this._p.protocol in ports ? this._p.protocol + "//" + this.host : "null"; }
    get host() { return this._p.hostname + (this._p.port ? ":" + this._p.port : ""); } set host(v) { this._change({ hostname: String(v).split(":")[0], port: String(v).split(":")[1] || "" }); }
    get searchParams() { if (!this._q) { const q = new URLSearchParams(this._p.search); q._then = s => { this._p.search = s ? "?" + s : ""; }; hide(this, { _q: q }); } return this._q; }
    _change(what) { const p = parts(glue({ ...this._p, ...what })); if (p) { this._p = p; if ("search" in what) this._q = undefined; } }
    toString() { return this.href; } toJSON() { return this.href; }
}
for (const n of ["protocol", "username", "password", "hostname", "port", "pathname", "search", "hash"])
    define(URL.prototype, n, function () { return this._p[n]; }, function (v) { v = String(v); this._change({ [n]: n === "protocol" ? v.replace(/:?$/, ":") : n === "search" ? v && v[0] !== "?" ? "?" + v : v : n === "hash" ? v && v[0] !== "#" ? "#" + v : v : v }); });
let here = new URL(host("address"));
const BASE = host("base") || null, ORIGIN = host("origin") || here.origin;      // a page without an address of its own (srcdoc) has those of the one it is in
const from = () => BASE ? join(BASE, null) : here._p;
const known = new Map();                        // links are asked for again and again
const whole = s => {
    s = String(s);
    if (/^https?:\/\/[a-z0-9.-]+\/[\w\/%=&?#;+,~.-]*$/.test(s) && !s.includes("/.")) return s;
    const base = document.baseURI, key = base + " " + s;
    let out = known.get(key);
    if (out === undefined) {
        const p = join(s, join(base, null));
        out = p ? glue(p) : s;
        if (known.size > 3000) known.clear();
        if (key.length < 2000) known.set(key, out);
    }
    return out;
};
// ---- time ----
let timers = [], lastTimer = 0;
function later(f, ms, args, every) {
    if (timers.length > 5000) return 0;
    const t = { id: ++lastTimer, f: typeof f === "function" ? f : () => (0, eval)(String(f)), when: now() + Math.max(+ms || 0, 0), args, every: every ? Math.max(+ms || 0, 20) : 0 };
    let i = timers.length;
    while (i && timers[i - 1].when > t.when) i--;
    timers.splice(i, 0, t);
    return t.id;
}
const soon = f => later(f, 0, []), stopTimer = id => { const i = timers.findIndex(t => t.id === id); if (i >= 0) timers.splice(i, 1); };

class FormData {
    constructor(form, submitter) {
        hide(this, { _all: [] });
        if (form) for (const e of form.elements) {
            const n = $.get(e[ID], "name");
            if (!n || e.disabled || e.localName === "fieldset") continue;
            if (e.localName === "select") for (const o of e.selectedOptions) this.append(n, o.value);
            else if (e.type === "checkbox" || e.type === "radio") { if (e.checked) this.append(n, e.value); }
            else if (!["submit", "button", "reset", "image", "file"].includes(e.type) || e === submitter) this.append(n, e.value);
        }
    }
    append(k, v) { this._all.push([String(k), v instanceof Blob ? v : String(v)]); }
    set(k, v) { this.delete(k); this.append(k, v); } delete(k) { this._all = this._all.filter(e => e[0] !== k); }
    get(k) { const e = this._all.find(e => e[0] === k); return e ? e[1] : null; } getAll(k) { return this._all.filter(e => e[0] === k).map(e => e[1]); } has(k) { return this._all.some(e => e[0] === k); }
    forEach(f, self) { for (const [k, v] of this._all) f.call(self, v, k, this); }
    keys() { return this._all.map(e => e[0])[Symbol.iterator](); } values() { return this._all.map(e => e[1])[Symbol.iterator](); } entries() { return this._all[Symbol.iterator](); } [Symbol.iterator]() { return this.entries(); }
}
// ---- getting things ----
class Blob {
    constructor(all = [], o = {}) { this.type = o.type || ""; hide(this, { _all: all.map(p => p instanceof Blob ? p._bytes() : bytesOf(p)) }); this.size = this._all.reduce((n, p) => n + p.byteLength, 0); }
    _bytes() { const out = new Uint8Array(this.size); let at = 0; for (const p of this._all) { out.set(new Uint8Array(p), at); at += p.byteLength; } return out.buffer; }
    text() { return Promise.resolve(host("text", this._bytes())); } arrayBuffer() { return Promise.resolve(this._bytes()); }
    slice(a, b, type = "") { return new Blob([this._bytes().slice(a, b)], { type }); }
}
class File extends Blob { constructor(all, name, o = {}) { super(all, o); this.name = name; this.lastModified = o.lastModified || Date.now(); } }
class FileReader extends EventTarget {
    _read(b, f) { soon(() => { this.result = f(b); this.readyState = 2; fire(this, "load"); fire(this, "loadend"); }); }
    readAsText(b) { this._read(b, x => host("text", x._bytes())); } readAsArrayBuffer(b) { this._read(b, x => x._bytes()); } readAsDataURL(b) { this._read(b, x => `data:${x.type};base64,` + btoa(String.fromCharCode(...new Uint8Array(x._bytes())))); }
}
const bytesOf = v => v instanceof ArrayBuffer ? v : ArrayBuffer.isView(v) ? v.buffer.slice(v.byteOffset, v.byteOffset + v.byteLength) : v instanceof Blob ? v._bytes() : host("bytes", String(v));
class Headers {
    constructor(init) { hide(this, { _all: new Map() }); if (init) for (const [k, v] of typeof init[Symbol.iterator] === "function" ? init : Object.entries(init)) this.append(k, v); }
    append(k, v) { k = String(k).toLowerCase(); this._all.set(k, this._all.has(k) ? this._all.get(k) + ", " + v : String(v)); } set(k, v) { this._all.set(String(k).toLowerCase(), String(v)); }
    get(k) { return this._all.get(String(k).toLowerCase()) ?? null; } has(k) { return this._all.has(String(k).toLowerCase()); } delete(k) { this._all.delete(String(k).toLowerCase()); }
    forEach(f, self) { for (const [k, v] of this._all) f.call(self, v, k, this); } keys() { return this._all.keys(); } values() { return this._all.values(); } entries() { return this._all.entries(); } [Symbol.iterator]() { return this._all[Symbol.iterator](); }
    getSetCookie() { return []; }
}
class AbortSignal extends EventTarget {
    constructor() { super(); this.aborted = false; this.reason = undefined; this.onabort = null; }
    throwIfAborted() { if (this.aborted) throw this.reason; }
    static abort(r) { const c = new AbortController(); c.abort(r); return c.signal; } static timeout(ms) { const c = new AbortController(); later(() => c.abort(new DOMException("it took too long", "TimeoutError")), ms, []); return c.signal; }
    static any(all) { const c = new AbortController(); for (const s of all) { if (s.aborted) c.abort(s.reason); else s.addEventListener("abort", () => c.abort(s.reason)); } return c.signal; }
}
class AbortController { constructor() { this.signal = new AbortSignal(); } abort(r) { const s = this.signal; if (s.aborted) return; s.aborted = true; s.reason = r === undefined ? new DOMException("stopped", "AbortError") : r; fire(s, "abort"); } }
function bodyOf(b, headers) {                   // what is sent; says its kind if the script didn't
    const kindIs = k => { if (!headers.has("content-type")) headers.set("content-type", k); };
    if (b === null || b === undefined) return null;
    if (b instanceof URLSearchParams) { kindIs("application/x-www-form-urlencoded;charset=UTF-8"); return b.toString(); }
    if (b instanceof FormData) {
        const line = "----planpi" + Math.random().toString(36).slice(2), out = [], name = s => s.replace(/"/g, "%22").replace(/\r?\n/g, "%0D%0A");
        for (const [k, v] of b._all) { if (v instanceof Blob) out.push(`--${line}\r\nContent-Disposition: form-data; name="${name(k)}"; filename="${name(v.name || "blob")}"\r\nContent-Type: ${v.type || "application/octet-stream"}\r\n\r\n`, v, "\r\n"); else out.push(`--${line}\r\nContent-Disposition: form-data; name="${name(k)}"\r\n\r\n${v}\r\n`); }
        kindIs("multipart/form-data; boundary=" + line);
        return new Blob([...out, `--${line}--\r\n`])._bytes();
    }
    if (b instanceof Blob) { if (b.type) kindIs(b.type); return b._bytes(); }
    if (b instanceof ArrayBuffer || ArrayBuffer.isView(b)) return bytesOf(b);
    kindIs("text/plain;charset=UTF-8");
    return String(b);
}
class Body {
    _init(b) { hide(this, { _b: b, _used: false }); }
    get bodyUsed() { return this._used; } get body() { return null; }
    _take() { if (this._used) return Promise.reject(new TypeError("it was read already")); this._used = true; return Promise.resolve(this._b); }
    text() { return this._take().then(b => b === null ? "" : typeof b === "string" ? b : host("text", bytesOf(b))); } json() { return this.text().then(JSON.parse); }
    arrayBuffer() { return this._take().then(b => b === null ? new ArrayBuffer(0) : bytesOf(b)); } blob() { return this.arrayBuffer().then(b => new Blob([b], { type: this.headers.get("content-type") || "" })); } bytes() { return this.arrayBuffer().then(b => new Uint8Array(b)); }
    formData() { return this.text().then(s => { const f = new FormData(); for (const [k, v] of new URLSearchParams(s)) f.append(k, v); return f; }); }
}
class Request extends Body {
    constructor(input, o = {}) {
        super();
        const from = input instanceof Request ? input : null;
        this.url = from ? from.url : whole(input);
        this.method = String(o.method || (from ? from.method : "GET")).toUpperCase(); this.headers = new Headers(o.headers || (from ? from.headers : undefined)); this.credentials = o.credentials || (from ? from.credentials : "same-origin"); this.signal = o.signal || (from ? from.signal : null); this.mode = o.mode || "cors"; this.cache = o.cache || "default"; this.redirect = o.redirect || "follow";
        this._init(o.body !== undefined ? bodyOf(o.body, this.headers) : from ? from._b : null);
    }
    clone() { return new Request(this); }
}
class Response extends Body {
    constructor(b = null, o = {}) { super(); this.status = o.status === undefined ? 200 : o.status; this.statusText = o.statusText || ""; this.headers = new Headers(o.headers); this.url = o.url || ""; this.redirected = !!o.redirected; this.type = "basic"; this._init(b === null ? null : bodyOf(b, this.headers)); }
    get ok() { return this.status >= 200 && this.status < 300; }
    clone() { return new Response(this._b, { status: this.status, statusText: this.statusText, headers: this.headers, url: this.url }); }
    static json(v, o = {}) { return new Response(JSON.stringify(v), { ...o, headers: { "content-type": "application/json", ...o.headers } }); } static error() { return new Response(null, { status: 0 }); } static redirect(url, status = 302) { return new Response(null, { status, headers: { location: url } }); }
}
const asked = new Map();
let lastAsked = 0;
function get(r, done) {                         // done(error, status, url, headers, bytes)
    const id = ++lastAsked;
    asked.set(id, done);
    if (/^blob:/i.test(r.url)) {
        const kind = host("blobkind", r.url), bytes = kind === null ? null : host("blobdata", r.url);
        soon(() => { if (asked.delete(id)) bytes ? done(null, 200, r.url, [["content-type", kind], ["content-length", String(bytes.byteLength)]], bytes) : done("there is no such blob"); });
        return id;
    }
    const wrong = host("fetch", id, r.method, r.url, JSON.stringify([...r.headers]), r._b, r.credentials === "omit" ? "" : "cookies");
    if (wrong) { asked.delete(id); soon(() => done(wrong)); }
    return id;
}
function fetch(input, o) {
    return new Promise((yes, no) => {
        const r = new Request(input, o);
        if (r.signal && r.signal.aborted) return no(r.signal.reason);
        if (/^data:/i.test(r.url)) { const m = /^data:([^,]*?)(;base64)?,([^]*)$/i.exec(r.url); return yes(new Response(m[2] ? Uint8Array.from(atob(decodeURIComponent(m[3])), c => c.charCodeAt(0)) : decodeURIComponent(m[3]), { headers: { "content-type": m[1] || "text/plain" } })); }
        const id = get(r, (wrong, status, url, headers, bytes) => { if (wrong) return no(new TypeError("Failed to fetch: " + wrong)); const a = new Response(null, { status, headers, url, redirected: url !== r.url }); a._b = bytes; yes(a); });
        if (r.signal) r.signal.addEventListener("abort", () => { if (asked.delete(id)) no(r.signal.reason); });
    });
}
class XMLHttpRequest extends EventTarget {
    constructor() { super(); this.readyState = this.status = this.timeout = 0; this.statusText = this.responseText = this.responseURL = this.responseType = ""; this.response = ""; this.responseXML = null; this.withCredentials = false; this.upload = new EventTarget(); hide(this, { _h: new Headers(), _id: 0, _r: null }); }
    open(method, url, async = true) { this._r = { method: String(method).toUpperCase(), url: whole(url), async }; this._h = new Headers(); this._id = 0; this.status = 0; this._state(1); }
    setRequestHeader(k, v) { if (this.readyState !== 1) throw new DOMException("open() comes first", "InvalidStateError"); this._h.append(k, v); }
    overrideMimeType() { }
    _state(n) { this.readyState = n; fire(this, "readystatechange"); }
    _done(wrong, status, url, headers, bytes) {
        if (wrong) { this.status = 0; this._state(4); fire(this, "error", {}, kinds.ProgressEvent); fire(this, "loadend", {}, kinds.ProgressEvent); return; }
        this.status = status; this.responseURL = url; hide(this, { _back: new Headers(headers) });
        const type = this.responseType;
        const s = type === "arraybuffer" || type === "blob" ? "" : typeof bytes === "string" ? bytes : host("text", bytes);
        if (type === "" || type === "text") this.responseText = this.response = s;
        else if (type === "json") { try { this.response = JSON.parse(s); } catch (e) { this.response = null; } }
        else if (type === "document") this.response = this.responseXML = other(s);
        else this.response = type === "blob" ? new Blob([bytes], { type: this._back.get("content-type") || "" }) : bytes;
        this._state(2); this._state(3); this._state(4);
        const size = { loaded: s.length, total: s.length, lengthComputable: true };
        fire(this, "progress", size, kinds.ProgressEvent); fire(this, "load", size, kinds.ProgressEvent); fire(this, "loadend", size, kinds.ProgressEvent);
    }
    send(b = null) {
        if (this.readyState !== 1) throw new DOMException("open() comes first", "InvalidStateError");
        const r = { method: this._r.method, url: this._r.url, headers: this._h, _b: /^(GET|HEAD)$/.test(this._r.method) ? null : bodyOf(b, this._h), credentials: "same-origin" };
        fire(this, "loadstart", {}, kinds.ProgressEvent);
        if (!this._r.async) {
            const s = host("fetchnow", r.method, r.url, JSON.stringify([...r.headers]), r._b);
            if (!s) { this._done("no answer"); throw new DOMException("no answer", "NetworkError"); }
            const at = s.indexOf("\n"), [status, url, headers] = JSON.parse(s.slice(0, at));
            this._done(null, status, url, headers, /^(arraybuffer|blob)$/.test(this.responseType) ? host("answered") : s.slice(at + 1));
            return;
        }
        this._id = get(r, (...a) => this._done(...a));
        if (this.timeout) { const id = this._id; later(() => { if (asked.delete(id)) { this._state(4); fire(this, "timeout", {}, kinds.ProgressEvent); } }, this.timeout, []); }
    }
    abort() { if (asked.delete(this._id)) { this.status = 0; this._state(4); fire(this, "abort", {}, kinds.ProgressEvent); this.readyState = 0; } }
    getResponseHeader(k) { return this._back ? this._back.get(k) : null; }
    getAllResponseHeaders() { return this._back ? [...this._back].map(([k, v]) => `${k}: ${v}\r\n`).join("") : ""; }
}
Object.assign(XMLHttpRequest, { UNSENT: 0, OPENED: 1, HEADERS_RECEIVED: 2, LOADING: 3, DONE: 4 }); Object.assign(XMLHttpRequest.prototype, { UNSENT: 0, OPENED: 1, HEADERS_RECEIVED: 2, LOADING: 3, DONE: 4 });

// ---- small things ----
const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
function btoa(s) {
    s = String(s);
    let out = "";
    for (let i = 0; i < s.length; i += 3) {
        const a = s.charCodeAt(i), b = s.charCodeAt(i + 1), c = s.charCodeAt(i + 2);
        if (a > 255 || b > 255 || c > 255) throw new DOMException("only characters up to 255", "InvalidCharacterError");
        out += letters[a >> 2] + letters[(a & 3) << 4 | b >> 4] + (isNaN(b) ? "=" : letters[(b & 15) << 2 | c >> 6]) + (isNaN(c) ? "=" : letters[c & 63]);
    }
    return out;
}
function atob(s) {
    s = String(s).replace(/[\t\n\f\r ]/g, "").replace(/={1,2}$/, "");
    if (/[^A-Za-z0-9+\/]/.test(s) || s.length % 4 === 1) throw new DOMException("this isn't base64", "InvalidCharacterError");
    let out = "", have = 0, bits = 0;
    for (const c of s) { have = have << 6 | letters.indexOf(c); bits += 6; if (bits >= 8) { bits -= 8; out += String.fromCharCode(have >> bits & 255); have &= (1 << bits) - 1; } }
    return out;
}
class TextEncoder { get encoding() { return "utf-8"; } encode(s = "") { return new Uint8Array(host("bytes", String(s))); } encodeInto(s, to) { const b = this.encode(s).subarray(0, to.length); to.set(b); return { read: s.length, written: b.length }; } }
class TextDecoder { constructor(name = "utf-8") { this.encoding = String(name).toLowerCase(); this.fatal = false; this.ignoreBOM = false; } decode(b) { return b === undefined ? "" : host("text", bytesOf(b)); } }
function structuredClone(v, seen = new Map()) {
    if (typeof v !== "object" || v === null) { if (typeof v === "function" || typeof v === "symbol") throw new DOMException("it can't be copied", "DataCloneError"); return v; }
    if (seen.has(v)) return seen.get(v);
    if (v instanceof Date) return new Date(v);
    if (v instanceof RegExp) return new RegExp(v.source, v.flags);
    if (v instanceof ArrayBuffer) return v.slice(0);
    if (ArrayBuffer.isView(v)) return new v.constructor(v);
    const out = Array.isArray(v) ? [] : v instanceof Map ? new Map() : v instanceof Set ? new Set() : {};
    seen.set(v, out);
    if (v instanceof Map) for (const [k, x] of v) out.set(structuredClone(k, seen), structuredClone(x, seen));
    else if (v instanceof Set) for (const x of v) out.add(structuredClone(x, seen));
    else for (const k of Object.keys(v)) out[k] = structuredClone(v[k], seen);
    return out;
}
const two = n => String(n).padStart(2, "0"), group = s => s.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
class NumberFormat {
    constructor(l, o = {}) { hide(this, { _o: o }); }
    format(v) { const o = this._o, x = Number(v) * (o.style === "percent" ? 100 : 1), low = o.minimumFractionDigits ?? (o.style === "currency" ? 2 : 0), high = Math.max(o.maximumFractionDigits ?? (o.style === "currency" ? 2 : o.style === "percent" ? 0 : 3), low); if (!isFinite(x)) return isNaN(x) ? "NaN" : x < 0 ? "-∞" : "∞"; let [a, b = ""] = Math.abs(x).toFixed(Math.min(high, 20)).split("."); while (b.length > low && b.endsWith("0")) b = b.slice(0, -1); a = a.padStart(o.minimumIntegerDigits || 1, "0"); const s = (o.useGrouping === false ? a : group(a)) + (b ? "." + b : ""); return (x < 0 ? "-" : "") + (o.style === "currency" ? ({ EUR: "€", USD: "$", GBP: "£", JPY: "¥" }[o.currency] || o.currency + " ") + s : s) + (o.style === "percent" ? "%" : ""); }
    formatToParts(v) { return [{ type: "integer", value: this.format(v) }]; } resolvedOptions() { return { locale: "en", numberingSystem: "latn", ...this._o }; } static supportedLocalesOf(l) { return [].concat(l || []); }
}
const months = "January February March April May June July August September October November December".split(" "), days = "Sunday Monday Tuesday Wednesday Thursday Friday Saturday".split(" ");
class DateTimeFormat {
    constructor(l, o = {}) { hide(this, { _o: o }); }
    format(d) {
        const o = this._o, x = d === undefined ? new Date() : new Date(d), out = [], none = !(o.weekday || o.year || o.month || o.day || o.hour || o.minute || o.second || o.dateStyle || o.timeStyle);
        if (isNaN(x)) throw new RangeError("Invalid time value");
        const long = o.dateStyle && o.dateStyle !== "short" || o.month && !/numeric|2-digit/.test(o.month);
        if (o.weekday || o.dateStyle === "full") out.push(o.weekday === "short" ? days[x.getDay()].slice(0, 3) : days[x.getDay()]);
        if (long) out.push([o.dateStyle === "medium" || o.month === "short" ? months[x.getMonth()].slice(0, 3) : months[x.getMonth()], o.day || o.dateStyle ? x.getDate() : ""].filter(Boolean).join(" "), ...(o.year || o.dateStyle ? [x.getFullYear()] : []));
        else if (none || o.dateStyle || o.year || o.month || o.day) out.push([none || o.dateStyle || o.month ? x.getMonth() + 1 : 0, none || o.dateStyle || o.day ? x.getDate() : 0, none || o.dateStyle || o.year ? x.getFullYear() : 0].filter(Boolean).join("/"));
        if (o.hour || o.minute || o.second || o.timeStyle) { const h = x.getHours(), half = o.hour12 !== false; out.push((half ? h % 12 || 12 : two(h)) + ":" + two(x.getMinutes()) + (o.second || o.timeStyle && o.timeStyle !== "short" ? ":" + two(x.getSeconds()) : "") + (half ? h < 12 ? " AM" : " PM" : "")); }
        return out.join(", ");
    }
    formatToParts(d) { const x = d === undefined ? new Date() : new Date(d); return [["month", two(x.getMonth() + 1)], ["day", two(x.getDate())], ["year", String(x.getFullYear())], ["hour", two(x.getHours())], ["minute", two(x.getMinutes())], ["second", two(x.getSeconds())]].map(([type, value]) => ({ type, value })); }
    resolvedOptions() { return { locale: "en", timeZone: "UTC", calendar: "gregory", numberingSystem: "latn" }; } static supportedLocalesOf(l) { return [].concat(l || []); }
}
const Intl = { NumberFormat, DateTimeFormat, Collator: class { compare(a, b) { return a < b ? -1 : a > b ? 1 : 0; } resolvedOptions() { return { locale: "en" }; } }, PluralRules: class { select(n) { return n === 1 ? "one" : "other"; } resolvedOptions() { return { locale: "en" }; } },
    ListFormat: class { format(l) { l = [...l]; return l.length < 2 ? l.join("") : l.slice(0, -1).join(", ") + " and " + l[l.length - 1]; } }, RelativeTimeFormat: class { format(n, u) { const a = Math.abs(n); u = String(u).replace(/s$/, "") + (a === 1 ? "" : "s"); return n < 0 ? `${a} ${u} ago` : `in ${a} ${u}`; } }, getCanonicalLocales: l => [].concat(l || []) };
for (const [K, name] of [[NumberFormat, "NumberFormat"], [DateTimeFormat, "DateTimeFormat"]]) Intl[name] = new Proxy(K, { apply: (t, self, a) => new K(...a) });     // both work without new
hide(Number.prototype, { toLocaleString(l, o) { return new NumberFormat(l, o).format(this); } });
hide(Date.prototype, { toLocaleDateString(l, o = {}) { return new DateTimeFormat(l, o.weekday || o.year || o.month || o.day || o.dateStyle ? o : { ...o, year: "numeric", month: "numeric", day: "numeric" }).format(this); }, toLocaleTimeString(l, o = {}) { return new DateTimeFormat(l, o.hour || o.minute || o.second || o.timeStyle ? o : { ...o, hour: "numeric", minute: "2-digit", second: "2-digit" }).format(this); }, toLocaleString(l, o) { return o ? new DateTimeFormat(l, o).format(this) : this.toLocaleDateString(l) + ", " + this.toLocaleTimeString(l); } });

// ---- other pages: those in this one, and the ones around it ----
// Nothing is shared with them. What is sent goes as text through the browser, which knows who sends it and says so.
function pack(v, given = []) {
    const all = [], seen = new Map();
    const wrong = what => { throw new DOMException(what + " can't be sent", "DataCloneError"); };
    const put = v => {
        if (v === null || typeof v === "string" || typeof v === "boolean") return v;
        if (typeof v === "number") return Number.isFinite(v) && !Object.is(v, -0) ? v : { n: Object.is(v, -0) ? "-0" : String(v) };
        if (v === undefined) return { u: 1 };
        if (typeof v === "bigint") return { b: String(v) };
        if (typeof v !== "object" || v instanceof Node || v === G || v instanceof FarWindow) wrong(typeof v);
        if (seen.has(v)) return { o: seen.get(v) };
        const at = all.length;
        seen.set(v, at); all.push(null);
        const port = given.indexOf(v);
        if (port >= 0 && v instanceof MessagePort) all[at] = ["p", port];
        else if (v instanceof MessagePort) wrong("a port");
        else if (v instanceof Date) all[at] = ["d", put(v.getTime())];
        else if (v instanceof RegExp) all[at] = ["r", v.source, v.flags];
        else if (v instanceof Error) all[at] = ["e", String(v.name), String(v.message)];
        else if (v instanceof Blob) all[at] = ["f", v.type, coded(v._bytes()), v instanceof File ? v.name : null];
        else if (v instanceof ArrayBuffer) all[at] = ["y", "", coded(v)];
        else if (ArrayBuffer.isView(v)) all[at] = ["y", v.constructor.name, coded(v.buffer.slice(v.byteOffset, v.byteOffset + v.byteLength))];
        else if (v instanceof Map) all[at] = ["m", [...v].map(([k, x]) => [put(k), put(x)])];
        else if (v instanceof Set) all[at] = ["s", [...v].map(put)];
        else if (Array.isArray(v)) all[at] = ["a", Array.from(v, put)];
        else all[at] = ["o", Object.keys(v).map(k => [k, put(v[k])])];
        return { o: at };
    };
    const top = put(v);
    return JSON.stringify([top, all]);
}
const coded = b => { const a = new Uint8Array(b), out = []; for (let i = 0; i < a.length; i += 3000) out.push(String.fromCharCode(...a.subarray(i, i + 3000))); return btoa(out.join("")); };
const decoded = s => Uint8Array.from(atob(s), c => c.charCodeAt(0)).buffer;
const arrays = { DataView, Int8Array, Uint8Array, Uint8ClampedArray, Int16Array, Uint16Array, Int32Array, Uint32Array, Float32Array, Float64Array, BigInt64Array, BigUint64Array };
function unpack(json, ports) {
    const [top, all] = JSON.parse(json), done = [];
    const get = v => {
        if (typeof v !== "object" || v === null) return v;
        if ("n" in v) return Number(v.n);
        if ("u" in v) return undefined;
        if ("b" in v) return BigInt(v.b);
        const at = v.o;
        if (at in done) return done[at];
        const [kind, a, b, c] = all[at];
        if (kind === "p") return done[at] = ports[a];
        if (kind === "d") return done[at] = new Date(get(a));
        if (kind === "r") return done[at] = new RegExp(a, b);
        if (kind === "e") { const e = new ({ TypeError, RangeError, SyntaxError, ReferenceError }[a] || Error)(b); if (e.name !== a) hide(e, { name: a }); return done[at] = e; }
        if (kind === "f") return done[at] = c === null ? new Blob([decoded(b)], { type: a }) : new File([decoded(b)], c, { type: a });
        if (kind === "y") { const bytes = decoded(b); return done[at] = a in arrays ? new arrays[a](bytes) : bytes; }
        const out = done[at] = kind === "a" ? [] : kind === "m" ? new Map() : kind === "s" ? new Set() : {};
        if (kind === "m") for (const [k, x] of a) out.set(get(k), get(x));
        else if (kind === "s") for (const x of a) out.add(get(x));
        else if (kind === "a") for (const x of a) out.push(get(x));
        else for (const [k, x] of a) Object.defineProperty(out, k, { value: get(x), writable: true, enumerable: true, configurable: true });
        return out;
    };
    return get(top);
}
const far = new Map();                          // number of the end that is elsewhere on the way to here: the port
class MessagePort extends EventTarget {
    constructor() { super(); hide(this, { _peer: null, _end: -1, _open: false, _queue: [], _gone: false, _on: null }); }
    postMessage(data, options) {
        const given = givenIn(options);
        if (given.includes(this)) throw new DOMException("a port can't be sent through itself", "DataCloneError");
        if (this._gone) return;
        if (this._end < 0) { const p = this._peer, m = { json: pack(data, given), ports: given.map(moved) }; if (p) p._take(m); }
        else host("through", this._end, pack(data, given), JSON.stringify(given.map(sent)));
    }
    _take(m) { this._queue.push(m); if (this._open) soon(() => this._give()); }
    _give() { const m = this._open && !this._gone && this._queue.shift(); if (m) message(this, m.json, m.ports, "", null); }
    start() { if (!this._open) { this._open = true; for (const m of this._queue) soon(() => this._give()); } }
    close() { this._gone = true; this._queue = []; if (this._end >= 0) far.delete(this._end); }
    get onmessage() { return this._on; } set onmessage(f) { this._on = f; this.start(); }
}
class MessageChannel { constructor() { this.port1 = new MessagePort(); this.port2 = new MessagePort(); this.port1._peer = this.port2; this.port2._peer = this.port1; } }
const givenIn = o => { const all = [...(Array.isArray(o) ? o : o && o.transfer || [])].filter(p => p instanceof MessagePort); if (all.some(p => p._gone) || new Set(all).size < all.length) throw new DOMException("this port is gone", "DataCloneError"); return all; };
function moved(p) {                             // to somebody else on this page: a new one takes its place
    const n = new MessagePort();
    n._end = p._end; n._queue = p._queue; n._peer = p._peer;
    if (n._peer) n._peer._peer = n;
    if (n._end >= 0) far.set(n._end, n);
    p._gone = true; p._queue = []; p._peer = null;
    return n;
}
function sent(p) {                              // to another page: from now on the browser is between the two ends
    const queue = p._queue, peer = p._peer;
    if (p._end < 0) {
        const n = host("channel");
        if (typeof n !== "number") throw new DOMException("too many ports", "DataCloneError");
        p._end = n;
        if (peer) { peer._end = n + 1; peer._peer = null; far.set(n + 1, peer); }
    } else far.delete(p._end);
    p._gone = true; p._queue = []; p._peer = null;
    if (queue.length) soon(() => { for (const m of queue) host("again", p._end, m.json, JSON.stringify(m.ports.map(sent))); });
    return p._end;
}
const received = json => JSON.parse(json).map(end => { const p = new MessagePort(); p._end = end; far.set(end, p); return p; });
function message(target, json, ports, origin, source) {
    let data = null, type = "message";
    try { data = unpack(json, ports); } catch (e) { type = "messageerror"; }
    fire(target, type, { data, origin, source, ports }, kinds.MessageEvent);
}

// ---- what both have ----
const shared = {
    MessageChannel, MessagePort, Intl, URL, URLSearchParams, FormData, Blob, File, FileReader, Headers, Request, Response, AbortController, AbortSignal, XMLHttpRequest, DOMException, TextEncoder, TextDecoder,
    fetch, btoa, atob, structuredClone,
    console: { log: (...a) => say("log", ...a), info: (...a) => say("log", ...a), debug: (...a) => say("log", ...a), warn: (...a) => say("warning", ...a), error: (...a) => say("error", ...a), trace() { }, dir: a => say("log", a), table: a => say("log", a), group() { }, groupCollapsed() { }, groupEnd() { }, time() { }, timeEnd() { }, timeLog() { }, count() { }, clear() { }, assert(ok, ...a) { if (!ok) say("error", "Assertion failed:", ...a); } },
    setTimeout: (f, ms, ...a) => later(f, ms, a, false), setInterval: (f, ms, ...a) => later(f, ms, a, true), clearTimeout: stopTimer, clearInterval: stopTimer, setImmediate: (f, ...a) => later(f, 0, a), clearImmediate: stopTimer,
    queueMicrotask: f => { Promise.resolve().then(() => quiet(f, undefined)); },
    performance: { now: () => now() - begun, timeOrigin: Date.now(), mark: name => ({ name, startTime: now() - begun }), measure: name => ({ name, duration: 0 }), clearMarks() { }, clearMeasures() { }, getEntries: () => [], getEntriesByType: () => [], getEntriesByName: () => [], timing: { navigationStart: Date.now() }, navigation: { type: 0 } },
    crypto: { getRandomValues(a) { new Uint8Array(a.buffer, a.byteOffset, a.byteLength).set(new Uint8Array(host("random", a.byteLength))); return a; }, randomUUID() { const b = [...new Uint8Array(host("random", 16))]; b[6] = b[6] & 15 | 64; b[8] = b[8] & 63 | 128; const s = b.map(x => x.toString(16).padStart(2, "0")).join(""); return [s.slice(0, 8), s.slice(8, 12), s.slice(12, 16), s.slice(16, 20), s.slice(20)].join("-"); } },
    isSecureContext: from().protocol === "https:", crossOriginIsolated: false, origin: ORIGIN,
};
const rejections = new Map();
const calls = {                                 // for the browser
    due() { return timers.length ? Math.max(0, timers[0].when - now()) : -1; },
    tick() {                                    // one of them: then promises have their turn
        const t = timers[0];
        if (!t || t.when > now()) return calls.due();
        timers.shift();
        if (t.every) { t.when = now() + t.every; let i = timers.length; while (i && timers[i - 1].when > t.when) i--; timers.splice(i, 0, t); }
        quiet(t.f, G, ...t.args);
        return calls.due();
    },
    fetched(id, wrong, status, url, headers, bytes) { const f = asked.get(id); if (!f) return; asked.delete(id); quiet(f, undefined, wrong, status, url, wrong ? null : JSON.parse(headers), bytes); },
    through(end, json, ports) { const p = far.get(end); if (p) p._take({ json, ports: received(ports) }); },
    rejected(promise, reason, handled) {
        if (handled) { rejections.delete(promise); return; }
        rejections.set(promise, reason);
        if (rejections.size === 1) soon(() => { for (const [p, r] of rejections) if (fire(G, "unhandledrejection", { promise: p, reason: r, cancelable: true }, kinds.PromiseRejectionEvent)) { say("error", "Uncaught (in promise)", r); wronged(r); } rejections.clear(); });
    },
};
