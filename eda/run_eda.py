"""Execute trusted, aggregate-only EDA SQL locally against a read-only database."""

import argparse
import datetime as dt
import decimal
import hashlib
import json
import os
from pathlib import Path
import re

import duckdb


def json_value(value):
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return str(value)  # Preserve exact financial evidence in this EDA artifact.
    raise TypeError(f"Unsupported result type: {type(value).__name__}")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default=os.environ.get("CLAIMS_DB"))
    ap.add_argument("--as-of", required=True, type=dt.date.fromisoformat)
    ap.add_argument("--output", type=Path, default=Path(__file__).parent / "results.json")
    args = ap.parse_args()
    if not args.db:
        ap.error("Set CLAIMS_DB or provide --db.")
    db = Path(args.db).expanduser().resolve(strict=True)
    # Keep output away from all source materials, including accidental --output paths.
    eda = Path(__file__).resolve().parent
    output = args.output.resolve()
    if not output.is_relative_to(eda) or output.suffix != ".json" or output == db:
        ap.error("--output must be a .json file inside eda/ and cannot be the database.")
    before = digest(db)
    results = {}
    with duckdb.connect(str(db), read_only=True) as con:
        for file in sorted((eda / "queries").glob("*.sql")):
            parts = re.split(r"^-- name: ([a-z0-9_]+)\s*$", file.read_text(), flags=re.M)
            for name, sql in zip(parts[1::2], parts[2::2]):
                statements = con.extract_statements(sql)
                if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
                    raise ValueError(f"Expected one SELECT investigation: {file.name}:{name}")
                if name in results:
                    raise ValueError(f"Duplicate investigation name: {name}")
                params = {key: args.as_of for key in statements[0].named_parameters}
                if any(key != "as_of" for key in params):
                    raise ValueError(f"Unsupported parameter in {name}")
                cursor = con.execute(sql, params)
                results[name] = {
                    "source": f"eda/queries/{file.name}",
                    "columns": [item[0] for item in cursor.description],
                    "rows": cursor.fetchall(),
                }
                print(f"PASS {name}: {len(results[name]['rows'])} aggregate/metadata rows")
    unchanged = before == digest(db)
    if not unchanged:
        raise RuntimeError("Database hash changed during EDA; results were not saved.")
    report = {
        "duckdb_version": duckdb.__version__,
        "as_of": args.as_of.isoformat(),
        "database_sha256": before,
        "database_unchanged": unchanged,
        "investigations": results,
    }
    output.write_text(json.dumps(report, default=json_value, indent=2, allow_nan=False) + "\n")
    print(f"Saved {len(results)} investigations to {output}; database hash unchanged.")


if __name__ == "__main__":
    main()
