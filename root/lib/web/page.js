// The document as scripts know it, made of the functions of src/python/webjs.c ($): those know nodes by their
// numbers. It goes on where common.js ends.
const [ROOT, HEAD, BODY] = $.root();
const nodes = [];                               // number: what scripts have for it
let version = 0;                                // counts the changes of the tree
let observers = [], custom = new Map(), upgrading = null, scrollTop = 0, focused = -1, userActs = false;
// ---- nodes ----
class NodeList extends Array { item(i) { return this[i] || null; } }
class HTMLCollection extends Array { item(i) { return this[i] || null; } namedItem(n) { return this.find(e => e.id === n || e.getAttribute("name") === n) || null; } }
for (const K of [NodeList, HTMLCollection]) Object.defineProperty(K, Symbol.species, { value: Array });
const list = (ids, K = NodeList) => { const out = new K(); for (let i = 0; i < ids.length; i++) out[i] = wrap(ids[i]); return out; };
function live(find, K = HTMLCollection) {       // changes with the page
    let have = null, at = -1;
    const get = () => { if (at !== version) { have = list(find(), K); at = version; } return have; };
    return new Proxy(new K(), {
        get: (t, k) => { const v = Reflect.get(get(), k); return v === undefined && K === HTMLCollection && typeof k === "string" ? get().namedItem(k) || undefined : v; },
        has: (t, k) => Reflect.has(get(), k), ownKeys: () => Reflect.ownKeys(get()),
        getOwnPropertyDescriptor: (t, k) => { const d = Reflect.getOwnPropertyDescriptor(get(), k); if (d && k !== "length") d.configurable = true; return k === "length" ? { ...Reflect.getOwnPropertyDescriptor(t, k), value: get().length } : d; },
    });
}
const byName = {                                // form.email is the field with this name
    get(t, k, self) { return typeof k === "symbol" || k in t ? Reflect.get(t, k, self) : fieldOf(t, k); },
};
function fieldOf(form, name) {
    const all = nodes[form[ID]].elements;
    return /^\d+$/.test(name) || !(name in Array.prototype) ? all[name] : undefined;
}
function wrap(id) {
    if (id < 0) return null;
    if (nodes[id]) return nodes[id];
    const k = $.kind(id);
    if (k === 1) {
        const tag = $.tag(id), K = custom.get(tag);
        let e = Object.create((classes[tag] || (tag.includes("-") ? HTMLElement : HTMLUnknownElement)).prototype);
        e[ID] = id;
        if (tag === "form") e = new Proxy(e, byName);
        nodes[id] = e;
        if (K) upgrade(e, K);
        return e;
    }
    const e = Object.create((k === 3 ? Text : k === 8 ? Comment : DocumentFragment).prototype);
    e[ID] = id;
    return nodes[id] = e;
}
const idOf = n => { if (!(n instanceof Node) || n[ID] === undefined) throw new TypeError("a node is needed"); return n[ID]; };
const childIds = id => { const out = []; for (let c = $.first(id); c >= 0; c = $.next(c)) out.push(c); return out; };
const elementIds = id => childIds(id).filter(c => $.kind(c) === 1);
function tell(id, type, more) {                 // MutationObserver
    if (!observers.length) return;
    for (const o of observers) for (const [target, want] of o._of) {
        if (!(type === "childList" ? want.childList : type === "attributes" ? want.attributes || want.attributeOldValue || want.attributeFilter : want.characterData)) continue;
        if (want.attributeFilter && type === "attributes" && !want.attributeFilter.includes(more.attributeName)) continue;
        let up = id;
        if (target === document) up = $.there(id) ? -5 : -1;
        else if (want.subtree) while (up >= 0 && up !== target[ID]) up = $.up(up);
        if (up !== -5 && up !== target[ID]) continue;
        if (!o._records.length) queueMicrotask(() => { const r = o.takeRecords(); if (r.length) quiet(o._f, o, r, o); });
        o._records.push({ type, target: wrap(id), addedNodes: [], removedNodes: [], attributeName: null, attributeNamespace: null, oldValue: null, previousSibling: null, nextSibling: null, ...more });
    }
}
function put(parent, child, before) {
    const p = idOf(parent), c = idOf(child), fragment = $.kind(c) === 11, added = fragment ? childIds(c) : [c], from = $.up(c);
    if (from >= 0) { tell(from, "childList", { removedNodes: [child] }); }
    $.put(p, c, before ? idOf(before) : null);
    version++;
    if (observers.length) tell(p, "childList", { addedNodes: list(added) });
    if ($.there(p)) for (const a of added) arrived(a);
    return child;
}
function cut(id) {
    const p = $.up(id);
    if (p < 0) return;
    const was = custom.size && $.there(id);
    $.cut(id);
    version++;
    if (observers.length) tell(p, "childList", { removedNodes: [wrap(id)] });
    if (was) each(id, e => { if (typeof e.disconnectedCallback === "function") quiet(e.disconnectedCallback, e); });
}
function each(id, f) {                          // the elements in it that a script has defined
    if ($.kind(id) !== 1) return;
    if (custom.has($.tag(id))) f(wrap(id));
    if ($.first(id) >= 0) for (const c of $.find(id, [...custom.keys()].join(), true)) f(wrap(c));
}
function arrived(id) {                          // it is on the page now
    if ($.kind(id) !== 1) return;
    const tag = $.tag(id);
    if (tag === "script") start(id);
    const own = $.get(id, "id");
    if (own) nameIt(own);
    if (tag === "iframe") nameFrame(id);
    if ($.first(id) >= 0) for (const s of $.find(id, "script,[id],iframe", true)) { if ($.tag(s) === "script") start(s); else { const n = $.get(s, "id"); if (n) nameIt(n); if ($.tag(s) === "iframe") nameFrame(s); } }
    if (custom.size) each(id, e => { if (typeof e.connectedCallback === "function") quiet(e.connectedCallback, e); });
}
function nameIt(name) {                         // an element with an id is a variable, too, if there is no other with this name
    if (name in G) return;
    Object.defineProperty(G, name, { get: () => document.getElementById(name) || undefined, set: v => Object.defineProperty(G, name, { value: v, writable: true, configurable: true, enumerable: true }), configurable: true });
}
function nameFrame(id) {                        // frames.name
    const name = $.get(id, "name");
    if (name && !(name in G)) Object.defineProperty(G, name, { get: () => { const e = ask(`iframe[name="${name.replace(/["\\]/g, "\\$&")}"]`, false); return e >= 0 ? wrap(e).contentWindow : undefined; }, set: v => Object.defineProperty(G, name, { value: v, writable: true, configurable: true, enumerable: true }), configurable: true });
}
const isScript = id => { const t = ($.get(id, "type") || "").trim().toLowerCase(); return t === "" || t === "module" || /^(text|application)\/(x-)?(java|ecma)script$/.test(t); };
function start(id) {
    if ($.started(id) || !isScript(id)) return;
    const src = $.get(id, "src"), text = wrap(id).textContent, module = ($.get(id, "type") || "").trim().toLowerCase() === "module";
    if (src === null && !text) return;          // it may get one later
    $.started(id, true);
    if (src !== null || module) { host("script", id, src === null ? "" : whole(src), module); return; }
    const was = api.current;
    api.current = id;
    try { (0, eval)(text); } catch (e) { complain(e); }
    api.current = was;
}
const toNode = v => v instanceof Node ? v : document.createTextNode(String(v));
const several = all => { if (all.length === 1) return toNode(all[0]); const f = document.createDocumentFragment(); for (const v of all) put(f, toNode(v)); return f; };

class Node extends EventTarget {
    constructor() {
        super();
        if (upgrading) { const e = upgrading; upgrading = null; Object.setPrototypeOf(e, new.target.prototype); return e; }
        let tag = null;
        for (const [name, K] of custom) if (K === new.target) tag = name;
        if (tag === null) throw new TypeError("Illegal constructor");
        this[ID] = $.make(tag);
        nodes[this[ID]] = this;
    }
    get nodeType() { return $.kind(this[ID]); }
    get nodeName() { const k = $.kind(this[ID]); return k === 1 ? this.tagName : k === 3 ? "#text" : k === 8 ? "#comment" : "#document-fragment"; }
    get nodeValue() { const k = $.kind(this[ID]); return k === 3 || k === 8 ? $.data(this[ID]) : null; }
    set nodeValue(v) { const k = $.kind(this[ID]); if (k === 3 || k === 8) this.data = v === null ? "" : v; }
    get ownerDocument() { return document; }
    get parentNode() { return this[ID] === ROOT ? document : wrap($.up(this[ID])); }
    get parentElement() { const p = $.up(this[ID]); return p >= 0 && $.kind(p) === 1 ? wrap(p) : null; }
    get firstChild() { return wrap($.first(this[ID])); }
    get lastChild() { return wrap($.last(this[ID])); }
    get nextSibling() { return wrap($.next(this[ID])); }
    get previousSibling() { return wrap($.prev(this[ID])); }
    get childNodes() { return this._nodes || (hide(this, { _nodes: live(() => childIds(this[ID]), NodeList) }), this._nodes); }
    get isConnected() { return $.there(this[ID]); }
    get baseURI() { return document.baseURI; }
    hasChildNodes() { return $.first(this[ID]) >= 0; }
    get textContent() {
        const k = $.kind(this[ID]);
        if (k === 3 || k === 8) return $.data(this[ID]);
        const out = [], walk = id => { for (let c = $.first(id); c >= 0; c = $.next(c)) { const t = $.kind(c); if (t === 3) out.push($.data(c)); else if (t === 1) walk(c); } };
        walk(this[ID]);
        return out.join("");
    }
    set textContent(v) {
        const k = $.kind(this[ID]), text = v === null || v === undefined ? "" : String(v);
        if (k === 3 || k === 8) { this.data = text; return; }
        const first = $.first(this[ID]);
        if (text && first >= 0 && $.next(first) < 0 && $.kind(first) === 3 && !observers.length) { $.data(first, text); version++; return; }     // the usual case, without a new node
        for (const c of childIds(this[ID])) cut(c);
        if (text) put(this, document.createTextNode(text));
    }
    appendChild(n) { return put(this, n); }
    insertBefore(n, before) { return put(this, n, before || null); }
    removeChild(n) { if ($.up(idOf(n)) !== this[ID]) throw new DOMException("this node isn't a child of it", "NotFoundError"); cut(n[ID]); return n; }
    replaceChild(n, old) {
        if ($.up(idOf(old)) !== this[ID]) throw new DOMException("this node isn't a child of it", "NotFoundError");
        if (n === old) return old;
        const next = old.nextSibling === n ? n.nextSibling : old.nextSibling;
        cut(old[ID]);
        put(this, n, next);
        return old;
    }
    cloneNode(deep) { return wrap($.copy(this[ID], !!deep)); }
    contains(n) { for (let i = n instanceof Node && n !== document ? n[ID] : -1; i >= 0; i = $.up(i)) if (i === this[ID]) return true; return false; }
    getRootNode() { let n = this; while (n.parentNode) n = n.parentNode; return n; }
    isSameNode(n) { return this === n; }
    isEqualNode(n) { return n instanceof Node && $.kind(n[ID]) === $.kind(this[ID]) && $.html(this[ID], true) === $.html(n[ID], true) && this.nodeValue === n.nodeValue; }
    compareDocumentPosition(n) {
        if (n === this) return 0;
        if (this.contains(n)) return 20;
        if (n.contains(this)) return 10;
        const path = id => { const out = []; for (; id >= 0; id = $.up(id)) out.unshift(id); return out; }, a = path(this[ID]), b = path(n[ID]);
        if (a[0] !== b[0]) return 1 | 32 | 4;
        let i = 0;
        while (a[i] === b[i]) i++;
        for (let c = a[i]; c >= 0; c = $.next(c)) if (c === b[i]) return 4;
        return 2;
    }
    normalize() {
        for (let c = $.first(this[ID]); c >= 0;) {
            const next = $.next(c);
            if ($.kind(c) === 3 && (!$.data(c) || next >= 0 && $.kind(next) === 3)) { if ($.data(c)) $.data(next, $.data(c) + $.data(next)); cut(c); }
            else if ($.kind(c) === 1) wrap(c).normalize();
            c = next;
        }
    }
}
["ELEMENT", "ATTRIBUTE", "TEXT", "CDATA_SECTION", "", "", "PROCESSING_INSTRUCTION", "COMMENT", "DOCUMENT", "DOCUMENT_TYPE", "DOCUMENT_FRAGMENT"].forEach((n, i) => { if (n) Node[n + "_NODE"] = Node.prototype[n + "_NODE"] = i + 1; });
["DISCONNECTED", "PRECEDING", "FOLLOWING", "CONTAINS", "CONTAINED_BY"].forEach((n, i) => { Node["DOCUMENT_POSITION_" + n] = Node.prototype["DOCUMENT_POSITION_" + n] = 1 << i; });

