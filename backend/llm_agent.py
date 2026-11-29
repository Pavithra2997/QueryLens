import os
import json
import re
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
from guardrail import validate_sql_ast

# Load .env from project root or backend folder
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path)
load_dotenv()

client = OpenAI(
    api_key=os.getenv("LLM_API_KEY"),
    base_url=os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1"),
)


def get_table_schema(con, table_name: str) -> str:
    try:
        cols = con.execute(f"DESCRIBE {table_name}").fetchall()
        return "\n".join([f"- {c[0]} ({c[1]})" for c in cols])
    except Exception:
        return ""


def _extract_json(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def generate_and_execute(con, question: str, table_name: str = "uploaded_data", history: list = None) -> dict:
    schema_info = get_table_schema(con, table_name)
    if not schema_info:
        return {"error": f"Table '{table_name}' not found. Please upload a CSV file first."}

    system_prompt = f"""You are a DuckDB SQL and data visualization assistant.
Table name: {table_name}
Schema:
{schema_info}

Rules:
- Respond ONLY with a raw JSON object (no markdown fences) containing:
  "sql": valid DuckDB SELECT query,
  "chart_type": one of "bar", "line", "pie", or "table",
  "x_col": column name for X-axis / labels (or null if table),
  "y_col": numeric column name for Y-axis / values (or null if table),
  "explanation": brief 1-sentence explanation of the result.
 - Always alias aggregated columns in SQL (e.g., SELECT region, SUM(sales) AS total_sales) and ensure "x_col" and "y_col" match those exact column aliases.
- If the user asks a follow-up (e.g., "filter to 2025", "sort descending", "switch to a pie chart"), refine the previous SQL query and chart settings accordingly.
- Only generate read-only SELECT queries."""

    messages = [{"role": "system", "content": system_prompt}]

    # Include up to the last 6 messages (3 prior Q&A turns) for follow-up context
    if history:
        for turn in history[-6:]:
            role = turn.get("role")
            if role == "user":
                messages.append({"role": "user", "content": turn["content"]})
            elif role == "assistant" and turn.get("sql"):
                prev_state = json.dumps({
                    "sql": turn["sql"],
                    "chart_type": turn.get("chart_type", "table"),
                    "x_col": turn.get("x_col"),
                    "y_col": turn.get("y_col"),
                })
                messages.append({"role": "assistant", "content": prev_state})

    messages.append({"role": "user", "content": question})

    try:
        response = client.chat.completions.create(
            model=os.getenv("LLM_MODEL", "openrouter/free"),
            messages=messages,
            temperature=0.1,
        )
        raw_reply = response.choices[0].message.content
        parsed = _extract_json(raw_reply)
    except Exception as e:
        return {"error": f"LLM response error: {str(e)}"}

    sql = parsed.get("sql", "").strip()
    is_valid, msg, is_blocked = validate_sql_ast(sql)
    if not is_valid:
        return {"error": msg, "blocked": is_blocked, "sql": sql}

    try:
        result_df = con.execute(sql).df()
        return {
            "sql": sql,
            "chart_type": parsed.get("chart_type", "table"),
            "x_col": parsed.get("x_col"),
            "y_col": parsed.get("y_col"),
            "explanation": parsed.get("explanation", "Query executed successfully."),
            "data": result_df.to_dict(orient="records"),
        }
    except Exception as e:
        return {"error": f"SQL execution error: {str(e)}", "sql": sql}
