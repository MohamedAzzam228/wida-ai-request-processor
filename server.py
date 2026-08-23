# -*- coding: utf-8 -*-
"""
=======================================================================
  WIDA AI Assistant - Live Web Server & API Gateway
  خادم الويب التفاعلي لمعالجة الطلبات وإدارتها مباشرة
=======================================================================
"""

import sys
import io
import json
import urllib.parse
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

def safe_print(*args, **kwargs):
    try:
        print(*args, **kwargs)
    except Exception:
        pass

from wida_ai_processor import (
    load_request_files,
    process_request,
    save_output,
    save_csv_log,
    save_json_log,
    SERVICE_CATALOG
)

BASE_DIR = Path(__file__).parent
PACKAGE_DIR = BASE_DIR / "Package_Files"
OUTPUT_DIR = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(exist_ok=True)

# In-memory store for interactive status updates and request texts
HUMAN_REVIEWS = {}
STORED_REQUEST_TEXTS = {}

def update_global_logs(result: dict):
    """تحديث أو إدراج الطلب الجديد في ملفات السجل المجمعة JSON و CSV تلقائياً."""
    json_file = OUTPUT_DIR / "all_requests_log.json"
    existing = []
    if json_file.exists():
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                existing = json.load(f)
        except Exception:
            existing = []

    clean_item = {k: v for k, v in result.items() if k != "output_text"}

    updated = False
    for i, r in enumerate(existing):
        if r.get('request_id') == clean_item['request_id']:
            existing[i] = clean_item
            updated = True
            break
    if not updated:
        existing.append(clean_item)

    with open(json_file, "w", encoding="utf-8") as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)

    save_csv_log(existing, OUTPUT_DIR)


class RequestHandler(BaseHTTPRequestHandler):
    def _set_headers(self, status=200, content_type='application/json'):
        self.send_response(status)
        self.send_header('Content-type', f'{content_type}; charset=utf-8')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_OPTIONS(self):
        self._set_headers(200)

    def do_GET(self):
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path

        if path == '/' or path == '/index.html':
            html_file = BASE_DIR / "web" / "index.html"
            if html_file.exists():
                self._set_headers(200, 'text/html')
                with open(html_file, 'rb') as f:
                    self.wfile.write(f.read())
            else:
                self._set_headers(404, 'text/plain')
                self.wfile.write('Index file not found'.encode('utf-8'))

        elif path == '/api/requests':
            requests = load_request_files(str(PACKAGE_DIR))
            for k, v in STORED_REQUEST_TEXTS.items():
                requests[k] = v
            catalog_summary = {k: v['name'] for k, v in SERVICE_CATALOG.items()}
            response = {
                'requests': requests,
                'catalog': catalog_summary
            }
            self._set_headers(200)
            self.wfile.write(json.dumps(response, ensure_ascii=False).encode('utf-8'))

        elif path == '/api/logs':
            json_file = OUTPUT_DIR / "all_requests_log.json"
            if json_file.exists():
                self._set_headers(200, 'application/json')
                with open(json_file, 'r', encoding='utf-8') as f:
                    self.wfile.write(f.read().encode('utf-8'))
            else:
                self._set_headers(200, 'application/json')
                self.wfile.write(json.dumps([]).encode('utf-8'))

        elif path == '/api/download_csv':
            csv_file = OUTPUT_DIR / "all_requests_log.csv"
            if csv_file.exists():
                self.send_response(200)
                self.send_header('Content-Type', 'text/csv; charset=utf-8-sig')
                self.send_header('Content-Disposition', 'attachment; filename=all_requests_log.csv')
                self.end_headers()
                with open(csv_file, 'rb') as f:
                    self.wfile.write(f.read())
            else:
                self._set_headers(404, 'text/plain')
                self.wfile.write('CSV file not found'.encode('utf-8'))

        else:
            self._set_headers(404, 'text/plain')
            self.wfile.write('Not Found'.encode('utf-8'))

    def do_POST(self):
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path

        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length).decode('utf-8')

        try:
            body = json.loads(post_data) if post_data else {}
        except Exception:
            body = {}

        if path == '/api/process':
            req_id = body.get('request_id', 'CUSTOM')
            req_text = body.get('text', '')

            # Save custom request text in memory and file
            if req_id and req_text and req_id != 'CUSTOM':
                STORED_REQUEST_TEXTS[req_id] = req_text
                try:
                    req_file = PACKAGE_DIR / f"Request_{req_id}.txt"
                    with open(req_file, "w", encoding="utf-8") as f:
                        f.write(req_text)
                except Exception as e:
                    safe_print(f"Error saving request file: {e}")

            result = process_request(req_id, req_text)

            # Apply human review override if exists
            if req_id in HUMAN_REVIEWS:
                result['human_review_status'] = HUMAN_REVIEWS[req_id]

            # Save individual output text
            save_output(result, OUTPUT_DIR)

            # Automatically update global JSON and CSV logs
            update_global_logs(result)

            self._set_headers(200)
            self.wfile.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))

        elif path == '/api/update_review':
            req_id = body.get('request_id')
            new_status = body.get('status', 'تمت المراجعة والمعالجة')
            if req_id:
                HUMAN_REVIEWS[req_id] = new_status

                # Update status in global JSON & CSV log
                json_file = OUTPUT_DIR / "all_requests_log.json"
                if json_file.exists():
                    try:
                        with open(json_file, 'r', encoding='utf-8') as f:
                            items = json.load(f)
                        for it in items:
                            if it.get('request_id') == req_id:
                                it['human_review_status'] = new_status
                        with open(json_file, 'w', encoding='utf-8') as f:
                            json.dump(items, f, ensure_ascii=False, indent=2)
                        save_csv_log(items, OUTPUT_DIR)
                    except Exception:
                        pass

                self._set_headers(200)
                self.wfile.write(json.dumps({'success': True, 'request_id': req_id, 'status': new_status}, ensure_ascii=False).encode('utf-8'))
            else:
                self._set_headers(400)
                self.wfile.write(json.dumps({'error': 'Missing request_id'}).encode('utf-8'))

        else:
            self._set_headers(404)
            self.wfile.write(json.dumps({'error': 'Endpoint not found'}).encode('utf-8'))


def run_server(port=8000):
    server_address = ('', port)
    httpd = HTTPServer(server_address, RequestHandler)
    safe_print(f"🚀 Server running on http://localhost:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        safe_print("\n🛑 Server stopped.")

if __name__ == '__main__':
    port = 8000
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        port = int(sys.argv[1])
    run_server(port)
