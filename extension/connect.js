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
  // "K7f2 9QxM ..." -> {key}. The old one-line code "pal1.<...>" carries the address too -> {key, url}.
  code(text) {
    const t = String(text || "").trim();
    if (t.startsWith("pal1.")) {
      const c = t.slice(5).replace(/-/g, "+").replace(/_/g, "/");
      const j = JSON.parse(atob(c + "===".slice((c.length + 3) % 4)));
      if (!j.url || !j.key) throw new Error("bad code");
      return { key: j.key, url: this.address(j.url) };
    }
    const key = t.replace(/\s+/g, "");
    if (!key) throw new Error("no code");
    return { key };
  },
};
