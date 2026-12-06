const SESSION_KEY = "throttlex.session";
const API_BASE_URL = "http://localhost:80";
const PERIOD_LABELS = {
  all_time: "All time",
  daily: "Today",
  weekly: "This week",
  monthly: "This month",
};
const GAME_GLYPHS = ["✦", "◈", "⌁", "✧", "◉"];

const state = {
  session: readSession(),
  games: [],
  gamesError: null,
  leaderboardGameSlug: "",
  leaderboard: null,
  leaderboardError: null,
  leaderboardLoading: false,
  leaderboardRequestId: 0,
  latestScore: null,
  pendingScoreSubmission: null,
  activeView: "overview",
  authMode: "login",
  refreshPromise: null,
};

const authScreen = document.querySelector("#auth-screen");
const appShell = document.querySelector("#app-shell");
const pageContent = document.querySelector("#page-content");
const apiDialog = document.querySelector("#api-dialog");
const toastRegion = document.querySelector("#toast-region");

function readSession() {
  try {
    return JSON.parse(sessionStorage.getItem(SESSION_KEY) || "null");
  } catch {
    sessionStorage.removeItem(SESSION_KEY);
    return null;
  }
}

function saveSession(session) {
  state.session = session;
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
  updateAccount();
}

function clearSession() {
  state.session = null;
  sessionStorage.removeItem(SESSION_KEY);
  state.games = [];
  state.gamesError = null;
  state.leaderboardGameSlug = "";
  state.leaderboard = null;
  state.leaderboardError = null;
  state.leaderboardLoading = false;
  state.leaderboardRequestId += 1;
  state.latestScore = null;
  state.pendingScoreSubmission = null;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

async function responseError(response) {
  let detail = `Request failed (${response.status})`;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    const body = await response.json();
    if (typeof body.detail === "string") detail = body.detail;
    else if (Array.isArray(body.detail)) {
      detail = body.detail.map((item) => item.msg || "Invalid input").join(", ");
    } else if (body.message) detail = body.message;
  } else {
    const text = await response.text();
    if (text.trim()) detail = text.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim().slice(0, 220);
  }
  return new Error(detail);
}

async function refreshSession() {
  if (!state.session?.refresh_token) throw new Error("Your session has expired. Please sign in again.");
  if (!state.refreshPromise) {
    state.refreshPromise = fetch(`${API_BASE_URL}/auth/refresh-token`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: state.session.refresh_token }),
    }).then(async (response) => {
      if (!response.ok) throw await responseError(response);
      const tokens = await response.json();
      saveSession({ ...state.session, ...tokens });
    }).catch((error) => {
      clearSession();
      render();
      throw error;
    }).finally(() => {
      state.refreshPromise = null;
    });
  }
  return state.refreshPromise;
}

async function apiRequest(path, options = {}, allowRefresh = true) {
  const headers = new Headers(options.headers || {});
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (state.session?.access_token) headers.set("Authorization", `Bearer ${state.session.access_token}`);
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers });
  } catch {
    setConnection(false);
    throw new Error(`Could not reach the API at ${API_BASE_URL}. Check the URL and make sure the backend is running.`);
  }
  setConnection(true);
  if (response.status === 401 && allowRefresh && state.session?.refresh_token && !path.includes("/refresh-token")) {
    await refreshSession();
    return apiRequest(path, options, false);
  }
  if (!response.ok) throw await responseError(response);
  const contentType = response.headers.get("content-type") || "";
  return contentType.includes("application/json") ? response.json() : response.text();
}

function setConnection(online) {
  const status = document.querySelector(".connection-status");
  const label = document.querySelector("#connection-label");
  if (!status || !label) return;
  status.classList.toggle("is-offline", !online);
  label.textContent = online ? "API connected" : "API unreachable";
}

function showToast(message, isError = false) {
  const toast = document.createElement("div");
  toast.className = `toast${isError ? " is-error" : ""}`;
  toast.textContent = message;
  toastRegion.append(toast);
  window.setTimeout(() => toast.remove(), 4200);
}

function showAuthError(message) {
  const target = document.querySelector("#auth-error");
  if (!target) return;
  target.textContent = message;
  target.classList.add("is-visible");
}

