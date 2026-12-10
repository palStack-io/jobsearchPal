// Send to Pal's connect helpers: the server address the person types and the code they paste. No Chrome calls here,
// so the tests run them in node (tests/test_send_extension_js.py).
globalThis.PalConnect = {
  // "100.64.12.7:8787", "http://host:8787/roles" -> "http://host:8787". Only http and https; throws on anything else.
  address(text) {
    let t = String(text || "").trim();
    if (!t) throw new Error("no address");
    if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(t)) t = "http://" + t;
    const u = new URL(t);
    if (!/^https?:$/.test(u.protocol) || !u.hostname || /\s/.test(t)) throw new Error("bad address");
    return u.origin;
  },
  // What the browser is asked for: the host on any port. Firefox refuses a pattern with a port; Chrome ignores it.
  pattern(url) {
    const u = new URL(url);
    return u.protocol + "//" + u.hostname + "/*";
  },
  // "K7f2 9QxM ..." -> {key}. The old one-line code "pal1.<...>" carries the address too -> {key, url}.
  code(text) {
    const t = String(text || "").trim();
    if (t.startsWith("pal1.")) {
      const c = t.slice(5).replace(/\s+/g, "").replace(/-/g, "+").replace(/_/g, "/");
      const j = JSON.parse(atob(c + "===".slice((c.length + 3) % 4)));
      if (typeof j.url !== "string" || typeof j.key !== "string") throw new Error("bad code");
      return { key: this.key(j.key), url: this.address(j.url) };
    }
    return { key: this.key(t) };
  },
  // The key's own letters only (A-Z, a-z, 0-9, - and _). Spaces are dropped; anything else, like a smart quote
  // pasted along with it, is refused here: the browser would refuse to send it anyway.
  key(text) {
    const k = String(text || "").replace(/\s+/g, "");
    if (!/^[A-Za-z0-9_-]+$/.test(k)) throw new Error("bad code");
    return k;
  },
};
