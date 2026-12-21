import streamlit as st
from copilot.pipeline_copilot import ask_pipeline_copilot

st.set_page_config(page_title="Pipeline Copilot", layout="wide")
st.title("Pipeline Copilot")
st.caption("All numbers are queried from SQLite in read-only mode — never invented by the model.")

samples = [
    "What is the total amount by stage?",
    "Which deals are flagged as High risk?",
    "Which deals have no activity for 7 or more days?",
    "What is the total pipeline value per owner?",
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

            with st.expander("Executed SQL"):
                st.code(result["sql"], language="sql")

            with st.expander("Raw SQL Rows"):
                st.dataframe(result["rows"], use_container_width=True)
        except ValueError as exc:
            st.error(f"Blocked by SQL guardrail: {exc}")
        except Exception as exc:
            st.error(f"Something went wrong: {exc}")