const childPart = {                             // what elements, fragments and the document have in common
    append(...all) { if (all.length) put(this, several(all)); },
    prepend(...all) { if (all.length) put(this, several(all), this.firstChild); },
    replaceChildren(...all) { for (const c of childIds(this[ID])) cut(c); if (all.length) put(this, several(all)); },
    querySelector(s) { return wrap($.find(this[ID], scoped(this, s), false)); },
    querySelectorAll(s) { return list($.find(this[ID], scoped(this, s), true)); },
    getElementsByTagName(name) { const s = name === "*" ? "*" : cssName(String(name).toLowerCase()); return live(() => $.find(this[ID], s, true)); },
    getElementsByTagNameNS(ns, name) { return this.getElementsByTagName(name); },
    getElementsByClassName(names) { const s = String(names).trim().split(/\s+/).map(n => "." + cssName(n)).join(""); return live(() => s === "." ? [] : $.find(this[ID], s, true)); },
};
const mix = (K, part) => Object.defineProperties(K.prototype, Object.fromEntries(Object.entries(Object.getOwnPropertyDescriptors(part)).map(([k, d]) => [k, { ...d, enumerable: false }])));
const childProps = { get children() { return this._kids || (hide(this, { _kids: live(() => elementIds(this[ID])) }), this._kids); }, get childElementCount() { return elementIds(this[ID]).length; },
    get firstElementChild() { let c = $.first(this[ID]); while (c >= 0 && $.kind(c) !== 1) c = $.next(c); return wrap(c); },
    get lastElementChild() { let c = $.last(this[ID]); while (c >= 0 && $.kind(c) !== 1) c = $.prev(c); return wrap(c); } };
const siblings = {
    remove() { cut(this[ID]); },
    before(...all) { if (this.parentNode) put(this.parentNode, several(all), this); },
    after(...all) { if (this.parentNode) put(this.parentNode, several(all), this.nextSibling); },
    replaceWith(...all) { const p = this.parentNode, next = this.nextSibling; if (!p) return; cut(this[ID]); if (all.length) put(p, several(all), next && next.parentNode === p ? next : null); },
    get nextElementSibling() { let c = $.next(this[ID]); while (c >= 0 && $.kind(c) !== 1) c = $.next(c); return wrap(c); },
    get previousElementSibling() { let c = $.prev(this[ID]); while (c >= 0 && $.kind(c) !== 1) c = $.prev(c); return wrap(c); },
};
const cssName = s => String(s).replace(/^\d/, c => "\\3" + c + " ").replace(/[^\w\-\u0080-\uffff\\ ]/g, c => "\\" + c);
let marks = 0;
function scoped(e, s) {                         // :scope is this element; the leading "> a" of jQuery, too
    s = String(s);
    if (!s.includes(":scope")) return s;
    if (e === document || e[ID] === ROOT) return s.replace(/:scope/g, ":root");
    if ($.kind(e[ID]) !== 1) return s.replace(/:scope\s*>?\s*/g, "");
    let id = $.get(e[ID], "data-planpi-scope");
    if (id === null) $.set(e[ID], "data-planpi-scope", id = String(++marks));
    return s.replace(/:scope/g, `[data-planpi-scope="${id}"]`);
}

class CharacterData extends Node {
    get data() { return $.data(this[ID]); }
    set data(v) { const old = $.data(this[ID]); $.data(this[ID], String(v)); version++; tell(this[ID], "characterData", { oldValue: old }); }
    get length() { return this.data.length; }
    substringData(at, n) { return this.data.substr(at, n); }
    appendData(s) { this.data += s; }
    insertData(at, s) { this.replaceData(at, 0, s); }
    deleteData(at, n) { this.replaceData(at, n, ""); }
    replaceData(at, n, s) { const d = this.data; this.data = d.slice(0, at) + s + d.slice(at + n); }
}
const nodeOf = (id, K) => { const e = Object.create(K.prototype); e[ID] = id; return nodes[id] = e; };
class Text extends CharacterData {
    constructor(s = "") { return nodeOf($.text(String(s), false), new.target); }
    get wholeText() { return this.data; }
    splitText(at) { const t = document.createTextNode(this.data.slice(at)); this.data = this.data.slice(0, at); if (this.parentNode) put(this.parentNode, t, this.nextSibling); return t; }
}
class Comment extends CharacterData { constructor(s = "") { return nodeOf($.text(String(s), true), new.target); } }
class DocumentFragment extends Node {
    constructor() { return nodeOf($.make(""), new.target); }
    getElementById(id) { return wrap($.find(this[ID], "#" + cssName(id), false)); }
}
mix(CharacterData, siblings); mix(DocumentFragment, childPart); mix(DocumentFragment, childProps);

// ---- elements ----
class DOMTokenList {
    constructor(e, name) { hide(this, { _e: e, _name: name }); }
    get _all() { const s = $.get(this._e[ID], this._name); return s ? [...new Set(s.split(/\s+/).filter(Boolean))] : []; }
    _set(all) { this._e.setAttribute(this._name, all.join(" ")); }
    get length() { return this._all.length; }
    get value() { return $.get(this._e[ID], this._name) || ""; }
    set value(v) { this._e.setAttribute(this._name, v); }
    item(i) { return this._all[i] || null; }
    contains(c) { return this._all.includes(String(c)); }
    add(...names) { const all = this._all, more = names.map(String).filter(n => n && !all.includes(n)); if (more.length) this._set(all.concat(more)); }
    remove(...names) { const all = this._all, less = all.filter(n => !names.includes(n)); if (less.length !== all.length) this._set(less); }
    toggle(name, on) { const has = this.contains(name), want = on === undefined ? !has : !!on; if (want !== has) want ? this.add(name) : this.remove(name); return want; }
    replace(a, b) { const all = this._all, i = all.indexOf(a); if (i < 0) return false; all[i] = b; this._set(all); return true; }
    supports() { return true; }
    forEach(f, self) { this._all.forEach(f, self); }
    keys() { return this._all.keys(); } values() { return this._all.values(); } entries() { return this._all.entries(); }
    [Symbol.iterator]() { return this._all[Symbol.iterator](); }
    toString() { return this.value; }
}
const dashed = s => s.startsWith("--") ? s : s === "cssFloat" ? "float" : s.replace(/[A-Z]/g, c => "-" + c.toLowerCase()).replace(/^(webkit|moz|ms)-/, "-$1-");
function declarations(s) {                      // a style attribute
    const out = new Map();
    let from = 0, deep = 0, quote = "";
    for (let i = 0; i <= s.length; i++) {
        const c = s[i];
        if (quote) { if (c === quote) quote = ""; if (i < s.length) continue; }
        if (c === '"' || c === "'") quote = c;
        else if (c === "(") deep++;
        else if (c === ")") deep--;
        else if (i === s.length || c === ";" && deep <= 0) {
            const one = s.slice(from, i), colon = one.indexOf(":");
            if (colon > 0) out.set(one.slice(0, colon).trim(), one.slice(colon + 1).trim());
            from = i + 1;
        }
    }
    return out;
}
class CSSStyleDeclaration {
    getPropertyValue(n) { const v = this._all().get(dashed(n)); return v === undefined ? "" : v.replace(/\s*!important$/, ""); }
    getPropertyPriority(n) { const v = this._all().get(dashed(n)); return v && /!important$/.test(v) ? "important" : ""; }
    setProperty(n, v, priority) {
        const all = this._all(), name = dashed(n), text = v === null || v === undefined ? "" : String(v).trim();
        if (text === "") { if (!all.delete(name)) return; } else all.set(name, priority ? text + " !important" : text);
        this._write([...all].map(([k, x]) => `${k}: ${x};`).join(" "));
    }
    removeProperty(n) { const old = this.getPropertyValue(n); this.setProperty(n, ""); return old; }
    get cssText() { return this._read(); }
    set cssText(v) { this._write(String(v)); }
    get length() { return this._all().size; }
    item(i) { return [...this._all().keys()][i] || ""; }
    _all() { return declarations(this._read()); }
}
const styleHandler = {
    get(t, k) { return typeof k === "symbol" || k in t ? Reflect.get(t, k) : /^\d+$/.test(k) ? t.item(+k) : t.getPropertyValue(k); },
    set(t, k, v) { if (k === "cssText") t.cssText = v; else if (typeof k === "string") t.setProperty(k, v); return true; },
    has(t, k) { return k in t || typeof k === "string" && !/^(webkit|moz|ms|o)[A-Z]/i.test(k); },
};
const styleOf = (read, write) => new Proxy(hide(new CSSStyleDeclaration(), { _read: read, _write: write }), styleHandler);

