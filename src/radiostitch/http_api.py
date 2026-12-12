"""JSON routes for correlator workers, release operators, and imagers."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json

from .console import dispatch, initialize, OPERATIONS
from .database import connect, DomainError

MAX_PAYLOAD = 8 * 1024 * 1024


def endpoint(operation):
    return '/v1/' + operation


def handler_for(database_path):
    class Handler(BaseHTTPRequestHandler):
        def _respond(self, status, payload):
            result = json.dumps(payload, separators=(',', ':')).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(result)))
            self.end_headers()
            self.wfile.write(result)

        def log_message(self, _format, *_args):
            pass

        def do_GET(self):
            if self.path == '/healthz':
                self._respond(200, {'status': 'ok'})
            elif self.path == '/routes':
                self._respond(200, {'get': ['/healthz', '/routes'],
                                    'post': sorted(map(endpoint, OPERATIONS))})
            else:
                self._respond(404, {'error': 'unknown route'})

        def do_POST(self):
            if not self.path.startswith('/v1/') or self.path.removeprefix('/v1/') not in OPERATIONS:
                self._respond(404, {'error': 'unknown route'})
                return
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if size < 1 or size > MAX_PAYLOAD:
                    raise DomainError('body length is out of range', 413)
                payload = json.loads(self.rfile.read(size))
                with connect(database_path) as connection:
                    result = dispatch(connection, self.path.removeprefix('/v1/'), payload)
            except DomainError as exc:
                self._respond(exc.status, {'error': str(exc)})
            except (ValueError, UnicodeError):
                self._respond(400, {'error': 'invalid JSON request'})
            else:
                self._respond(200, result)

    return Handler


def server(database_path, host, port):
    with connect(database_path) as connection:
        initialize(connection)
    return ThreadingHTTPServer((host, port), handler_for(database_path))
