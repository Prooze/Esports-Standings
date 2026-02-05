import os
from datetime import datetime

from dotenv import load_dotenv
from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import select
from starlette.middleware.sessions import SessionMiddleware

from app.startgg import gql
from app.scoring import score_points
from app.db import create_db, get_session
from app.models import EventResult
from app.sync_tournament import get_tournament_and_event

# --------------------------------------------------
# Setup
# --------------------------------------------------

load_dotenv()

app = FastAPI()
templates = Jinja2Templates(directory="app/templates")

app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET", "dev-secret-change-me"),
)

# --------------------------------------------------
# start.gg query
# --------------------------------------------------

Q_EVENT_STANDINGS = """
query EventStandings($eventId: ID!) {
  event(id: $eventId) {
    id
    name
    numEntrants
    standings(query: { page: 1, perPage: 128 }) {
      nodes {
        placement
        entrant {
          id
          name
          participants {
            id
            gamerTag
            user { id slug }
            player { id gamerTag }
          }
        }
      }
    }
  }
}
"""

# --------------------------------------------------
# Startup
# --------------------------------------------------

@app.on_event("startup")
def on_startup():
    create_db()

# --------------------------------------------------
# Helpers
# --------------------------------------------------

def is_admin(request: Request) -> bool:
    return bool(request.session.get("admin"))

def require_admin(request: Request):
    if not is_admin(request):
        raise HTTPException(status_code=401, detail="Not authenticated")

def list_synced_tournaments(season_year: int, game_key: str | None = None):
    with get_session() as session:
        stmt = select(EventResult).where(EventResult.season_year == season_year)
        if game_key:
            stmt = stmt.where(EventResult.game_key == game_key)

        rows = session.exec(stmt).all()

    grouped = {}
    for r in rows:
        key = (r.game_key, r.tournament_slug or f"(unknown)-event-{r.event_id}")
        grouped.setdefault(key, {
            "gameKey": r.game_key,
            "tournamentSlug": r.tournament_slug,
            "tournamentName": r.tournament_name,
            "seasonYear": r.season_year,
            "eventId": r.event_id,
            "eventName": r.event_name,
            "numEntrants": r.num_entrants,
        })

    items = list(grouped.values())
    items.sort(key=lambda x: (x["tournamentName"] or "", x["eventName"] or ""))
    return items

def available_seasons() -> list[int]:
    # Simple for now; later we can query DB for distinct seasons
    return [2024, 2025, 2026]

def available_games() -> list[dict]:
    # Simple for now; later we can query DB for distinct game keys
    return [
        {"key": "ssbu", "label": "Smash Ultimate"},
    ]

# --------------------------------------------------
# Public routes
# --------------------------------------------------

@app.get("/")
def root():
    return {"status": "ok", "has_token": bool(os.getenv("STARTGG_TOKEN"))}

@app.get("/api/standings")
def api_standings(season_year: int = datetime.now().year, game: str = "ssbu"):
    with get_session() as session:
        results = session.exec(
            select(EventResult).where(
                EventResult.season_year == season_year,
                EventResult.game_key == game,
            )
        ).all()

    totals: dict[int, int] = {}
    meta: dict[int, dict] = {}

    for r in results:
        pid = r.player_id or r.user_id or r.entrant_id
        totals[pid] = totals.get(pid, 0) + r.points
        meta.setdefault(pid, {"name": r.display_name, "event_ids": set()})
        meta[pid]["event_ids"].add(r.event_id)

    rows = [{
        "entrantId": pid,
        "name": meta[pid]["name"],
        "points": totals[pid],
        "eventsCounted": len(meta[pid]["event_ids"]),
    } for pid in totals]

    rows.sort(key=lambda x: x["points"], reverse=True)
    for i, row in enumerate(rows, start=1):
        row["rank"] = i

    return {"season": season_year, "game": game, "rows": rows}

@app.get("/standings/view", response_class=HTMLResponse)
def standings_single_view(
    request: Request,
    season_year: int = datetime.now().year,
    game: str = "ssbu",
):
    data = api_standings(season_year=season_year, game=game)

    return templates.TemplateResponse(
        "standings_single.html",
        {
            "request": request,
            "season_year": season_year,
            "game": game,
            "season_options": available_seasons(),
            "game_options": available_games(),
            "rows": data["rows"],
        }
    )

# Optional: keep old JSON route for compatibility (no conflict now)
@app.get("/standings/{season_year}")
def legacy_standings_json(season_year: int):
    # Default to ssbu for old route
    return api_standings(season_year=season_year, game="ssbu")

# Optional: keep old HTML route for compatibility
@app.get("/standings/{season_year}/view", response_class=HTMLResponse)
def legacy_standings_view(request: Request, season_year: int):
    data = api_standings(season_year=season_year, game="ssbu")
    return templates.TemplateResponse(
        "standings.html",
        {"request": request, "season_year": season_year, "rows": data["rows"]}
    )

# --------------------------------------------------
# Admin auth
# --------------------------------------------------

@app.get("/admin/login", response_class=HTMLResponse)
def admin_login_form(request: Request):
    return templates.TemplateResponse("admin_login.html", {"request": request, "error": None})

@app.post("/admin/login", response_class=HTMLResponse)
def admin_login(request: Request, username: str = Form(...), password: str = Form(...)):
    if username == os.getenv("ADMIN_USERNAME") and password == os.getenv("ADMIN_PASSWORD"):
        request.session["admin"] = True
        return RedirectResponse("/admin", status_code=303)

    return templates.TemplateResponse("admin_login.html", {"request": request, "error": "Invalid login"})

