# ThrottleX frontend

A dependency-free, light-theme web frontend for the FastAPI service in `backend/`.

## Run locally

From the repository root, start the static frontend server:

```powershell
py -m http.server 8001 --directory frontend
```

Open [http://localhost:8001](http://localhost:8001). Every frontend API request is sent to the fixed base URL `http://localhost:80`, where the nginx reverse proxy forwards requests to the backend. The backend must allow browser requests from the frontend origin. The frontend script URL is versioned to avoid reusing an older cached API configuration.

## API integration

The app uses the API routes mounted by `backend/src/main.py`:

| Route | Frontend behavior |
| --- | --- |
| `POST /auth/register` | Creates an account, then prompts the user to verify their email. |
| `GET /auth/verify-email?token=…` | Verifies the token when the user opens the email link in the frontend. |
| `POST /auth/login` | Signs in and retains the returned tokens and profile for this browser tab. |
| `POST /auth/refresh-token` | Refreshes an expired access token and retries the original request. |
| `POST /auth/logout` | Revokes the refresh token before signing out. |
| `GET /games/` | Loads active games for the dashboard and score form. |
| `GET /leaderboards/{game_id}/leaderboard` | Loads the selected game's daily global leaderboard on the overview. |
| `POST /games/create` | Admin-only form for creating a game. |
| `POST /players/scores` | Submits points with a client-generated UUID and displays returned standings. A retry of the same unconfirmed score reuses its UUID. |

Game, account, score, leaderboard, and standings data come from API responses; the frontend does not seed or substitute example records. The overview loads a daily global leaderboard for the selected game, defaulting to the first active game. Personal standings are also shown after a score is submitted. If game or leaderboard loading fails, the UI shows the API error instead of presenting it as an empty result.