const layoutOf = e => { const b = $.box(e[ID]); return e[ID] === ROOT ? [0, 0, $.size()[0], b[4], b[4]] : b; };
class DOMRect {
    constructor(x = 0, y = 0, width = 0, height = 0) { this.x = x; this.y = y; this.width = width; this.height = height; }
    get left() { return this.x; } get top() { return this.y; } get right() { return this.x + this.width; } get bottom() { return this.y + this.height; }
    toJSON() { return { x: this.x, y: this.y, width: this.width, height: this.height, top: this.top, left: this.left, right: this.right, bottom: this.bottom }; }
}
class Element extends Node {
    get tagName() { const t = $.tag(this[ID]); return this._ns ? t : t.toUpperCase(); }
    get localName() { return $.tag(this[ID]); }
    get prefix() { return null; }
    get namespaceURI() { return this._ns || (this.closest("svg") ? "http://www.w3.org/2000/svg" : "http://www.w3.org/1999/xhtml"); }
    getAttribute(n) { return $.get(this[ID], this._ns ? String(n) : String(n).toLowerCase()); }
    setAttribute(n, v) {
        const name = this._ns ? String(n) : String(n).toLowerCase(), old = observers.length || custom.size ? $.get(this[ID], name) : null, text = String(v);
        $.set(this[ID], name, text);
        changed(this, name, old, text);
    }
    removeAttribute(n) { const name = this._ns ? String(n) : String(n).toLowerCase(), old = $.get(this[ID], name); if (old === null) return; $.set(this[ID], name, null); changed(this, name, old, null); }
    hasAttribute(n) { return this.getAttribute(n) !== null; }
    toggleAttribute(n, on) { const has = this.hasAttribute(n), want = on === undefined ? !has : !!on; if (want && !has) this.setAttribute(n, ""); else if (!want && has) this.removeAttribute(n); return want; }
    getAttributeNames() { return $.names(this[ID]); }
    hasAttributes() { return $.names(this[ID]).length > 0; }
    getAttributeNS(ns, n) { return this.getAttribute(String(n).replace(/^xlink:/, "")) || this.getAttribute(n); }
    setAttributeNS(ns, n, v) { this.setAttribute(n, v); }
    removeAttributeNS(ns, n) { this.removeAttribute(n); }
    hasAttributeNS(ns, n) { return this.hasAttribute(n); }
    getAttributeNode(n) { const v = this.getAttribute(n); return v === null ? null : { name: n, nodeName: n, value: v, specified: true, ownerElement: this }; }
    get attributes() {
        const out = $.names(this[ID]).map(name => ({ name, nodeName: name, localName: name, value: $.get(this[ID], name), nodeValue: $.get(this[ID], name), specified: true, ownerElement: this }));
        out.getNamedItem = n => out.find(a => a.name === n) || null;
        out.item = i => out[i] || null;
        return out;
    }
    get id() { return $.get(this[ID], "id") || ""; } set id(v) { this.setAttribute("id", v); }
    get className() { return $.get(this[ID], "class") || ""; } set className(v) { this.setAttribute("class", v); }
    get classList() { return this._classes || (hide(this, { _classes: new DOMTokenList(this, "class") }), this._classes); } set classList(v) { this.className = v; }
    get slot() { return this.getAttribute("slot") || ""; }
    get innerHTML() { return $.html(this[ID], false); }
    set innerHTML(v) {
        const text = v === null || v === undefined ? "" : String(v);
        if (this.localName === "template") { $.note(this[ID], text); this._content = undefined; return; }
        if (/^(script|style|textarea|title)$/.test(this.localName)) { this.textContent = text; return; }
        const part = text ? wrap($.parse(this[ID], text)) : null;
        for (const c of childIds(this[ID])) cut(c);
        if (part && $.first(part[ID]) >= 0) put(this, part);
    }
    get outerHTML() { return $.html(this[ID], true); }
    set outerHTML(v) { const p = this.parentNode; if (!p) return; put(p, wrap($.parse(idOf(p), String(v))), this); cut(this[ID]); }
    setHTMLUnsafe(v) { this.innerHTML = v; }
    getHTML() { return this.innerHTML; }
    insertAdjacentHTML(where, html) { this._adjacent(where, wrap($.parse(/^(before|after)(begin|end)$/i.test(where) && /^(afterbegin|beforeend)$/i.test(where) ? this[ID] : Math.max($.up(this[ID]), 0), String(html)))); }
    insertAdjacentElement(where, e) { this._adjacent(where, e); return e; }
    insertAdjacentText(where, s) { this._adjacent(where, document.createTextNode(s)); }
    _adjacent(where, n) {
        switch (String(where).toLowerCase()) {
        case "beforebegin": if (this.parentNode) put(this.parentNode, n, this); break;
        case "afterbegin": put(this, n, this.firstChild); break;
        case "beforeend": put(this, n); break;
        case "afterend": if (this.parentNode) put(this.parentNode, n, this.nextSibling); break;
        default: throw new DOMException("beforebegin, afterbegin, beforeend or afterend", "SyntaxError");
        }
    }
    matches(s) { return $.fits(this[ID], scoped(this, s)); }
    webkitMatchesSelector(s) { return this.matches(s); }
    msMatchesSelector(s) { return this.matches(s); }
    closest(s) { s = scoped(this, s); for (let i = this[ID]; i >= 0; i = $.up(i)) if ($.kind(i) === 1 && $.fits(i, s)) return wrap(i); return null; }
    getBoundingClientRect() { const b = layoutOf(this); return new DOMRect(b[0], b[1] - scrollTop, b[2], b[3]); }
    getClientRects() { const r = this.getBoundingClientRect(); return r.width || r.height ? [r] : []; }
    get clientWidth() { return layoutOf(this)[2]; } get clientHeight() { return this[ID] === ROOT || this[ID] === BODY ? $.size()[1] : layoutOf(this)[3]; }
    get clientTop() { return 0; } get clientLeft() { return 0; }
    get scrollWidth() { return layoutOf(this)[2]; }
    get scrollHeight() {
        const b = layoutOf(this);
        if (this[ID] === ROOT || this[ID] === BODY) return b[4];
        let most = b[1] + b[3];
        for (const c of elementIds(this[ID])) { const k = $.box(c); if (k[3]) most = Math.max(most, k[1] + k[3]); }
        return Math.max(most - b[1], 0);
    }
    get scrollTop() { return this[ID] === ROOT || this[ID] === BODY ? scrollTop : 0; } set scrollTop(v) { if (this[ID] === ROOT || this[ID] === BODY) scrollToY(v); }
    get scrollLeft() { return 0; } set scrollLeft(v) { }
    scrollIntoView(o) { const b = layoutOf(this); if (b[3]) scrollToY(b[1] - (o && o.block === "center" ? ($.size()[1] - b[3]) / 2 : 0)); }
    scrollIntoViewIfNeeded() { const b = layoutOf(this); if (b[1] < scrollTop || b[1] > scrollTop + $.size()[1]) this.scrollIntoView(); }
    scrollTo() { } scrollBy() { } scroll() { }
    setPointerCapture() { } releasePointerCapture() { } hasPointerCapture() { return false; }
    animate() { return { finished: Promise.resolve(), cancel() { }, play() { }, pause() { }, finish() { }, addEventListener() { }, onfinish: null }; }
    getAnimations() { return []; }
    requestFullscreen() { return Promise.reject(new TypeError("not here")); }
}
mix(Element, childPart); mix(Element, childProps); mix(Element, siblings);
function changed(e, name, old, text) {
    version++;
    if (observers.length) tell(e[ID], "attributes", { attributeName: name, oldValue: old });
    if (custom.size && typeof e.attributeChangedCallback === "function" && (e.constructor.observedAttributes || []).includes(name)) quiet(e.attributeChangedCallback, e, name, old, text, null);
    if (name === "id" && text && $.there(e[ID])) nameIt(text);
    if (name === "src") {
        const tag = $.tag(e[ID]);
        if (tag === "script" && $.there(e[ID])) start(e[ID]);
        else if (tag === "img" && text) soon(() => fire(e, "load"));     // the browser gets it when it is seen; nobody has to wait
    }
}
class HTMLElement extends Element {
    get style() {
        if (!this._style) hide(this, { _style: styleOf(() => $.get(this[ID], "style") || "", v => v ? this.setAttribute("style", v) : this.removeAttribute("style")) });
        return this._style;
    }
    set style(v) { this.setAttribute("style", v); }
    get dataset() {
        const e = this, name = k => "data-" + String(k).replace(/[A-Z]/g, c => "-" + c.toLowerCase());
        return this._data || (hide(this, { _data: new Proxy({}, {
            get: (t, k) => typeof k === "symbol" ? undefined : $.get(e[ID], name(k)) ?? undefined, set: (t, k, v) => (e.setAttribute(name(k), v), true), has: (t, k) => $.get(e[ID], name(k)) !== null,
            deleteProperty: (t, k) => (e.removeAttribute(name(k)), true),
            ownKeys: () => $.names(e[ID]).filter(n => n.startsWith("data-")).map(n => n.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())),
            getOwnPropertyDescriptor: (t, k) => { const v = $.get(e[ID], name(k)); return v === null ? undefined : { value: v, enumerable: true, configurable: true, writable: true }; },
        }) }), this._data);
    }
    get innerText() { return this.textContent; } set innerText(v) { this.textContent = v; }
    get outerText() { return this.textContent; }
    get hidden() { return this.hasAttribute("hidden"); } set hidden(v) { this.toggleAttribute("hidden", !!v); }
    get tabIndex() { const v = parseInt(this.getAttribute("tabindex")); return isNaN(v) ? /^(a|button|input|select|textarea)$/.test(this.localName) ? 0 : -1 : v; } set tabIndex(v) { this.setAttribute("tabindex", v); }
    get offsetWidth() { return layoutOf(this)[2]; } get offsetHeight() { return layoutOf(this)[3]; }
    get offsetParent() { if (!layoutOf(this)[3] && look(this, "display") === "none") return null; for (let p = this.parentElement; p; p = p.parentElement) if (p === document.body || look(p, "position") !== "static") return p; return null; }
    get offsetLeft() { const p = this.offsetParent; return layoutOf(this)[0] - (p ? layoutOf(p)[0] : 0); }
    get offsetTop() { const p = this.offsetParent; return layoutOf(this)[1] - (p ? layoutOf(p)[1] : 0); }
    get isContentEditable() { return false; }
    click() { host("act", press(this, {}, false)); }
    focus() { focusOn(this); host("focus", this[ID]); }
    blur() { if (focused === this[ID]) { focused = -1; fire(this, "blur"); fire(this, "focusout", { bubbles: true }); } }
    attachInternals() { return { setFormValue() { }, setValidity() { } }; }
}
const look = (e, name) => $.look(e[ID], name);
define(Element.prototype, "onclick", function () { return this._onclick || inline(this, "click"); }, function (f) { hide(this, { _onclick: typeof f === "function" ? f : null }); if (f && this[ID] !== BODY) $.clicks(this[ID]); });
for (const n of "input change submit keydown keyup keypress load error focus blur mousedown mouseup mousemove mouseover mouseout mouseenter mouseleave dblclick contextmenu scroll wheel toggle reset select pointerdown pointerup animationend transitionend".split(" ")) Element.prototype["on" + n] = null;

class HTMLUnknownElement extends HTMLElement { }
const classes = {}, named = { Node, NodeList, HTMLCollection, EventTarget, Element, HTMLElement, HTMLUnknownElement, CharacterData, Text, Comment, DocumentFragment, DOMTokenList, CSSStyleDeclaration, DOMRect, DOMRectReadOnly: DOMRect };
const tagClass = (name, tags, K = class extends HTMLElement { }) => { Object.defineProperty(K, "name", { value: `HTML${name}Element` }); named[K.name] = K; for (const t of tags.split(" ")) classes[t] = K; return K; };
for (const t of "a abbr address article aside b bdi bdo big center cite code dd dfn dt em figcaption figure footer header hgroup i kbd main mark nav noscript nobr rp rt ruby s samp search section small strike strong sub summary sup tt u var wbr".split(" ")) classes[t] = HTMLElement;
for (const [name, tags] of Object.entries({ Div: "div", Span: "span", Paragraph: "p", Body: "body", Html: "html", Head: "head", UList: "ul", OList: "ol", LI: "li", DList: "dl", Heading: "h1 h2 h3 h4 h5 h6", HR: "hr", BR: "br", Pre: "pre",
    Quote: "blockquote q", Picture: "picture", Source: "source", Object: "object", Embed: "embed", Map: "map", Area: "area", Mod: "ins del", Time: "time", Data: "data", FieldSet: "fieldset", Legend: "legend", OptGroup: "optgroup", DataList: "datalist",
    Table: "table", TableSection: "tbody thead tfoot", TableRow: "tr", TableCell: "td th", TableCaption: "caption", TableCol: "col colgroup", Meta: "meta", Base: "base", Title: "title", Menu: "menu", Slot: "slot", Param: "param", Font: "font", Progress: "progress", Meter: "meter", Output: "output" }))
    tagClass(name, tags);
