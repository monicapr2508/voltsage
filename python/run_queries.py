import os
from pathlib import Path
import psycopg

BASE_DIR = Path(__file__).resolve().parent.parent
QUERIES_DIR = BASE_DIR / "queries"

QUERY_FILES = [
    "01_fleet_and_battery_health.sql",
    "02_charging_behavior_and_climate.sql",
    "03_service_and_warranty_analytics.sql",
    "04_advanced_window_and_cte_queries.sql",
]

DB_CONFIG = {
    "dbname": os.getenv("VOLTSAGE_DB_NAME", "voltsage"),
    "user": os.getenv("VOLTSAGE_DB_USER", "postgres"),
    "password": os.getenv("VOLTSAGE_DB_PASSWORD", "root"),
    "host": os.getenv("VOLTSAGE_DB_HOST", "localhost"),
    "port": os.getenv("VOLTSAGE_DB_PORT", "5432"),
}


def main() -> None:
    print(f"Connecting to '{DB_CONFIG['dbname']}' to validate analytical queries...\n")
    with psycopg.connect(**DB_CONFIG, autocommit=True) as conn:
        with conn.cursor() as cur:
            for filename in QUERY_FILES:
                path = QUERIES_DIR / filename
                sql_text = path.read_text(encoding="utf-8")
                statements = [s.strip() for s in sql_text.split(";") if s.strip() and not all(
                    line.strip().startswith("--") or not line.strip()
                    for line in s.splitlines()
                )]
                print(f"=== {filename} ({len(statements)} queries) ===")
                for idx, stmt in enumerate(statements, start=1):
                    cur.execute(stmt)
                    rows = cur.fetchall()
                    print(f"  [OK] Query {idx}: returned {len(rows)} rows")
                print()

    print("All VoltSage analytical queries executed successfully!")


if __name__ == "__main__":
    main()