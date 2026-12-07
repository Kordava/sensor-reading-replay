"""Compare saved sensor readings with a corrected replay of the same archive."""

import argparse
import hashlib
import json
import re
from pathlib import Path


def unique_fields(pairs):
    """Reject duplicate fields in an input JSON object."""
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"duplicate JSON field {key!r}")
        data[key] = value
    return data


def index_readings(readings, label):
    """Index a list of readings by its distinct nonempty message IDs."""
    if not isinstance(readings, list):
        raise ValueError(f"{label} readings must be an array")

    indexed = {}
    for reading in readings:
        message_id = reading.get("id") if isinstance(reading, dict) else None
        if not isinstance(message_id, str) or not message_id.strip():
            raise ValueError(f"{label} contains a missing or invalid message ID")
        if message_id in indexed:
            raise ValueError(f"{label} contains duplicate message ID {message_id!r}")
        indexed[message_id] = reading
    return indexed


def previous_outcome(reading):
    """Read one historical temperature or recorded error."""
    temperature = reading.get("temperature_c")
    error = reading.get("error")
    if set(reading) == {"id", "temperature_c"} and isinstance(temperature, str):
        if re.fullmatch(r"-?(?:0|[1-9][0-9]*)\.[0-9]", temperature) and temperature != "-0.0":
            return {"temperature_c": temperature}
    if set(reading) == {"id", "error"} and isinstance(error, str) and error.strip():
        return {"error": error}
    raise ValueError(f"invalid previous result for {reading['id']!r}")


def parse_temperature(reading):
    """Decode a sensor value stored in whole or tenths of a degree Celsius."""
    encoding = reading.get("encoding")
    value = reading.get("value")
    if type(value) is not int:
        return {"error": "value_must_be_an_integer"}
    if encoding == "celsius":
        return {"temperature_c": f"{value}.0"}
    if encoding == "tenths_celsius":
        whole, fraction = divmod(abs(value), 10)
        sign = "-" if value < 0 else ""
        return {"temperature_c": f"{sign}{whole}.{fraction}"}
    return {"error": "unknown_temperature_encoding"}


def compare(archive_path, snapshot_path):
    """Pair previous and corrected results after verifying snapshot provenance."""
    archive = archive_path.read_bytes()
    snapshot = json.loads(snapshot_path.read_bytes(), object_pairs_hook=unique_fields)
    if not isinstance(snapshot, dict):
        raise ValueError("the previous snapshot must be an object")
    if snapshot.get("archive_sha256") != hashlib.sha256(archive).hexdigest():
        raise ValueError("previous snapshot belongs to a different archive")
    version = snapshot.get("parser_version")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("the previous snapshot must name its parser version")

    old_readings = index_readings(snapshot.get("readings"), "previous snapshot")
    raw_readings = index_readings(json.loads(archive, object_pairs_hook=unique_fields), "archive")
    if old_readings.keys() != raw_readings.keys():
        raise ValueError("archive and previous snapshot have different message IDs")

    report = []
    for message_id, raw in raw_readings.items():
        previous = previous_outcome(old_readings[message_id])
        replayed = parse_temperature(raw)
        if "error" in replayed:
            status = "error"
        else:
            status = "unchanged" if previous == replayed else "changed"
        report.append({"id": message_id, "status": status, "previous": previous, "replayed": replayed})
    return {"previous_parser": version, "replay_parser": "corrected-v2", "readings": report}


def main():
    """Read two input files and write a deterministic JSON report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="archived sensor messages")
    parser.add_argument("previous", type=Path, help="saved results from the previous parser")
    args = parser.parse_args()
    try:
        report = compare(args.archive, args.previous)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
