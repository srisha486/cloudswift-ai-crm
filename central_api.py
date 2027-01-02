import crm_pg
"""CloudSwift local integration entry point. Save beside the root api.py.
Check: python central_api.py
Run: python -m uvicorn central_api:app --host 127.0.0.1 --port 8000
Service key required. Keep this process private.
"""
from contextlib import closing
from pathlib import Path
from importlib import import_module
from importlib.util import find_spec
import sqlite3
import sys
import hmac
import os


class APIKeyMiddleware:
    """Require the shared API key for all routes except the health check."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        if scope.get("path") == "/health":
            return await self.app(scope, receive, send)

        expected = os.environ.get("CLOUDSWIFT_API_KEY", "").strip()
        headers = dict(scope.get("headers", []))
        supplied = headers.get(b"x-api-key", b"").decode("latin-1")

        if not expected or not supplied or not hmac.compare_digest(supplied, expected):
            body = b'{"detail":"Not authenticated"}'
            await send({
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"cache-control", b"no-store"),
                ],
            })
            await send({
                "type": "http.response.body",
                "body": body,
            })
            return

        await self.app(scope, receive, send)
ROOT = Path(__file__).resolve().parent
PASTE = ROOT / "Paste-to- record"
TARGET = ROOT / "data" / "cloudswift.db"
CORE = {"clients", "client_identifiers", "conversations", "deals",
        "conversation_deals", "tasks", "extraction_evidence"}
EXT = {"paste_changes", "deal_scores", "approval_queue", "approval_audit"}
FILES = ["api.py", "database.py", "paste_sync.py", "Paste-to- record/main.py",
         "Paste-to- record/extraction.py", "client_memory/router.py", "copilot/api.py"]

def inspect_db(path):
    if crm_pg.enabled():
        crm_pg.verify()
        return True
    if not path.is_file():
        print("Missing:", path)
        return False
    print("Database:", path.resolve())
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ("clients","deals","conversations","tasks"):
                if table in tables:
                    print(table,db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0])
            if "paste_changes" in tables:
                print("Latest event:",db.execute("SELECT COALESCE(MAX(version),0) FROM paste_changes").fetchone()[0])
            if EXT-tables:
                print("Additional tables absent:",", ".join(sorted(EXT-tables)))
            if CORE-tables:
                print("Missing core tables:",", ".join(sorted(CORE-tables)))
                return False
            return True
    except sqlite3.Error as exc:
        print("Cannot check database:",exc)
        return False

def check():
    print("Project:",ROOT)
    print("Python:",sys.executable)
    for name in FILES:
        if not (ROOT/name).is_file():
            print("Missing source:",name)
    for f in sorted(ROOT.rglob("requirements*.txt")):
        if not any(x in f.parts for x in (".venv","venv",".git")):
            print("Dependency file:",f.relative_to(ROOT))
    for package in ("fastapi","uvicorn","pydantic","dotenv","streamlit","requests","chromadb","google.genai"):
        try:
            available = find_spec(package) is not None
        except ImportError:
            available = False
        if not available:
            print("Check package:",package)
    print("Combined project")
    ready=inspect_db(TARGET)
    for p in (ROOT.parent/"data"/"cloudswift.db", PASTE/"data"/"cloudswift.db"):
        if p.is_file() and p.resolve()!=TARGET.resolve():
            print("Separate candidate only. No automatic copying.")
            inspect_db(p)
    if not ready:
        print("STOP: confirm the team database location before starting.")
        return 1
    print("Core tables found. This does not verify the team's live database or router dependencies.")
    return 0

def build():
    from crm_auth import service_key
    service_key()  # Fail before starting the live sync worker.
    if not inspect_db(TARGET):
        raise RuntimeError("Shared database missing or incomplete. Run python central_api.py first.")
    from fastapi import Query, HTTPException, APIRouter
    # Resolve root database.py first, then the two legacy absolute imports.
    sys.path.insert(0,str(ROOT))
    sys.path.insert(1,str(PASTE))
    try:
        for name,folder in (("database",ROOT),("paste_sync",ROOT),("extraction",PASTE),
                            ("main",PASTE),("api",ROOT)):
            spec=find_spec(name)
            if not spec or not spec.origin or Path(spec.origin).resolve()!= (folder/(name+".py")).resolve():
                raise RuntimeError("Unexpected import location: "+name)
        import database
        if Path(database.DB_PATH).resolve()!=TARGET.resolve():
            raise RuntimeError("Check root database.DB_PATH before running.")
        from paste_sync import changes_after
        from api import app
    finally:
        sys.path.pop(1)
        sys.path.pop(0)

    app.title="CloudSwift AI CRM"
    app.openapi_schema=None
    @app.get("/changes",tags=["Synchronization"])
    def changes(after: int=Query(0,ge=0,le=9223372036854775807)):
        """Read up to 100 events. Advance after only once processing succeeds."""
        try:
            return changes_after(after,db_path=TARGET)
        except (sqlite3.Error,ValueError,TypeError):
            raise HTTPException(503,"Change feed unavailable.") from None

    from client_memory.router import router as memory_router
    app.include_router(memory_router)
    # Reuse the existing POST handler without registering Copilot's second /health.
    copilot=import_module("copilot.api")
    if hasattr(copilot,"router"):
        app.include_router(copilot.router)
    else:
        bridge=APIRouter(tags=["Pipeline Copilot"])
        bridge.add_api_route("/copilot/ask",copilot.ask_copilot,methods=["POST"])
        app.include_router(bridge)
    for folder in ("src","score_and_risk","approval_queue"):
        if (ROOT/folder/"router.py").is_file():
            app.include_router(import_module(folder+".router").router)
    from live_sync import install
    install(app, TARGET)
    # api.app already registers DemoLimits and ServiceKey.
    # Do not register duplicate security middleware here.
    seen=set()
    for route in app.routes:
        for method in getattr(route,"methods",()) or ():
            key=(method,route.path)
            if key in seen:
                raise RuntimeError("Duplicate route: "+str(key))
            seen.add(key)
    for path in ("/scores","/approvals"):
        if "get" not in app.openapi()["paths"].get(path, {}):
            print("Pending router:",path)
    return app

if __name__=="__main__":
    raise SystemExit(check())
else:
    app=build()
