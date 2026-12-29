import csv
import os
from pathlib import Path
import psycopg

BASE_DIR = Path(__file__).resolve().parent.parent
QUERIES_DIR = BASE_DIR / "queries"
EXPORT_DIR = BASE_DIR / "dashboard" / "data"

DB_CONFIG = {
    "dbname": os.getenv("VOLTSAGE_DB_NAME", "voltsage"),
    "user": os.getenv("VOLTSAGE_DB_USER", "postgres"),
    "password": os.getenv("VOLTSAGE_DB_PASSWORD", "root"),
    "host": os.getenv("VOLTSAGE_DB_HOST", "localhost"),
    "port": os.getenv("VOLTSAGE_DB_PORT", "5432"),
}

# Maps output CSV filename -> (query SQL file, 1-based query index in that file)
EXPORTS = {
    "fleet_overview.csv": ("01_fleet_and_battery_health.sql", 1),
    "soh_by_chemistry.csv": ("01_fleet_and_battery_health.sql", 2),
    "soh_by_cycle_bucket.csv": ("01_fleet_and_battery_health.sql", 5),
    "plant_quality.csv": ("01_fleet_and_battery_health.sql", 6),
    "charging_by_type.csv": ("02_charging_behavior_and_climate.sql", 1),
    "dc_fast_vs_soh.csv": ("02_charging_behavior_and_climate.sql", 2),
    "thermal_by_climate.csv": ("02_charging_behavior_and_climate.sql", 3),
    "soh_by_climate.csv": ("02_charging_behavior_and_climate.sql", 7),
    "warranty_status.csv": ("03_service_and_warranty_analytics.sql", 1),
    "warranty_by_reason.csv": ("03_service_and_warranty_analytics.sql", 2),
    "warranty_by_model.csv": ("03_service_and_warranty_analytics.sql", 3),
    "service_by_type.csv": ("03_service_and_warranty_analytics.sql", 5),
    "risk_quartiles.csv": ("04_advanced_window_and_cte_queries.sql", 4),
    "top_risk_vehicles.csv": ("04_advanced_window_and_cte_queries.sql", 7),
    "executive_kpis.csv": ("04_advanced_window_and_cte_queries.sql", 8),
}


def load_statements(file_path: Path) -> list[str]:
    sql_text = file_path.read_text(encoding="utf-8")
    return [
        s.strip()
        for s in sql_text.split(";")
        if s.strip()
        and not all(
            line.strip().startswith("--") or not line.strip()
            for line in s.splitlines()
        )
    ]


def main() -> None:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    cache: dict[str, list[str]] = {}

    with psycopg.connect(**DB_CONFIG, autocommit=True) as conn:
        with conn.cursor() as cur:
            for csv_name, (sql_file, q_index) in EXPORTS.items():
                if sql_file not in cache:
                    cache[sql_file] = load_statements(QUERIES_DIR / sql_file)

                stmt = cache[sql_file][q_index - 1]
                cur.execute(stmt)
                headers = [desc.name for desc in cur.description]
                rows = cur.fetchall()

                out_path = EXPORT_DIR / csv_name
                with out_path.open("w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(headers)
                    writer.writerows(rows)

                print(f"  [EXPORTED] {csv_name} ({len(rows)} rows)")

    print(f"\nDone! All CSVs saved to: {EXPORT_DIR}")


if __name__ == "__main__":
    main()