function updateAccount() {
  if (!state.session) return;
  const name = state.session.full_name || state.session.username || "Player";
  const initial = name.trim().charAt(0).toUpperCase() || "P";
  document.querySelector("#account-name").textContent = name;
  document.querySelector("#account-role").textContent = (state.session.role || "user").toUpperCase();
  document.querySelector("#account-avatar").textContent = initial;
  document.querySelector("#top-avatar").textContent = initial;
  document.querySelector("#admin-accounts-nav").classList.toggle("is-hidden", state.session.role !== "admin");
}

function brandMarkup() {
  return `<span class="brand-mark" aria-hidden="true"><span></span><span></span><span></span></span><span class="brand-copy"><strong>Throttle<span>X</span></strong><small>HALL OF FAME</small></span>`;
}

function renderAuth() {
  const verifying = new URLSearchParams(location.search).get("token");
  authScreen.classList.remove("is-hidden");
  appShell.classList.add("is-hidden");
  const register = state.authMode === "register";
  authScreen.innerHTML = `
    <section class="auth-visual">
      <a class="brand" href="#" aria-label="ThrottleX home">${brandMarkup()}</a>
      <div class="visual-copy">
        <div class="eyebrow">YOUR GAME. YOUR LEGACY.</div>
        <h2>Play hard.<br />Rise higher.</h2>
        <p>One place to track the games you love, put your scores on the board, and see how you stack up.</p>
      </div>
      <div>
        <div class="visual-art" aria-hidden="true">${Array.from({ length: 9 }, () => '<span class="art-bar"></span>').join("")}</div>
        <div class="visual-foot">A new personal best is always one game away.</div>
      </div>
    </section>
    <section class="auth-panel-wrap">
      <div class="auth-panel">
        <div class="eyebrow">WELCOME TO THROTTLEX</div>
        <h1>${register ? "Create your account" : "Good to see you again"}</h1>
        <p class="subtitle">${register ? "Join the arena and start building your hall of fame." : "Sign in to pick up where you left off."}</p>
        ${verifying ? '<div class="auth-notice" id="verify-notice">Checking your email verification link…</div>' : ""}
        <div class="auth-tabs"><button type="button" class="auth-tab ${register ? "" : "is-active"}" data-auth-mode="login">Sign in</button><button type="button" class="auth-tab ${register ? "is-active" : ""}" data-auth-mode="register">Create account</button></div>
        <div class="auth-error" id="auth-error"></div>
        <form class="auth-form" id="auth-form">
          ${register ? `
            <div class="field"><label for="full-name">Full name</label><input id="full-name" name="full_name" autocomplete="name" required placeholder="Enter your full name" maxlength="100" /></div>
            <div class="field"><label for="username">Username</label><input id="username" name="username" autocomplete="username" required placeholder="Choose a username" maxlength="40" /></div>
          ` : ""}
          <div class="field"><label for="email">Email address</label><input id="email" name="email" type="email" autocomplete="email" required placeholder="Enter your email address" /></div>
          <div class="field"><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="${register ? "new-password" : "current-password"}" required placeholder="Enter your password" /></div>
          ${register ? '<div class="field"><label for="region-code">Region code <span class="form-help">(optional)</span></label><input id="region-code" name="region_code" placeholder="Enter your region code" maxlength="20" /></div>' : ""}
          <button class="button button-primary" type="submit">${register ? "Create account" : "Sign in"} <span aria-hidden="true">→</span></button>
        </form>
        <p class="auth-footer">${register ? "By creating an account, you agree to play fair and have fun." : "Email verification is required before your first sign in."}</p>
      </div>
    </section>`;
  authScreen.querySelectorAll("[data-auth-mode]").forEach((button) => {
    button.addEventListener("click", () => {
      state.authMode = button.dataset.authMode;
      renderAuth();
    });
  });
  document.querySelector("#auth-form").addEventListener("submit", submitAuth);
  if (verifying) verifyEmail(verifying);
}

async function verifyEmail(token) {
  const notice = document.querySelector("#verify-notice");
  try {
    await apiRequest(`/auth/verify-email?token=${encodeURIComponent(token)}`, {}, false);
    notice.className = "auth-notice";
    notice.textContent = "Your email is verified. You can now sign in.";
    history.replaceState({}, "", location.pathname);
    state.authMode = "login";
    renderAuth();
    const nextNotice = document.querySelector("#verify-notice");
    if (nextNotice) {
      nextNotice.className = "auth-notice";
      nextNotice.textContent = "Your email is verified. You can now sign in.";
    } else {
      const message = document.createElement("div");
      message.className = "auth-notice";
      message.textContent = "Your email is verified. You can now sign in.";
      document.querySelector(".auth-tabs").after(message);
    }
  } catch (error) {
    notice.className = "auth-error is-visible";
    notice.textContent = error.message;
    history.replaceState({}, "", location.pathname);
  }
}

