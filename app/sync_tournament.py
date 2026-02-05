import re
from app.startgg import gql

Q_TOURNAMENT_EVENTS = """
query TournamentEvents($slug: String!) {
  tournament(slug: $slug) {
    id
    name
    events {
      id
      name
      numEntrants
    }
  }
}
"""

def extract_tournament_slug(url_or_slug: str) -> str:
    s = url_or_slug.strip()
    if s.startswith("tournament/"):
        return s.rstrip("/")

    # Accept full URL like https://www.start.gg/tournament/smash-champions-8/
    m = re.search(r"start\.gg/(tournament/[^/?#]+)", s)
    if not m:
        raise ValueError("Could not find tournament slug in URL")
    return m.group(1).rstrip("/")

def pick_event(events: list[dict]) -> dict:
    # Prefer Ultimate Singles / 1v1 (case-insensitive)
    preferred = []
    for e in events:
        name = e.get("name", "")
        if re.search(r"ultimate", name, re.I) and re.search(r"singles|1v1", name, re.I):
            preferred.append(e)

    if preferred:
        return sorted(preferred, key=lambda x: int(x.get("numEntrants") or 0), reverse=True)[0]

    # Fallback: biggest entrants
    return sorted(events, key=lambda x: int(x.get("numEntrants") or 0), reverse=True)[0]

async def get_tournament_and_event(url_or_slug: str) -> dict:
    t_slug = extract_tournament_slug(url_or_slug)
    data = await gql(Q_TOURNAMENT_EVENTS, {"slug": t_slug})
    t = data["tournament"]
    if not t:
        raise ValueError("Tournament not found")
    if not t["events"]:
        raise ValueError("No events found on this tournament")

    chosen = pick_event(t["events"])
    return {
        "tournamentSlug": t_slug,
        "tournamentName": t["name"],
        "eventId": int(chosen["id"]),
        "eventName": chosen["name"],
        "eventEntrants": int(chosen.get("numEntrants") or 0),
    }