const text = (K, names) => { for (const n of names.split(" ")) { const [prop, attr = prop.toLowerCase()] = n.split("="); define(K.prototype, prop, function () { return this.getAttribute(attr) || ""; }, function (v) { this.setAttribute(attr, v); }); } };
const flag = (K, names) => { for (const n of names.split(" ")) { const [prop, attr = prop.toLowerCase()] = n.split("="); define(K.prototype, prop, function () { return this.hasAttribute(attr); }, function (v) { this.toggleAttribute(attr, !!v); }); } };
const number = (K, names) => { for (const n of names.split(" ")) define(K.prototype, n, function () { return parseInt(this.getAttribute(n)) || 0; }, function (v) { this.setAttribute(n, v); }); };
const address = (K, name) => define(K.prototype, name, function () { const v = this.getAttribute(name); return v === null ? "" : whole(v); }, function (v) { this.setAttribute(name, v); });
text(HTMLElement, "title lang dir accessKey role nonce contentEditable inputMode popover ariaLabel=aria-label ariaHidden=aria-hidden ariaExpanded=aria-expanded ariaSelected=aria-selected ariaChecked=aria-checked ariaDisabled=aria-disabled");
const plainAnchor = tagClass("Anchor", "a", class extends HTMLElement { toString() { return this.href; } });
address(plainAnchor, "href"); address(named.HTMLAreaElement, "href"); address(named.HTMLBaseElement, "href");
text(plainAnchor, "target rel download hreflang type"); define(plainAnchor.prototype, "text", function () { return this.textContent; }, function (v) { this.textContent = v; });
for (const part of ["protocol", "host", "hostname", "port", "pathname", "search", "hash", "origin", "username", "password"])
    define(plainAnchor.prototype, part, function () { const h = this.href; try { return h ? new URL(h)[part] : ""; } catch (e) { return ""; } }, function (v) { try { const u = new URL(this.href); u[part] = v; this.href = u.href; } catch (e) { } });
const Img = tagClass("Image", "img", class extends HTMLElement {
    get complete() { return true; } get naturalWidth() { return this.width; } get naturalHeight() { return this.height; } get currentSrc() { return this.src; }
    get width() { return parseInt(this.getAttribute("width")) || layoutOf(this)[2]; } set width(v) { this.setAttribute("width", v); }
    get height() { return parseInt(this.getAttribute("height")) || layoutOf(this)[3]; } set height(v) { this.setAttribute("height", v); }
    decode() { return Promise.resolve(); }
});
address(Img, "src"); text(Img, "alt srcset sizes loading decoding crossOrigin referrerPolicy useMap"); text(named.HTMLSourceElement, "srcset type media sizes src");
const Script = tagClass("Script", "script", class extends HTMLElement { get text() { return this.textContent; } set text(v) { this.textContent = v; } });
Script.supports = t => t === "classic" || t === "module";
address(Script, "src"); text(Script, "type charset crossOrigin integrity referrerPolicy event"); flag(Script, "defer noModule");
define(Script.prototype, "async", function () { return this.hasAttribute("async"); }, function (v) { this.toggleAttribute("async", !!v); });
const sheetOf = e => ({ ownerNode: e, disabled: false, href: e.href || null, media: { mediaText: e.media || "" }, type: "text/css",
    get cssRules() { return ruleTexts(e.textContent).map(cssText => ({ cssText, selectorText: cssText.split("{")[0].trim(), type: 1 })); }, get rules() { return this.cssRules; },
    insertRule(rule, at = 0) { const all = ruleTexts(e.textContent); all.splice(at, 0, rule); if (at === all.length - 1) e.appendChild(document.createTextNode(rule)); else e.textContent = all.join("\n"); return at; },
    deleteRule(at) { const all = ruleTexts(e.textContent); all.splice(at, 1); e.textContent = all.join("\n"); }, addRule(s, r) { this.insertRule(`${s}{${r}}`, this.cssRules.length); return -1; },
    replaceSync(s) { e.textContent = s; }, replace(s) { e.textContent = s; return Promise.resolve(this); } });
const ruleTexts = s => { const out = []; let deep = 0, from = 0; for (let i = 0; i < s.length; i++) { if (s[i] === "{") deep++; else if (s[i] === "}" && --deep <= 0) { out.push(s.slice(from, i + 1).trim()); from = i + 1; deep = 0; } } return out; };
const Style = tagClass("Style", "style", class extends HTMLElement { get sheet() { return this._sheet || (hide(this, { _sheet: sheetOf(this) }), this._sheet); } });
text(Style, "media type"); flag(Style, "disabled");
const Link = tagClass("Link", "link", class extends HTMLElement { get sheet() { return /stylesheet/i.test(this.rel) ? sheetOf(this) : null; } get relList() { return new DOMTokenList(this, "rel"); } });
hide(Link.prototype, {}); define(DOMTokenList.prototype, "_", () => null); DOMTokenList.prototype.supports = t => t === "stylesheet";
address(Link, "href"); text(Link, "rel media type as crossOrigin integrity hreflang"); flag(Link, "disabled"); text(named.HTMLMetaElement, "name content httpEquiv=http-equiv charset media property");
tagClass("Template", "template", class extends HTMLElement { get content() { if (!this._content) hide(this, { _content: wrap($.parse(ROOT, $.note(this[ID]) || "")) }); return this._content; } set _x(v) { } });
tagClass("Canvas", "canvas", class extends HTMLElement { getContext() { return null; } toDataURL() { return "data:,"; } toBlob(f) { soon(() => f(null)); } });
number(named.HTMLCanvasElement, "width height");
const Frame = tagClass("IFrame", "iframe frame", class extends HTMLElement {
    get contentWindow() { return this.isConnected && this.localName === "iframe" ? win(host("frame", this[ID])) : null; }
    get contentDocument() { const w = this.contentWindow; return w ? emptyOf(this) : null; }
    get sandbox() { return new DOMTokenList(this, "sandbox"); } set sandbox(v) { this.setAttribute("sandbox", v); }
});
address(Frame, "src"); text(Frame, "name srcdoc allow width height loading referrerPolicy frameBorder scrolling"); flag(Frame, "allowFullscreen"); address(named.HTMLEmbedElement, "src");
const Media = class extends HTMLElement { play() { return Promise.reject(new DOMException("this browser plays nothing", "NotSupportedError")); } pause() { } load() { } canPlayType() { return ""; } get paused() { return true; } get currentTime() { return 0; } set currentTime(v) { } get duration() { return NaN; } get readyState() { return 0; } get textTracks() { return []; } };
named.HTMLMediaElement = Media; address(Media, "src"); flag(Media, "controls loop muted autoplay");
address(tagClass("Video", "video", class extends Media { }), "poster"); tagClass("Audio", "audio", class extends Media { });
const Details = tagClass("Details", "details"), Dialog = tagClass("Dialog", "dialog", class extends HTMLElement {
    show() { this.open = true; } showModal() { this.open = true; } close(v) { if (v !== undefined) this.returnValue = v; if (this.open) { this.open = false; soon(() => fire(this, "close")); } } });
flag(Details, "open"); flag(Dialog, "open");
tagClass("Label", "label", class extends HTMLElement { get control() { const f = this.getAttribute("for"); return f !== null ? document.getElementById(f) : this.querySelector("input,select,textarea,button"); } });
text(named.HTMLLabelElement, "htmlFor=for");
define(named.HTMLTitleElement.prototype, "text", function () { return this.textContent; }, function (v) { this.textContent = v; });
define(named.HTMLTableElement.prototype, "rows", function () { return live(() => $.find(this[ID], "tr", true)); }); define(named.HTMLTableElement.prototype, "tBodies", function () { return live(() => $.find(this[ID], "tbody", true)); });
define(named.HTMLTableSectionElement.prototype, "rows", function () { return live(() => $.find(this[ID], "tr", true)); }); define(named.HTMLTableRowElement.prototype, "cells", function () { return live(() => elementIds(this[ID])); });
named.HTMLTableRowElement.prototype.insertCell = function () { return this.appendChild(document.createElement("td")); };
named.HTMLTableElement.prototype.insertRow = named.HTMLTableSectionElement.prototype.insertRow = function (at = -1) { const r = document.createElement("tr"), body = this.localName === "table" ? this.querySelector("tbody") || this.appendChild(document.createElement("tbody")) : this; return body.insertBefore(r, at < 0 ? null : body.children[at] || null); };
class SVGElement extends HTMLElement { getBBox() { const b = layoutOf(this); return { x: 0, y: 0, width: b[2], height: b[3] }; } get ownerSVGElement() { return this.closest("svg"); } get className() { return { baseVal: $.get(this[ID], "class") || "" }; } set className(v) { } }
named.SVGElement = SVGElement; named.SVGSVGElement = classes.svg = class SVGSVGElement extends SVGElement { }; named.MathMLElement = classes.math = class MathMLElement extends HTMLElement { };