@app.post("/admin/logout")
def admin_logout(request: Request):
    request.session.clear()
    return RedirectResponse("/admin/login", status_code=303)

@app.get("/admin", response_class=HTMLResponse)
def admin_panel(request: Request):
    if not is_admin(request):
        return RedirectResponse("/admin/login", status_code=303)

    season_year = datetime.now().year
    synced = list_synced_tournaments(season_year)

    return templates.TemplateResponse(
        "admin_panel.html",
        {
            "request": request,
            "result": None,
            "error": None,
            "synced": synced,
            "season_year": season_year,
        }
    )

# --------------------------------------------------
# Sync by event
# --------------------------------------------------

@app.post("/admin/sync/event/{event_id}")
async def sync_event(
    event_id: int,
    season_year: int = datetime.now().year,
    tournament_slug: str | None = None,
    tournament_name: str | None = None,
    force: bool = False,
    game_key: str = "ssbu",
):
    # Duplicate guard
    if tournament_slug and not force:
        with get_session() as session:
            existing = session.exec(
                select(EventResult).where(
                    EventResult.season_year == season_year,
                    EventResult.game_key == game_key,
                    EventResult.tournament_slug == tournament_slug,
                )
            ).first()
            if existing:
                return {"ok": False, "error": "Tournament already synced for this season (for this game)."}

    data = await gql(Q_EVENT_STANDINGS, {"eventId": event_id})
    ev = data["event"]
    entrants = int(ev["numEntrants"])

    rows_to_save = []
    for n in ev["standings"]["nodes"]:
        placement = int(n["placement"])
        entrant = n["entrant"]

        entrant_id = int(entrant["id"])
        entrant_name = entrant["name"]

        player_id = None
        user_id = None
        user_slug = None
        display_name = entrant_name

        participants = entrant.get("participants") or []
        if participants:
            p0 = participants[0]
            if p0.get("player") and p0["player"].get("id"):
                player_id = int(p0["player"]["id"])
            if p0.get("user") and p0["user"].get("id"):
                user_id = int(p0["user"]["id"])
                user_slug = p0["user"].get("slug")

            if p0.get("gamerTag"):
                display_name = p0["gamerTag"]
            elif p0.get("player") and p0["player"].get("gamerTag"):
                display_name = p0["player"]["gamerTag"]

        points = score_points(entrants, placement)

        rows_to_save.append({
            "entrant_id": entrant_id,
            "player_id": player_id,
            "user_id": user_id,
            "user_slug": user_slug,
            "display_name": display_name,
            "placement": placement,
            "points": points,
        })

    with get_session() as session:
        # Remove existing rows for this event+season+game
        existing = session.exec(
            select(EventResult).where(
                EventResult.event_id == event_id,
                EventResult.season_year == season_year,
                EventResult.game_key == game_key,
            )
        ).all()
        for r in existing:
            session.delete(r)
        session.commit()

        # Insert
        for row in rows_to_save:
            session.add(EventResult(
                season_year=season_year,
                game_key=game_key,
                tournament_slug=tournament_slug,
                tournament_name=tournament_name,
                event_id=event_id,
                event_name=ev["name"],
                num_entrants=entrants,
                entrant_id=row["entrant_id"],
                player_id=row["player_id"],
                user_id=row["user_id"],
                user_slug=row["user_slug"],
                display_name=row["display_name"],
                placement=row["placement"],
                points=row["points"],
            ))
        session.commit()

    return {
        "ok": True,
        "eventId": event_id,
        "eventName": ev["name"],
        "seasonYear": season_year,
        "gameKey": game_key,
        "rowsSaved": len(rows_to_save),
    }

# --------------------------------------------------
# Sync by tournament URL (Admin)
# --------------------------------------------------

@app.post("/admin/sync/tournament", response_class=HTMLResponse)
async def admin_sync_tournament(
    request: Request,
    tournament_url: str = Form(...),
    season_year: int = Form(default=datetime.now().year),
):
    if not is_admin(request):
        return RedirectResponse("/admin/login", status_code=303)

    # For now hardcode SSBU; later make it a dropdown in admin form
    game_key = "ssbu"

    try:
        info = await get_tournament_and_event(tournament_url)

        out = await sync_event(
            event_id=info["eventId"],
            season_year=season_year,
            tournament_slug=info["tournamentSlug"],
            tournament_name=info["tournamentName"],
            game_key=game_key,
        )

        synced = list_synced_tournaments(season_year)

        error = out.get("error") if out.get("ok") is False else None
        result = {**info, **out}

        return templates.TemplateResponse(
            "admin_panel.html",
            {
                "request": request,
                "result": result,
                "error": error,
                "synced": synced,
                "season_year": season_year,
            },
        )

    except Exception as e:
        synced = list_synced_tournaments(season_year)
        return templates.TemplateResponse(
            "admin_panel.html",
            {
                "request": request,
                "result": None,
                "error": str(e),
                "synced": synced,
                "season_year": season_year,
            },
        )

# --------------------------------------------------
# Delete tournament (Admin)
# --------------------------------------------------

@app.post("/admin/tournament/delete")
def admin_delete_tournament(
    request: Request,
    season_year: int = Form(...),
    tournament_slug: str = Form(...),
):
    if not is_admin(request):
        return RedirectResponse("/admin/login", status_code=303)

    # For now hardcode SSBU; later include game_key in the form
    game_key = "ssbu"

    with get_session() as session:
        rows = session.exec(
            select(EventResult).where(
                EventResult.season_year == season_year,
                EventResult.game_key == game_key,
                EventResult.tournament_slug == tournament_slug,
            )
        ).all()

        for r in rows:
            session.delete(r)

        session.commit()

    return RedirectResponse("/admin", status_code=303)
