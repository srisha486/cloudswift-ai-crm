from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from copilot.pipeline_copilot import ask_pipeline_copilot

app = FastAPI(title="CloudSwift Pipeline Copilot API")


class CopilotRequest(BaseModel):
    question: str


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/copilot/ask")
def ask_copilot(payload: CopilotRequest) -> dict:
    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    try:
        return ask_pipeline_copilot(question)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Copilot error: {exc}") from exc