// ---- forms ----
const values = new Map();                       // what is in the fields, once that isn't their attribute any more
const formOf = e => { const f = e.getAttribute("form"); return f !== null ? document.getElementById(f) : e.closest("form"); };
class Field extends HTMLElement {
    get form() { return formOf(this); }
    get type() { return (this.getAttribute("type") || this._type).toLowerCase(); } set type(v) { this.setAttribute("type", v); }
    get value() { const v = values.get(this[ID]); return v !== undefined ? v : this._value(); }
    set value(v) { v = v === null || v === undefined ? "" : String(v); values.set(this[ID], v); host("value", this[ID], v); }
    get defaultValue() { return this._value(); } set defaultValue(v) { this.setAttribute("value", v); }
    _value() { return this.getAttribute("value") || ""; }
    get labels() { return this.id ? list($.find(ROOT, `label[for="${this.id}"]`, true)) : new NodeList(); }
    get willValidate() { return true; } get validationMessage() { return this._wrong || ""; } get validity() { const missing = this.required && !(this.type === "checkbox" || this.type === "radio" ? this.checked : this.value); return { valid: !missing && !this._wrong, valueMissing: !!missing, customError: !!this._wrong, typeMismatch: false, patternMismatch: false }; }
    checkValidity() { return this.validity.valid || (fire(this, "invalid", { cancelable: true }), false); } reportValidity() { return this.checkValidity(); } setCustomValidity(s) { hide(this, { _wrong: String(s) }); }
    select() { this.focus(); } setSelectionRange() { } setRangeText(s) { this.value = s; }
    get selectionStart() { return this.value.length; } set selectionStart(v) { } get selectionEnd() { return this.value.length; } set selectionEnd(v) { }
}
text(Field, "name placeholder autocomplete pattern min max step"); flag(Field, "disabled readOnly required autofocus multiple");
define(Field.prototype, "maxLength", function () { const v = parseInt(this.getAttribute("maxlength")); return isNaN(v) ? -1 : v; }, function (v) { this.setAttribute("maxlength", v); });
const plainValue = new Set(["hidden", "submit", "button", "reset", "checkbox", "radio", "image"]);
const Input = tagClass("Input", "input", class extends Field {
    get value() { return plainValue.has(this.type) ? this.getAttribute("value") ?? (this.type === "checkbox" || this.type === "radio" ? "on" : "") : super.value; }
    set value(v) { if (plainValue.has(this.type)) this.setAttribute("value", v === null ? "" : v); else super.value = v; }
    get checked() { return $.on(this[ID]); }
    set checked(v) { if (v && this.type === "radio") for (const o of radios(this)) if (o !== this) $.on(o[ID], false); $.on(this[ID], !!v); version++; }
    get defaultChecked() { return this.hasAttribute("checked"); } set defaultChecked(v) { this.toggleAttribute("checked", !!v); }
    get valueAsNumber() { return this.value === "" ? NaN : Number(this.value); } set valueAsNumber(v) { this.value = String(v); }
    get files() { return []; } stepUp(n = 1) { this.value = String(Number(this.value) + n * (Number(this.step) || 1)); } stepDown(n = 1) { this.stepUp(-n); }
    get list() { return document.getElementById(this.getAttribute("list") || ""); }
});
Input.prototype._type = "text"; address(Input, "src"); text(Input, "alt accept size"); define(Input.prototype, "indeterminate", () => false, () => { });
const radios = e => { const f = e.form; return [...(f || document).querySelectorAll("input")].filter(o => o.type === "radio" && o.name === e.name && o.form === f); };
const Area = tagClass("TextArea", "textarea", class extends Field { _value() { return this.textContent; } get textLength() { return this.value.length; } });
Area.prototype._type = "textarea"; number(Area, "rows cols");
const Button = tagClass("Button", "button", class extends Field { set value(v) { this.setAttribute("value", v); } get value() { return this._value(); } });
Button.prototype._type = "submit";
const Option_ = tagClass("Option", "option", class extends HTMLElement {
    get value() { return this.getAttribute("value") ?? this.text; } set value(v) { this.setAttribute("value", v); }
    get text() { return this.textContent.trim().replace(/\s+/g, " "); } set text(v) { this.textContent = v; }
    get selected() { const s = this.closest("select"); return $.on(this[ID]) || !!s && !s.multiple && s.options.find(o => $.on(o[ID])) === undefined && s.options.find(o => !o.disabled) === this; }
    set selected(v) { const s = this.closest("select"); if (v && s && !s.multiple) for (const o of s.options) $.on(o[ID], false); $.on(this[ID], !!v); version++; }
    get index() { const s = this.closest("select"); return s ? s.options.indexOf(this) : 0; } get form() { return formOf(this); }
});
text(Option_, "label"); flag(Option_, "disabled defaultSelected=selected"); flag(named.HTMLOptGroupElement, "disabled"); text(named.HTMLOptGroupElement, "label"); flag(named.HTMLFieldSetElement, "disabled");
const Select = tagClass("Select", "select", class extends Field {
    get type() { return this.multiple ? "select-multiple" : "select-one"; }
    get options() { const out = list($.find(this[ID], "option", true), HTMLCollection); out.add = o => this.add(o); out.selectedIndex = out.findIndex(o => $.on(o[ID])); return out; }
    get length() { return this.options.length; } item(i) { return this.options[i] || null; }
    get selectedOptions() { return this.options.filter(o => o.selected); }
    get selectedIndex() { return this.options.findIndex(o => o.selected); } set selectedIndex(i) { this.options.forEach((o, k) => { $.on(o[ID], k === i); }); version++; }
    get value() { const o = this.options.find(o => o.selected); return o ? o.value : ""; } set value(v) { this.selectedIndex = this.options.findIndex(o => o.value === String(v)); }
    add(o, before) { this.insertBefore(o, typeof before === "number" ? this.options[before] || null : before || null); } remove(i) { if (i === undefined) cut(this[ID]); else if (this.options[i]) this.options[i].remove(); }
});
const Form = tagClass("Form", "form", class extends HTMLElement {
    get elements() { const out = list($.find(ROOT, "input,select,textarea,button,fieldset", true), HTMLCollection).filter(e => formOf(e) === this), all = new HTMLCollection(); out.forEach((e, i) => { all[i] = e; const n = $.get(e[ID], "name") || $.get(e[ID], "id"); if (n && !(n in all)) all[n] = e; }); return all; }
    get length() { return this.elements.length; }
    get action() { const v = this.getAttribute("action"); return whole(v || ""); } set action(v) { this.setAttribute("action", v); }
    get method() { return (this.getAttribute("method") || "get").toLowerCase(); } set method(v) { this.setAttribute("method", v); }
    submit() { host("send", this[ID], -1); }
    requestSubmit(b) { if (submitting(this, b || null)) host("send", this[ID], b ? b[ID] : -1); }
    reset() { if (!fire(this, "reset", { bubbles: true, cancelable: true })) return; for (const e of this.elements) { if (e.type === "checkbox" || e.type === "radio") e.checked = e.defaultChecked; else if (e.localName === "select") e.options.forEach(o => $.on(o[ID], o.hasAttribute("selected"))); else if (e instanceof Field && e.localName !== "button" && !plainValue.has(e.type)) e.value = e.defaultValue; } }
    checkValidity() { return [...this.elements].every(e => !e.checkValidity || e.checkValidity()); } reportValidity() { return this.checkValidity(); }
});
text(Form, "name target enctype acceptCharset=accept-charset"); flag(Form, "noValidate");
const submitting = (form, button) => fire(form, "submit", { bubbles: true, cancelable: true, submitter: button }, kinds.SubmitEvent);

// ---- clicks and keys ----
const activeOf = e => { for (let i = e[ID]; i >= 0; i = $.up(i)) if ($.kind(i) === 1 && /^(a|area|button|input|select|textarea|summary|label)$/.test($.tag(i))) return i; return -1; };
function focusOn(e) {
    if (focused === e[ID]) return;
    const old = focused >= 0 ? wrap(focused) : null;
    focused = e[ID];
    if (old) { fire(old, "blur"); fire(old, "focusout", { bubbles: true }); }
    fire(e, "focus"); fire(e, "focusin", { bubbles: true });
}
// The click itself, and what the page can undo; returns the element with which the browser goes on, or -1
function press(target, where, trusted) {
    const id = activeOf(target), e = id >= 0 ? wrap(id) : null, own = { bubbles: true, cancelable: true, composed: true, view: G, detail: 1, ...where };
    if (e && e.disabled) return -1;
    const box = e && e.localName === "input" && (e.type === "checkbox" || e.type === "radio") ? e : null, was = box && box.checked, others = box && box.type === "radio" ? radios(box).filter(o => o.checked) : [];
    if (box) box.checked = box.type === "radio" ? true : !was;
    const click = new PointerEvent("click", own);
    click.isTrusted = trusted;
    const go = target.dispatchEvent(click);
    if (box) {
        if (!go) { box.checked = was; for (const o of others) o.checked = true; }
        else if (box.checked !== was) { fire(box, "input", { bubbles: true }); fire(box, "change", { bubbles: true }); }
        return -1;
    }
    if (!go || !e) return -1;
    if (e.localName === "label") {
        const c = e.control;
        if (c && !c.contains(target)) { if (c.type === "checkbox" || c.type === "radio") press(c, {}, trusted); else { c.focus(); } }
        return -1;
    }
    if (e.localName === "a" && /^\s*javascript:/i.test($.get(id, "href") || "")) { try { (0, eval)(decodeURIComponent($.get(id, "href").replace(/^\s*javascript:/i, ""))); } catch (x) { complain(x); } return -1; }
    if (e.localName === "button" && e.type === "button" || e.localName === "input" && e.type === "button") return -1;
    if ((e.localName === "button" || e.localName === "input") && e.type === "reset") { if (e.form) e.form.reset(); return -1; }
    if ((e.localName === "button" || e.localName === "input") && (e.type === "submit" || e.type === "image")) { if (!e.form) return -1; if (!submitting(e.form, e)) return -1; host("send", e.form[ID], id); return -1; }
    return id;
}
const codes = { 8: "Backspace", 9: "Tab", 13: "Enter", 27: "Escape", 32: " ", 33: "PageUp", 34: "PageDown", 35: "End", 36: "Home", 37: "ArrowLeft", 38: "ArrowUp", 39: "ArrowRight", 40: "ArrowDown", 46: "Delete" };
const keyInit = (key, code, mods) => ({ bubbles: true, cancelable: true, composed: true, key, code: key.length === 1 ? /[a-z]/i.test(key) ? "Key" + key.toUpperCase() : /\d/.test(key) ? "Digit" + key : key === " " ? "Space" : "" : key, keyCode: code, which: code, shiftKey: !!(mods & 1), ctrlKey: !!(mods & 2), altKey: !!(mods & 4) });

const go = (to, replace) => { const p = join(to, from()); if (!p) throw new DOMException("Invalid URL: " + to, "SyntaxError"); if (p.protocol === "javascript:") { (0, eval)(decodeURIComponent(p.pathname)); return; } host("go", glue(p), !!replace); };
const location = hide(Object.create({ toString() { return here.href; }, assign(u) { go(u, false); }, replace(u) { go(u, true); }, reload() { host("reload"); } }), {});
define(location, "href", () => here.href, v => go(v, false)); define(location, "origin", () => ORIGIN); define(location, "ancestorOrigins", () => []);
for (const n of ["protocol", "host", "hostname", "port", "pathname", "search", "hash"]) define(location, n, () => here[n], v => { const u = new URL(here.href); u[n] = v; if (u.href !== here.href) go(u.href, false); });
let state = null;
const history = { get length() { return host("history"); }, get state() { return state; }, scrollRestoration: "auto", back() { host("back", -1); }, forward() { host("back", 1); }, go(n = 0) { n ? host("back", n) : host("reload"); },
    pushState(s, title, url) { move(s, url, false); }, replaceState(s, title, url) { move(s, url, true); } };
function move(s, url, replace) {
    const to = url === undefined || url === null ? here.href : whole(url), json = JSON.stringify(s === undefined ? null : s);
    if (new URL(to).origin !== ORIGIN) throw new DOMException("this address is of another site", "SecurityError");
    host("push", to, json, replace);
    here = new URL(to);
    state = JSON.parse(json);
}

