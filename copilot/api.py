from crm_capacity import QuotaPause, quota_error
from crm_auth import ServiceKey
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from copilot.pipeline_copilot import ask_pipeline_copilot

app = FastAPI(title="CloudSwift Pipeline Copilot API")


app.add_middleware(ServiceKey)

class CopilotRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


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
    except QuotaPause as exc:
        raise quota_error(exc) from None
    except ValueError:
        raise HTTPException(status_code=400, detail="Could not safely answer this pipeline question. Try a narrower question.") from None
    except Exception:
        raise HTTPException(status_code=502, detail="Pipeline service unavailable. Check server configuration.") from None