async function submitAuth(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form).entries());
  const register = state.authMode === "register";
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = register ? "Creating account…" : "Signing in…";
  try {
    if (register) {
      const payload = {
        full_name: data.full_name.trim(),
        username: data.username.trim(),
        email: data.email.trim(),
        password: data.password,
      };
      if (data.region_code.trim()) payload.region_code = data.region_code.trim();
      await apiRequest("/auth/register", { method: "POST", body: JSON.stringify(payload) }, false);
      state.authMode = "login";
      renderAuth();
      const message = document.createElement("div");
      message.className = "auth-notice";
      message.textContent = "Account created. Check your email for a verification link, then sign in.";
      document.querySelector(".auth-tabs").after(message);
      return;
    }
    const session = await apiRequest("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email: data.email.trim(), password: data.password }),
    }, false);
    saveSession(session);
    state.activeView = "overview";
    try {
      await loadGames();
    } catch (error) {
      showToast(error.message, true);
    }
    render();
  } catch (error) {
    showAuthError(error.message);
    button.disabled = false;
    button.innerHTML = `${register ? "Create account" : "Sign in"} <span aria-hidden="true">→</span>`;
  }
}

function render() {
  if (!state.session) {
    renderAuth();
    return;
  }
  if (state.activeView === "accounts" && state.session.role !== "admin") {
    state.activeView = "overview";
  }
  authScreen.classList.add("is-hidden");
  appShell.classList.remove("is-hidden");
  updateAccount();
  document.querySelectorAll(".nav-item").forEach((item) => item.classList.toggle("is-active", item.dataset.view === state.activeView));
  const viewName = { overview: "Overview", games: "Games", submit: "Submit score", accounts: "Create account" }[state.activeView] || "Overview";
  document.querySelector("#page-crumb").textContent = viewName;
  document.querySelector("#game-count").textContent = state.gamesError ? "!" : (state.games.length || "");
  if (state.activeView === "games") renderGames();
  else if (state.activeView === "submit") renderScoreForm();
  else if (state.activeView === "accounts") renderAccountForm();
  else renderOverview();
}

function gameGlyph(index) {
  return GAME_GLYPHS[index % GAME_GLYPHS.length];
}

function gameRows(games) {
  return games.map((game, index) => `
    <div class="game-row">
      <span class="game-glyph" aria-hidden="true">${gameGlyph(index)}</span>
      <span class="game-title"><strong>${escapeHtml(game.name)}</strong><small>Active game · ${escapeHtml(game.slug)}</small></span>
      <span class="game-arrow" aria-hidden="true">›</span>
    </div>`).join("");
}

function preferredGameSlug(games) {
  return games.find((game) => game.slug.toLowerCase() === "cricket")?.slug || games[0]?.slug || "";
}

