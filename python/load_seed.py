import os
from pathlib import Path
import psycopg

BASE_DIR = Path(__file__).resolve().parent.parent
DB_DIR = BASE_DIR / "database"

SQL_FILES = [
    "06_seed_data.sql",
]

DB_CONFIG = {
    "dbname": os.getenv("VOLTSAGE_DB_NAME", "voltsage"),
    "user": os.getenv("VOLTSAGE_DB_USER", "postgres"),
    "password": os.getenv("VOLTSAGE_DB_PASSWORD", "root"),
    "host": os.getenv("VOLTSAGE_DB_HOST", "localhost"),
    "port": os.getenv("VOLTSAGE_DB_PORT", "5432"),
}

def main() -> None:
    with psycopg.connect(**DB_CONFIG, autocommit=True) as conn:
        with conn.cursor() as cur:
            for filename in SQL_FILES:
                sql_path = DB_DIR / filename
                print(f"[RUN] {filename} ...", end=" ", flush=True)
                cur.execute(sql_path.read_text(encoding="utf-8"))
                print("OK")

            print("\n--- Row counts in public schema ---")
            cur.execute("""
                SELECT table_name,
                       (xpath('/row/cnt/text()',
                              query_to_xml(format('SELECT count(*) AS cnt FROM %I.%I', table_schema, table_name),
                                           false, true, '')))[1]::text::int AS row_count
                FROM information_schema.tables
                WHERE table_schema = 'public'
                ORDER BY table_name;
            """)
            for table_name, count in cur.fetchall():
                print(f"  {table_name:<30} {count:>6} rows")

    print("\nVoltSage seed data loaded!")

if __name__ == "__main__":
    main()
