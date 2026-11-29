import os
import requests
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="QueryLens", page_icon="🔍", layout="wide")

# Read BACKEND_URL from Streamlit Secrets (production) or environment/localhost (local)
try:
    BACKEND_URL = st.secrets.get("BACKEND_URL", os.getenv("BACKEND_URL", "http://127.0.0.1:8000")).rstrip("/")
except Exception:
    BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


def render_chart(df: pd.DataFrame, chart_type: str, x_col: str, y_col: str):
    if df.empty:
        st.info("Query returned 0 rows.")
        return

    # Use exact column names if present, otherwise fall back to the first two columns
    if chart_type in ("bar", "line", "pie") and len(df.columns) >= 2:
        x = x_col if x_col in df.columns else df.columns[0]
        y = y_col if y_col in df.columns else df.columns[1]

        if chart_type == "bar":
            st.plotly_chart(px.bar(df, x=x, y=y, template="plotly_dark"), use_container_width=True)
        elif chart_type == "line":
            st.plotly_chart(px.line(df, x=x, y=y, markers=True, template="plotly_dark"), use_container_width=True)
        elif chart_type == "pie":
            st.plotly_chart(px.pie(df, names=x, values=y, template="plotly_dark"), use_container_width=True)

    st.dataframe(df, use_container_width=True)


# Initialize session state
if "messages" not in st.session_state:
    st.session_state.messages = []
if "uploaded_file_name" not in st.session_state:
    st.session_state.uploaded_file_name = None

# Sidebar: CSV Upload & History Reset
with st.sidebar:
    st.header("1. Upload Dataset")
    uploaded_file = st.file_uploader("Upload a CSV file", type=["csv"])

    if uploaded_file is not None and uploaded_file.name != st.session_state.uploaded_file_name:
        with st.spinner("Uploading dataset to backend..."):
            try:
                files = {"file": (uploaded_file.name, uploaded_file.getvalue(), "text/csv")}
                res = requests.post(f"{BACKEND_URL}/upload", files=files, timeout=90)
                if res.status_code == 200:
                    info = res.json()
                    st.session_state.uploaded_file_name = uploaded_file.name
                    st.session_state.messages = []
                    st.success(info.get("message", f"Uploaded '{uploaded_file.name}' successfully!"))
                else:
                    st.error(f"Upload failed ({res.status_code}): {res.text}")
            except requests.exceptions.RequestException as e:
                st.error(f"Connection error: {e}")

    st.divider()
    if st.button("Clear Conversation History", use_container_width=True):
        st.session_state.messages = []
        st.rerun()

# Main Interface
st.title("🔍 QueryLens — Natural Language Data Explorer")

# Render chat history
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg["role"] == "assistant":
            if msg.get("sql"):
                with st.expander("View Generated SQL"):
                    st.code(msg["sql"], language="sql")
            if msg.get("data") is not None:
                df = pd.DataFrame(msg["data"])
                render_chart(df, msg.get("chart_type", "table"), msg.get("x_col"), msg.get("y_col"))

# Chat Input
if prompt := st.chat_input("Ask a question or refine the previous chart..."):
    if not st.session_state.uploaded_file_name:
        st.warning("Please upload a CSV file in the sidebar first.")
    else:
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        # Build lightweight history payload (without heavy dataframe rows)
        history_payload = [
            {
                "role": m["role"],
                "content": m["content"],
                "sql": m.get("sql"),
                "chart_type": m.get("chart_type"),
                "x_col": m.get("x_col"),
                "y_col": m.get("y_col"),
            }
            for m in st.session_state.messages[:-1]
        ]

        with st.chat_message("assistant"):
            with st.spinner("Analyzing data..."):
                try:
                    res = requests.post(
                        f"{BACKEND_URL}/query",
                        json={"question": prompt, "history": history_payload},
                        timeout=90,
                    )
                    if res.status_code == 200:
                        result = res.json()
                        if "error" in result:
                            err_msg = f"⚠️ {result['error']}"
                            st.error(err_msg)
                            if result.get("sql"):
                                with st.expander("View Blocked/Failed SQL"):
                                    st.code(result["sql"], language="sql")
                            st.session_state.messages.append({"role": "assistant", "content": err_msg})
                        else:
                            explanation = result.get("explanation", "Here are your results:")
                            sql = result.get("sql", "")
                            chart_type = result.get("chart_type", "table")
                            x_col = result.get("x_col")
                            y_col = result.get("y_col")
                            data = result.get("data", [])

                            st.markdown(explanation)
                            if sql:
                                with st.expander("View Generated SQL"):
                                    st.code(sql, language="sql")

                            df = pd.DataFrame(data)
                            render_chart(df, chart_type, x_col, y_col)

                            st.session_state.messages.append({
                                "role": "assistant",
                                "content": explanation,
                                "sql": sql,
                                "chart_type": chart_type,
                                "x_col": x_col,
                                "y_col": y_col,
                                "data": data,
                            })
                    else:
                        err_msg = f"Backend error ({res.status_code}): {res.text}"
                        st.error(err_msg)
                        st.session_state.messages.append({"role": "assistant", "content": err_msg})
                except requests.exceptions.RequestException as e:
                    err_msg = f"Failed to reach backend: {e}"
                    st.error(err_msg)
                    st.session_state.messages.append({"role": "assistant", "content": err_msg})
