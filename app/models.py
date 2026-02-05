from sqlmodel import SQLModel, Field
from typing import Optional
from datetime import datetime

class EventResult(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    player_id: int | None = Field(default=None, index=True)
    user_id: int | None = Field(default=None, index=True)
    user_slug: str | None = Field(default=None, index=True)
    game_key: str = Field(default="ssbu", index=True)

    season_year: int
    


    tournament_slug: Optional[str] = Field(default=None, index=True)
    tournament_name: Optional[str] = Field(default=None)

    event_id: int
    event_name: str
    num_entrants: int

    entrant_id: int
    display_name: str
    placement: int
    points: int

    synced_at: datetime = Field(default_factory=datetime.utcnow)