// ---- the document ----
const factory = {
    createElement(name) {
        name = String(name).toLowerCase();
        if (!/^[a-z][^\s\/>\0<]*$/.test(name)) throw new DOMException("this is no name: " + name, "InvalidCharacterError");
        const K = custom.get(name);
        if (K) return new K();
        return wrap($.make(name));
    },
    createElementNS(ns, name) { if (!ns || ns === "http://www.w3.org/1999/xhtml") return this.createElement(name); const e = wrap($.make(String(name))); if (!(e instanceof SVGElement) && /svg$/.test(ns)) Object.setPrototypeOf(e, SVGElement.prototype); hide(e, { _ns: ns }); return e; },
    createTextNode(s) { return new Text(s); }, createComment(s) { return new Comment(s); }, createDocumentFragment() { return new DocumentFragment(); }, createCDATASection(s) { return new Text(s); },
    createEvent(k) { const K = kinds[k] || kinds[String(k).replace(/s$/, "")] || Event; return new K(""); },
    importNode(n, deep) { return n.cloneNode(deep); }, adoptNode(n) { if (n.parentNode) n.remove(); return n; },
    createTreeWalker(root, show = 0xFFFFFFFF, filter = null) { return new TreeWalker(root, show, filter); }, createNodeIterator(root, show = 0xFFFFFFFF, filter = null) { const w = new TreeWalker(root, show, filter); let first = true; return { root, nextNode() { if (first) { first = false; if (w._ok(root) === 1) return root; } return w.nextNode(); } }; },
    createRange() { return new Range(); }, createAttribute(name) { return { name, value: "" }; },
};
class TreeWalker {
    constructor(root, show, filter) { this.root = this.currentNode = root; this.whatToShow = show; this.filter = filter; }
    _ok(n) { if (!(this.whatToShow >>> (n.nodeType - 1) & 1)) return 3; const f = this.filter; return f ? (typeof f === "function" ? f(n) : f.acceptNode(n)) : 1; }
    nextNode() {
        let n = this.currentNode, r = 1;
        for (;;) {
            let next = r !== 2 && n.firstChild;
            while (!next) { if (n === this.root || !n) return null; next = n.nextSibling; if (!next) n = n.parentNode; }
            n = next; r = this._ok(n);
            if (r === 1) return this.currentNode = n;
        }
    }
    previousNode() { let n = this.currentNode; while (n !== this.root) { let p = n.previousSibling; if (p) { while (p.lastChild) p = p.lastChild; n = p; } else n = n.parentNode; if (!n) return null; if (this._ok(n) === 1) return this.currentNode = n; } return null; }
    parentNode() { let n = this.currentNode; while (n && n !== this.root) { n = n.parentNode; if (n && this._ok(n) === 1) return this.currentNode = n; } return null; }
    firstChild() { for (let c = this.currentNode.firstChild; c; c = c.nextSibling) if (this._ok(c) === 1) return this.currentNode = c; return null; }
    nextSibling() { for (let c = this.currentNode.nextSibling; c; c = c.nextSibling) if (this._ok(c) === 1) return this.currentNode = c; return null; }
}
const NodeFilter = { FILTER_ACCEPT: 1, FILTER_REJECT: 2, FILTER_SKIP: 3, SHOW_ALL: 0xFFFFFFFF, SHOW_ELEMENT: 1, SHOW_TEXT: 4, SHOW_COMMENT: 128 };
class Range {
    constructor() { this.startContainer = this.endContainer = null; this.startOffset = this.endOffset = 0; }
    setStart(n, o) { this.startContainer = n; this.startOffset = o; } setEnd(n, o) { this.endContainer = n; this.endOffset = o; } setStartBefore() { } setStartAfter() { } setEndBefore() { } setEndAfter() { } collapse() { }
    selectNode(n) { this.startContainer = this.endContainer = n; } selectNodeContents(n) { this.selectNode(n); } get commonAncestorContainer() { return this.startContainer; } get collapsed() { return true; }
    createContextualFragment(s) { const f = wrap($.parse(BODY, String(s))); for (const x of $.find(f[ID], "script", true)) $.started(x, false); return f; }
    getBoundingClientRect() { return this.startContainer instanceof Element ? this.startContainer.getBoundingClientRect() : new DOMRect(); } getClientRects() { return []; } deleteContents() { if (this.startContainer) this.startContainer.textContent = ""; } cloneRange() { return this; } detach() { } toString() { return ""; }
}
class Document extends Node { }
class HTMLDocument extends Document { }
const document = Object.create(HTMLDocument.prototype);
const ask = (s, all) => { s = scoped(document, s); const top = $.fits(ROOT, s); return all ? (top ? [ROOT] : []).concat($.find(ROOT, s, true)) : top ? ROOT : $.find(ROOT, s, false); };
let ready = "loading", written = [];
mix(Document, factory);
mix(Document, {
    get nodeType() { return 9; }, get nodeName() { return "#document"; }, get ownerDocument() { return null; }, get parentNode() { return null; }, get isConnected() { return true; }, get textContent() { return null; },
    get childNodes() { return list([ROOT]); }, get children() { return list([ROOT], HTMLCollection); }, get firstChild() { return wrap(ROOT); }, get lastChild() { return wrap(ROOT); }, get firstElementChild() { return wrap(ROOT); }, get nextSibling() { return null; }, get previousSibling() { return null; },
    contains(n) { return n === document || n instanceof Node && $.there(n[ID]); }, getRootNode() { return document; }, cloneNode() { return document; }, compareDocumentPosition(n) { return n === this ? 0 : 20; },
    appendChild(n) { throw new DOMException("the document has its element", "HierarchyRequestError"); },
    querySelector(s) { return wrap(ask(s, false)); }, querySelectorAll(s) { return list(ask(s, true)); },
    getElementById(id) { return id === "" || id === null || id === undefined ? null : wrap(ask("#" + cssName(id), false)); },
    getElementsByTagName(n) { const s = n === "*" ? "*" : cssName(String(n).toLowerCase()); return live(() => ask(s, true)); }, getElementsByClassName(n) { const s = String(n).trim().split(/\s+/).map(x => "." + cssName(x)).join(""); return live(() => s === "." ? [] : ask(s, true)); },
    getElementsByName(n) { return live(() => ask(`[name="${String(n).replace(/["\\]/g, "\\$&")}"]`, true), NodeList); },
    get documentElement() { return wrap(ROOT); }, get head() { return wrap(HEAD); }, get body() { return wrap(BODY); }, get scrollingElement() { return wrap(ROOT); },
    get title() { const t = ask("title", false); return t >= 0 ? wrap(t).textContent.trim().replace(/\s+/g, " ") : ""; }, set title(v) { let t = this.querySelector("title"); if (!t) t = this.head.appendChild(this.createElement("title")); t.textContent = v; host("title", String(v)); },
    get readyState() { return ready; }, get URL() { return here.href; }, get documentURI() { return here.href; }, get location() { return location; }, set location(v) { go(v, false); }, get referrer() { return host("referrer"); }, get domain() { return here.hostname; }, set domain(v) { },
    get baseURI() { const b = $.find(ROOT, "base[href]", false); const p = b >= 0 ? join($.get(b, "href"), from()) : null; return p ? glue(p) : BASE || here.href; },
    get cookie() { return host("cookie"); }, set cookie(v) { host("cookie", String(v)); }, get characterSet() { return "UTF-8"; }, get charset() { return "UTF-8"; }, get inputEncoding() { return "UTF-8"; }, get contentType() { return "text/html"; }, get compatMode() { return "CSS1Compat"; }, get doctype() { return { name: "html", publicId: "", systemId: "", nodeType: 10 }; },
    get hidden() { return false; }, get visibilityState() { return "visible"; }, get defaultView() { return G; }, get activeElement() { return focused >= 0 && $.there(focused) ? wrap(focused) : wrap(BODY); }, get currentScript() { return api.current === null || api.current === undefined || api.current < 0 ? null : wrap(api.current); },
    get forms() { return live(() => ask("form", true)); }, get images() { return live(() => ask("img", true)); }, get links() { return live(() => ask("a[href]", true)); }, get scripts() { return live(() => ask("script", true)); }, get anchors() { return live(() => ask("a[name]", true)); }, get all() { return live(() => ask("*", true)); },
    get styleSheets() { return ask("style,link[rel=stylesheet]", true).map(i => wrap(i).sheet); }, get adoptedStyleSheets() { return this._adopted || []; }, set adoptedStyleSheets(all) { hide(this, { _adopted: all }); for (const s of all) if (s._adopt) s._adopt(); },
    hasFocus() { return true; }, elementFromPoint() { return null; }, elementsFromPoint() { return []; }, execCommand() { return false; }, queryCommandSupported() { return false; }, getSelection() { return G.getSelection(); }, exitFullscreen() { return Promise.resolve(); },
    open() { return this; }, close() { }, writeln(...s) { this.write(...s, "\n"); }, write(...s) { written.push(...s); if (api.current === null || api.current === undefined || api.current < 0) flush(-1); },
    implementation: { hasFeature: () => true, createHTMLDocument(title = "") { return other(`<title>${title}</title>`); }, createDocument() { return other(""); }, createDocumentType: () => ({}) },
    fonts: { ready: Promise.resolve(), load: () => Promise.resolve([]), check: () => true, addEventListener() { }, add() { }, status: "loaded" },
});
function flush(script) {                        // what document.write() wrote comes after the script that did
    if (!written.length) return;
    const html = written.join("");
    written = [];
    const at = script >= 0 && $.there(script) && $.up(script) !== HEAD ? wrap(script) : null, part = wrap($.parse(BODY, html));
    for (const s of $.find(part[ID], "script", true)) $.started(s, false);
    if (at) put(at.parentNode, part, at.nextSibling); else put(wrap(BODY), part, script >= 0 ? wrap(BODY).firstChild : null);
}
function other(html) {                          // a document that isn't shown: only something to look things up in
    const top = wrap($.make("html")), head = wrap($.make("head")), body = wrap($.make("body"));
    put(top, head); put(top, body);
    const cut = /^([^]*?)<body[^>]*>([^]*)$/i.exec(html), rest = cut ? cut[2] : html;
    if (cut) put(head, wrap($.parse(ROOT, cut[1])));
    put(body, wrap($.parse(ROOT, rest)));
    const doc = Object.create(HTMLDocument.prototype);
    const own = { nodeType: 9, documentElement: top, head, body, firstChild: top, childNodes: [top], children: [top], defaultView: null, readyState: "complete", location: null, baseURI: here.href, cookie: "" };
    for (const k in own) Object.defineProperty(doc, k, { value: own[k], writable: true, configurable: true });
    for (const k of ["querySelector", "querySelectorAll", "getElementsByTagName", "getElementsByClassName"]) Object.defineProperty(doc, k, { value: s => childPart[k].call(top, s) });
    Object.defineProperty(doc, "getElementById", { value: id => childPart.querySelector.call(top, "#" + cssName(id)) });
    define(doc, "title", () => { const t = childPart.querySelector.call(top, "title"); return t ? t.textContent : ""; }, () => { });
    return doc;
}
class DOMParser { parseFromString(s) { return other(String(s)); } }
class XMLSerializer { serializeToString(n) { return n[ID] === undefined ? $.html(ROOT, true) : n.nodeType === 1 ? $.html(n[ID], true) : $.html(n[ID], false); } }

// ---- elements a script defines ----
function upgrade(e, K) { upgrading = e; try { new K(); } catch (x) { complain(x); } upgrading = null; for (const n of K.observedAttributes || []) { const v = $.get(e[ID], n); if (v !== null && e.attributeChangedCallback) quiet(e.attributeChangedCallback, e, n, null, v, null); } }
const waiting = new Map();
const customElements = {
    define(name, K) {
        if (!/^[a-z][^A-Z\s]*-[^A-Z\s]*$/.test(name)) throw new DOMException("this is no name: " + name, "SyntaxError");
        if (custom.has(name)) throw new DOMException("it is there already: " + name, "NotSupportedError");
        custom.set(name, K);
        for (const id of ask(name, true)) { const e = nodes[id]; if (e) upgrade(e, K); const now = wrap(id); if (typeof now.connectedCallback === "function") quiet(now.connectedCallback, now); }
        if (waiting.has(name)) waiting.get(name).yes(K);
    },
    get(name) { return custom.get(name); }, getName(K) { for (const [n, k] of custom) if (k === K) return n; return null; }, upgrade() { },
    whenDefined(name) { if (custom.has(name)) return Promise.resolve(custom.get(name)); if (!waiting.has(name)) { const w = {}; w.promise = new Promise(yes => { w.yes = yes; }); waiting.set(name, w); } return waiting.get(name).promise; },
};