function rankRows(standings) {
  return standings
    .filter((standing) => standing.scope === "global")
    .sort((a, b) => ["all_time", "monthly", "weekly", "daily"].indexOf(a.period_type) - ["all_time", "monthly", "weekly", "daily"].indexOf(b.period_type))
    .map((standing, index) => `
      <div class="rank-row">
        <span class="rank-badge">${index + 1}</span>
        <span class="rank-copy"><strong>${escapeHtml(PERIOD_LABELS[standing.period_type] || standing.period_type)}</strong><small>Global leaderboard</small></span>
        <span class="rank-value">${standing.rank == null ? "—" : `#${escapeHtml(standing.rank)}`}</span>
      </div>`).join("");
}

function renderOverview() {
  const totalGames = state.games.length;
  const snapshot = state.latestScore;
  const scoreResponseStandings = snapshot?.game_id === state.leaderboardGameSlug
    ? snapshot.standings
    : [];
  const scoreResponseRank = scoreResponseStandings
    .filter((standing) => standing.scope === "global" && standing.rank != null)
    .reduce((best, standing) => Math.min(best, standing.rank), Infinity);
  const selectedGame = snapshot && state.games.find((game) => game.slug === snapshot.game_id);
  const leaderboardGame = state.games.find((game) => game.slug === state.leaderboardGameSlug);
  const username = state.session.username?.toLowerCase();
  const currentPlayerEntry = username
    ? state.leaderboard?.entries.find((entry) => entry.username?.toLowerCase() === username)
    : null;
  const currentRank = currentPlayerEntry?.rank
    ?? (Number.isFinite(scoreResponseRank) ? scoreResponseRank : null);
  const bestRankText = currentRank == null ? "—" : `#${currentRank}`;
  const personalStandings = currentPlayerEntry
    ? [{ scope: "global", period_type: state.leaderboard.period_type || "all_time", rank: currentPlayerEntry.rank }]
    : scoreResponseStandings;
  const leaderboardOptions = state.games.map((game) => `
    <option value="${escapeHtml(game.slug)}"${game.slug === state.leaderboardGameSlug ? " selected" : ""}>${escapeHtml(game.name)}</option>
  `).join("");
  const defaultScoreGame = preferredGameSlug(state.games);
  const scoreGameOptions = state.games.map((game) => `
    <option value="${escapeHtml(game.slug)}"${game.slug === defaultScoreGame ? " selected" : ""}>${escapeHtml(game.name)}</option>
  `).join("");
  const leaderboardEntries = state.leaderboard?.entries?.length
    ? state.leaderboard.entries.map((entry) => `
      <div class="leaderboard-row${username && entry.username?.toLowerCase() === username ? " is-current-player" : ""}">
        <span class="rank-badge">${escapeHtml(entry.rank)}</span>
        <span class="leaderboard-player">${escapeHtml(entry.username || "Anonymous player")}</span>
        <span class="leaderboard-score">${escapeHtml(Number(entry.score).toLocaleString())}</span>
      </div>`).join("")
    : "";
  const leaderboardTotal = state.leaderboard?.total_entries ?? 0;
  pageContent.innerHTML = `
    <div class="welcome-row">
      <div class="welcome-copy">
        <div class="eyebrow">PLAYER DASHBOARD</div>
        <h1>Welcome back, ${escapeHtml((state.session.full_name || state.session.username || "Player").split(" ")[0])} <span aria-hidden="true">✦</span></h1>
        <p class="subtitle">Your games and standings, from the data returned by the API.</p>
      </div>
      <button class="button button-primary" type="button" data-view="submit"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg> Submit a score</button>
    </div>
    <div class="stat-grid">
      <article class="stat-card"><div class="stat-card-top"><span>AVAILABLE GAMES</span><span class="stat-icon violet">✦</span></div><div class="stat-number">${state.gamesError ? "—" : totalGames}</div><div class="stat-note">${state.gamesError ? "Unable to load games" : "Ready when you are"}</div></article>
      <article class="stat-card"><div class="stat-card-top"><span>BEST GLOBAL RANK</span><span class="stat-icon peach">♛</span></div><div class="stat-number">${bestRankText}</div><div class="stat-note">${currentPlayerEntry ? "From refreshed leaderboard" : scoreResponseStandings.length ? "From latest score response" : "No rank returned for this game"}</div></article>
      <article class="stat-card"><div class="stat-card-top"><span>LATEST SCORE RESPONSE</span><span class="stat-icon mint">↗</span></div><div class="stat-number">${snapshot ? (snapshot.duplicate ? "Synced" : "Added") : "—"}</div><div class="stat-note">${snapshot ? `For ${escapeHtml(selectedGame?.name || snapshot.game_id)}` : "Submit a score to fetch standings"}</div></article>
    </div>
    ${!state.gamesError && state.games.length ? `
      <section class="panel quick-score-panel">
        <div class="quick-score-heading"><div><h2 class="panel-heading">Quick score</h2><p class="panel-subtitle">Add your points without leaving the dashboard.</p></div></div>
        <form class="score-form quick-score-form score-entry-form" id="quick-score-form">
          <div class="field"><label for="quick-score-game">Game</label><select id="quick-score-game" name="game_id" required>${scoreGameOptions}</select></div>
          <div class="field"><label for="quick-score-points">Points</label><input id="quick-score-points" name="points" type="number" step="1" min="0" max="2147483647" required placeholder="Enter your score" /></div>
          <button class="button button-primary" type="submit" data-idle-label="Add score">Add score <span aria-hidden="true">→</span></button>
        </form>
      </section>` : ""}
    <div class="overview-grid">
      <section class="panel">
        <div class="panel-header"><div><h2 class="panel-heading">Game library</h2><p class="panel-subtitle">Choose your next challenge</p></div><button class="text-link" type="button" data-view="games">View all <span aria-hidden="true">→</span></button></div>
        ${state.gamesError ? `<div class="empty-state"><div class="empty-illustration">!</div><h3>Couldn’t load games</h3><p>${escapeHtml(state.gamesError)}</p><button class="text-link" type="button" data-retry-games>Retry →</button></div>` : totalGames ? `<div class="game-list">${gameRows(state.games.slice(0, 4))}</div>` : `<div class="empty-state"><div class="empty-illustration">◈</div><h3>No games available yet</h3><p>There are no active games in the database.</p></div>`}
      </section>
      <section class="panel">
        <div class="panel-header"><div><h2 class="panel-heading">Your standings</h2><p class="panel-subtitle">${escapeHtml(leaderboardGame?.name || "Selected game")} · Global</p></div><span class="stat-icon violet">♛</span></div>
        <div class="rank-list">${personalStandings.length ? rankRows(personalStandings) : state.leaderboardLoading ? '<p class="rank-empty">Refreshing your rank…</p>' : state.leaderboardError ? `<p class="rank-empty">Could not refresh your rank: ${escapeHtml(state.leaderboardError)}</p>` : '<p class="rank-empty">No rank is available for this game yet.</p>'}</div>
      </section>
    </div>
    <section class="panel leaderboard-panel">
      <div class="panel-header leaderboard-header">
        <div><h2 class="panel-heading">All-time leaderboard</h2><p class="panel-subtitle">${escapeHtml(leaderboardGame?.name || "Select a game")} · Global</p></div>
        ${state.games.length ? `<div class="leaderboard-controls"><label class="sr-only" for="leaderboard-game">Choose a game</label><select class="leaderboard-select" id="leaderboard-game">${leaderboardOptions}</select><button class="button button-quiet leaderboard-refresh" type="button" data-refresh-leaderboard aria-label="Refresh leaderboard"${state.leaderboardLoading ? " disabled" : ""}><span aria-hidden="true">↻</span>${state.leaderboardLoading ? "Refreshing…" : "Refresh"}</button></div>` : '<span class="stat-icon violet">♛</span>'}
      </div>
      ${state.gamesError ? `<div class="rank-empty leaderboard-message">Load games to view a leaderboard.</div>` : !state.games.length ? `<div class="rank-empty leaderboard-message">No active games are available.</div>` : state.leaderboardLoading ? `<div class="rank-empty leaderboard-message">Loading leaderboard…</div>` : state.leaderboardError ? `<div class="rank-empty leaderboard-message">${escapeHtml(state.leaderboardError)}<button class="text-link" type="button" data-retry-leaderboard>Retry →</button></div>` : leaderboardEntries ? `<div class="leaderboard-list" tabindex="0" aria-label="All-time global leaderboard players"><div class="leaderboard-column-labels"><span>RANK</span><span>PLAYER</span><span>SCORE</span></div>${leaderboardEntries}</div><div class="leaderboard-summary">${leaderboardTotal.toLocaleString()} players</div>` : `<div class="rank-empty leaderboard-message">No players have scores on this leaderboard yet.</div>`}
    </section>`;
  bindViewButtons();
  bindGamesRetry();
  bindLeaderboardControls();
  pageContent.querySelectorAll(".score-entry-form").forEach((form) => form.addEventListener("submit", submitScore));
}

function renderGames() {
  const isAdmin = state.session.role === "admin";
  pageContent.innerHTML = `
    <div class="section-heading">
      <div><div class="eyebrow">EXPLORE</div><h1>Game library</h1><p class="subtitle">${state.gamesError ? "Unable to load games." : `${state.games.length} active ${state.games.length === 1 ? "game" : "games"} to play.`}</p></div>
      <button class="button button-primary" type="button" data-view="submit"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg> Submit a score</button>
    </div>
    ${state.gamesError ? `<section class="panel"><div class="empty-state"><div class="empty-illustration">!</div><h3>Couldn’t load games</h3><p>${escapeHtml(state.gamesError)}</p><button class="text-link" type="button" data-retry-games>Retry →</button></div></section>` : state.games.length ? `<div class="game-grid">${state.games.map((game, index) => `
      <article class="game-card">
        <span class="game-glyph" aria-hidden="true">${gameGlyph(index)}</span>
        <h3>${escapeHtml(game.name)}</h3><p>Play, score, and climb the board.</p>
        <span class="slug-chip">${escapeHtml(game.slug)}</span>
      </article>`).join("")}      </div>` : `<section class="panel"><div class="empty-state"><div class="empty-illustration">◈</div><h3>The arena is quiet</h3><p>There are no active games in the database.</p></div></section>`}
    ${isAdmin ? `
      <section class="panel admin-panel">
        <div class="panel-header"><div><h2 class="panel-heading">Add a game</h2><p class="panel-subtitle">Publish a new game to the active library</p></div></div>
        <form class="inline-form" id="create-game-form">
          <div class="field"><label for="game-name">Game name</label><input id="game-name" name="name" required maxlength="100" placeholder="Enter a game name" /></div>
          <div class="field"><label for="game-slug">URL slug</label><input id="game-slug" name="slug" required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" maxlength="60" placeholder="Enter a URL slug" /><small class="form-help">Lowercase letters, numbers, and hyphens.</small></div>
          <button class="button button-primary" type="submit">Create game</button>
        </form>
      </section>` : ""}`;
  bindViewButtons();
  bindGamesRetry();
  const form = document.querySelector("#create-game-form");
  if (form) form.addEventListener("submit", createGame);
}

function renderScoreForm() {
  const defaultGame = preferredGameSlug(state.games);
  const options = state.games.map((game) => `<option value="${escapeHtml(game.slug)}"${game.slug === defaultGame ? " selected" : ""}>${escapeHtml(game.name)}</option>`).join("");
  pageContent.innerHTML = `
    <div class="section-heading">
      <div><div class="eyebrow">MAKE YOUR MARK</div><h1>Submit a score</h1><p class="subtitle">Log your points and see your updated leaderboard standings.</p></div>
    </div>
    <div class="score-layout">
      <section class="panel form-panel">
        <div class="panel-header"><div><h2 class="panel-heading">Score details</h2><p class="panel-subtitle">Choose a game and enter the points you earned.</p></div><span class="stat-icon violet">↗</span></div>
        ${state.gamesError ? `<div class="empty-state"><div class="empty-illustration">!</div><h3>Couldn’t load games</h3><p>${escapeHtml(state.gamesError)}</p><button class="text-link" type="button" data-retry-games>Retry →</button></div>` : state.games.length ? `
          <form class="score-form score-entry-form" id="score-form">
            <div class="field"><label for="score-game">Game</label><select id="score-game" name="game_id" required>${options}</select></div>
            <div class="field"><label for="score-points">Points earned</label><input id="score-points" name="points" type="number" step="1" min="0" max="2147483647" required placeholder="Enter your score" /><small class="form-help">Use the points total for this game session.</small></div>
            <button class="button button-primary" type="submit" data-idle-label="Submit score">Submit score <span aria-hidden="true">→</span></button>
          </form>` : `<div class="empty-state"><div class="empty-illustration">◈</div><h3>No games to score yet</h3><p>An active game needs to be available before you can submit a score.</p><button class="text-link" type="button" data-view="games">Browse games →</button></div>`}
      </section>
      <aside class="score-note"><span class="tip-icon">✦</span><strong>One score, multiple boards</strong><p>Each submission updates your global and regional all-time, daily, weekly, and monthly standings.</p></aside>
    </div>
    ${state.latestScore ? `<section class="panel snapshot-panel">
      <div class="panel-header"><div><h2 class="panel-heading">Latest standings snapshot</h2><p class="panel-subtitle">Returned by the score submission API</p></div><span class="stat-icon mint">✓</span></div>
      <div class="snapshot-body">
        <div class="snapshot-event"><strong>${state.latestScore.duplicate ? "Already recorded" : "Score recorded"}</strong> · ${escapeHtml(state.games.find((game) => game.slug === state.latestScore.game_id)?.name || state.latestScore.game_id)} · Event ${escapeHtml(state.latestScore.event_id)}</div>
        <div class="rank-list">${rankRows(state.latestScore.standings) || '<p class="rank-empty">No global standings were returned for this event.</p>'}</div>
      </div>
    </section>` : ""}`;
  bindViewButtons();
  bindGamesRetry();
  pageContent.querySelectorAll(".score-entry-form").forEach((form) => form.addEventListener("submit", submitScore));
}

function renderAccountForm() {
  pageContent.innerHTML = `
    <div class="section-heading">
      <div><div class="eyebrow">ADMINISTRATION</div><h1>Create a player account</h1><p class="subtitle">Register a player and send them an email verification link.</p></div>
    </div>
    <section class="panel account-create-panel">
      <div class="panel-header"><div><h2 class="panel-heading">Account details</h2><p class="panel-subtitle">New accounts are created with the player role.</p></div><span class="stat-icon violet">＋</span></div>
      <form class="account-create-form" id="create-account-form">
        <div class="field"><label for="account-full-name">Full name</label><input id="account-full-name" name="full_name" autocomplete="name" required maxlength="100" placeholder="Enter the player's full name" /></div>
        <div class="field"><label for="account-username">Username</label><input id="account-username" name="username" autocomplete="username" required maxlength="40" placeholder="Choose a username" /></div>
        <div class="field"><label for="account-email">Email address</label><input id="account-email" name="email" type="email" autocomplete="email" required placeholder="Enter the player's email" /></div>
        <div class="field"><label for="account-password">Temporary password</label><input id="account-password" name="password" type="password" autocomplete="new-password" required placeholder="Set an initial password" /></div>
        <div class="field"><label for="account-region">Region code <span class="form-help">(optional)</span></label><input id="account-region" name="region_code" maxlength="20" placeholder="Enter a region code" /></div>
        <p class="account-create-note">The player must verify their email before signing in.</p>
        <button class="button button-primary" type="submit">Create account <span aria-hidden="true">→</span></button>
      </form>
    </section>`;
  document.querySelector("#create-account-form").addEventListener("submit", createAccount);
}

async function createAccount(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form).entries());
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = "Creating account…";
  try {
    const payload = {
      full_name: data.full_name.trim(),
      username: data.username.trim(),
      email: data.email.trim(),
      password: data.password,
    };
    if (data.region_code.trim()) payload.region_code = data.region_code.trim();
    const account = await apiRequest("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    form.reset();
    button.disabled = false;
    button.innerHTML = 'Create account <span aria-hidden="true">→</span>';
    showToast(`Account created. Verification email sent to ${account.email}.`);
    form.querySelector("#account-full-name").focus();
  } catch (error) {
    showToast(error.message, true);
    button.disabled = false;
    button.innerHTML = 'Create account <span aria-hidden="true">→</span>';
  }
}

