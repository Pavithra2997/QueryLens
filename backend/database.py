import duckdb
import pandas as pd
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "session_data.duckdb")
TABLE_NAME = "uploaded_data"

def ingest_csv(file_path: str) -> dict:
    con = duckdb.connect(DB_PATH)
    try:
        con.execute(f"CREATE OR REPLACE TABLE {TABLE_NAME} AS SELECT * FROM read_csv_auto(?)", [file_path])
        schema_df = con.execute(f"DESCRIBE {TABLE_NAME}").df()
        schema_info = [
            {"column": row["column_name"], "type": row["column_type"]}
            for _, row in schema_df.iterrows()
        ]
        sample_df = con.execute(f"SELECT * FROM {TABLE_NAME} LIMIT 3").df()
        row_count = con.execute(f"SELECT COUNT(*) FROM {TABLE_NAME}").fetchone()[0]
        return {
            "table_name": TABLE_NAME,
            "row_count": int(row_count),
            "schema": schema_info,
            "sample_rows": sample_df.fillna("").to_dict(orient="records")
        }
    finally:
        con.close()

def get_schema_context() -> str:
    if not os.path.exists(DB_PATH):
        raise ValueError("No dataset uploaded yet.")
    con = duckdb.connect(DB_PATH, read_only=True)
    try:
        schema_df = con.execute(f"DESCRIBE {TABLE_NAME}").df()
        sample_df = con.execute(f"SELECT * FROM {TABLE_NAME} LIMIT 3").df()
        schema_lines = [f"- {row['column_name']} ({row['column_type']})" for _, row in schema_df.iterrows()]
        sample_str = sample_df.to_string(index=False)
        return f"Table Name: {TABLE_NAME}\nColumns:\n" + "\n".join(schema_lines) + f"\n\nSample Rows:\n{sample_str}"
    finally:
        con.close()

def execute_readonly_query(sql: str) -> list[dict]:
    if not os.path.exists(DB_PATH):
        raise ValueError("No dataset uploaded yet.")
    con = duckdb.connect(DB_PATH, read_only=True)
    try:
        result_df = con.execute(sql).df()
        for col in result_df.select_dtypes(include=["datetime64[ns]", "datetimetz"]).columns:
            result_df[col] = result_df[col].astype(str)
        return result_df.where(pd.notnull(result_df), None).to_dict(orient="records")
    finally:
        con.close()