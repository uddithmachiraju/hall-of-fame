import csv
import itertools
import os
import random
import uuid
from pathlib import Path

from locust import HttpUser, between, task

CSV_PATH = Path(os.getenv("CSV_PATH", Path(__file__).resolve().parent / "users.csv"))
BASE_URL = os.getenv("BASE_URL", "http://localhost:80")
GAME_ID = os.getenv("GAME_ID", "cricket")
USER_LIMIT = int(os.getenv("USER_LIMIT", "20000"))
LEADERBOARD_VIEWS = [
    ("daily", "global"),
    ("weekly", "global"),
    ("monthly", "global"),
    ("all_time", "global"),
    ("daily", "regional"),
    ("weekly", "regional"),
]


def load_users(csv_file: Path, limit: int) -> list[dict]:
    """Loads up to `limit` users (email, password, region) from the CSV."""
    if not csv_file.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_file}")

    users = []
    with csv_file.open("r", newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("email") and row.get("password"):
                users.append(
                    {
                        "email": row["email"].strip(),
                        "password": row["password"].strip(),
                        "region_code": (row.get("region_code") or "").strip(),
                    }
                )
            if len(users) >= limit:
                break

    if not users:
        raise ValueError(f"No user rows found in CSV: {csv_file}")

    return users


USERS = load_users(CSV_PATH, USER_LIMIT)
USER_POOL = itertools.cycle(USERS)


class GameUser(HttpUser):
    host = BASE_URL
    wait_time = between(0.1, 0.5)

    def on_start(self):
        """Assigns this virtual user its own account and logs in once."""
        self.user = next(USER_POOL)
        self.access_token = None
        self.refresh_token = None
        if not self.login():
            self.stop()

    def on_stop(self):
        """Logs out when the virtual user stops."""
        if self.refresh_token:
            self.client.post("/auth/logout", json={"refresh_token": self.refresh_token}, name="/auth/logout")

    def login(self) -> bool:
        """Logs in with this user's credentials and stores the tokens."""
        with self.client.post(
            "/auth/login",
            json={"email": self.user["email"], "password": self.user["password"]},
            name="/auth/login",
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"Login failed for {self.user['email']}: {response.status_code} - {response.text}")
                return False
            body = response.json()
            self.access_token = body.get("access_token")
            self.refresh_token = body.get("refresh_token")
            response.success()
            return True

    def authed(self, method: str, url: str, **kwargs):
        """Sends an authenticated request and re-logs in once if the token expired."""
        for attempt in range(2):
            with self.client.request(
                method, url, headers={"Authorization": f"Bearer {self.access_token}"}, catch_response=True, **kwargs
            ) as response:
                if response.status_code == 401 and attempt == 0:
                    response.failure("401 token expired, re-logging in")
                    if not self.login():
                        return None
                    continue
                if response.status_code == 429:
                    response.failure("429 rate limited")
                    return None
                if response.status_code not in (200, 202):
                    response.failure(f"{method} {url} failed: {response.status_code} - {response.text}")
                    return None
                response.success()
                return response
        return None

    @task(3)
    def submit_score(self):
        """Submits a score with a fresh event id."""
        self.authed(
            "POST",
            "/players/scores",
            json={"game_id": GAME_ID, "points": random.randint(10, 5000), "event_id": str(uuid.uuid4())},
            name="/players/scores",
        )

    @task(1)
    def submit_duplicate_score(self):
        """Submits the same event twice to exercise the idempotency path."""
        payload = {"game_id": GAME_ID, "points": random.randint(10, 5000), "event_id": str(uuid.uuid4())}
        self.authed("POST", "/players/scores", json=payload, name="/players/scores (duplicate)")
        self.authed("POST", "/players/scores", json=payload, name="/players/scores (duplicate)")

    @task(6)
    def view_leaderboard(self):
        """Views a random leaderboard period, scope and page."""
        period, scope = random.choice(LEADERBOARD_VIEWS)
        params = {
            "period": period,
            "scope": scope,
            "limit": random.choice([20, 50, 100]),
            "offset": random.choice([0, 0, 0, 50, 200, 1000]),
        }
        if scope == "regional":
            if not self.user["region_code"]:
                return
            params["region_code"] = self.user["region_code"]
        self.authed(
            "GET", f"/leaderboards/{GAME_ID}/leaderboard", params=params, name="/leaderboards/[game]/leaderboard"
        )