function bindViewButtons() {
  pageContent.querySelectorAll("[data-view]").forEach((button) => {
    button.addEventListener("click", () => navigate(button.dataset.view));
  });
}

function bindGamesRetry() {
  pageContent.querySelectorAll("[data-retry-games]").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await loadGames();
      } catch {
        // The failure is rendered below rather than treated as an empty result.
      }
      render();
    });
  });
}

function bindLeaderboardControls() {
  const selector = pageContent.querySelector("#leaderboard-game");
  if (selector) {
    selector.addEventListener("change", () => loadGameLeaderboard(selector.value));
  }
  const refresh = pageContent.querySelector("[data-refresh-leaderboard]");
  if (refresh) refresh.addEventListener("click", () => loadGameLeaderboard(state.leaderboardGameSlug));
  const retry = pageContent.querySelector("[data-retry-leaderboard]");
  if (retry) retry.addEventListener("click", () => loadGameLeaderboard(state.leaderboardGameSlug));
}

async function loadGames() {
  state.gamesError = null;
  try {
    const result = await apiRequest("/games/");
    if (!result || !Array.isArray(result.games)) {
      throw new Error("The API returned an invalid game list.");
    }
    state.games = result.games;
    if (!state.games.some((game) => game.slug === state.leaderboardGameSlug)) {
      state.leaderboardGameSlug = preferredGameSlug(state.games);
    }
    setConnection(true);
    await loadGameLeaderboard(state.leaderboardGameSlug);
  } catch (error) {
    state.gamesError = error.message;
    throw error;
  }
}

