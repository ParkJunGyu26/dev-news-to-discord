"""One request, with a few more tries. The text of a Problem may be shown to everybody, so it never contains an address."""
import json
import time
from urllib import error, request
from urllib.parse import urlsplit

GONE = 403, 404, 410, 451  # Asking again will not help.


class Problem(Exception):
    def __init__(self, what, status):
        super().__init__(f'{what}: {status}')
        self.what, self.status = what, status


class SameHost(request.HTTPRedirectHandler):
    """A renamed repository answers with a redirect. A token must not follow one to another host, and a message must not turn into a GET."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        same = urlsplit(newurl)[:2] == urlsplit(req.full_url)[:2] and req.data is None
        return super().redirect_request(req, fp, code, msg, headers, newurl) if same else None


OPENER = request.build_opener(SameHost)


def call(what, url, headers=None, body=None, method=None):
    headers = {'User-Agent': 'dev-news-to-discord', 'Content-Type': 'application/json'} | (headers or {})
    for attempt in range(4):
        wait = 2 ** attempt
        try:
            with OPENER.open(request.Request(url, None if body is None else json.dumps(body).encode(), headers, method=method), timeout=20) as answer:
                return json.loads(answer.read() or b'null'), answer.headers
        except error.HTTPError as e:
            status = e.code
            used_up = e.headers.get('X-RateLimit-Remaining') == '0' and not e.headers.get('X-RateLimit-Bucket')  # Discord also counts what it refuses, and says 429 itself.
            if status == 403 and (e.headers.get('Retry-After') or used_up or b'rate limit' in e.read(5000).lower()):
                status = 429
            if status != 429 and status < 500:
                break
            try:
                wait = min(float(e.headers.get('Retry-After') or wait), 60)
            except ValueError:
                pass
        except (OSError, ValueError) as e:
            status = type(e).__name__
        if attempt < 3:
            time.sleep(wait)
    raise Problem(what, status) from None
