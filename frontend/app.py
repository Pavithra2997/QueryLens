import streamlit as st
import requests
import pandas as pd
import plotly.express as px
import os


BACKEND_URL = st.secrets.get("BACKEND_URL", os.getenv("BACKEND_URL", "http://127.0.0.1:8000"))

st.set_page_config(page_title="QueryLens", page_icon="🔍", layout="wide")
st.title("🔍 QueryLens — Natural Language Data Explorer")

if "messages" not in st.session_state:
    st.session_state.messages = []
if "uploaded_file_name" not in st.session_state:
    st.session_state.uploaded_file_name = None


def render_chart(df: pd.DataFrame, chart_type: str, x_col: str, y_col: str):
    if df.empty:
        st.info("Query returned 0 rows.")
        return

    if chart_type == "bar" and x_col in df.columns and y_col in df.columns:
        fig = px.bar(df, x=x_col, y=y_col, template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)
    elif chart_type == "line" and x_col in df.columns and y_col in df.columns:
        fig = px.line(df, x=x_col, y=y_col, markers=True, template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)
    elif chart_type == "pie" and x_col in df.columns and y_col in df.columns:
        fig = px.pie(df, names=x_col, values=y_col, template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)

    st.dataframe(df, use_container_width=True)


with st.sidebar:
    st.header("1. Upload Dataset")
    uploaded_file = st.file_uploader("Upload a CSV file", type=["csv"])

    if uploaded_file is not None and uploaded_file.name != st.session_state.uploaded_file_name:
        res = requests.post(
            f"{BACKEND_URL}/upload",
            files={"file": (uploaded_file.name, uploaded_file.getvalue(), "text/csv")},
        )
        if res.status_code == 200:
            info = res.json()
            st.session_state.uploaded_file_name = uploaded_file.name
            st.session_state.messages = []  # Reset chat for new dataset
            st.success(info.get("message", f"Uploaded '{uploaded_file.name}' successfully!"))
        else:
            st.error(res.json().get("detail", "Upload failed."))

    st.divider()
    if st.button("Clear Conversation History"):
        st.session_state.messages = []
        st.rerun()

# Render full conversation history
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("sql"):
            with st.expander("View Generated SQL"):
                st.code(msg["sql"], language="sql")
        if msg.get("data") is not None:
            render_chart(
                pd.DataFrame(msg["data"]),
                msg.get("chart_type"),
                msg.get("x_col"),
                msg.get("y_col"),
            )

# Chat input for initial and follow-up queries
if prompt := st.chat_input("Ask a question or refine the previous chart..."):
    history_payload = [
        {
            "role": m["role"],
            "content": m["content"],
            "sql": m.get("sql"),
            "chart_type": m.get("chart_type"),
            "x_col": m.get("x_col"),
            "y_col": m.get("y_col"),
        }
        for m in st.session_state.messages
    ]

    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Analyzing data..."):
            res = requests.post(
                f"{BACKEND_URL}/query",
                json={"question": prompt, "history": history_payload},
                timeout=60,
            ).json()

        if res.get("error"):
            st.error(res["error"])
            st.session_state.messages.append({
                "role": "assistant",
                "content": f"Error: {res['error']}",
            })
        else:
            explanation = res.get("explanation", "Here are your results:")
            st.markdown(explanation)
            with st.expander("View Generated SQL"):
                st.code(res["sql"], language="sql")

            df = pd.DataFrame(res["data"])
            render_chart(df, res.get("chart_type"), res.get("x_col"), res.get("y_col"))

            st.session_state.messages.append({
                "role": "assistant",
                "content": explanation,
                "sql": res["sql"],
                "chart_type": res.get("chart_type"),
                "x_col": res.get("x_col"),
                "y_col": res.get("y_col"),
                "data": res["data"],
            })