async function loadGameLeaderboard(gameSlug) {
  const requestId = ++state.leaderboardRequestId;
  state.leaderboardGameSlug = gameSlug;
  state.leaderboard = null;
  state.leaderboardError = null;
  state.leaderboardLoading = Boolean(gameSlug);
  if (state.activeView === "overview") renderOverview();
  if (!gameSlug) return;

  try {
    const params = new URLSearchParams({ period: "all_time", scope: "global" });
    const result = await apiRequest(`/leaderboards/${encodeURIComponent(gameSlug)}/leaderboard?${params}`);
    if (
      !result
      || !Array.isArray(result.entries)
      || !Number.isInteger(result.total_entries)
    ) {
      throw new Error("The API returned an invalid leaderboard.");
    }
    if (requestId === state.leaderboardRequestId) state.leaderboard = result;
  } catch (error) {
    if (requestId === state.leaderboardRequestId) state.leaderboardError = error.message;
  } finally {
    if (requestId === state.leaderboardRequestId) {
      state.leaderboardLoading = false;
      if (state.activeView === "overview") renderOverview();
    }
  }
}

async function createGame(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form).entries());
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = "Creating…";
  try {
    await apiRequest("/games/create", {
      method: "POST",
      body: JSON.stringify({ name: data.name.trim(), slug: data.slug.trim() }),
    });
    await loadGames();
    renderGames();
    showToast("Game added to the active library.");
  } catch (error) {
    showToast(error.message, true);
    button.disabled = false;
    button.textContent = "Create game";
  }
}

