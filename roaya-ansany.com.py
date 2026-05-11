from playwright.sync_api import sync_playwright
from urllib.parse import urlparse, unquote
import requests, os, re, shutil, http.server, socketserver, json, time

TARGET = "https://narsunstudios.com/en/"
PORT = 8080

domain = urlparse(TARGET).netloc.replace("www.", "")
OUTPUT = f"./{domain}"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}
downloaded = set()

# ---- STEP 1: Clean old folder ----
def force_remove(path, retries=5, delay=1):
    for i in range(retries):
        try:
            shutil.rmtree(path)
            print(f"Deleted old folder: {path}")
            return
        except PermissionError:
            print(f"[Retry {i+1}/{retries}] Folder in use, waiting {delay}s...")
            time.sleep(delay)
    print(f"[Warning] Could not delete {path}, continuing anyway...")

if os.path.exists(OUTPUT):
    force_remove(OUTPUT)
os.makedirs(OUTPUT, exist_ok=True)

# ---- STEP 2: Download asset ----
def download_asset(url):
    if url in downloaded:
        return
    downloaded.add(url)
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        if r.status_code != 200:
            return
        rel_path = unquote(urlparse(url).path.lstrip("/"))
        if not rel_path or rel_path.endswith("/"):
            rel_path += "index.html"
        filepath = os.path.join(OUTPUT, rel_path)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, "wb") as f:
            f.write(r.content)
        print(f"[Asset] {rel_path}")
    except Exception as e:
        print(f"[Failed] {url} - {e}")

# ---- STEP 3: Safe filename ----
def safe_filename(url_path):
    decoded = unquote(url_path)
    parts = decoded.strip("/").split("/")
    clean_parts = []
    for part in parts:
        part = re.sub(r'[<>:"/\\\|?*]', '-', part)
        if len(part) > 100:
            part = part[:100]
        clean_parts.append(part)
    return "/".join(clean_parts)

# ---- STEP 4: Fix HTML paths ----
def fix_paths(html, depth):
    prefix = "../" * depth
    patterns = [
        (r'(href|src)="/_next/', f'\\1="{prefix}_next/'),
        (r'(href|src)="/website/', f'\\1="{prefix}website/'),
        (r'(href|src)="/storage/', f'\\1="{prefix}storage/'),
        (r'(href|src)="/fonts/', f'\\1="{prefix}fonts/'),
        (r'(href|src)="/cdn-cgi/', f'\\1="{prefix}cdn-cgi/'),
        (r'(href|src)="/favicon', f'\\1="{prefix}favicon'),
        (r'(href|src)="/icon', f'\\1="{prefix}icon'),
        (r'(href|src)="/apple-touch-icon', f'\\1="{prefix}apple-touch-icon'),
        (r'(href|src)="/site\.webmanifest"', f'\\1="{prefix}site.webmanifest"'),
    ]
    for pattern, repl in patterns:
        html = re.sub(pattern, repl, html)
    return html

# ---- STEP 5: Collect pages from sitemap ----
all_pages = [TARGET]
try:
    sitemap = requests.get(TARGET.rstrip("/") + "/sitemap.xml", headers=HEADERS, timeout=10)
    if sitemap.status_code == 200:
        for u in re.findall(r'<loc>(.*?)</loc>', sitemap.text):
            if urlparse(u).netloc == domain and u not in all_pages:
                all_pages.append(u)
        print(f"[Sitemap] Found {len(all_pages)} pages")
except:
    pass

# ---- STEP 6: Scrape all pages (محدث - يحمّل كل حاجة) ----
network_urls = []

