// The world of a worker: what common.js has, messages to and from its page, and nothing of that page. It goes on where
// common.js ends.

// ---- there is no page here ----
class Node { }
class Element { }
class FarWindow { }
const BODY = -1, document = { get baseURI() { return here.href; }, body: {} }, other = () => null;
const wronged = e => { host("broke", e instanceof Error ? `${e.name}: ${e.message}` : show(e)); };

// ---- what its scripts see ----
class WorkerGlobalScope extends EventTarget { constructor() { throw new TypeError("Illegal constructor"); } }
class DedicatedWorkerGlobalScope extends WorkerGlobalScope { }
const loaded = u => {                           // its text; the worker stops here until the browser has it
    const p = join(u, join(document.baseURI, null)), code = p && host("import", glue(p));
    if (typeof code !== "string") throw new DOMException("can't be loaded: " + u, "NetworkError");
    return [code, glue(p)];
};
const agent = host("agent"), { MessageEvent, ErrorEvent, ProgressEvent, PromiseRejectionEvent } = kinds;
hide(G, {
    self: G, Event, EventTarget, CustomEvent, MessageEvent, ErrorEvent, ProgressEvent, PromiseRejectionEvent, WorkerGlobalScope, DedicatedWorkerGlobalScope, ...shared,
    name: host("name") || "", onmessage: null, onmessageerror: null, onerror: null, onunhandledrejection: null,
    navigator: { userAgent: agent, appVersion: "5.0", appName: "Netscape", appCodeName: "Mozilla", product: "Gecko", platform: "PlanPi", language: "en", languages: ["en", "el"], onLine: true, hardwareConcurrency: 1 },
    location: hide({ href: here.href, origin: ORIGIN, protocol: here.protocol, host: here.host, hostname: here.hostname, port: here.port, pathname: here.pathname, search: here.search, hash: here.hash }, { toString() { return here.href; } }),
    postMessage(data, options) { const given = givenIn(options); host("reply", pack(data, given), JSON.stringify(given.map(sent))); },
    importScripts(...all) { for (const u of all) $.script(...loaded(String(u))); },
    close() { host("close"); },
    requestAnimationFrame: f => later(() => f(now() - begun), 40, []), cancelAnimationFrame: stopTimer,
});
for (const n of ["addEventListener", "removeEventListener", "dispatchEvent"]) hide(G, { [n]: (...a) => EventTarget.prototype[n].apply(G, a) });
try { Object.setPrototypeOf(G, DedicatedWorkerGlobalScope.prototype); } catch (e) { }

return { ...calls, message(json, ports) { message(G, json, received(ports), "", null); } };
})
