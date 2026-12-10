"""Regenerates the README and docs pictures from fictional demo data. Needs Playwright's Chromium.
    python3 scripts/screenshots.py            # writes docs/images/*.png and docs/setup.png
It builds a demo folder with scripts/demo-data.py, serves it on 127.0.0.1:8799 and captures each page at 2x.
The app pictures are the page at the desktop app's window size (1280x860, less its 32 px title bar) in a plain Mac
window frame; Send to Pal is the extension's own popup.html and popup.css, fed a job the way extract.js reads one.
"""
import base64, os, subprocess, sys, tempfile, time
from pathlib import Path
from playwright.sync_api import sync_playwright

repo = Path(__file__).resolve().parents[1]
out = repo / "docs" / "images"
out.mkdir(exist_ok=True)
ext = repo / "extension"
demo = Path(tempfile.mkdtemp(prefix="upal-demo-"))
subprocess.run([sys.executable, str(repo / "scripts" / "demo-data.py"), str(demo)], check=True, cwd=repo)
# The pictures show an install in use: every tour already seen. The public demo has no guide.json, so its visitors get the tours.
sys.path.insert(0, str(repo))
from autoapply import guide as _guide  # noqa: E402
_guide.save(demo / "data", _guide.kit.mark_all_seen({}, _guide.KEYS, "2026-12-02") | {"checklist_hidden": True})
env = {**os.environ, "PYTHONPATH": str(repo), "GMAIL_USER": "demo@example.org", "GMAIL_APP_PASSWORD": "demo"}
env.pop("AUTOAPPLY_TOKEN", None)
srv = subprocess.Popen([sys.executable, "-m", "autoapply.cli", "serve"], cwd=demo, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = "http://127.0.0.1:8799"
CLEAN = "document.querySelectorAll('dialog[open]').forEach(d=>d.close());document.querySelectorAll('.pg-layer,.pg-card').forEach(e=>e.remove());scrollTo(0,0)"


def frame(page_png, title, w, h, dark=False):
    bar, line, ink = ("#2b2f2e", "#1c201f", "#c9cfcc") if dark else ("#ece9e4", "#d9d5cf", "#4a4744")
    b64 = base64.b64encode(page_png).decode()
    return f"""<html><body style="margin:0;padding:48px;background:transparent">
<div style="width:{w}px;border-radius:12px;overflow:hidden;box-shadow:0 0 0 .5px rgba(0,0,0,.25),0 24px 60px rgba(0,0,0,.22),0 6px 16px rgba(0,0,0,.12)">
<div style="height:32px;background:{bar};display:flex;align-items:center;position:relative;border-bottom:1px solid {line}">
<div style="display:flex;gap:8px;padding-left:13px"><i style="width:12px;height:12px;border-radius:50%;background:#ff5f57;display:block"></i><i style="width:12px;height:12px;border-radius:50%;background:#febc2e;display:block"></i><i style="width:12px;height:12px;border-radius:50%;background:#28c840;display:block"></i></div>
<div style="position:absolute;left:0;right:0;text-align:center;font:600 13px -apple-system,system-ui;color:{ink}">{title}</div></div>
<img src="data:image/png;base64,{b64}" style="display:block;width:{w}px;height:{h}px"></div></body></html>"""

try:
    time.sleep(4)
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(); pg = ctx.new_page()
        pg.goto(base + "/login"); pg.fill("input[name=email]", "demo@example.org"); pg.fill("input[name=password]", "demo password"); pg.click("button"); pg.wait_for_url(base + "/")
        cookies = ctx.cookies(); pg.close()

        def shot(path, w, h, theme="light", full=False, prep=None):
            c = b.new_context(viewport={"width": w, "height": h}, color_scheme=theme, device_scale_factor=2)
            c.add_cookies(cookies); pg = c.new_page(); pg.goto(base + path)
            pg.evaluate(f"localStorage.setItem('aa-theme','{theme}')"); pg.goto(base + path); pg.wait_for_timeout(2500); pg.evaluate(CLEAN)
            if prep: prep(pg)
            pg.wait_for_timeout(900); png = pg.screenshot(full_page=full); c.close(); return png

        def framed(name, png, w, h, title="jobsearchPal", dark=False):
            c = b.new_context(viewport={"width": w + 96, "height": h + 32 + 96}, device_scale_factor=2)
            pg = c.new_page(); pg.set_content(frame(png, title, w, h, dark)); pg.wait_for_timeout(300)
            pg.screenshot(path=str(out / name), omit_background=True); c.close(); print(name)

        W, H = 1280, 828  # the app window is 1280x860; 32 px of that is the title bar
        framed("app-today.png", shot("/", W, H), W, H)
        framed("app-progress.png", shot("/progress", W, H, prep=lambda pg: pg.evaluate("document.querySelector('.flow-wrap')?.scrollIntoView({block:'center'})")), W, H)
        def ask(pg):
            pg.click("#askd-launch"); pg.wait_for_timeout(900)
        framed("app-ask.png", shot("/", W, H, prep=ask), W, H)
        framed("app-dark.png", shot("/leads", W, H, theme="dark"), W, H, dark=True)
        framed("app-work-search.png", shot("/dua", W, H), W, H)
        for name, path, theme in [("phone-today.png", "/", "light"), ("phone-dark.png", "/progress", "dark")]:
            (out / name).write_bytes(shot(path, 390, 844, theme=theme)); print(name)

        # Send to Pal: the extension's own popup.html/css, fed a job the way extract.js would read it, over a job page.
        stub = """window.chrome={storage:{local:{get:async()=>({pal:{url:'http://127.0.0.1:8787',key:'x'}}),set:async()=>{}}},
          tabs:{query:async()=>[{id:1}]},permissions:{request:async()=>true},
          scripting:{executeScript:async()=>[{result:{site:'Brightwater careers',list:[],one:{title:'Senior Analytics Engineer',company:'Brightwater',location:'Remote (US)',pay:'$170K–$200K',posted_at:'2026-12-09',description:'x'}}}]}};"""
        c = b.new_context(viewport={"width": 360, "height": 420}, device_scale_factor=2); pg = c.new_page()
        pg.add_init_script(stub); pg.goto((ext / "popup.html").as_uri()); pg.wait_for_timeout(800)
        pw0 = pg.evaluate("Math.ceil(document.documentElement.scrollWidth)"); pg.set_viewport_size({"width": pw0, "height": 420}); pg.wait_for_timeout(200)
        hgt = pg.evaluate("document.body.scrollHeight"); pg.set_viewport_size({"width": pw0, "height": hgt})
        pop = pg.screenshot(); c.close()
        page = f"""<html><body style="margin:0;font:15px/1.5 -apple-system,system-ui;color:#1d1b19;background:#fff">
    <div style="height:40px;background:#f1efec;border-bottom:1px solid #ddd;display:flex;align-items:center;gap:10px;padding:0 14px">
    <span style="flex:1;background:#fff;border-radius:16px;padding:5px 14px;color:#6b6762;font-size:13px">careers.brightwater.example/jobs/senior-analytics-engineer</span>
    <img src="data:image/png;base64,{base64.b64encode((ext / 'icon48.png').read_bytes()).decode()}" style="width:20px;height:20px;outline:2px solid #3fb3a5;outline-offset:3px;border-radius:4px"></div>
    <div style="padding:36px 56px;max-width:620px"><div style="color:#6b6762;font-size:13px">Brightwater · Data</div>
    <h1 style="font-size:30px;margin:6px 0 4px">Senior Analytics Engineer</h1><div style="color:#6b6762">Remote (US) · $170K–$200K · Posted yesterday</div>
    <div style="margin:26px 0 10px;font-weight:600">About the role</div>
    {''.join(f'<div style="height:10px;background:#eceae6;border-radius:5px;margin:10px 0;width:{w}%"></div>' for w in (96,88,92,70,94,85,60))}
    <div style="margin-top:22px;display:inline-block;background:#1d1b19;color:#fff;border-radius:8px;padding:9px 18px">Apply</div></div>
    <img src="data:image/png;base64,{base64.b64encode(pop).decode()}" style="position:absolute;top:50px;right:16px;width:{pw0}px;border-radius:10px;box-shadow:0 0 0 .5px rgba(0,0,0,.2),0 18px 44px rgba(0,0,0,.25)"></body></html>"""
        pw, ph = 1180, max(560, hgt + 90)
        c = b.new_context(viewport={"width": pw, "height": ph}, device_scale_factor=2); pg = c.new_page()
        pg.set_content(page); pg.wait_for_timeout(400); browser_png = pg.screenshot(); c.close()
        framed("extension.png", browser_png, pw, ph, title="Chrome")
        # The Setup page, which docs/setup.md shows.
        (repo / "docs" / "setup.png").write_bytes(shot("/setup", 1440, 900)); print("setup.png")
        b.close()
finally:
    srv.terminate()
