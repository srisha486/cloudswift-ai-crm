import pandas as pd
import streamlit as st
from copilot.pipeline_copilot import ask_pipeline_copilot

st.set_page_config(page_title="Pipeline Copilot", layout="wide")
st.title("Pipeline Copilot")
st.caption("All numbers are queried from SQLite in read-only mode — never invented by the model.")

samples = [
    "What is the total current budget by stage?",
    "Which deals have High risk_level?",
    "Show me all open deals and their lead scores",
    "What is the total budget per assigned_salesperson_id?",
]

if "question" not in st.session_state:
    st.session_state.question = samples[0]

st.subheader("Try a sample question")
cols = st.columns(2)
for i, sample in enumerate(samples):
    if cols[i % 2].button(sample, key=f"sample_{i}"):
        st.session_state.question = sample

question = st.text_input("Ask a pipeline question", key="question")

if st.button("Ask Copilot", type="primary"):
    if not question.strip():
        st.warning("Please enter a question.")
    else:
        try:
            with st.spinner("Querying SQLite and summarizing..."):
                result = ask_pipeline_copilot(question.strip())

            st.subheader("Answer")
            st.markdown(result["answer"])

            rows = result["rows"]
            if rows:
                df = pd.DataFrame(rows)
                numeric_cols = df.select_dtypes(include="number").columns.tolist()
                label_cols = [c for c in df.columns if c not in numeric_cols]
                if numeric_cols and label_cols and len(df) > 1:
                    st.subheader("Chart")
                    st.bar_chart(df.set_index(label_cols[0])[numeric_cols[0]])

            with st.expander("Executed SQL"):
                st.code(result["sql"], language="sql")

            with st.expander("Raw SQL Rows"):
                st.dataframe(rows, width="stretch")
        except ValueError as exc:
            st.error(f"Blocked by SQL guardrail: {exc}")
        except Exception as exc:
            st.error(f"Something went wrong: {exc}")