async function submitScore(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form).entries());
  const points = Number(data.points);
  if (!Number.isSafeInteger(points) || points < 0 || points > 2147483647) {
    showToast("Enter a whole number of points between 0 and 2,147,483,647.", true);
    return;
  }
  const button = form.querySelector('button[type="submit"]');
  button.disabled = true;
  button.textContent = "Submitting…";
  try {
    const pending = state.pendingScoreSubmission;
    const eventId = pending?.game_id === data.game_id && pending.points === points
      ? pending.event_id
      : crypto.randomUUID();
    state.pendingScoreSubmission = { event_id: eventId, game_id: data.game_id, points };
    const result = await apiRequest("/players/scores", {
      method: "POST",
      body: JSON.stringify({ game_id: data.game_id, points, event_id: eventId }),
    });
    state.pendingScoreSubmission = null;
    state.latestScore = { ...result, game_id: data.game_id };
    if (state.leaderboardGameSlug === data.game_id) {
      await loadGameLeaderboard(state.leaderboardGameSlug);
    }
    if (state.activeView === "overview") renderOverview();
    else renderScoreForm();
    showToast(result.duplicate ? "This score was already recorded. Your standings are up to date." : "Score submitted — your standings are updated.");
  } catch (error) {
    showToast(error.message, true);
    button.disabled = false;
    button.textContent = button.dataset.idleLabel || "Submit score";
  }
}