// ---- observers ----
class MutationObserver {
    constructor(f) { hide(this, { _f: f, _of: new Map(), _records: [] }); }
    observe(n, want = {}) { this._of.set(n, want); if (!observers.includes(this)) observers.push(this); }
    disconnect() { this._of.clear(); this._records = []; observers = observers.filter(o => o !== this); }
    takeRecords() { const r = this._records; this._records = []; return r; }
}
const watchers = new Set();                     // looked at when the page was laid out or scrolled
class IntersectionObserver {
    constructor(f, options = {}) { hide(this, { _f: f, _of: new Map() }); this.root = null; this.rootMargin = options.rootMargin || "0px"; this.thresholds = [].concat(options.threshold || 0); }
    observe(e) { if (!this._of.has(e)) this._of.set(e, null); watchers.add(this); lookSoon(); }
    unobserve(e) { this._of.delete(e); } disconnect() { this._of.clear(); watchers.delete(this); } takeRecords() { return []; }
    _look() {
        const [wide, high] = $.size(), more = parseInt(this.rootMargin) || 0, found = [];
        for (const [e, was] of this._of) {
            const b = layoutOf(e), seen = e.isConnected && look(e, "display") !== "none" && b[1] < scrollTop + high + more && b[1] + b[3] >= scrollTop - more;
            if (seen === was) continue;
            this._of.set(e, seen);
            const r = e.getBoundingClientRect(), view = new DOMRect(0, 0, wide, high);
            found.push({ target: e, isIntersecting: seen, intersectionRatio: seen ? Math.min(1, b[3] ? (Math.min(b[1] + b[3], scrollTop + high) - Math.max(b[1], scrollTop)) / b[3] : 1) : 0, boundingClientRect: r, intersectionRect: seen ? r : new DOMRect(), rootBounds: view, time: now() - begun });
        }
        if (found.length) quiet(this._f, this, found, this);
    }
}
class ResizeObserver {
    constructor(f) { hide(this, { _f: f, _of: new Map() }); }
    observe(e) { this._of.set(e, ""); watchers.add(this); lookSoon(); }
    unobserve(e) { this._of.delete(e); } disconnect() { this._of.clear(); watchers.delete(this); }
    _look() {
        const found = [];
        for (const [e, was] of this._of) {
            const b = layoutOf(e), size = b[2] + "x" + b[3], box = [{ inlineSize: b[2], blockSize: b[3] }];
            if (size === was) continue;
            this._of.set(e, size);
            found.push({ target: e, contentRect: new DOMRect(0, 0, b[2], b[3]), contentBoxSize: box, borderBoxSize: box });
        }
        if (found.length) quiet(this._f, this, found, this);
    }
}
let looking = false;
const lookSoon = () => { if (!looking) { looking = true; soon(() => { looking = false; for (const w of [...watchers]) w._look(); }); } };

// ---- what a site keeps: only until the browser closes ----
function storage(which) {
    let all = null;
    const have = () => all || (all = new Map(Object.entries(JSON.parse(host("storage", which) || "{}"))));
    const own = hide({}, {
        getItem(k) { return have().get(String(k)) ?? null; }, setItem(k, v) { if (host("store", which, String(k), String(v))) throw new DOMException("no more room", "QuotaExceededError"); have().set(String(k), String(v)); },
        removeItem(k) { host("store", which, String(k), null); have().delete(String(k)); }, clear() { for (const k of [...have().keys()]) own.removeItem(k); }, key(i) { return [...have().keys()][i] ?? null; },
    });
    Object.defineProperty(own, "length", { get: () => have().size, configurable: true });
    return new Proxy(own, { get: (t, k) => typeof k === "symbol" || k in t ? t[k] : have().get(k), set: (t, k, v) => (own.setItem(k, v), true), deleteProperty: (t, k) => (own.removeItem(k), true), has: (t, k) => k in t || have().has(k),
        ownKeys: () => [...Reflect.ownKeys(own), ...[...have().keys()].filter(k => !(k in own))], getOwnPropertyDescriptor: (t, k) => typeof k === "string" && have().has(k) ? { value: have().get(k), enumerable: true, configurable: true, writable: true } : Reflect.getOwnPropertyDescriptor(t, k) });
}

function matchMedia(q) {
    const fits = one => one.split(/\s+and\s+/).every(p => {
        p = p.trim().toLowerCase();
        const [w, h] = $.size(), m = /^\(\s*(min|max)-(width|height)\s*:\s*([\d.]+)(px|em|rem)?\s*\)$/.exec(p);
        if (m) { const have = m[2] === "width" ? w : h, want = m[3] * (m[4] && m[4] !== "px" ? 16 : 1); return m[1] === "min" ? have >= want : have <= want; }
        return /^(only )?(screen|all)$/.test(p) || /^\((prefers-color-scheme:\s*light|hover:\s*hover|pointer:\s*fine|any-hover:\s*hover|any-pointer:\s*fine|prefers-reduced-motion:\s*reduce|prefers-reduced-motion|orientation:\s*landscape)\)$/.test(p);
    });
    const m = new EventTarget();
    return Object.assign(m, { media: String(q), onchange: null, addListener() { }, removeListener() { }, get matches() { return String(q).split(",").some(fits); } });
}
function getComputedStyle(e) {
    const s = styleOf(() => "", () => { }), t = { getPropertyValue(n) { n = dashed(String(n)); return $.look(idOf(e), n) || (e.style ? e.style.getPropertyValue(n) : "") || { opacity: "1", transform: "none", "z-index": "auto", animation: "none", "transition-duration": "0s", "animation-duration": "0s", "animation-name": "none", cursor: "auto", "background-image": "none", "pointer-events": "auto", content: "none", direction: "ltr", zoom: "1" }[n] || ""; }, getPropertyPriority: () => "", length: 0, item: () => "", cssText: "" };
    return new Proxy(t, { get: (o, k) => typeof k === "symbol" || k in o ? o[k] : o.getPropertyValue(k), set: () => true });
}
const scrollToY = (y, trusted) => { const to = Math.max(0, Math.round(typeof y === "object" && y ? y.top ?? scrollTop : +y || 0)); if (to !== scrollTop) { host("scroll", to); } };
class CSSStyleSheet { constructor() { hide(this, { _e: wrap($.make("style")) }); } _adopt() { if (!this._e.isConnected) put(wrap(HEAD), this._e); } get cssRules() { return this._e.sheet.cssRules; } insertRule(r, i) { return this._e.sheet.insertRule(r, i); } deleteRule(i) { this._e.sheet.deleteRule(i); } replaceSync(s) { this._e.textContent = s; } replace(s) { this.replaceSync(s); return Promise.resolve(this); } }

// ---- workers: workers.py and worker.js ----
const wronged = () => { };                      // a mistake of a page is told to nobody else
const workers = new Map();
let failures = 0;
class Worker extends EventTarget {
    constructor(url, o = {}) {
        super();
        const p = join(url, join(document.baseURI, null));
        if (!p) throw new DOMException("Invalid URL: " + url, "SyntaxError");
        const at = glue(p), inside = p.protocol === "data:" || p.protocol === "blob:";
        if (!inside && new URL(at).origin !== ORIGIN) throw new DOMException("this script is of another site", "SecurityError");
        const n = host("worker", at, o && o.type === "module", String(o && o.name || ""));
        hide(this, { _n: typeof n === "number" ? n : --failures, _at: at });
        this.onmessage = this.onerror = this.onmessageerror = null;
        workers.set(this._n, this);
        if (this._n < 0) soon(() => api.broke(this._n, "there can't be more workers"));
    }
    postMessage(data, options) { const given = givenIn(options); host("work", this._n, pack(data, given), JSON.stringify(given.map(sent))); }
    terminate() { if (workers.delete(this._n)) host("finish", this._n); }
}

const windows = new Map();                      // number: what a script has for the window of another page
const win = n => { if (typeof n !== "number" || n < 0) return null; if (n === ME) return G; if (!windows.has(n)) windows.set(n, new Proxy(new FarWindow(n), inThere)); return windows.get(n); };
// An empty <iframe> belongs to the page, and scripts look for the language itself in there, untouched by other scripts
const language = new Set(("JSON Object Array Function String Number Boolean Symbol BigInt Date Math RegExp Map Set WeakMap WeakSet Promise Proxy Reflect Error TypeError RangeError SyntaxError ArrayBuffer DataView " +
    "Int8Array Uint8Array Uint8ClampedArray Int16Array Uint16Array Int32Array Uint32Array Float32Array Float64Array parseInt parseFloat isNaN isFinite encodeURIComponent decodeURIComponent encodeURI decodeURI").split(" "));
const ownFrame = w => ask("iframe", true).map(wrap).find(e => e.contentWindow === w);
const inThere = { get(w, k, me) { if (language.has(k)) { const e = ownFrame(me); return e && emptyOf(e) ? G[k] : undefined; } return typeof k !== "string" || k in w ? Reflect.get(w, k, me) : win(host("around", w._n, "in " + k)) ?? undefined; } };     // frames[0], frames.name
class FarWindow {
    constructor(n) { hide(this, { _n: n }); }
    postMessage(data, to = "/", more) {
        if (typeof to === "object" && to !== null) { more = to; to = to.targetOrigin || "/"; }
        const given = givenIn(more);
        to = String(to);
        if (to !== "*" && to !== "/") { const p = join(to, null); if (!p) throw new DOMException("Invalid target origin: " + to, "SyntaxError"); to = new URL(glue(p)).origin; }
        host("post", this._n, pack(data, given), to, JSON.stringify(given.map(sent)));
    }
    get window() { return this; } get self() { return this; } get frames() { return this; } get closed() { return host("around", this._n, "there") !== true; }
    get parent() { return win(host("around", this._n, "parent")); } get top() { return win(TOP); } get length() { return host("around", this._n, "length") || 0; }
    get location() { const n = this._n, to = u => { const p = join(String(u), join(document.baseURI, null)); if (!p) throw new DOMException("Invalid URL", "SyntaxError"); host("steer", n, glue(p)); }; const l = { assign: to, replace: to, toString: denied }; define(l, "href", denied, to); return l; }
    set location(u) { this.location.assign(u); }
    get document() { const e = ownFrame(this), d = e ? emptyOf(e) : null; return d || denied(); }
    focus() { } blur() { } close() { }
}
const denied = () => { throw new DOMException("this is a page of its own: messages can be sent to it", "SecurityError"); };
const empties = new Map();                      // iframe without an address: the document that a script may fill for it
function emptyOf(e) {
    const src = $.get(e[ID], "src");
    if (src && !/^\s*(about:blank|javascript:)/i.test(src) || $.get(e[ID], "srcdoc") !== null || $.get(e[ID], "sandbox") !== null) return null;
    let d = empties.get(e[ID]);
    if (!d) {
        d = other("");
        let had = "", text = null;
        const look = () => {
            const html = text !== null ? text : $.html(d.documentElement[ID], true);
            if (html !== had && $.there(e[ID])) { had = html; host("fill", e[ID], html); }
        };
        const later = () => { soon(look); };
        hide(d, { open() { text = ""; return d; }, write(...s) { text = (text || "") + s.join(""); later(); }, writeln(...s) { d.write(...s, "\n"); }, close() { later(); }, _later: later, ...factory });
        had = $.html(d.documentElement[ID], true);
        empties.set(e[ID], d);
    }
    d._later();
    return d;
}
const [ME, PARENT, TOP] = JSON.parse(host("windows") || "[0,0,0]");

