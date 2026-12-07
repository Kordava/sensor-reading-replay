# Sensor Reading Replay

Cold-storage operators can check how a parser correction affects old temperature
readings. This CLI compares a saved result with a fresh replay of a synthetic
message archive.

| Message | Archived value | Previous result | Replay result |
| --- | --- | --- | --- |
| S-01 | 42 tenths of a degree | 42.0 °C | 4.2 °C |
| S-02 | 5 whole degrees | 5.0 °C | 5.0 °C |
| S-03 | `"offline"` | Invalid reading | Value must be an integer |

[Run and verify the demo](#run-and-verify-the-demo).

## Run and verify the demo

Use CPython 3.12.x and a POSIX shell with `mktemp`, `diff`, and `cmp`.
The demo and tests were verified on Linux with CPython 3.12.3. From the
repository root, install the self-contained command in a temporary directory
and run it from outside the checkout.

```sh
(
  set -e
  project_dir=$PWD
  demo_dir=$(mktemp -d)
  python3.12 -B -m zipapp src \
    -p '/usr/bin/env python3.12' -o "$demo_dir/sensor-reading-replay"
  cp examples/archive.json examples/previous.json "$demo_dir/"
  cd "$demo_dir"
  ./sensor-reading-replay archive.json previous.json > replay.json
  ./sensor-reading-replay archive.json previous.json > repeated.json
  cmp replay.json repeated.json
  cmp archive.json "$project_dir/examples/archive.json"
  cmp previous.json "$project_dir/examples/previous.json"
  cat replay.json
  diff -u "$project_dir/examples/expected.json" replay.json
)
```

The report names both parser versions, marks S-01 as changed and S-02 as
unchanged, and shows the error for S-03 beside its previous outcome. Every
comparison exits successfully. The [archive](examples/archive.json) and
[previous snapshot](examples/previous.json) remain available for inspection.

Run the complete test suite from the repository root.

```sh
python3.12 -B -m unittest discover -s tests -v
```

## Why the snapshot identifies its archive

An operator can receive two archive exports with the same message IDs and
different payloads. A comparison keyed only by ID could attribute a changed
payload to the parser correction. The [replay command](src/__main__.py)
checks the SHA-256 digest of the archived bytes recorded in the supplied
snapshot and then pairs the two files by unique message IDs. This works even
when the saved rows are ordered differently. The [CLI tests](tests/test_replay.py)
change a payload while keeping its ID, verify the rejection, and compare the
inputs byte for byte after a successful replay.

The snapshot stores one historical temperature or error per message and names
the parser that produced it. It is a trusted local input. Temperatures use
strings with one decimal place so the JSON preserves the recorded precision.
The command exits with status 2 when it cannot read or match the inputs.
Individual replay errors are included in an otherwise successful report.
