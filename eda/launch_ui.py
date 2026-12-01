"""Launch a local DuckDB UI with the claims database attached read-only."""

import os
from pathlib import Path

import duckdb


def main():
    default_db = Path(__file__).resolve().parents[1] / "claims.duckdb"
    db_path = Path(os.environ.get("CLAIMS_DB", str(default_db))).expanduser().resolve()
    if not db_path.is_file():
        raise FileNotFoundError(f"Claims database not found: {db_path}")

    # The UI needs writable internal state; only the claims attachment is read-only.
    with duckdb.connect(":memory:") as con:
        con.execute("ATTACH ? AS claims (READ_ONLY)", [str(db_path)])
        con.execute("USE claims")
        con.execute("CALL start_ui()")
        print(f"Claims database (read-only): {db_path}")
        try:
            input("Press Enter to close DuckDB UI...")
        except (EOFError, KeyboardInterrupt):
            pass


if __name__ == "__main__":
    main()