async function logout() {
  const refreshToken = state.session?.refresh_token;
  try {
    if (refreshToken) {
      await apiRequest("/auth/logout", {
        method: "POST",
        body: JSON.stringify({ refresh_token: refreshToken }),
      }, false);
    }
    clearSession();
    render();
  } catch (error) {
    showToast(`Sign out failed: ${error.message}`, true);
  }
}

function navigate(view) {
  if (!["overview", "games", "submit", "accounts"].includes(view)) return;
  if (view === "accounts" && state.session?.role !== "admin") return;
  state.activeView = view;
  document.querySelector("#account-actions").classList.add("is-hidden");
  render();
}

function openApiSettings() {
  apiDialog.showModal();
}

document.querySelectorAll(".nav-item").forEach((button) => button.addEventListener("click", () => navigate(button.dataset.view)));
document.querySelector(".brand").addEventListener("click", (event) => {
  event.preventDefault();
  navigate("overview");
});
document.querySelector("#account-button").addEventListener("click", () => document.querySelector("#account-actions").classList.toggle("is-hidden"));
document.querySelector("#logout-button").addEventListener("click", logout);
document.querySelector("#api-settings-button").addEventListener("click", openApiSettings);
document.querySelector("#top-api-settings").addEventListener("click", openApiSettings);
apiDialog.addEventListener("click", (event) => {
  if (event.target === apiDialog) apiDialog.close();
});

async function init() {
  const token = new URLSearchParams(location.search).get("token");
  if (token) {
    state.authMode = "login";
    renderAuth();
    return;
  }
  if (state.session) {
    try {
      await loadGames();
    } catch (error) {
      showToast(error.message, true);
    }
  }
  render();
}

init();
