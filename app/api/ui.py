"""
app/api/ui.py
─────────────
FastAPI router for serving the Jinja2 + Bootstrap dashboard.
"""
import os
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.api.deps import DbSession
from app.models.campaign import Campaign

router = APIRouter()

# Setup templates directory
templates_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "templates")
os.makedirs(templates_dir, exist_ok=True)
templates = Jinja2Templates(directory=templates_dir)

@router.get("/", response_class=HTMLResponse, summary="Dashboard UI")
def dashboard(request: Request, db: DbSession):
    """Render the Minimal Dashboard UI."""
    # Fetch all campaigns for the initial page load, sorted newest first
    campaigns = db.query(Campaign).order_by(Campaign.created_at.desc()).all()
    
    # Render the template with the campaigns
    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={"campaigns": campaigns}
    )
