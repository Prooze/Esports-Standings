import os
import httpx

STARTGG_ENDPOINT = "https://api.start.gg/gql/alpha"

async def gql(query: str, variables: dict):
    token = os.getenv("STARTGG_TOKEN")
    if not token:
        raise RuntimeError("STARTGG_TOKEN missing (set it in .env)")

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(
            STARTGG_ENDPOINT,
            headers=headers,
            json={"query": query, "variables": variables},
        )
        r.raise_for_status()
        data = r.json()
        if data.get("errors"):
            raise RuntimeError(str(data["errors"]))
        return data["data"]
