"""Read-only deployment acceptance. Does not start any OGE job."""
import argparse
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin
from urllib.request import urlopen


def run(origin: str) -> None:
    def get(path: str):
        return urlopen(urljoin(origin, path), timeout=10)

    def api(path: str):
        with get(path) as response:
            return json.load(response)

    assert api("/readyz") == {"status": "ready"}
    with get("/results") as response:
        html = response.read().decode()
        assert "禾灌智析" in html and response.headers["Cache-Control"] == "no-cache"
    assets = re.findall(r'(?:src|href)="(\./assets/[^"]+)"', html)
    assert assets, "no relative Vite assets"
    for path in assets:
        with get(path) as response:
            assert response.status == 200 and "immutable" in response.headers["Cache-Control"]
    version_path = "/api/v1/oge/assessments/jiangxia-v3"
    assert version_path in api("/api/v1/openapi.json")["paths"]
    try:
        get("/api/v1/no-such-route").close()
    except HTTPError as error:
        assert error.code == 404 and "json" in error.headers["Content-Type"]
    else:
        raise AssertionError("unknown API route did not return 404")
    current = api(version_path)
    assert current["revision"] == 4 and current["candidate_area_mu"] == 5.55
    assert current["candidate_scenario"]["reference_demand_m3"] == 1803.75
    assert current["source"]["process_id"] == "job-c302fa69-ae48-42f9-a0ae-04e0f05d1dcc"
    assert [x["revision"] for x in api(version_path + "/versions")] == [4, 3, 2, 1]
    state = api(version_path + "/runs/latest")
    assert state == {"enabled": False, "latest": None}
    query = urlencode({
        "province_code": "42", "analysis_date": "2025-08-16", "zone_code": "jianghan_plain",
        "season": "middle_rice", "method": "flooding", "assurance_pct": 50,
    })
    result = api("/api/v1/agronomy/irrigation-quotas?" + query)
    row, = result["records"]
    assert row["value_m3_per_mu"] == 325
    print("PASS: readiness, deep link, relative assets, OpenAPI, JSON 404, verified history, quota API. No OGE calls.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("origin", nargs="?", default="http://127.0.0.1:8080")
    run(parser.parse_args().origin)
