"""Seed the local running API with repeatable wheat fields and assessment cases."""
import base64
import json
import os
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5


def api(role, path, body=None):
    prefix = "CROSAFE_" + role.upper()
    user = os.getenv(prefix + "_USER") or role
    credentials = f"{user}:{os.environ[prefix + '_PASSWORD']}".encode()
    request = Request("http://127.0.0.1:8000" + path,
                      data=None if body is None else json.dumps(body).encode(),
                      headers={"Content-Type": "application/json",
                               "Authorization": "Basic " + base64.b64encode(credentials).decode()})
    with urlopen(request, timeout=60) as response:
        return json.load(response)


def main():
    cases = [("Aleppo", 36.05, 36.95, 2.5, "rainfed"),
             ("Hama", 35.14, 36.75, 4.0, "irrigated"),
             ("Hasakah", 36.55, 40.75, 3.0, "rainfed")]
    for name, lat, lon, area, water in cases:
        key = "crosafe/demo/wheat/" + (os.getenv("CROSAFE_CUSTOMER_USER") or "customer") + "/" + name
        field_id = str(uuid5(NAMESPACE_URL, key))
        field = dict(id=field_id, latitude=lat, longitude=lon, area_ha=area, irrigation=water)
        api("customer", "/v1/planning/fields", dict(field, name="Demo wheat - " + name))
        api("customer", "/v1/planning/confirm", dict(id=str(uuid5(NAMESPACE_URL, key + "/2026")),
            field_id=field_id, crop="wheat", planted_on="2026-11-15"))
        api("admin", "/v1/fields/sync", dict(field, captured_at="2026-11-15T12:00:00Z"))
        print(name, field_id, flush=True)
    fields = api("customer", "/v1/planning/fields")
    for f in fields:
        if f["name"] in {"Demo wheat - " + case[0] for case in cases}:
            result = api("admin", "/v1/fields/" + f["id"] + "/assessment")
            irrigation = next(item for item in result["results"] if item["module"] == "irrigation")
            print(f["name"], irrigation["status"], irrigation.get("drought_class"))


if __name__ == "__main__":
    main()
