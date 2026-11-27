"""Check the container's built-in browser workflow over HTTP."""

import json
import sys
from http.cookiejar import CookieJar
from urllib.request import HTTPCookieProcessor, Request, build_opener

url = sys.argv[1]
client = build_opener(HTTPCookieProcessor(CookieJar()))
headers = {}


def request(path, *, method="GET", body=None):
    data = None
    request_headers = dict(headers)
    if body is not None:
        data = json.dumps(body).encode()
        request_headers["Content-Type"] = "application/json"
    with client.open(
        Request(url + path, data=data, headers=request_headers, method=method), timeout=30
    ) as response:
        return response.read() if response.status != 204 else None


assert b"</html>" in request("/")
assert b"--ink" in request("/static/base.css")

session = json.loads(request("/api/v1/sessions", method="POST"))
headers["X-CSRF-Token"] = session["csrf_token"]
dataset = json.loads(request("/api/v1/examples/sales", method="POST"))
dataset_id = dataset["dataset_id"]
analysis = json.loads(
    request(
        "/api/v1/analyses",
        method="POST",
        body={
            "dataset_id": dataset_id,
            "question": "Chart the total amount by region",
            "mode": "demo",
        },
    )
)
table = analysis["tables"][0]["rows"]
assert {row["region"]: row["total"] for row in table} == {"AZ": "100.00", "DE": "70.00"}
assert analysis["charts"]
request(f"/api/v1/datasets/{dataset_id}", method="DELETE")
print("Container browser assets and CSV evidence passed.")
