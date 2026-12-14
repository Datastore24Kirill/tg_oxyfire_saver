"""Follow the running Mac engine across local port changes."""
import json
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


_http = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def follow_service(window, port_file, port, stopped):
    while not stopped.wait(2):
        try:
            candidate = int(port_file.read_text().strip())
            if not 1024 <= candidate <= 65535 or candidate == port:
                continue
            url = f"http://127.0.0.1:{candidate}/"
            with _http.open(url + "api/health", timeout=1) as response:
                health = json.loads(response.read(1024))
            if not isinstance(health, dict) or health.get("service") != "tg-oxyfire-saver" or health.get("ok") is not True:
                continue
            if stopped.is_set() or int(port_file.read_text().strip()) != candidate:
                continue
            window.load_url(url)
            port = candidate
        except (OSError, ValueError, RuntimeError):
            # Service startup and replacement of the port file can overlap.
            continue
