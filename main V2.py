from playwright.sync_api import sync_playwright
from urllib.parse import urlparse, unquote
import requests, os, re, shutil

TARGET = "https://app.tujuhbulir.com"

domain = urlparse(TARGET).netloc.replace("www.", "")
OUTPUT = f"./{domain}"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"}
downloaded = set()


# ---- STEP 1: Clean old folder ----
if os.path.exists(OUTPUT):
    shutil.rmtree(OUTPUT)
    print(f"Deleted old folder: {OUTPUT}")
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


# ---- STEP 3: Fix HTML paths based on page depth ----
def fix_paths(html, depth):
    prefix = "../" * depth
    patterns = [
        (r'(href|src)="/_next/', f'\\1="{prefix}_next/'),
        (r'(href|src)="/wp-content/', f'\\1="{prefix}wp-content/'),
        (r'(href|src)="/wp-includes/', f'\\1="{prefix}wp-includes/'),
        (r'(href|src)="/biza-', f'\\1="{prefix}biza-'),
        (r'(href|src)="/clients-', f'\\1="{prefix}clients-'),
        (r'(href|src)="/team/', f'\\1="{prefix}team/'),
        (r'(href|src)="/certificates/', f'\\1="{prefix}certificates/'),
        (r'(href|src)="/cdn-cgi/', f'\\1="{prefix}cdn-cgi/'),
        (r'(href|src)="/favicon', f'\\1="{prefix}favicon'),
        (r'(href|src)="/icon', f'\\1="{prefix}icon'),
        (r'(href|src)="/apple-touch-icon', f'\\1="{prefix}apple-touch-icon'),
        (r'certificates/(\w[\w\-]+)\.png', r'certificates/\1.webp'),
    ]
    for pattern, repl in patterns:
        html = re.sub(pattern, repl, html)
    pages = ["about", "contact", "financial-consulting", "business-development", "entrepreneurship"]
    for p in pages:
        html = re.sub(rf'href="/{p}[/]*"', f'href="{prefix}{p}/"', html)
    return html


# ---- STEP 4: Collect pages from sitemap ----
all_pages = [TARGET]
try:
    sitemap = requests.get(TARGET.rstrip("/") + "/sitemap.xml", headers=HEADERS, timeout=10)
    if sitemap.status_code == 200:
        for u in re.findall(r'<loc>(.*?)</loc>', sitemap.text):
            parsed_u = urlparse(u)
            if parsed_u.netloc == domain and u not in all_pages and not u.endswith(".xml"):
                all_pages.append(u)
        print(f"[Sitemap] Found {len(all_pages)} pages")
except:
    pass


# ---- STEP 5: Scrape all pages ----
# ✅ جمع كل network URLs هون برا اللوب
all_network_urls = []

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()

    # ✅ listener واحد بس برا اللوب
    page.on("response", lambda r: all_network_urls.append(r.url))

    processed = set()
    i = 0

    while i < len(all_pages):
        url = all_pages[i]
        i += 1

        if url in processed:
            continue

        # ✅ تخطي ملفات XML
        if url.endswith(".xml"):
            print(f"[Skipped XML] {url}")
            continue

        # ✅ تخطي الأنكور لينكس مثل #brx-content
        parsed_check = urlparse(url)
        if parsed_check.fragment and not parsed_check.path.strip("/"):
            print(f"[Skipped Fragment] {url}")
            continue

        processed.add(url)
        print(f"\n[Scraping] {url}")

        try:
            page.goto(url, wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(2000)

            for link in page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)"):
                parsed_link = urlparse(link)
                if (
                    parsed_link.netloc == domain
                    and link not in all_pages
                    and not parsed_link.fragment
                    and not link.endswith(".xml")
                ):
                    all_pages.append(link)
                    print(f"[Page Found] {link}")

            html = page.content()

            parsed_url = urlparse(url)
            page_path = parsed_url.path.lstrip("/")
            depth = len(page_path.strip("/").split("/")) if page_path.strip("/") else 0
            html = fix_paths(html, depth)

            if not page_path or page_path.endswith("/"):
                save_path = os.path.join(OUTPUT, page_path, "index.html")
            else:
                save_path = os.path.join(OUTPUT, page_path + ".html")

            os.makedirs(os.path.dirname(save_path), exist_ok=True)
            with open(save_path, "w", encoding="utf-8") as f:
                f.write(html)
            print(f"[Saved] {save_path}")

        except Exception as e:
            print(f"[Error] {url} - {e}")

    browser.close()


# ---- STEP 6: Download all assets ----
print("\n[Downloading assets...]")
allowed_exts = [
    ".css", ".js", ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".gif",
    ".avif", ".bmp"  # ✅ مضاف
]

for url in set(all_network_urls):  # ✅ all_network_urls بدل network_urls
    parsed = urlparse(url)
    if parsed.netloc != domain:
        continue
    if os.path.splitext(parsed.path)[1].lower() in allowed_exts:
        download_asset(url)


# ---- STEP 7: Download favicons ----
print("\n[Downloading favicons...]")
for name in ["favicon.ico", "favicon.png", "favicon.svg", "apple-touch-icon.png", "icon.png", "icon.svg"]:
    try:
        r = requests.get(f"{TARGET.rstrip('/')}/{name}", headers=HEADERS, timeout=10)
        if r.status_code == 200:
            with open(os.path.join(OUTPUT, name), "wb") as f:
                f.write(r.content)
            print(f"[Favicon] {name}")
    except:
        pass


# ---- STEP 8: Fix certificate extensions ----
certs_dir = os.path.join(OUTPUT, "certificates")
if os.path.exists(certs_dir):
    for f in os.listdir(certs_dir):
        if f.endswith(".png"):
            os.rename(os.path.join(certs_dir, f), os.path.join(certs_dir, f.replace(".png", ".webp")))
            print(f"[Cert Fixed] {f}")


# ---- STEP 9: Inject favicon in all HTML files if missing ----
print("\n[Injecting favicons in HTML...]")
for root, dirs, files in os.walk(OUTPUT):
    for file in files:
        if file != "index.html":
            continue
        filepath = os.path.join(root, file)
        depth = len(os.path.relpath(filepath, OUTPUT).replace("\\", "/").split("/")) - 1
        prefix = "../" * depth
        with open(filepath, "r", encoding="utf-8") as f:
            html = f.read()
        if "favicon" not in html:
            favicon_tag = f'<link rel="icon" type="image/x-icon" href="{prefix}favicon.ico"/>'
            html = html.replace("</head>", f"{favicon_tag}\n</head>", 1)
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(html)
            print(f"[Injected] {filepath}")


print(f"\n[Done] Files saved in: {OUTPUT}")