def handle_route(route):
    route.continue_()  # شيل الحظر كله - يحمّل كل حاجة

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(
        user_agent=HEADERS["User-Agent"],
        viewport={"width": 1920, "height": 1080},
        extra_http_headers=HEADERS,
        bypass_csp=True,
    )
    page = context.new_page()
    page.route("**/*", handle_route)

    processed = set()
    i = 0

    while i < len(all_pages):
        url = all_pages[i]
        i += 1

        parsed = urlparse(url)

        # تجاهل fragment-only وصفحات query وصفحات مكررة
        if parsed.fragment or parsed.query:
            continue
        if url.rstrip("/") in [p.rstrip("/") for p in processed]:
            continue
        processed.add(url)
        print(f"\n[Scraping] {url}")

        page_urls = []
        page.on("response", lambda r: page_urls.append(r.url) if r.status == 200 else None)

        try:
            page.goto(url, wait_until="load", timeout=120000)
            page.wait_for_selector("body", state="visible", timeout=15000)
            page.wait_for_function("document.readyState === 'complete'", timeout=10000)
            page.wait_for_timeout(4000)

            # جمع روابط نظيفة
            links = page.eval_on_selector_all("a[href]", """
                els => [...new Set(
                    els.map(e => {
                        let h = e.href.split('#')[0].split('?')[0];
                        return h.endsWith('/') ? h : h;
                    })
                )]
            """)

            for link in links:
                pl = urlparse(link)
                if (pl.netloc == domain
                        and not pl.fragment
                        and not pl.query
                        and link not in all_pages):
                    all_pages.append(link)
                    print(f"[Page Found] {link}")

            html = page.content()
            network_urls.extend(page_urls)

            page_path = parsed.path.lstrip("/")
            depth = len(page_path.strip("/").split("/")) if page_path.strip("/") else 0
            html = fix_paths(html, depth)

            safe_path = safe_filename(parsed.path)
            if not safe_path or parsed.path.endswith("/"):
                save_path = os.path.join(OUTPUT, safe_path or "", "index.html")
            else:
                save_path = os.path.join(OUTPUT, safe_path + ".html")

            os.makedirs(os.path.dirname(save_path), exist_ok=True)
            with open(save_path, "w", encoding="utf-8") as f:
                f.write(html)
            print(f"[Saved] {os.path.relpath(save_path, OUTPUT)}")

        except Exception as e:
            print(f"[Error] {url} - {e}")

    browser.close()

# ---- STEP 7: Download all assets (مع فيديوهات) ----
print("\n[Downloading assets...]")
allowed_exts = [
    ".css", ".js", ".woff", ".woff2", ".ttf", ".otf",
    ".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".gif", ".eot",
    ".mp4", ".webm", ".mov", ".avi"  # فيديوهات
]

for url in set(network_urls):
    parsed = urlparse(url)
    if parsed.netloc != domain:
        continue
    if os.path.splitext(parsed.path)[1].lower() in allowed_exts:
        download_asset(url)

# ---- STEP 8: Download favicons + manifest ----
print("\n[Downloading favicons & manifest...]")
extra_files = [
    "favicon.ico", "favicon.png", "favicon.svg",
    "favicon-16x16.png", "favicon-32x32.png",
    "apple-touch-icon.png", "icon.png", "icon.svg",
    "site.webmanifest"
]
for name in extra_files:
    try:
        r = requests.get(f"{TARGET.rstrip('/')}/{name}", headers=HEADERS, timeout=10)
        if r.status_code == 200:
            filepath = os.path.join(OUTPUT, name)
            if name.endswith(".webmanifest"):
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(r.text)
            else:
                with open(filepath, "wb") as f:
                    f.write(r.content)
            print(f"[Downloaded] {name}")
    except Exception as e:
        print(f"[Failed] {name} - {e}")

# ---- STEP 9: Fix site.webmanifest icon paths ----
manifest_path = os.path.join(OUTPUT, "site.webmanifest")
if os.path.exists(manifest_path):
    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
        for icon in manifest.get("icons", []):
            icon["src"] = icon["src"].lstrip("/")
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        print("[Fixed] site.webmanifest icon paths")
    except Exception as e:
        print(f"[Warning] Could not fix site.webmanifest - {e}")

# ---- STEP 10: Inject favicon in all HTML files ----
print("\n[Injecting favicons in HTML...]")
for root, dirs, files in os.walk(OUTPUT):
    for file in files:
        if not file.endswith(".html"):
            continue
        filepath = os.path.join(root, file)
        depth = len(os.path.relpath(root, OUTPUT).replace("\\", "/").split("/"))
        prefix = "../" * depth
        with open(filepath, "r", encoding="utf-8") as f:
            html = f.read()
        if "favicon" not in html:
            favicon_tag = f'<link rel="icon" type="image/x-icon" href="{prefix}favicon.ico"/>'
            html = html.replace("</head>", f"{favicon_tag}\n</head>", 1)
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(html)
            print(f"[Injected] {os.path.relpath(filepath, OUTPUT)}")

# ---- STEP 11: Start local server ----
class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=os.path.abspath(OUTPUT), **kwargs)

    def log_message(self, format, *args):
        status = args[1] if len(args) > 1 else "?"
        if status not in ("200", "304", "-"):
            print(f"  [{status}] {self.path}")
        else:
            print(f"  [OK]  {self.path}")

    def copyfile(self, source, outputfile):
        try:
            super().copyfile(source, outputfile)
        except (ConnectionAbortedError, BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        self.send_response(200)
        self.end_headers()

socketserver.TCPServer.allow_reuse_address = True

with socketserver.ThreadingTCPServer(("", PORT), QuietHandler) as httpd:
    print(f"\n[Done] Files saved in: {OUTPUT}")
    print(f"Server running at: http://localhost:{PORT}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[Server Stopped]")