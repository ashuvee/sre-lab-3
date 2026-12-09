import json
import time
import secrets
import urllib.request
from http.server import HTTPServer, BaseHTTPRequestHandler

OTEL_URL = "http://otel-collector.monitoring.svc.cluster.local:4318/v1/traces"

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        start = time.time_ns()
        time.sleep(0.1)

        trace_id = secrets.token_hex(16)

        data = {
            "resourceSpans": [{
                "resource": {
                    "attributes": [{
                        "key": "service.name",
                        "value": {"stringValue": "tiny-app"}
                    }]
                },
                "scopeSpans": [{
                    "spans": [{
                        "traceId": trace_id,
                        "spanId": secrets.token_hex(8),
                        "name": "GET " + self.path,
                        "kind": 2,
                        "startTimeUnixNano": str(start),
                        "endTimeUnixNano": str(time.time_ns()),
                        "status": {"code": 1}
                    }]
                }]
            }]
        }

        request = urllib.request.Request(
            OTEL_URL,
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"}
        )

        with urllib.request.urlopen(request, timeout=5):
            pass

        self.send_response(200)
        self.end_headers()
        self.wfile.write(trace_id.encode())

HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
