import http.server, socketserver, os

domain = "app.tujuhbulir.com"
PORT = 8081

os.chdir(f"./{domain}")  # ✅ يدخل لمجلد الموقع تلقائياً

Handler = http.server.SimpleHTTPRequestHandler
with socketserver.TCPServer(("", PORT), Handler) as httpd:
    print(f"Server running at: http://localhost:{PORT}")
    httpd.serve_forever()