// ---- the window ----
const visible = {
    window: G, self: G, top: win(TOP), parent: win(PARENT), frames: G, document, history, customElements, NodeFilter, screen: { get width() { return $.size()[0]; }, get height() { return $.size()[1]; }, get availWidth() { return $.size()[0]; }, get availHeight() { return $.size()[1]; }, colorDepth: 24, pixelDepth: 24, orientation: { type: "landscape-primary", angle: 0, addEventListener() { } } },
    ...kinds, ...named, Document, HTMLDocument, MutationObserver, IntersectionObserver, ResizeObserver, DOMParser, XMLSerializer, TreeWalker, Worker, Range, CSSStyleSheet,
    ...shared, matchMedia, getComputedStyle, SVGElement,
    requestAnimationFrame: f => later(() => f(now() - begun), 40, []), cancelAnimationFrame: stopTimer, requestIdleCallback: f => later(() => f({ didTimeout: false, timeRemaining: () => 20 }), 1, []), cancelIdleCallback: stopTimer,
    alert(s = "") { host("alert", String(s)); }, confirm(s = "") { return host("confirm", String(s)) === true; }, prompt(s = "", v = "") { return host("prompt", String(s), String(v)); }, print() { }, focus() { }, blur() { }, close() { }, stop() { },
    open(u) { if (u) go(u, false); return null; }, postMessage(data, to = "/", more) { if (typeof to === "object" && to !== null) { more = to; to = to.targetOrigin || "/"; } const given = givenIn(more), json = pack(data, given), ports = given.map(moved); if (to !== "*" && to !== "/" && new URL(String(to)).origin !== ORIGIN) return; soon(() => message(G, json, ports, ORIGIN, G)); },
    scrollTo(x, y) { scrollToY(typeof x === "object" ? x : y); }, scroll(x, y) { scrollToY(typeof x === "object" ? x : y); }, scrollBy(x, y) { scrollToY(scrollTop + (typeof x === "object" ? x.top || 0 : +y || 0)); },
    getSelection: () => ({ rangeCount: 0, isCollapsed: true, type: "None", anchorNode: null, focusNode: null, toString: () => "", removeAllRanges() { }, addRange() { }, getRangeAt() { return new Range(); } }),
    Image: function (w, h) { const e = document.createElement("img"); if (w !== undefined) e.width = w; if (h !== undefined) e.height = h; return e; }, Audio: function (src) { const e = document.createElement("audio"); if (src) e.src = src; return e; }, Option: function (t = "", v, d, s) { const e = document.createElement("option"); e.textContent = t; if (v !== undefined) e.value = v; if (s) e.selected = true; return e; },
    navigator: { userAgent: host("agent"), appVersion: "5.0", appName: "Netscape", appCodeName: "Mozilla", product: "Gecko", vendor: "", platform: "PlanPi", language: "en", languages: ["en", "el"], onLine: true, cookieEnabled: true, doNotTrack: null, webdriver: false, hardwareConcurrency: 1, maxTouchPoints: 0, plugins: [], mimeTypes: [], javaEnabled: () => false, sendBeacon(u, b) { fetch(u, { method: "POST", body: b }).catch(() => { }); return true; }, permissions: { query: () => Promise.resolve({ state: "denied", addEventListener() { } }) } },
    CSS: { escape: cssName, supports: () => true }, devicePixelRatio: 1, name: host("name") || "", closed: false, opener: null, status: "", frameElement: null, screenX: 0, screenY: 0, onerror: null, onload: null, onmessage: null, onpopstate: null, onhashchange: null, onresize: null, onscroll: null,
};
hide(G, visible);
for (const [n, f] of Object.entries({ innerWidth: () => $.size()[0], innerHeight: () => $.size()[1], outerWidth: () => $.size()[0], outerHeight: () => $.size()[1], scrollY: () => scrollTop, pageYOffset: () => scrollTop, scrollX: () => 0, pageXOffset: () => 0, event: () => undefined }))
    Object.defineProperty(G, n, { get: f, set(v) { Object.defineProperty(G, n, { value: v, writable: true, configurable: true }); }, configurable: true });
Object.defineProperty(G, "length", { get: () => ask("iframe", true).length, set(v) { Object.defineProperty(G, "length", { value: v, writable: true, configurable: true }); }, configurable: true });
for (let i = 0; i < 8; i++) Object.defineProperty(G, i, { get: () => { const e = wrap(ask("iframe", true)[i] ?? -1); return e ? e.contentWindow : undefined; }, configurable: true });       // frames[0]
Object.defineProperty(G, "location", { get: () => location, set: v => go(v, false), configurable: false, enumerable: true });
Object.defineProperty(G, "localStorage", { value: storage("local"), configurable: true }); Object.defineProperty(G, "sessionStorage", { value: storage("session"), configurable: true });
function Window() { throw new TypeError("Illegal constructor"); }
Window.prototype = Object.create(EventTarget.prototype);
hide(G, { Window });
for (const n of ["addEventListener", "removeEventListener", "dispatchEvent"]) hide(G, { [n]: (...a) => EventTarget.prototype[n].apply(G, a) });
try { Object.setPrototypeOf(G, Window.prototype); } catch (e) { }
// Scripts look whether a name like oninput is there before they rely on the event
for (const type of ("click dblclick mousedown mouseup mousemove mouseover mouseout mouseenter mouseleave contextmenu wheel keydown keyup keypress input change submit reset invalid focus blur scroll load error resize select " +
    "pointerdown pointerup pointermove copy cut paste toggle").split(" ")) {
    for (const o of [Element.prototype, Document.prototype, G]) if (!("on" + type in o)) Object.defineProperty(o, "on" + type, { value: null, writable: true, configurable: true, enumerable: false });
}

// ---- what the browser calls: scripts.py ----
const api = {
    ...calls,
    current: null,
    // the scripts the page begins with: [[node, address or "", kind]]; kind: "", "defer", "async" or "module"
    begin() {
        const out = [];
        for (const id of $.find(ROOT, "[id]", true)) { const name = $.get(id, "id"); if (name) nameIt(name); }
        for (const id of $.find(ROOT, "iframe[name]", true)) nameFrame(id);
        for (const id of $.find(ROOT, "script", true)) {
            if ($.started(id) || !isScript(id)) continue;
            $.started(id, true);
            const module = ($.get(id, "type") || "").trim().toLowerCase() === "module", src = $.get(id, "src");
            if ($.get(id, "nomodule") !== null || src === null && !wrap(id).textContent.trim()) continue;
            out.push([id, src === null ? "" : whole(src), module ? "module" : src !== null && $.get(id, "async") !== null ? "async" : src !== null && $.get(id, "defer") !== null ? "defer" : ""]);
        }
        return JSON.stringify(out);
    },
    text(id) { return wrap(id).textContent; },
    ran(id) { flush(id); },
    heard(n, json, ports) { const w = workers.get(n); if (w) message(w, json, received(ports), "", null); },
    broke(n, message) {                         // a mistake in a worker; no message: it couldn't be loaded
        const w = workers.get(n), m = message && message.split("\n")[0];
        if (w && message) fire(w, "error", { message: m, filename: w._at, cancelable: true }, kinds.ErrorEvent); else if (w) fire(w, "error");
    },
    message(source, origin, json, ports) { message(G, json, received(ports), origin, win(source)); },
    loaded(id, ok) { fire(wrap(id), ok ? "load" : "error"); },
    failed(message) { fire(G, "error", { message, error: new Error(message) }, kinds.ErrorEvent); },
    ready(state) {
        ready = state;
        fire(document, "readystatechange");
        if (state === "interactive") fire(document, "DOMContentLoaded", { bubbles: true });
        if (state === "complete") { fire(G, "load"); fire(G, "pageshow", {}, kinds.PageTransitionEvent); }
    },
    click(id, x, y) {
        const e = wrap(id), where = { clientX: x, clientY: y - scrollTop, pageX: x, pageY: y, screenX: x, screenY: y - scrollTop }, all = { bubbles: true, cancelable: true, composed: true, view: G, ...where };
        fire(e, "pointerover", all, PointerEvent); fire(e, "mouseover", all, MouseEvent); fire(e, "pointerdown", { ...all, buttons: 1 }, PointerEvent);
        const down = fire(e, "mousedown", { ...all, buttons: 1 }, MouseEvent), a = activeOf(e);
        if (down) { if (a >= 0) focusOn(wrap(a)); else if (focused >= 0) wrap(focused).blur(); }
        fire(e, "pointerup", all, PointerEvent); fire(e, "mouseup", all, MouseEvent);
        return press(e, where, true);
    },
    act(id) { return press(wrap(id), {}, true); },              // Enter on something
    typed(id, text, value) {                    // the user changed a field
        const e = wrap(id);
        focusOn(e);
        fire(e, "keydown", keyInit("Unidentified", 229, 0), KeyboardEvent);
        values.set(id, value === undefined ? text : value);
        fire(e, "input", { bubbles: true, data: text.length === 1 ? text : null, inputType: "insertText" }, kinds.InputEvent);
        fire(e, "keyup", keyInit("Unidentified", 229, 0), KeyboardEvent);
    },
    changed(id) { fire(wrap(id), "input", { bubbles: true }); fire(wrap(id), "change", { bubbles: true }); },
    left(id) { fire(wrap(id), "change", { bubbles: true }); },
    enter(id) { const e = wrap(id), k = keyInit("Enter", 13, 0), go = fire(e, "keydown", k, KeyboardEvent) && fire(e, "keypress", k, KeyboardEvent); fire(e, "keyup", k, KeyboardEvent); return go; },
    submit(form, button) { return submitting(wrap(form), button >= 0 ? wrap(button) : null); },
    value(id) { const v = values.get(id); return v === undefined ? null : v; },
    key(code, char, mods) {
        const e = document.activeElement, k = keyInit(codes[code] || char || "Unidentified", code, mods), go = fire(e, "keydown", k, KeyboardEvent);
        if (go && char) fire(e, "keypress", { ...k, charCode: char.charCodeAt(0) }, KeyboardEvent);
        fire(e, "keyup", k, KeyboardEvent);
        return go;
    },
    scrolled(top) { if (top === scrollTop) return; scrollTop = top; fire(document, "scroll", { bubbles: true }); lookSoon(); },
    placed(top) { scrollTop = top; if (watchers.size) lookSoon(); },
    resized() { fire(G, "resize"); lookSoon(); },
    moved(url, json, how) {                     // back, forward, or a link to a place on this page
        const old = here.href;
        here = new URL(url);
        state = json ? JSON.parse(json) : null;
        fire(G, "popstate", { state }, kinds.PopStateEvent);
        if (old.split("#")[0] === url.split("#")[0] && old !== url) fire(G, "hashchange", { oldURL: old, newURL: url }, kinds.HashChangeEvent);
    },
};
return api;
})
