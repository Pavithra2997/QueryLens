import io
import duckdb
import pandas as pd
from typing import List, Dict, Any, Optional
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from llm_agent import generate_and_execute

app = FastAPI(title="QueryLens API", version="1.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared in-memory DuckDB connection
con = duckdb.connect(database=":memory:")


class QueryRequest(BaseModel):
    question: str
    table_name: str = "uploaded_data"
    history: Optional[List[Dict[str, Any]]] = []


@app.post("/upload")
async def upload_csv(file: UploadFile = File(...), table_name: str = "uploaded_data"):
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are supported.")
    try:
        contents = await file.read()
        df = pd.read_csv(io.BytesIO(contents))
        con.register("temp_df", df)
        con.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM temp_df")
        con.unregister("temp_df")

        columns = [{"name": col, "type": str(dtype)} for col, dtype in df.dtypes.items()]
        return {
            "message": f"Loaded {len(df)} rows into '{table_name}'.",
            "table_name": table_name,
            "rows": len(df),
            "columns": columns,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to process CSV: {str(e)}")


@app.post("/query")
async def run_query(request: QueryRequest):
    return generate_and_execute(
        con=con,
        question=request.question,
        table_name=request.table_name,
        history=request.history or [],
    )