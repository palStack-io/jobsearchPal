// The popup: connect once with the code from jobsearchPal, then read the page and send it.
const $ = (id) => document.getElementById(id);
let conf = null, page = null;

function show(which) { $("connect").hidden = which !== "connect"; $("main").hidden = which !== "main"; }
function msg(el, text, ok) { el.textContent = text; el.className = "msg " + (ok ? "ok" : "bad"); }

const DESKTOP = "http://127.0.0.1:8787";

$("save").onclick = async () => {
  const out = $("connmsg"), btn = $("save");
  let code, url;
  if (!$("code").value.trim()) {
    if (!conf) return msg(out, "Paste the connection code from jobsearchPal.", false);
    code = { key: conf.key };  // changing only the address keeps the code already saved
  } else {
    try { code = PalConnect.code($("code").value); }
    catch (e) { return msg(out, "That doesn't look like a connection code. Copy it again from jobsearchPal.", false); }
  }
  try { url = code.url || PalConnect.address($("addr").value || (conf ? conf.url : DESKTOP)); }
  catch (e) { return msg(out, "That isn't a server address. It looks like http://100.64.12.7:8787", false); }
  $("addr").value = url;
  // The browser asks the person, once per address. Firefox closes the popup while it asks, so what's being connected
  // is kept first and finished the next time the popup opens (see the end of this file).
  await chrome.storage.local.set({ pending: { url, key: code.key } });
  let ok = false;
  try { ok = await chrome.permissions.request({ origins: [PalConnect.pattern(url)] }); }
  catch (e) { await chrome.storage.local.remove("pending"); return msg(out, "Your browser can't ask to reach " + url + ". Try the address with its number instead, like http://192.168.1.20:8787", false); }
  if (!ok) { await chrome.storage.local.remove("pending"); return msg(out, "Your browser needs your OK to reach " + url + ".", false); }
  await check(url, code.key);
};

// Checks the code with the server, then saves the connection.
async function check(url, key) {
  const out = $("connmsg"), btn = $("save");
  await chrome.storage.local.remove("pending");
  btn.disabled = true; msg(out, "Checking the code...", true);
  try {
    const r = await fetch(url + "/api/send/check", { method: "POST", headers: { "x-pal-key": key } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return msg(out, d.error || "The server said " + r.status + ".", false);
  } catch (e) {
    return msg(out, "Couldn't reach " + url + ". Is jobsearchPal on, and can this computer reach it?", false);
  } finally { btn.disabled = false; }
  conf = { url, key };
  await chrome.storage.local.set({ pal: conf });
  show("main"); read();
  msg($("result"), "Connected to " + url.replace(/^https?:\/\//, "") + ".", true);
}
$("back").onclick = () => { show("main"); };
$("gear").onclick = () => {
  $("addr").value = conf ? conf.url : ""; $("code").value = "";
  $("connmsg").className = "msg";
  $("connmsg").textContent = conf ? "Connected to " + conf.url + ". Paste a new code, or change the address." : "";
  $("back").hidden = !conf;
  show("connect");
};

async function read() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const [r] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: palExtract });
    page = r.result;
    if (!page || !Array.isArray(page.list)) throw new Error("nothing read");
  } catch (e) {
    $("status").textContent = "Your browser doesn't let extensions read this page. Open the job on its own site and try again.";
    return;
  }
  const one = page.one || {};
  if (page.list.length >= 2) {
    $("status").textContent = page.site + ": " + page.list.length + " jobs listed on this page.";
    $("many-n").textContent = "Pick the ones to send";
    const ul = $("list"); ul.innerHTML = "";
    page.list.forEach((j, i) => {
      const li = document.createElement("li");
      const box = document.createElement("input"); box.type = "checkbox"; box.dataset.i = i;
      const label = document.createElement("label"); label.style.cssText = "margin:0;color:inherit;font-size:13px";
      const sub = document.createElement("span"); sub.className = "sub";
      label.append(document.createElement("span"), sub); li.append(box, label);
      li.querySelector("span").textContent = j.title;
      li.querySelector(".sub").textContent = [j.company, j.location, j.meta].filter(Boolean).join(" · ");
      li.querySelector("label").onclick = () => { const b = li.querySelector("input"); b.checked = !b.checked; };
      ul.appendChild(li);
    });
    $("one").hidden = true; $("many").hidden = false;
    if (one.title && one.description) { $("just-open").hidden = false; $("just-open").textContent = "Send only the open job: " + one.title; }
  } else {
    single(one);
  }
}

function single(one) {
  $("many").hidden = true;
  $("status").textContent = one.title ? page.site + ": check the details, then send." : "Couldn't find a job on this page. Fill in what you can, or select the job text first and press the button again.";
  $("f-title").value = one.title || ""; $("f-company").value = one.company || ""; $("f-location").value = one.location || "";
  $("f-meta").textContent = [one.meta, one.pay, one.posted_at && "posted " + one.posted_at.slice(0, 10)].filter(Boolean).join(" · ");
  $("one").hidden = false;
}

$("all").onclick = () => { const boxes = [...document.querySelectorAll("#list input")]; const on = boxes.some((b) => !b.checked); boxes.forEach((b) => (b.checked = on)); };
$("just-open").onclick = () => single(page.one);
$("send-one").onclick = () => send([{ ...page.one, title: $("f-title").value, company: $("f-company").value, location: $("f-location").value }], $("send-one"));
$("send-many").onclick = () => {
  const picked = [...document.querySelectorAll("#list input:checked")].map((b) => page.list[+b.dataset.i]);
  if (!picked.length) return msg($("result"), "Tick at least one job.", false);
  send(picked, $("send-many"));
};

async function send(jobs, btn) {
  btn.disabled = true; msg($("result"), "Sending...", true);
  try {
    const r = await fetch(conf.url + "/api/send", { method: "POST", headers: { "content-type": "application/json", "x-pal-key": conf.key },
                                                    body: JSON.stringify({ site: page.site, jobs }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { msg($("result"), d.error || "The server said " + r.status + ".", false); return; }
    const parts = [d.added && `${d.added} added`, d.updated && `${d.updated} already in Roles`, d.applied && `${d.applied} already applied`, d.skipped && `${d.skipped} skipped`].filter(Boolean);
    const applied = (d.results || []).find((x) => x.result === "applied");
    msg($("result"), (parts.join(", ") || "Nothing sent") + (applied && jobs.length === 1 ? `: you ${applied.why}.` : "."), !!(d.added || d.updated));
  } catch (e) {
    msg($("result"), "Couldn't reach " + conf.url + ". Is jobsearchPal on, and can this computer reach it?", false);
  } finally { btn.disabled = false; }
}

chrome.storage.local.get(["pal", "pending"]).then(async ({ pal, pending }) => {
  conf = pal || null;
  if (pending) {  // a connect the browser's question interrupted (Firefox closes the popup to ask)
    show("connect"); $("addr").value = pending.url; $("back").hidden = !conf;
    const granted = await chrome.permissions.contains({ origins: [PalConnect.pattern(pending.url)] }).catch(() => false);
    if (granted) return check(pending.url, pending.key);
    await chrome.storage.local.remove("pending");
    return msg($("connmsg"), "Your browser needs your OK to reach " + pending.url + ". Press Connect again.", false);
  }
  if (conf) { show("main"); read(); } else show("connect");
});
