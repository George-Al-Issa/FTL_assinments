"""Download available full-text sources listed in the wheat evidence catalog."""
import argparse
import json
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    catalog = Path(__file__).resolve().parents[1] / "crosafe" / "wheat_evidence.json"
    sources = json.loads(catalog.read_text(encoding="utf-8"))["sources"]
    args.destination.mkdir(parents=True, exist_ok=True)
    failures = 0
    for source_id, source in sources.items():
        if "pdf" not in source:
            print(f"{source_id}: citation only · {source['url']}")
            continue
        try:
            with urlopen(source["pdf"], timeout=30) as response:
                data = response.read()
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
                raise ValueError("the server did not return a complete PDF")
            destination = args.destination / f"{source_id}.pdf"
            destination.write_bytes(data)
            print(f"{source_id}: saved {destination}")
        except (URLError, OSError, ValueError) as error:
            failures += 1
            print(f"{source_id}: {error} · {source['url']}")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
