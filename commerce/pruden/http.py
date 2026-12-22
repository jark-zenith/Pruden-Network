"""Tiny JSON/form HTTP client on urllib (no third-party packages)."""
import base64
import json
import urllib.error
import urllib.parse
import urllib.request


class HTTPError(Exception):
    pass


def request(method, url, *, json_body=None, form=None, headers=None, basic=None, timeout=30):
    headers = dict(headers or {})
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if basic:
        token = base64.b64encode(f"{basic[0]}:{basic[1]}".encode()).decode()
        headers["Authorization"] = "Basic " + token
    headers.setdefault("Accept", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode() or "{}"
    except urllib.error.HTTPError as e:
        raise HTTPError(f"{e.code} {e.read().decode(errors='replace')[:500]}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise HTTPError(f"network error: {e}") from None
    try:
        return json.loads(body)
    except ValueError:
        raise HTTPError(f"bad JSON from {url}: {body[:200]}") from None
