---
name: openmarket-chart-actions
description: Inspect and mutate the user's chart workspaces through the local OpenMarket Collab Service Bridge. Verbs live directly under `om chart` (`status`/`events` for bridge health and observed edits, `list`/`select`/`create`/`show`/`refresh`/`screenshot`/`open` for workspaces, `view`/`symbol`/`interval`/`plot-type` per-pane plus `layout`/`grid`/`sync` workspace-global for chart mutations), with two grouped families, `om chart indicator` for indicator add/remove/update and `om chart drawing` for drawing add/remove. Multichart is supported on every persisting verb via `--chart <n>`. Use this skill when the user asks "is my orchestrator/bridge/daemon connected?", "what workspaces do I have?", "what's on my BTC workspace?", "what symbol / indicators / drawings are on chart N?", or asks to (a) add an indicator (RSI, MACD, EMA, BB, ATR, Stoch, Liquidations), (b) draw a trendline / fibonacci retracement between two anchor points, (c) seek / zoom / pan the visible time range, (d) change the symbol / interval / plot type / multi-chart layout, (e) toggle multi-chart sync (symbol / interval / crosshair), or (f) tune indicator settings. Read this file when invoking any `om chart ...` command.
user-invocable: true
allowed-tools:
  - Bash(om *)
  - Read
  - AskUserQuestion
---

# om chart

The Collab Service Bridge is a long-lived WebSocket from the local `om` daemon to a remote collab gateway. At boot it joins one workspace, receives a `STATE_SYNC` snapshot, caches it in-process, and stays open for the edits that follow; a mutation is an intent the daemon posts to the gateway over REST. The agent reads that cache and submits intents via the chart tools — `chart_status`, `chart_refresh`, `chart_symbol`, … (`om chart …` on the CLI).

Commands are grouped by **resource**, not by action verb — same pattern as `kubectl get pods`, `docker container run`, `git remote add`. Picking the right group is the agent's first job; the verbs under each group are small and consistent.

### Guardrails

The chart is the display plane where your work turns visible. When the user asks to SEE anything (price action around an event, a support/resistance level, market structure, a comparison between symbols), express it ON the chart: set the symbol and interval, add the indicator, draw the level or zone, and confirm with `chart_screenshot` when they ask how it looks. Prefer this over ASCII sketches, text tables of candles, or describing what a chart would show. Two checks before acting: `chart_status` for the active workspace (and whether a human is watching), and the verb section the ask names (§"Panes and layout" for a grid) so a grid ask lands on the right verb first: `chart_layout` for the standard 1 to 4 panes, `chart_grid` for anything bigger.

**Workspace policy: frictionless, scratch by default.** A target the user NAMED is used as-is (with the consent language first); something already on screen (`here`) is painted, creating nothing. Everything else ad-hoc lands on a SCRATCH canvas: `chart_pins` mints its own fresh-or-same-view day workspace as one, and a bare fresh canvas is `chart_create` with `scratch: true` and no name (48h sliding TTL relay-side, exempt from the plan workspace count, listed only on the dim scratch shelf, zero residue when the user walks away). Never mint a NAMED workspace unless the user named it, and never promote one on your own: `chart_keep` is the user's naming act that makes a scratch permanent IN PLACE, same id, same share link; a follow never promotes anything. When a run reports a scratch mint, disclose the expiry once and name the keep verb once.

> **⚠️ Always read CURRENT state before you answer about — or act on — a chart: `chart_refresh` (a workspace the user NAMES: `chart_show`).**
>
> The user can edit the chart manually at any time. Edits made inside a **live session** (the `?live=true` view) do reach the daemon — `chart_status` flips `stateStale: true` — but edits made in the **plain chart UI** (no live session) bypass the bridge entirely: they persist straight to the workspace backend with no push, so any snapshot you hold goes stale with **no signal**. Your conversation transcript is stale in both cases.
>
> **`chart_refresh` reads fresh from the source of truth** (for a workspace the user NAMES, `chart_show` is that read — no live session needed). Run it:
> - before **answering any question** about what's on the chart (indicators, symbol, interval, drawings) — *including* before refusing ("there's no RSI") — your last read may predate a manual edit;
> - immediately before **any persisting action** whose correctness depends on current state — picking a chart by symbol, choosing an indicator/drawing `id` to update or remove, computing drawing anchors from candles.
>
> Do not reuse a prior read across turns or across a mutation — re-`refresh` each time. The cost is one ~10–100ms round-trip and it eliminates the entire "agent acted on a stale snapshot" class of bug.

> **⚠️ This applies to MUTATIONS too, not just questions.** When the user says "add RSI", "switch to SOL", "draw a trendline" without naming a workspace, OMIT the workspace id and the mutation lands on the daemon's active workspace, resolved at call time. **Never reuse a workspace id from earlier in the conversation** — the user may have switched since (via `/workspace` or `chart_workspace_select`, a switch you don't see in the transcript), so an id you "remember" can silently mutate the workspace they just left. Omit, or select first, then act.

**Never loop. NO_CHANGE and out-of-range are terminal, not retryable:**

- `No change — symbol is already 'X'` → that pane is **already correct**. Treat as done. Do NOT re-issue it.
- `chartIndex N out of range (have M charts)` → pane N **doesn't exist yet**. This means the layout step didn't run or didn't grow enough panes. Run `chart_layout` to the right mode FIRST, then set that pane **once**. Do NOT retry the `chart_symbol` against the missing pane.

If you ever find yourself issuing the same `chart_symbol` call a second time, stop — you are looping. Re-read current state with one `chart_refresh`, then act on the diff only.

NEVER call `indicator add` while trying to remove; if you lack information, use `--type`/`--every-indicator` (no id needed) or read state first.

Pane targeting on a multichart: `--chart 0` / `--chart 1` guesses misroute — identify the target pane from current state first (on the CLI, `--chart <SYMBOL>` resolves the pane by symbol; agent tools take the numeric `chartIndex` you verified).

Watching the agent drive the chart live (ghost cursor, narration) is the primary feedback loop for chart-actions. Whether the user is watching is REPORTED, not guessed: `chart_status` → `humanPresent` on the active workspace. Theater a viewer misses is NOT replayed — a late joiner only gets the end state — so seat the audience BEFORE mutating, not after.

### Routing

Quick routing — the common asks, each row a recipe (tool + the decisions to make and say; the loaded tool schema owns argument shapes):

| Ask | Recipe |
| --- | --- |
| "show me BTC" / "open a chart" | `chart_create` — scratch, no name; default the market like a price ask (BTC/ETH/SOL → Binance spot, 1h); say "temporary, 48h — say keep to make it permanent". |
| "add RSI and the 200 EMA" | one `chart_indicator_add` per indicator on the active chart (omit the workspace id), `rsi` then `ema` with `{"period": 200}`; each draws as om's own series in its sheet's pane; defaults RSI 14, EMA 20 — state them. |
| "screenshot it" / "how does it look" | `chart_screenshot` on the active chart. |
| "2x2 with BTC, ETH, SOL, DOGE" | `chart_layout` FIRST (2x2 = mode `4`), then one `chart_symbol` per pane whose target differs; `NO_CHANGE` = done, never re-issue. |
| "show me the top 16 by volume" / "a 3x3 of the majors" (more than 4 charts) | ONE `chart_grid` (up to `4x4`), markets row-major in `symbols`. Never a `chart_layout` plus a run of `chart_symbol` calls. |
| "mark 21,350" (a named exact level) | `chart_drawing_add`, HorizontalLine at the named price — the explicit-anchor verb is for user-named levels only. |
| "draw the fib / trendline for the swing" | `chart_drawing_auto` — anchors computed from candles; read the drawing detail file first. |
| "plot my headlines / alert fires" | `chart_pins` — its own day workspace by default, no approval; a NAMED workspace or `here` needs the user's explicit yes. |
| "plot / place @scope/name (or my watch) on a chart" as a layer | `chart_layers` when the home's `charts.layers` setting is on (the default): `refs` plus `here: true`, `workspace: <id>` or `market: EXCHANGE:SYMBOL`; a watch of the user's is shared privately first: the card says so and supplies `yes` (never set it yourself), and `dry_run: true` previews the share. `chart_pins` when the setting is off. |
| "what's on my chart?" | `chart_refresh` with the workspace id omitted — never answered from `chart_list`. |
| "plot watch readings" | `chart_series_push`; read §"Numeric series" or §"Chart targets" for a main plot. |
| "chart my data as a pie / heatmap / bars / table" | `feed_list`, then ONE `chart_indicator_add` FEED view; §"Own data". |
| "set up a stream", "my sensor posts every N seconds", "stream my prices" | `watch_kit` with the sentence, then its handoff; connect-source.md §"Stream your own numbers". |
| "push fast or frequent numbers" | `reading_push`. Stored grain: Free 1 an hour, Plus 1 a minute, Pro and Business 1 a second on 10 or 50 feeds. |
| "show it as candles" | One FEED add, `plot: "candles"`, `fold: "ohlc"` (open, high, low, close[, volume]) or `"range"` (one column). |
| "bands / a smoothed line / a signal over my series" | A wrun package with the feed as its `series` input (indicators.md). |
| Text, over 8 categories per feed, or no time | A snapshot: `chart_panel_push` or `chart_widget_push`. |
| "make a watchlist of …", "add SOL to my watchlist", "what's on my watchlist?" | The app's own watchlists: `watchlist_list` for the ids, `watchlist_create`, `watchlist_add_symbols` (refs `EXCHANGE:SYMBOL` off a `markets` row or `symbol_resolve`; an unknown ref is refused with candidates), `watchlist_get`. Never build a panel instead, and never call a panel a watchlist. |
| "show a table or comparison beside the chart" | `chart_panel_push`; read §"Panels". |
| "show a book, feed or timer" | `chart_widget_push`; read §"Widgets". |
| "show this market scan" | `chart_scan_push`: complete snapshots for live viewers; read §"Scan". |

**Events on charts are their own lane: `chart_pins`.** It plots event sources (news feeds, custom watches, price-alert fires) onto a chart's event lane as a live view; the call shape is §"Pins", and the defaults, predicates, depth and workspace consent live in §"Pins". Do not confuse it with `chart_events`, the session-edit stream: that verb READS the human's and peers' recent manual chart edits and plots nothing.

**A shared watch on a chart is a layer: `chart_layers`.** "Plot X on a chart", "put @scope/name on my chart", "place this watch on NQ" map to `chart_layers` when the home's `charts.layers` setting is on (the default), and to `chart_pins` otherwise. A layer is the watch's stream (the same address and door `watch_share` and `watch_follow` use) placed on a chart workspace, read by the chart from the signed ledger under the viewer's own grant on any symbol and any interval; the daemon pushes nothing per chart. One call: `refs` (a watch of the user's by id, slug or label; an address they publish or follow; a topic id) plus the chart (`here: true` for the chart they are looking at, `workspace: <id>` for a chart they keep, or `market: EXCHANGE:SYMBOL` for a new chart named after the watch, reused the same day unless `fresh: true`). A watch of the user's that streams nowhere yet is shared first through the normal share with a private door, a private listing and every entry kept. That share needs the user's yes exactly as `watch_share` does: the call cards in every mode, the card shows the share and supplies `yes` and `approved_intent_sha256` (never set them yourself); without the yes the call refuses `confirmation_required` naming the watches it would share, and `dry_run: true` previews them (address, consent rows, digest) sharing and placing nothing. A folder watch or a watch that reads other watches refuses `share_composite_layer_refused`: share it from its own `watch_share` card first, then place the address. The registry's or the store's refusal (a name limit with its `next_at`, a scope that is not the username, the topic quota) is the answer, relayed verbatim (the upstream code rides `details`), and nothing is placed. A followed address places its topic; an installed copy is refused with the follow hint. `op: "remove"` takes a layer off the named chart; `op: "list"` (no refs, no chart) shows every layer the account publishes or follows with the charts it is on. `op: "adopt_pins"` (no refs, no chart; `om chart layers --adopt-pins`) is the one-time move off the old per-chart pins: every chart the user plotted through `chart_pins` gets the watches it was plotted from placed on it as layers when they already stream, and the watches not shared yet come back under `needs_share` with nothing shared: place each on its charts, which shares it first on the user's yes. The user sees where a watch is placed without asking you: the `/watches` list has a CHARTS tab while a watch is on a chart (one row per watch on a chart: the watch, the chart, `live` / `STALE` / `ended`, when it was placed; `enter` opens the watch, `x` takes the layer off after one confirm line) and a `⇢ <chart> · <door> · placed <when>` line under each placed watch, the `/follows` FOLLOWING tab has an ON CHARTS column, and `om chat` raises one NEEDS YOU line while a chart plotted the old way still has a watch with no layer. "Which charts is my watch on" and "what am I streaming to a chart" are `op: "list"`. Relay the result's `disclosures`. `layers_disabled` means the setting is off: use `chart_pins`.

**Drawing tools have their own detail file → read [`chart-actions-tool-drawing.md`](chart-actions-tool-drawing.md).**
It covers every Super Search tool (lines, shapes/ranges, fibonacci, arrows, markers, positions,
annotations), `chart_drawing_auto` (anchors computed from market data — preferred),
`chart_drawing_add` (caller-supplied role-tagged anchors), `chart_drawing_schema` (a tool's anchor
roles), and `chart_drawing_remove`. Read it before drawing, adding, or removing any chart tool.

## Single-binary setup

Daemon requirement classes per verb, the REST-floor fallback, `bridge_disabled` recovery, and what persists server-side when sharing links.

Same `om` binary as alerts. The daemon (`om run` foreground or `om service start` background) holds the bridge; the `om chart` subcommands either:

- **call the daemon's loopback HTTP** (`status`, `refresh`, `view`, `indicator add` — they require the daemon to be running),
- **call the daemon but fall back to direct gateway REST when it is down** (`symbol`, `interval`, `drawing add`, `drawing remove` — the persistent quartet: the change lands in the workspace document either way; daemon-down you lose only session extras like playback and blackboard reads), or
- **call the upstream collab gateway REST directly** (`list` — works even when the daemon is down).

Durability when relaying results: the workspace DOCUMENT (symbols, intervals, drawings, indicators, persistent backtest fill markers) is relay-stored, and the OM payload lanes (Strategy Tester panels, `chart pins` event pins, Indicator previews) are stored server-side by the platform's relay payload store — a share link renders all of it to any signed-in viewer with the user's daemon off. The store write-behind is best-effort: a running daemon re-pushes anything it missed, plus live updates, so routine URL hand-offs need no daemon-down warning.

Configuration is handled by `om init`:

- **API key** — captured during the API-key step and stored in the SQLite `settings` table.
- **Default workspace** — `om init`'s workspace picker lists workspaces the API key can access and writes the chosen id to the settings table.

Both feed the daemon at boot. Users do not need to export `OM_API_KEY` or `OM_COLLAB_WORKSPACE_ID` themselves once `om init` has run. If the daemon boots without one of these, the bridge is disabled and every command except `om chart list` returns a clear `bridge_disabled` error — surface that to the user as *"the orchestrator isn't configured for collab yet — run `om init`."*

## Status and sessions

Bridge health and presence (`om chart status`: `humanPresent`, `stateStale`), the live session edit log (`om chart events`), and the one-time alert offer on drawn levels.

| Tool (CLI) | Purpose | Requires daemon |
| --- | --- | --- |
| `chart_status` (`om chart status`) | Report peerId, every workspace WS state, pending intent count, whether STATE_SYNC is cached, session participants + `humanPresent`, and `stateStale`. | yes |
| `chart_events` (`om chart events`) | List the human's recent MANUAL chart edits observed on the live session (oldest first) — drawings placed (with time+price points), indicators added/removed, symbol/interval/layout changes. `--since <epochMs>` filters to edits after a watermark. | yes |

```jsonc
{
  "peerId": "agent:720ecfa0-79de-4328-984f-798f12ae598e",
  "workspaces": [
    {
      "workspaceId": "<workspaceId>",
      "state": "open",          // idle | connecting | open | reconnecting | closed
      "pendingIntents": 0,
      "hasStateSync": true,     // false → first STATE_SYNC hasn't landed yet
      "participants": [ { "userId": "…", "username": "openmarket", "sessionRole": "HOST" } ],
      "humanPresent": true,     // a human has the live chart open right now
      "stateStale": false,      // true → a manual edit landed after the cached snapshot
      "lastHumanEditAt": 1783300000000,     // epoch ms, absent until a manual edit is seen
      "lastHumanActivityAt": 1783300000000  // epoch ms, mouse/viewport activity on the live chart
    }
  ]
}
```

Interpretation:

| Output | Meaning |
| --- | --- |
| `state: "open"` + `hasStateSync: true` | Fully connected, safe to query state. |
| `state: "open"` + `hasStateSync: false` | Connected, STATE_SYNC pending. Retry in ~2 seconds. |
| `state: "connecting"` / `"reconnecting"` | Transient — recovers automatically. |
| `state: "closed"` | Terminal (almost always 1008 policy violation — key revoked or non-owner). |
| `workspaces: []` | Bridge disabled (missing config) or no session yet. |
| `humanPresent: true` | The user (or another person) is watching the live chart RIGHT NOW — chart actions are visible immediately; no need to push the live-view link this turn. |
| `humanPresent: false` | Nobody is watching. After a mutation, surface the live-view link so the user can open the chart. |
| `stateStale: true` | The user edited the chart manually after the last snapshot; the daemon auto-resyncs within ~2s, but run `om chart refresh` before answering anything state-dependent. |

### User asks "is my orchestrator/bridge connected?"

Call `chart_status`. Interpret as in the table above; answer in one sentence.

### The user edits the chart too — offer alerts on drawn levels

Live-session manual edits stream to the daemon. `chart_events` lists them oldest-first; each drawing event's `data.tool.points` carries exact `{ time, price }` anchors. When the user just placed a line/level tool (HorizontalLine, TrendLine, a Fib level they call out) and the conversation touches the chart, offer ONCE to arm a price alert at that level — quote the price, ask, and only create it on a yes (alerts skill). Don't propose alerts for annotation/cosmetic tools (Text, Note, arrows, emoji), and don't repeat the offer if they pass.

## Workspaces

List, select, show, refresh, open; the omitted-id active default, friendly-name → id lookup, VIEWER read-only joins, and `version` change checks.

| Tool (CLI) | Purpose | Requires daemon |
| --- | --- | --- |
| `chart_list` (`om chart list`) | List the account's workspaces: the same names and ids the user sees in the web app. Direct REST call. `mine: true` lists this agent's own housekeeping ledger instead (a subset), never the user's list. | **no** |
| `chart_workspace_select` (`om chart select`) | Make a workspace the ACTIVE chart-actions target: persists the default and repoints the live bridge (the same switch as the TUI `/workspace` command, minus its restart fallback: a failed live repoint reports the remedy and rolls the default back instead of bouncing the daemon). Accepts a short id or share-link URL. Selecting a workspace the user does not own joins it READ-ONLY (VIEWER). | yes |
| `chart_refresh` (`om chart refresh`) | Read the LIVE workspace snapshot: force a fresh `STATE_SYNC` from the gateway and print it (charts, viewport, theme, version). | yes |
| `chart_show` (`om chart show`) | Read **any** workspace's content by short id or share-link URL, WITHOUT joining a live session. Direct REST call; read-only; does not change the active workspace. | **no** |
| `chart_open` (`om chart open`) | Open the workspace's LIVE view (`?live=true`) in this machine's browser; `--wait-human <ms>` blocks until a viewer joins the session (or the wait elapses). Use before the first mutation when nobody is watching — see "Make chart actions visible" below. | for `--wait-human` |

Use `chart_list` for first-run sanity ("does the key work against the gateway?") and to resolve a user-named workspace ("my BTC playground") to its `id`.

`chart_show` is the static, no-session read: use it whenever the user points you at a SPECIFIC workspace (a short id or a `openmarket.xyz/chart/<id>` link) to look at its content or before an edit on it — it needs no live session, and `chart_refresh` on a workspace the daemon has no session for fails with a no-session error that is NOT "workspace missing". `chart_refresh` is the live read: the daemon's CURRENT active workspace with the id omitted, or a named workspace only when the user asks for its LIVE state.

Use `chart_refresh` to answer ANY question about what's currently on the active chart (`chart_show` for a workspace the user names). The `workspace.*` payload is opaque pass-through from the gateway's store — read whatever field names actually appear in the JSON; do not invent. Useful traversal:

- `workspace.charts[i]` — per-chart config (symbol, exchange, interval, plot type).
- `workspace.onchart[]` — price-axis overlays (EMA, SMA, Bollinger Bands).
- `workspace.offchart[]` — sub-pane indicators (RSI, MACD, Stochastic, ATR, Liquidations).
- `workspace.charts[i].drawings[]` (or `tools[]`) — trendlines, fibs.
- `viewport[i]` — current visible time range per chart.
- `version` — monotonic int. Use it to answer "did anything change since I last looked?".

**Naming overlays — two identity encodings; enumerate EVERY entry.** An overlay in `onchart[]`/`offchart[]` is not always identified by its `type`:

- `type: "TECHNICAL_SCRIPT"` → a TA script; its name is `settings.name` (fallback `settings.subType`) — e.g. RSI, MACD, EMA, Bollinger Bands.
- any OTHER `type` → a **native** overlay whose identity IS the `type` value and which carries **no** `settings.name` — e.g. `OPEN_INTEREST` → Open Interest, `LIQUIDATIONS` → Liquidations, `AGGREGATED_FUNDING_RATE` → funding, `PM_SIGNAL` → PolyMarket signal. Resolve the enum to a friendly name with `om chart indicator list`.

When you report what's on a chart, walk **every** `onchart[]`/`offchart[]` entry and name it by that rule — TECHNICAL_SCRIPT from `settings.name`, everything else from `type`. Never drop an entry just because it has no `settings.name`: a nameless entry is a native indicator (open interest, liquidations, funding…), not noise. Skip only entries flagged `isHidden: true`.

### User asks "what workspaces do I have?"

Call `chart_list`. Render each as `<name> (id: <id>)` if name is present, else just `<id>`. Don't dump raw JSON to the user.

If the response is empty, say so plainly: *"No workspaces under this API key."*.

### User asks "delete my workspaces" / "delete all my workspaces" / "clean up my workspaces"

Two inventories exist and only one of them is the user's:

- `chart_list` (no arguments) is the account's own list: the names the user sees in the web app. This is the list a user means.
- `chart_list` with `mine: true` is this agent's housekeeping ledger: the scratch canvases, bare-plot day charts, feed and backtest charts it minted itself. A subset, usually a small one, and never the answer to "all my workspaces".

Three steps, one list:

1. Call `chart_list` (no arguments), show the names with the count, and ask for consent over THAT list.
2. After consent, pass those ids to `chart_delete` (`targets`, up to 50 per call; batch a bigger account). Do not re-list with `mine: true` between the consent and the call: the batch the user approved is the batch that runs.
3. Report from the result, not from memory. `deleted` is how many went; `remaining` is the account's count afterwards, read from the same list as step 1. If the user asked for all and `remaining` is not zero, say which are left (`refused_session_active` is the workspace with a live stream: end the stream or leave it) and re-run with their ids.

### User asks "what workspace am I / are you on?"

Call `chart_status` and report the `open` (else `workspaces[0]`) `workspaceId` — that's the workspace the daemon is connected to and where chart-actions land. Map it to a friendly name with `om chart list` if helpful. **Do not say you "aren't on a workspace"** — the daemon always has an active one. The answer changes after the user runs `/workspace`, so always read it live; never answer from memory of an earlier turn.

### User asks "what's on my workspace?" / "what's on chart 0?" / "what indicators are on the chart?"

Two steps:

1. **Pick the target — omission is the default.**
   - If the user did NOT name a workspace, **omit the workspace id entirely** (agent tools: omit `workspaceId`; CLI: `--workspace` may be omitted on the chart verbs). The daemon resolves the ACTIVE workspace live at call time, so an omitted id can never be stale. This is the correct call for "my workspace" / "this workspace" / "what do you see".
   - If they named one for a ONE-OFF action ("also add RSI on Y"), pass that id explicitly for that call only.
   - If they used a friendly name (*"my BTC playground"*), call `chart_list` first to map name → id.
   - If they asked to **work on** a workspace ("switch to X", "do stuff on X from now on"), call `chart_workspace_select` FIRST — it moves the active pointer exactly like the TUI `/workspace` command — then keep omitting the id; later turns inherit it.
2. **Call `chart_refresh`** (workspace id omitted; a workspace the user names is read with `chart_show` instead, unless they ask for its LIVE state) and answer from the JSON.

Never answer "what's on my chart / workspace" from `chart_list` (that only enumerates all workspaces — it doesn't say which one is active or what's on it), and never tell the user you aren't on any workspace: the daemon is always connected to one, and `om chart status` reports it.

Reading rules:

- **Quote actual values, not types.** *"BTCUSDT on Binance Futures, 1h"* — pull the specific values from `workspace.charts[0]`. Don't say *"chart 0 has a symbol selector"*.
- **Humanize enums** per the table below.
- **One short answer per question.** Don't tail with the full workspace JSON.

### User asks "did anything change since last time?"

Track the `version` field. Re-run `chart_refresh`; if `version` is higher, diff the relevant sub-tree against the prior snapshot.

### Read-only (VIEWER) workspaces

A user can join **someone else's** live session by short id with `/workspace join <short-id>`. The
role is assigned by the server from the API-key identity: **HOST** if they own that workspace,
**VIEWER** if they don't. `chart_status` reports the active workspace's `role`.

When `role` is **`VIEWER`**:

- **Reads work normally** — answer "what's on the chart?" etc. from `chart_refresh` as usual; you see the host's live chart.
- **Writes are blocked** — every chart mutation (indicator/drawing/symbol/interval/plot-type/layout/sync add·remove·update) is refused locally (`FORBIDDEN`) and server-side. Don't attempt them.
- If the user asks for an edit, say briefly: *you're viewing this workspace read-only and can't modify a workspace you don't own.* (Proposing changes for the owner to approve is not available yet.)

When `role` is `HOST`/`CO_HOST` (or absent — your own workspace), chart actions work as normal.

## Own data

Chart the user's own feeds as any view kind: `feed_list`, then one FEED view.

- `feed_list` gives each feed's address, columns, cadence and stored grain; never guess an address or a column.
- The add: `indicatorType: "FEED"`, `settings` `{address, plot, fold, columns}`; `window` (`range` or the `last` N rows), `pane`, `title` and `units` are optional.
- `plot` and `fold` come from the table below; a kind with one fold takes it when `fold` is left out.
- `columns`: 1 to 8 columns of the feed, or `@scope/name:column` from up to 16 feeds.
- Candles: `ohlc` takes open, high, low, close and an optional volume, in that order; `range` takes one column and draws each bar's open, high, low and close of it.
- A refused kind, fold or column count names what fits before any card; retry with that, never another guess.
- A FEED view is the same for every viewer, live, with the daemon off; a pushed panel or widget is a snapshot.

<!-- AUTO: CHART VIEWS — do not edit by hand. Regenerate with `bun packages/cli/scripts/gen-skills.ts` -->

| kind | family | draws | folds: columns | feed | rows |
| --- | --- | --- | --- | --- | --- |
| line | series | A line over time | time 1-8 | yes | 2000 |
| area | series | A filled area over time | time 1-8 | yes | 2000 |
| histogram | series | A bar per reading over time | time 1 | yes | 2000 |
| step | series | A stepped line over time | time 1-8 | yes | 2000 |
| markers | series | A dot per reading over time | time 1 | yes | 2000 |
| levels | series | Horizontal bars at price levels | none | no | 512 |
| inset | series | A small strip docked to the top or bottom of the price pane | none | no | 2000 |
| bars | panel | Bars per category, index or time | latest 1-128 | yes | 2000 |
| line | panel | Lines per category, index or time in a panel | none | no | 2000 |
| scatter | panel | One value against another | pair 2 | yes | 2000 |
| histogram | panel | How often values fall in each range | bins 1 | yes | 2000 |
| pie | panel | Slices of a whole | latest 1-24 | yes | 24 |
| heatmap | panel | A grid of cells coloured by value | grid 1-16, calendar 1 | yes | 2000 |
| table | panel | Rows and columns of cells | rows 1-7 | yes | 32 |
| tiles | panel | A tile per value with a caption | latest 1-24 | yes | 24 |
| card | widget | A card of labelled values on the chart | latest 1-12 | yes | 12 |
| ladder | widget | Sizes per price, docked to one side | none | no | 64 |
| feed | widget | A list of stamped lines | none | no | 50 |
| meter | widget | One value as a filled gauge | latest 1-2 | yes | 1 |
| drawings | widget | Lines, boxes, labels and markers placed on the chart | none | no | 256 |
| candles | candles | A candle per bar: open, high, low and close | range 1, ohlc 4-5 (open, high, low, close, volume) | yes | 2000 |

<!-- AUTO: END CHART VIEWS -->

## Run a job on your assistant's computer

A scheduled job on Grok Bot, Claude Code or a self-hosted agent that pushes readings to a feed; read before setting one up.

- Push at least once per the feed's declared cadence, each row stamped with the slot it measured; a re-send of a slot replaces its reading.
- A run that fails pushes nothing, never a zero; send an ok column when partial results are possible.
- Routines start minutes late; schedule at the cadence you declare.
- A feed that declares a cadence and goes stale or offline is reported once, with one line when it is back (`feeds.quiet_notices`, on by default). `feed_show` and `feed_list` give `observed_cadence_s` and, while late, `late_s`.
- Push key: the user runs `om feed key <name>` at a terminal and stores it where the provider keeps secrets; never ask for a key in chat.
- Make it public: the user runs `om feed publish <name>` at a terminal.
- Grok Bot: a routine, every 5 minutes at the fastest, calls `feed_append` on `agent.<name>`; no key is needed.
- Claude Code cloud scheduled task: hourly at the fastest; allow `relay.openmarket.xyz`, keep the push key as a network secret for that host, and POST `{"rows":[[stamp, v1, ...]]}` to `https://relay.openmarket.xyz/api/v2/feeds/@<user>/<name>/rows`.
- Hermes or OpenClaw: a cron job POSTs rows to the same address with the push key from the environment; Hermes `--no-agent` runs it with no model.
- A rule on the feed is a timer `check` whose read names the feed: `read: {"mood": {feed: "@<user>/agent.<name>"}}` (watch.md §"Timer source").

## Numeric series

Use `chart_series_push` for numeric history, price levels or a compact inset; a watch source keeps the plot updated from committed readings, a metric source as each bar closes.

`om chart series push` takes one source: `--watch <slug> --key <key>`, `--metric <metric>`, `--feed <@scope/name> --key <column>`, or `--times <json> --values <json>`.
A feed source mounts a Feed pane (lower or overlay) or sets the main plot to the feed's `OM` target; `om feed append` writes such a feed from any job.
Use `--id` to replace the same plot and `--clear` to remove it. Watch publication needs the `series_watch_follow` effect in chat.
A metric source reads the pane's market and interval unless `selector` is given, and the daemon follows it: a forming series is recomputed as each new bar of that interval opens and keeps reading the forming bar; `--bar closed` (action: `source.bar: "closed"`) makes the newest row the last closed bar, the value an alert rule reads, recomputed as each bar closes, which is what a stock indicator add uses.

| Plot | Flags and input |
| --- | --- |
| Ordinary series | `--kind line|area|histogram|step|markers`; `--pane lower|overlay`; `--scale shared|own` only on overlay; `--group <id>` puts several lower series in one pane with one shared scale, up to 8 per group |
| Price levels | `--kind levels --pane overlay --dock right|left`; `--prices` with `--values`, or `--rows '[[price,value,color?],...]'`; `--width-frac`, `--poc`, `--labels` |
| Inset | `--kind inset --pane overlay --dock top|bottom`; `--height-px 16..120`, `--shape histogram|area|line`; times and values |
| Main plot | `--pane main --kind line|area|step --cadence <interval>`; watch sources derive cadence when omitted |

Action inputs put level options in `levels`, inset options in `inset`, and main cadence in `cadence_s`.
Levels use strictly monotonic `prices`, matching `values` and optional hex `colors`, with no `times`.
Main plots floor seconds to their cadence grid and keep the last reading per bucket.
Supported grids are 1s, 5s, 15s, 30s, 1m, 5m, 15m, 30m, 1h, 4h, 1d and 1w.
Limits: 2000 time rows, 512 levels, 16 series per chart, 8 per group, and 96 KiB for the whole intent.

## Panels

Use `chart_panel_push` for a plot with its own axes or a table, below the chart or in a separate layout cell beside it.

`om chart panel push` requires `--id` and a source. Choose `--rows <json>`, `--screen <file-or->`, or `--watch <slug> --keys k1,k2`.
Screen files contain `metric_screen` output; `-` reads stdin. The action source is `{kind: "screen", screen: <output>}`.
Supply `--title` except for screens, which use the metric name. `--clear` removes the panel.

Kinds: `bars`, `line`, `scatter`, `histogram`, `pie`, `heatmap`, `table`, `tiles`.
Set `--x time|index|category` and `--place below|side`.
Bars, lines and tables require `--series <json>` column definitions for a rows source.
Optional styling: `--orientation vertical|horizontal` for bars/histograms, `--stacked` for bars/lines,
`--labels`, `--bins 2..200` for histograms, and `--hole 0..0.8` for pies.
Table cells may carry `text`, `color`, `bar` and `spark`; sparks contain 1..64 finite numbers.

A screen becomes symbol/value/distance/age columns in a table or a single value series in bars.
Watch bars show the newest committed values by key; watch tables show the last 32 events;
watch lines show the last 2000 events on a time axis. Watch publication requires `panel_watch_follow` and continues until cleared.

Side placement grows a one-pane workspace to `2H`, sets pane 1 to `panel:<id>` on exchange `OM`, and pushes there.
On an existing grid it reuses that target or the first non-primary panel cell without a live panel.
`panel_no_free_pane` means choose `--chart-index`; an explicit index always skips layout and symbol changes.
Use the returned chart index for subsequent updates or clears.
Limits: 2000 rows, 32 table rows, 24 pie slices or tiles, eight panels per chart, 96 KiB for the complete intent.

## Widgets

Use `chart_widget_push` for cards, orderbook ladders, event feeds and progress meters that share the chart display.

Every widget takes `--id`, `--title`, and `--kind card|ladder|feed|meter`; `--clear` removes it.
Cards retain `--rows`, `--watch`, `--keys`, `--state`, `--no-state`, and `--no-next-check`.
A card row may include `spark`, 1..64 finite numbers. Cards, feeds and meters accept `--anchor`, `--offset` and `--z`.

| Kind | Source and flags |
| --- | --- |
| Ladder | `--rows '[[price,value,fraction,color?],...]' --side right|left --divider <json>`, or `--polymarket <token-or-market> --depth 5..50` |
| Feed | `--lines '[[timeMs,text,color?],...]'` or `--watch <slug>` |
| Meter | `--label --fraction --ramp <json> --text`, or `--watch <slug>` |

Ladders have no anchor, offset, z or state. Polymarket market names select the Yes outcome;
use a token id for another outcome. Displayed book rows stay within 64, favoring levels nearest the spread.
Size fractions use the largest displayed size; asks are red and bids green.
Watch feeds show the newest 50 committed source events, with text clipped to 80 characters.
Watch meters show elapsed fraction since the last check, clamped to 0..1, and time to the next check.
Watch widgets require `widget_watch_follow` and keep updating until cleared.
Limits: eight widgets per chart and 32 KiB for the whole serialized intent, including narration.

## Chart targets

Use a series target when watch readings should be the main plot; use a panel target when a layout cell belongs to a panel.

`om chart create --series watch/<slug>/<key>` creates `series:watch.<slug>.<key>` on exchange `OM`,
then publishes its numeric history through `chart_series_push` with `pane: main`.
The stored source cadence rounds up to a supported main-plot interval; an unknown cadence uses 1h.
`symbol` and `exchange` are ignored for this create form. Named workspace reuse keeps the existing setup.
An `@scope/name` address refuses with `series_ref_unsupported`; use `om series` for that address form.
`chart_symbol` accepts `series:<id>` or `panel:<id>` with exchange `OM` and sets the matching `OM|<target>` transform.
A series target's main plot IS its target id: a `pane: main` push under another id is plotted as `<id>` and the reply says so; a second series on that pane goes to `overlay` or `lower`.
Targets are not market selectors. A metric series cannot replay onto a target pane; watch series, panels and widgets replay independently of market.

## Panes and layout

Symbol, interval (`1m` minutes vs `1M` months), plot type, view zoom/pan; layout grids (`2H`/`3V`/`4`, 4-pane cap), sync, multichart cells, `NO_CHANGE`, `chartIndex out of range`.

| Tool (CLI) | Wire action | Persistence | Requires daemon |
| --- | --- | --- | --- |
| `chart_view` (`om chart view`) | `SET_VISIBLE_RANGE` | ephemeral (broadcast only) | yes |
| `chart_symbol` (`om chart symbol`) | `update_symbol` | persisting | falls back to gateway REST when down |
| `chart_interval` (`om chart interval`) | `update_interval` | persisting | falls back to gateway REST when down |
| `chart_plot_type` (`om chart plot-type`) | `update_plot_type` | persisting | yes |
| `chart_layout` (`om chart layout`) | `update_layout` | persisting | yes |
| `chart_grid` (`om chart grid`) | `update_grid` | persisting (saved on the workspace) | falls back to gateway REST when down |
| `chart_sync` (`om chart sync`) | `update_sync` | persisting | yes |

All seven verbs are wired. The per-pane verbs (`chart_view`, `chart_symbol`, `chart_interval`, `chart_plot_type`) take a REQUIRED 0-based `chartIndex` — chart 0 is the primary pane, chart 1+ are the multichart sub-cells (read them from `multiCharts.workspaces[N-1]` in the refreshed workspace snapshot). There is no default: identify the pane from a fresh read. `chart_layout`, `chart_grid` and `chart_sync` are workspace-global and take no `chartIndex`.

### `chart_view` (`om chart view`) — pan / zoom

Successful JSON has `version: 0` — the ephemeral sentinel.

### `chart_symbol` (`om chart symbol`) — switch symbol/exchange

`coin` is an optional base-ticker hint (`BTC`, `ETH`) — the venue symbol still goes in `symbol`.

`exchange` is the data-plane exchange id (`BINANCE_FUTURES`, `BYBIT`, `HYPERLIQUID_FUTURES`; `om exchanges` lists them), the same form `chart_create` takes. A chart-UI alias like `BINANCE.F` is stored as given and the pane then loads no data.

A market named in human form ("NQ", "Apple", "EURUSD") resolves to these wire values through `symbol_resolve` (the chart plane's names-only directory, TradFi venues included): a `bound` answer's `exchange` and `symbol` are exactly the `exchange` and `symbol` to pass, and ambiguity returns named candidates to pick with the user rather than a guess.

### `chart_interval` (`om chart interval`) — switch timeframe

The tool takes only the short forms. A snapshot reporting a data-plane name maps back — `HOUR` → `1h`, `DAY` → `1d`, `FIFTEEN_MINUTES` → `15m` — so never echo a read-back value straight into the call.

`1s` requires Plus tier; everything else is on free.

### `chart_plot_type` (`om chart plot-type`) — switch candle/line/area/…

The `plotType` enum on the tool is the authoritative domain — 18 values, wider than the common candle/line/area set (`volumeCandle`, `heatmap`, `stem`, `point`, `hlcArea`, … are all valid). Read a name off the enum rather than guessing one: there is no bare `line`, so a "line chart" ask maps to `markerLine` or `stepLine`.

### `chart_layout` (`om chart layout`) — switch the multi-chart grid

**Grid dimensions ARE layout requests.** When the user gives a grid like `3x1`, `1x3`, `2x2`, `2x1`, `1x2`, or phrases like "three across", "split into 2", "stacked", "quad", "2 by 2" — that is a `chart_layout` change. Read the grid as **columns × rows** (matching the layout picker: "3 × 1" = 3 columns side by side). Map to `mode`:

| User says | Panes | `mode` |
| --- | --- | --- |
| `1`, `1x1`, "single", "one chart" | 1 | `1` |
| `2x1`, "two across", "side by side", "two columns" | 2 | `2H` |
| `1x2`, "two stacked", "top/bottom", "two rows" | 2 | `2V` |
| `3x1`, "three across", "three columns" | 3 | `3H` |
| `1x3`, "three stacked", "three rows" | 3 | `3V` |
| `2x2`, "grid", "quad", "four charts" | 4 | `4` |

`mode` values are strings — `"1"` and `"4"` included, despite looking numeric.

`chart_layout` tops out at **4 panes (2x2)**. A grid above 4 panes (`3x3`, `4x4`) is set with `chart_grid`, below, and a grid is reshaped by sending `chart_grid` again with the new shape. Never tell the user to set it by hand.

Workspace-global, no `chartIndex`. Growing the grid appends new panes that inherit chart 0's symbol/exchange/interval (1:1 with a manual layout change); shrinking keeps the extra panes persisted and paints only the mode's count. On a workspace the current app has not opened yet, `chart_layout` changes the standard panes and leaves the grid in place. Free tier caps at 2 panes; 3+ requires Plus.

**Set the layout BEFORE per-pane symbols.** If the user wants a multi-pane layout AND specific symbols per pane (e.g. "3x1 with BTC, XRP, SOL"), the layout change must land first — the new panes don't exist until then, so a `chart_symbol` at `chartIndex` 2 issued before the grid grows fails with `chartIndex 2 out of range`. See the workflow under "User asks for a grid layout (with or without per-pane symbols)" below.

### `chart_grid` (`om chart grid`): a grid of up to 16 charts

`chart_grid` sets a grid of up to **4x4 (16 cells)** in the workspace's layout, every cell its own chart, and states the WHOLE grid in one call: `cols` x `rows` is the shape, and `symbols` names the market in each cell **row-major** (left to right, then down).

```jsonc
chart_grid { "cols": 4, "rows": 4,
             "symbols": [ { "symbol": "BTC", "exchange": "HYPERLIQUID_FUTURES" },
                          { "symbol": "ETH", "exchange": "HYPERLIQUID_FUTURES" }
                          /* ... up to 16, row-major */ ] }
```

- **Declarative, not incremental.** The call says what the grid IS. To change one cell, re-send the grid with that one market changed; only that cell is written. An identical call succeeds with `changed: false`: the grid was already in place, which is NOT an error and is never retried (this verb has no `NO_CHANGE` refusal). One exception rides the same flag: `superseded: true` means this exact call had landed earlier and someone has changed the grid since, so `changed: false` there does NOT mean the grid shows what was asked. Report its current shape from `grid` and ask before re-sending.
- **An unknown outcome (a dropped or timed-out call) is recovered by sending the same call again.** A chart read may not show the grid yet, so do not check with `chart_refresh`; the verb is idempotent by value, so repeating it is safe.
- `symbols` may be shorter than the grid. Cells it does not name keep what they show; brand-new cells copy the first cell's market. Each entry is `symbol` + `exchange` exactly as for `chart_symbol` (data-plane exchange ids; a CME root frames as its continuous contract).
- A cell whose market changes **keeps its indicators**, the same as a symbol change made by hand.
- **Shrinking never deletes.** Send `chart_grid` again with the new shape: a `4x4` taken down to `2x2` keeps the first four cells in place and hides the other twelve; growing back restores them where they were.
- It is saved on the workspace, server-side: it lands even when no tab is open.
- Workspace-global, no `chartIndex`. **Do not follow it with per-cell `chart_symbol` calls**: name each cell's market in `symbols`; until the grid shows in a chart read, `chart_symbol` addresses other panes, not the grid cells.
- A grid larger than one cell needs a paid plan: `TIER_LIMIT_EXCEEDED` names the limit. `CONFLICT` means a person was editing the same grid while the write ran; send it again once.

### `chart_sync` (`om chart sync`) — toggle multi-chart sync (symbol / interval / crosshair)

Workspace-global — no `chartIndex`; the sync master is the primary pane (chart 0). Enabling `symbol` or `interval` sync makes every pane follow chart 0 (the server propagates chart 0's symbol/interval onto the other panes). One key per call — to toggle two settings, make two calls.

**Sync awareness.** Before changing a per-pane symbol or interval, check `multiCharts.syncStatus` in the refreshed workspace snapshot. If `syncStatus.symbol` is `true`, every pane shows ONE symbol: a per-pane `chart_symbol` won't give panes different symbols; it changes the symbol for all of them. If the user asks for different symbols per pane while symbol sync is on, tell them sync is on and ask whether to turn it off first (`chart_sync` with `key: symbol`, `enabled: false`) or pick one symbol for all panes. Same for `syncStatus.interval`. While a grid does not show in a chart read yet, only `crosshair` sync is togglable via the agent; symbol/interval sync is fixed by that grid.

### NO_CHANGE response (the persisting verbs)

A persisting verb whose requested value already matches answers `NO_CHANGE` — informational, defined with every other failure shape in §"Errors".

### Multichart panes

Every PER-PANE tool (`chart_view`, `chart_symbol`, `chart_interval`, `chart_plot_type`) takes a numeric `chartIndex`; identify the pane from a fresh read, never by guessing. (The CLI's `--chart` flag additionally resolves a symbol name to the pane — see §"CLI equivalents".)

Index semantics:
- `chartIndex` 0 is the primary pane (hoisted to the workspace's top-level `onchart` / `offchart` / `metadata`).
- `chartIndex` 1, 2, … target multichart sub-cells in `multiCharts.workspaces[N-1]`.
- `multiCharts.workspaces.length` from `chart_refresh` tells you how many cells exist.

### User asks for a grid layout (with or without per-pane symbols)

Triggers: any grid dimension (`3x1`, `1x3`, `2x2`, `2x1`, `1x2`) or layout phrasing ("three across", "split into two", "stacked", "quad", "2 by 2").

**Pick the verb first.** More than 4 charts is ONE `chart_grid` call (shape plus row-major `symbols`): no ordering, no per-pane follow-ups. Reshaping a grid set with `chart_grid` is `chart_grid` again, at any size. The steps below are the `chart_layout` path, for the standard 1 to 4 pane layouts: see the grid→mode table above.

**Order matters — layout first, then symbols.** A combined request like *"change to 3x1 with BTC, XRP, SOL"* is ONE layout change plus per-pane symbol sets, in this exact order:

1. **Resolve the workspace id** (same default rules — see §"Workspaces").
2. **Change the layout once** — map the grid to a layout mode and call `chart_layout`. This grows the workspace to 3 panes; the new panes inherit chart 0's symbol.
3. **Then set each pane's symbol once** with `chart_symbol`, lowest `chartIndex` first — and only for a pane whose target differs from what's already there. Map the symbols to panes in the order the user listed them. Worked calls for *"3x1 with BTC, XRP, SOL"* (chart 0 already on BTCUSDT):

```jsonc
chart_layout   { "mode": "3H" }                       // workspaceId omitted → the active workspace
chart_symbol   { "chartIndex": 1, "symbol": "XRPUSDT", "exchange": "BINANCE_FUTURES" }
chart_symbol   { "chartIndex": 2, "symbol": "SOLUSDT", "exchange": "BINANCE_FUTURES" }
// chart 0 already matches — re-sending it just earns a NO_CHANGE
```
4. **No confirmation** — chart mutations on the agent's own canvas dispatch immediately; state the outcome once.

### User asks to seek / pan / zoom

This is the `chart_view` path — ephemeral viewport change, broadcasts to peers, no persistence.

1. **Parse the target time range** (*"last 24h"*, *"yesterday"*, *"the hour around 2026-05-15 14:00"*).
2. **Resolve the workspace id** (same default rules — see §"Workspaces").
3. **Compute `startTime` and `endTime`** in integer epoch MILLISECONDS — a seconds value is schema-valid and lands the viewport in 1970. `endTime` must be after `startTime`. `cursorTimestamp` is optional and defaults to the midpoint, so pass it only when the user named a focus instant.
4. **Execute** `chart_view` — no preview, no confirmation (ephemeral, reversible). Success response has `version: 0` — expected, not an error.

## Scan

Push complete scan snapshots and clear the transient canvas and run HUD; use this for a running market scan on the active or named workspace.

`chart_scan_push` takes the frame fields plus optional `workspaceId`. Each
non-clear frame carries `run`, `phase`, `progress` and `hud`. Include `wall`
with exactly 16 slots to show the canvas; omit it to retain only the HUD.
Keep the same `run.id` and `run.startedAt` throughout a run. Use `clear: true`
with identity only to end it. The sender supplies a durable revision.

Send probabilities to two decimals and sparks to four significant
digits. Frames over 24 KiB refuse. A successful submit reaches current viewers;
there is no persistence or join replay. Both the daemon and chart service must
support this lane. CLI forms live in §"CLI equivalents"; field bounds live in
`docs/SCAN_STATE_CONTRACT.md`.

A slot showing a backtest (keeper or not) carries its equity curve in `spark` with
`sparkLabel` (the variant), `sparkPct` (its return in percent) and `verdict`
(`pass`, `fail`, `survivor`); a new label on the same slot means the next
backtest of that coin. `counter` (`{value, label}`) is the one big number on
screen and `board` (`title`, optional `pick`, 1..8 ranked rows of `symbol`,
`name`, `pct`, `drawdownPct`, `trades`, `spark`) is the survivors leaderboard
once the wall is done; a frame carries `wall` and `board` together or either
alone, and a clear frame carries neither.

To stream a whole run from one process, `om chart scan play [file]` (a JSONL
path or `-` for stdin) sends one frame per line through the same validation
and RPC as push, one in flight at a time in input order, and prints one JSON
ack line per frame; a refused line never stops the stream (CLI only, no
action).

## Indicators

Add (a stock name draws as om's own series), remove, update, list; every registry native, Indicator ids, `NO_CHANGE`, `VALIDATION`, defaults, the alert round trip.

Several indicators = ONE `chart_indicator_remove` call with `ids` on one pane (`om chart indicator remove --id a --id b`): one card lists every member (type, pane), an overlay the daemon reports already gone is an unchanged row, and a member that fails never voids the others.

| Tool (CLI) | Wire action | Requires daemon |
| --- | --- | --- |
| `chart_indicator_add` (`om chart indicator add`) | `add_indicator` | yes |
| `chart_indicator_remove` (`om chart indicator remove`) | `remove_indicator` | yes |
| `chart_indicator_update` (`om chart indicator update`) | `update_settings` | yes |
| `chart_indicator_list` (`om chart indicator list`) | local catalog; with `--chart <n>` the pane's live rows (read-only) | no / yes |
| `chart_indicator_schema` (`om chart indicator schema <type-or-id>`) | local (read-only); by id it reads the pane | no / yes |

Settings by name: `chart_indicator_schema` answers the keys an indicator takes with each key's kind, default, range or options, by type (`RSI`, `VWAP`, an alias, `wrun/@scope/name/output`) or by a live id on a pane (then with its current values; a package answer lists its outputs' `__style__<output>__<property>` paint rows). An add or update sends a package's or a script's keys only after they are checked by name (a wrong one is refused with the valid keys named); a native's keys are the ones its pane lists (`chart_indicator_list` with `chartIndex`) and the chart warns about an unknown one. Call the schema only when a key, kind or range is unknown.

All verbs are wired. `chartIndex` selects the multichart cell.

**Discovery first.** `chart_indicator_list` returns every addable
type from the local registry — canonical key, display name, placement
(onchart/offchart), friendly aliases, and whether it is single-instance. Call it
whenever the user names an indicator you cannot map to an `indicatorType`; do not
guess. It needs no daemon.

**A stock indicator is om's own series.** A stock indicator name (`rsi`, `ema`, `macd`, `bb_upper`, `stoch_k`, … the `metric_list` indicator rows, any case) or its output id (`wrun/@om-core/rsi/rsi`) does not mount a chart script: om computes the pack's output for the pane's market and interval and pushes it as a followed series (a `set_series` frame, one series per output, id `rsi` or `rsi-21` when the params leave the defaults, `adx-plusdi` for an output with no name of its own (`wrun/@om-core/adx/plusDi`), lowercase throughout, title `RSI(14)`) in the pane the sheet declares (`lower` for RSI, `overlay` for EMA). The newest row is the last CLOSED bar, the value an alert rule reads, and the daemon recomputes the tail as each bar of the pane's interval closes, so the line keeps moving after the add and the chart's RSI and an alert's RSI are one number. A sheet name that draws several outputs (`bb`, `stoch`, `ichimoku`, `adx`, `rolling`) is refused naming them: add one output per call. The series is not an overlay: `chart_indicator_remove` and `chart_indicator_update` never reach it; remove it with `chart_series_push` `clear: true` and its `series.id` (`om chart series push --id rsi --clear`), and a re-add with other params is a second series (`rsi-21`) beside the first unless you clear the first. A stock name whose sheet declares a bindable input (`zscore`, `wma`, `sma`, `ema`, each reading close unless bound) takes `sourceBindings` on the add: `{ "close": { "source": "oi", "field": "close" } }` (or `{ "close": { "metric": "open_interest" } }`, the feed's own name) draws the z-score of open interest as its own series (id `zscore-oi.close-<digest>`, title `Z-Score(20) of oi.close`; a later clear takes the id from the reply's `series.id`), `{ "close": { "metric": "rsi" } }` the z-score of RSI (`zscore-of-rsi-<digest>`); the reply's `series` block echoes the bindings, and an alert on that number carries the same `sourceBindings` on its operand. Bindings on any other indicator type are refused (the hosted overlay carries none), and the hosted chart endpoint takes no `sourceBindings` at all: it has no series lane, so a stock name there draws the chart's own script. The chart's own built-in script is reachable only by the explicit form, `indicatorType: "TECHNICAL_SCRIPT"` with `subType`; a bare script name that is not a stock name (`supertrend`) is refused before anything is sent.

**Indicator type normalization.** On `chart_indicator_add`, the `indicatorType` you pass is normalized before it is sent (`chart_indicator_remove` forwards yours verbatim and the server matches). Both shorthand (`rsi`, `liquidations`, `funding`) and canonical (`TECHNICAL_SCRIPT`, `LIQUIDATIONS`, `AGGREGATED_FUNDING_RATE`) forms work:

| User-friendly input | Normalized to | Notes |
| --- | --- | --- |
| `rsi`, `sma`, `ema`, `atr`, `volume_sma`, `rolling_high`, `rolling_low`, `stoch_k`, `stoch_d`, `macd`, `macd_signal`, `macd_histogram`, `bb_upper`, `bb_middle`, `bb_lower`, `bb_width`, `wma`, `zscore` (any case), or `wrun/@om-core/<sheet>/<output>` | om's own followed series (`set_series`), in the sheet's pane | The stock pack, computed by om; the reply's `series` block carries the alert operand. |
| `TECHNICAL_SCRIPT` + `subType` (`RSI`, `EMA`, `SMA`, `BOLLINGER_BANDS`, `MACD`, `ICHI_CLOUD`, `STOCH`, `CCI`, `MFI`, `OBV`, `ADL`, `ADX`, `PSAR`, `VOLUME_BUBBLES`, `VOLUME_BAR`) | `TECHNICAL_SCRIPT` + `settings.subType: '<KEY>'` | The chart's own built-in script, explicit form only; its numbers are the chart's, not the alert engine's. |
| `liquidations` / `Liquidations` | `LIQUIDATIONS` | Basic liquidations indicator — free tier, any exchange. |
| `aggregated_liquidations` | `AGGREGATED_LIQUIDATIONS` | Aggregated across exchanges. |
| `hyperliquid_liquidations` / `liquidation_heatmap` | `HYPERLIQUID_LIQUIDATION_HEATMAP` | **Plus tier only.** |
| `tpsl` | `HYPERLIQUID_TPSL_HEATMAP` | **Plus tier only.** |
| `orderbook` / `orderbook_heatmap` / `heatmap` | `ORDERBOOK_HEATMAP` | **Plus tier only.** |
| `aggregated_orderbook` / `aggregated_heatmap` | `AGGREGATED_ORDERBOOK_HEATMAP` | **Plus tier only.** |
| `funding` / `funding_rate` | `AGGREGATED_FUNDING_RATE` | Exact key `FUNDING_RATE` instead resolves to the per-exchange native. |
| `oi` / `open_interest` | `AGGREGATED_OPEN_INTEREST` | Exact key `OPEN_INTEREST` instead resolves to the per-exchange native. |
| `dominance` / `btc_dominance` | `BITCOIN_DOMINANCE` | |
| `footprint` | `VOLUME_FOOTPRINT` | |
| `tpo` | `TIME_PRICE_OPPORTUNITY` | |
| `svp` | `SESSION_VOLUME_PROFILE` | |
| `vrvp` | `VISIBLE_RANGE_VOLUME_PROFILE` | |

For Plus-gated types on a non-Plus account, the server returns `403 TIER_FEATURE_LOCKED` — surface verbatim, do not retry. The user must upgrade or stick to free-tier types.

**Indicator packages with cross-symbol pinned input sources stay off charts for now.** A `wrun/@scope/name/output` add whose package pins a NON-odds feed source to a fixed `symbol`+`exchange` (a cross-symbol reference leg) is UNVERIFIED on the hosted chart lane (the chart backend computes with its own data path); when you KNOW a package carries such a pin (you authored it this session, or its listing says so), decline the add, say why, and offer the metric via alerts/`metric get` instead. Odds-pinned packages (conditionId markets) chart as they always have, and a package you cannot inspect is not grounds for refusal.

**Parameter names come from the catalogue, not from memory.** `chart_indicator_list` lists every Indicator package output this machine carries in `packages[]` (`id`, `params`, `placement`), the same rows `metric_list` gives under the indicator names. A stock name takes exactly its `metric_list` row's keys (`rsi`: `period`; `macd`: `fast`, `slow`, `signal`; `stoch_k`: `period`, `smoothing`) with that row's defaults filled in, and any other key, or a non-numeric value, is refused by name before anything is sent, so RSI(14) is `indicatorType: "rsi"` with `{"period": 14}`. A package installed from the registry goes on a chart by that id with those keys (`indicatorType: "wrun/@acme/momentum/fast"` with `{"period": 14}`), mounted as the hosted overlay. On the hosted chart endpoint, which has no series lane, a stock name still mounts the chart's own script; its keys are the script's and a key it does not take is dropped server-side and echoed in `warnings`.

**Every registry native is addable.** Beyond the stock names and the explicit script form, ALL ~80 registry types (`chart_indicator_list`) work as `indicatorType` values — exact keys win over aliases, any casing accepted. A handful of interaction-only overlay types are excluded from the agent path and rejected with a clear error. If the user names an indicator not in the list output, submit anyway — an unsupported type is rejected either way: the normalizer throws before the call goes out, and the server returns a `VALIDATION` error. Do not silently substitute.

**Minimal params contract.** Send only the settings the user explicitly asked to change (period, funding interval, value area, ...). The chart fills every other default client-side — theme colors, widths, market identity from chart context. Do NOT invent colors or cosmetic settings unless asked. Setting keys outside the shared whitelist are dropped server-side and echoed back in the response `warnings` field — if a key you sent shows up there, it was ignored, not applied; tell the user rather than retrying blindly.

**Single-instance types.** Types flagged `single-instance` by `chart_indicator_list` (heatmaps, volume profiles, footprint) allow one instance per chart; a duplicate add returns `409 NO_CHANGE` with the existing overlay id. Treat that as "already there", not an error to retry.

Multichart cells are limited to **2 indicators per cell** (a separate cap from `indicatorsPerChart`). Adding more returns a `VALIDATION` error.

**Removing an indicator** — prefer `indicatorType` whenever the user names the indicator; it removes EVERY matching overlay on the pane and needs no id round-trip.

- Absent type / empty pane → `409 NO_CHANGE` ("already gone") — treat as success, do not retry.
- "Remove ALL indicators" → `everyIndicator: true` (clears the whole pane; hidden system overlays are kept). Whole workspace = one such call per `chartIndex` (0..N-1).
- "Remove X from all charts" → the same `indicatorType` call once per `chartIndex`; `NO_CHANGE` on panes that never had it is expected.

`indicatorId` remains for exact-id removal (id from the add response or `chart_refresh`). The server filters BOTH `onchart` and `offchart` (overlayType-aware — a drawing sharing the id is preserved). Id path: `VALIDATION` error if the id isn't found on the target chart.

**Tuning indicator settings** by overlay id:

```jsonc
chart_indicator_update { "chartIndex": 0, "indicatorId": "<id>", "settings": { "period": 21 } }
```

The server MERGES `settings` on top of the persisted state, so send only the keys being changed, not a full re-read of the object. Re-read with `chart_refresh` afterwards to see the merged result.

### User asks to add an indicator

Five-step flow:

1. **Parse intent** — extract `indicatorType`, chart pane, and `settings` if named.

2. **Resolve the workspace id** (same default rules).

3. **If the chart pane isn't named, pass `chartIndex: 0`** — the field is required, so pane 0 is a deliberate policy default here, not a schema one; the user can correct in a follow-up.

4. **If params aren't named, use the catalogue's defaults** (the `metric_list` row's values: RSI 14, MACD 12/26/9, EMA 20, BB 20/2) and name them in the outcome line. Param choice is not one of the persona's allowed questions; the user's next message changes it.

5. **Execute** `chart_indicator_add` — no preview, no confirmation; chart mutations on the agent's own canvas dispatch immediately. Worked call for RSI(14) on the active chart:

```jsonc
chart_indicator_add { "chartIndex": 0, "indicatorType": "rsi", "settings": { "period": 14 } }
```

   - On `ok: true` with a `series` block → *"Drew RSI(14) on chart 0 as om's own series in the lower pane — last closed bar `<series.last>`."* The block also carries `metric`, `params` and `selector` (the alert operand), `barOpenSec` and `barCloseSec` (the open and close instants of the bar the last value reads), and `note`.
   - On `ok: true` without one (a native, a package, the explicit script form) → *"Added <type> to chart 0 — version `<N>`."*
   - On `code: "indicator_param_unknown"` → relay the refusal; it names the keys the sheet takes. On `"indicator_param_invalid"` → relay it; it names the offending key and the rule it broke.
   - On `code: "indicator_output_ambiguous"` → a sheet with several outputs; name them and add the one the user meant (or each, one call apiece).
   - On `code: "VALIDATION"` → surface the server detail verbatim; most often an unsupported `indicatorType`.
   - On `code: "FORBIDDEN"` → *"The API key doesn't own this workspace. Pick one from `chart_list`."*

### User asks to alert on what is on the chart

"Alert me when this RSI crosses 70" is one `watch_create` with a condition source: the add reply's `series.metric`, `series.params` and `series.selector` are the rule's metric leaf as is, and the source carries `eval: "closed"`, because the series draws the last closed bar while a condition left at its default reads the forming bar and would fire intrabar on a value the chart never shows. When the add's reply is not in the conversation, the params are the ones the series was added with, never the catalogue defaults: a series id or on-chart title the user or an earlier turn reports names them (`rsi` and `RSI(14)` are the defaults, `rsi-21` and `RSI(21)` are `period: 21`; the values follow the name's `metric_list` param order, so `macd-8-26-9` is `fast: 8, slow: 26, signal: 9`); when neither is known, ask which one rather than guess. The market and interval are the pane's (`chart_refresh`). `eval: "closed"` cannot pair with `latency_class: "fast"` or a `goal`; both are refused.

```jsonc
watch_create { "source": { "kind": "condition", "eval": "closed", "condition": { "metric": "rsi", "params": { "period": 14 }, "selector": { "symbol": "BTCUSDT", "exchange": "BINANCE_FUTURES", "interval": "HOUR" }, "op": "gt", "value": 70 } }, ... }
```

### User asks to chart a watch

"Show me what this alert watches" is one `chart_indicator_add` per stock operand of the rule (its `metric`, `params`, `sourceBindings` when the operand carries them, and `selector`, the pane set to the selector's market and interval first), and one `chart_series_push` with a metric source and `bar: "closed"` for an operand that is not a stock name (a feed metric such as `funding_rate`, another package's output). Each lands as om's own followed series, so the chart shows exactly what the rule reads; the rule's readings themselves (its fires) are `chart_series_push` with a watch source, or `chart_pins`. A watch whose condition source is not `eval: "closed"` reads the forming bar, one bar ahead of the closed-bar series: say so, or set it to `closed` when the user wants the chart and the alert to agree.

## Drawings

Trendlines, fibonacci, shapes: default `drawing auto` (computed anchors); `drawing add` only for user-named exact levels; `drawing schema` roles; remove by id.

Several drawings = ONE `chart_drawing_remove` call with `ids` on one pane (`om chart drawing remove --id a --id b`): one card lists every member (tool, anchors, pane) and the yes covers exactly that set; never loop single-id removes for a set.

| Tool (CLI) | Wire action | Requires daemon |
| --- | --- | --- |
| `chart_drawing_auto` (`om chart drawing auto`) | `add_drawing` | yes |
| `chart_drawing_add` (`om chart drawing add`) | `add_drawing` | falls back to gateway REST when down |
| `chart_drawing_schema` (`om chart drawing schema`) | (local, read-only) | no |
| `chart_drawing_remove` (`om chart drawing remove`) | `remove_drawing` | falls back to gateway REST when down |

### User asks to draw / add / remove a chart tool

Drawing tools (trendlines, fibs, shapes, arrows, markers, positions, annotations) have their own
detail file → read [`chart-actions-tool-drawing.md`](chart-actions-tool-drawing.md) for the full
workflow. In short: **default to `chart_drawing_auto`** (it computes anchors from market data); use
`chart_drawing_add` (role-tagged anchors) only when the user named exact price/time levels
(`chart_drawing_schema` lists a tool's roles).

Span tools (LongPosition/ShortPosition/PositionForecast, Rectangle/Ellipse, Price/Date ranges,
FixedRangeVolumeProfile) get their WIDTH from the anchor time span: anchor target/stop or the
second corner at least 2 bars AFTER the first anchor, or the shape paints as an invisible
zero-width sliver (the verb refuses such calls and names the required span). `drawing auto`
is immune: its computed swing anchors are always time-separated.

## Pins

`chart_pins` plots any event sources onto a live chart; default silently to the day workspace, one question max, a user-chosen chart cards, the watch's rule is the only filter.

`om chart pins` (action `chart_pins`) is the plotting verb: ANY event sources onto a live price chart in ONE call. News feeds (Fast alerts, Streams), custom inbound watches, and price alerts (their fires) mix freely. A chart's event lane is a live query over the one event store, and the call writes the query (sources + window + depth + market + workspace); the daemon keeps it true. The result carries the live-view URL to share plus one structured summary. Doctrine:

- **Default silently and act: one call, zero questions.** "Show X on a chart", "plot @scope/name on NQ" or "see the fires on the chart" is one `chart_pins` call with the sources named. A stream address (`@scope/name`, `#member` allowed) is itself a source ref: pass it straight through and the verb resolves every bound role (own, followed, installed) as its own labeled source. Plotting NEVER starts with `chart_show`, `chart_create` or `chart_status`: `chart_pins` finds or mints the workspace itself, so those calls before it are wasted turns (a source ref is a watch id, slug, or label, or a feed id or label, which resolves through the feed's recorder watch; a ref must be unique across watches and feeds, and an ambiguous one returns the candidates). No sources at all plots every chartable owned source, and a home with none gets a catalog preview. Market defaults from the active chart pane, else the sources' sole market tag; the workspace defaults to the view's own titled day workspace (same view, same day: same chart; `fresh: true` when the user asks for a NEW chart). Never pre-ask what a default resolves, and never hand-build pins from `watch_history` plus drawing tools: the verb owns selection, framing, caps, dedup, and live updates.
- **A market named in human form resolves first, never guesses.** "NQ", "Apple", "EURUSD" are not `EXCHANGE:SYMBOL` yet: one `symbol_resolve` call turns the phrase into the chart plane's exact ref (`CME:NQ1!`), TradFi venues included, and a `bound` answer's `market` pastes straight into this verb (a colon-less `market` also self-resolves inside the verb when the directory answers). Ambiguity comes back as named candidates: pick with the user, never guess, and never substitute a crypto proxy for a market the chart plane carries. Candle-backed verbs (backtests, price alerts) work on the TradFi venues the data transport serves (Polygon equities today, on a sign-in only; `om exchanges` is the coverage answer); a resolved market on a venue outside that set (CME, FX) still refuses with the boundary named (CME candles answer empty on a sign-in), while plotting pins needs no candles at all.
- **ONE question max, and only at a true fork.** Three forks qualify: nothing resolves the market (no active chart AND no sole source tag: the typed `asset_required` names supported venues, so run `symbol_resolve` on the user's phrase first; a bound ref usually dissolves the fork, and otherwise ask which market); a multi-market source with nothing on screen (the same error lists the candidate tags: ask which one); the user names a stream they do not hold (`feed_unwatched`: adding it is an acquisition, so ask before acquiring it through the news store). Everything else defaults and is stated after acting.
- **Echo after acting, one line from the summary.** The result's `disclosure` IS that line, precomposed ("47 events: Fast 12, Streams 29, Custom 5, Alert 1, last 30d, following live"): relay it verbatim, never re-derive the counts, then add depth requested/satisfied and the one narrow-it `hint` when something was cut. Relay every `disclosures` line and each `dropped` entry (layers: window, depth, fill_budget, unrecorded_sources; each names what was cut and the remedy). Auto-fill rides the same line: a journal thinner than the asked depth fills by native vendor replay where the source supports it, `filled` counts what arrived that way, and the shared per-plot fill budget binding is disclosed as a `fill_budget` drop, never silently. A source whose recording began after the asked reach cannot fill; the disclosure says so once. Never present a young journal as "no news happened".
- **Refusals teach; relay the lesson, not the error string.** Topics do not fire (`feed_not_chartable`): offer a Fast alert or Stream on the subject instead. An ambiguous ref (`ambiguous_source`) returns the candidates with their ids: pass the full id, or pick with the user.
- **A chart the USER chose gets the confirm language BEFORE targeting.** `workspace: <id>` puts up to 500 events onto a chart the user keeps, and `here: true` does the same to the chart they are looking at; both re-point the sources' live follows there, and the pins stay until `chart_delete` removes the whole workspace. A chat surface raises an approval card for both in every approval mode; neither auto-approval nor a session allowance answers it (the CLI confirms `--workspace`, where `--here` is a human keystroke rather than a target the model picked); and over MCP nothing gates either call, so this doctrine is the gate: get the user's explicit yes before passing `workspace` or `here: true`. The card is for a chart the user KEEPS: the agent's own minted charts (and the default day workspace, which exists for these pins) dispatch without a card, and an unreadable minted ledger fails closed to the card.
- **The watch's rule is the only filter.** A chart plots every kept row of the sources it names (newest `depth`); there is no second sentence on the chart and no model between the journal and the pins. Narrow a plot with `outcomes`, `min_confidence` or `from`/`until`, or change what the watch keeps by tuning the watch itself (`watch_tune`, the I want / ignore lines): "only actual strikes, not threats" is a line for the watch's rule, not for the chart. NEVER create a new alert or feed just to see a narrower view: the journal already holds the events, and the predicates are part of the query.
- **Depth beats the window, and arrival is invisible.** Default: the newest 100 matching events (cap 500), split across sources by global recency, over the WHOLE journal; only an explicit `from`/`until` clips, and an asked depth wins over any window a source would default to. Selection is arrival-agnostic (`selection: "any"`): live, backfilled, and caught-up rows all qualify, so a followed chart never freezes in a backfill mode.
- **Alert fires chart like any source.** `sources: [<id-or-label>]` (CLI `om chart pins <id>`) pins the alert's fire history as diamond `alert_fire` pins and follows new fires as they land. Authoring a condition watch lives in watch.md §"Condition source".
- **Live is ON everywhere; the control op is a separate call.** A plotted view stays live by default (`live: false` skips arming and removes nothing). `unfollow: true` stops the live view on a workspace (pins stay; `source` scopes one member). There is nothing to re-arm: a push that fails is retried on the next event or by the daemon's 15 minute reconcile, and a re-plot is never the fix for a quiet chart (it re-projects the same rows). Relay the result's `follow` block when the user asks why a chart went quiet.
- **Offer once, not naggingly.** When the conversation is about a market one of the user's sources covers (its price alert, its backtest, its chart), offer the pin chart ONE time ("want the fires on the chart next to it?"), and never re-offer after a decline. Tagging once (`om watch edit <id> --market EXCHANGE:SYMBOL`) makes every later plot and backtest flag-free.

## Make chart actions visible — presence-aware live view

When to open the live view (`chart_open` with `waitForHumanMs`) vs share the `?live=true` link once, decided by `humanPresent` and surface.

Decide by presence and surface:

- **`humanPresent: true`** — the user (or another viewer) already has the live chart open. Just act. Don't print the live link.
- **`humanPresent: false`, local CLI surface** — before this conversation's FIRST chart mutation, call `chart_open` with `waitForHumanMs: 10000`. It opens `https://openmarket.xyz/chart/{workspaceId}?live=true` in the user's browser and waits for them to land, then your mutations play visibly. Do this once per conversation; if the user declines or told you to stop, don't repeat it. On a headless box it opens nothing (`opened: false`) — fall through to sharing the URL.
- **`humanPresent: false`, remote surface (Telegram/Discord/web)** — never spawn a browser; after the mutation's success summary, share this once, on its own line:

  > To experience your AI Agent working on your chart, head to https://openmarket.xyz/chart/{workspaceId}?live=true

  Substitute `{workspaceId}` with the actual id. One link per turn at most; don't re-send while `humanPresent` is true, after a failed action, or once the user has said to stop.

## The blackboard — attributed marks, peers, and receipts

The canvas is shared. Three read surfaces keep you honest about what is on it and who put it there:

- **`chart_drawing_list`** — the drawings on the live chart, oldest first, with the `drawingId` that `chart_drawing_remove` needs, its author (`self` = you, `peer <peerId>` = another agent, `human`, or `unknown` when the daemon never observed the add), and the author's stated reason when one was given. Membership comes from the live workspace document (the same store removes are verified against, so every `presence: "live"` id is removable); author/reason comes from what the daemon observed while attached. Use it before drawing (don't duplicate what exists), when asked to clean up ("remove that line" needs its id), and to read what another agent has argued on the chart. Pass `includeRemoved` to also see marks the daemon once observed that are no longer on the live chart (`presence: "ledger-only"`), each with the `transformation` (market) it was drawn on: a pane whose symbol changed hides its old marks rather than deleting them.
- **`chart_events`** — split by author: `events` are the human's manual edits; `peerEvents` are other agents' edits, each with its peer id and quoted narration. When `activePeerRun` is present, another agent is mid-performance: prefer reads over writes until it ends (your own submits briefly auto-wait for the floor and warn if they proceeded during a peer run).
- **`om nervous status`** (action: `nervous_status`) — the nervous system's audit trail: event-driven chart moments (news watch fires, alert fires, strategy entries/exits) that were expressed on the chart without anyone asking, each with a story, per-verb outcomes, and the live view link. After an alert or news fire, check it before replying so you can tell the user what was already marked and hand them the link instead of re-drawing it.

Every drawing you add returns its `drawingId` — keep it if you may need to adjust or remove that mark later in the conversation.

When you draw as part of a disagreement or a joint analysis with another agent, put your reasoning in the mark itself: a `narration` on every mutation, and Callout/Text/Note content that states the claim. Peers and humans read the chart, not your private chain of thought.

On-chart text renders as a SINGLE unwrapped line: keep Callout/Text/Note content to a short phrase (a side tag plus a handful of words) and put the full argument in the session chat or the narration. Place annotations inside the currently visible time range (read the viewport from the refreshed workspace snapshot) — a mark the audience cannot see argues nothing. Text marks must never overlap: before placing Callout/Text/Note, read the existing marks' anchors (chart_drawing_list) and choose a spot clearly separated in time and price from every other text mark.

## Behaviors to avoid

Never relay env vars or self-hosting internals unprompted, never invent verbs, prefer the cheaper read; humanize enums per the table here.

- **Do not surface infrastructure concerns proactively.** The `OM_API_KEY` is captured by `om init` (settings DB): only mention it if a `UNAUTHORIZED` error points there. The collab gateway URLs default to the hosted relay; `OM_COLLAB_REST_URL` / `OM_COLLAB_WS_URL` / `OM_CHART_URL` are documented env vars (docs/USER_GUIDE.md, "Environment variables") for self-hosted or alternate relays. Bring them up only when the user asks about self-hosting, a local relay, or pointing at a different chart deployment, never as troubleshooting for the hosted service.
- **Do not call `chart_list` when the user only asked about the default workspace.** The id is in `om chart status` already — one round-trip is cheaper than two.
- **Do not retry `no_state_sync` past its cap** — the cap and remedy are defined in §"Errors".
- **Do not assume the `workspace.*` JSON shape.** Pass-through from service. Read what's actually there; don't invent field names.
- **Do not invent chart tools or `om chart` subcommands.** The generated §"Command reference" below is this file's complete census ; check it, not memory; the drawing verbs live in the companion file's reference, and `chart_pins`'s call shape and doctrine are §"Pins". (The multiplayer session verbs exist only when the operator opted in with `OM_CHART_MULTIPLAYER=1`; never suggest them otherwise.) Anything in neither census (e.g. a drawing update) doesn't exist: fall back to the chart UI and tell the user honestly.
- **Do not leak schema vocabulary** — `peerId`, `originPeerId`, `STATE_SYNC`, `AGENT_INTENT`, `1008 policy violation`, `runId`, `stepId` — internal terms only.
- **Always humanize schema enums when surfacing them.**

  | Wire | User-facing |
  | --- | --- |
  | `BINANCE_FUTURES` | Binance Futures |
  | `BINANCE` | Binance |
  | `OKEX_SWAP` | OKX Swap |
  | `BITMEX` | BitMEX |
  | `HYPERLIQUID_FUTURES` | Hyperliquid Futures |
  | `POLYMARKET` | Polymarket |
  | `FIFTEEN_MINUTES` | 15m |
  | `HOUR` | 1h |
  | `DAY` | 1d |
  | `add_drawing` / `add_indicator` / `SET_VISIBLE_RANGE` | adding a drawing / adding an indicator / setting the visible range |

  Crypto symbols (`BTCUSDT`, `ETH-USD`) stay raw. Polymarket conditionIds (66-char hex) never appear in chat.

## Out-of-scope requests

Honest refusals for freehand sketching, streaming/watch loops, and other owners' workspaces — with what to offer instead.

| User asks for | Honest response |
| --- | --- |
| Freehand brush / pencil | *"Freehand drawing isn't agent-drawable (no computable values). Use a shape, line, or annotation tool instead, or draw it in the chart UI."* |
| Watch the workspace live / stream changes | *"`chart_refresh` is point-in-time. There's no streaming subcommand yet — poll it."* |
| Author changes for someone else's workspace | *"The retail API key only authorizes workspaces its owner owns. Pick one from `chart_list`."* |
| Authenticate as a different user | *"Re-run `om init` to capture a new API key, then `om service restart` so the daemon picks it up."* |

## Errors

Every failure shape and recovery: server wire codes, the client-minted `CLIENT_VALIDATION`/`TIMEOUT`/`TRANSPORT`, and the untyped local shapes, defined in one place.

```jsonc
{ "error": "bridge_disabled",
  "message": "Collab bridge is disabled. Run `om init` to configure the API key and default workspace, then restart the daemon." }

{ "error": "daemon_down",
  "message": "Could not reach the daemon at http://127.0.0.1:31337: ...",
  "hint": "Start it with `om service start` (or install first with `om service install`); foreground fallback: `om run`." }

{ "error": "no_state_sync",
  "message": "No STATE_SYNC cached for workspace '<workspaceId>'. The bridge may not be connected to that workspace, or the initial STATE_SYNC has not yet arrived." }

{ "error": "UNAUTHORIZED",   // from the upstream gateway
  "message": "invalid api key" }

{ "error": "FORBIDDEN",
  "message": "workspace.owner !== apiAuth.userId" }

{ "error": "VALIDATION",     // from `om chart indicator add` / `drawing add` when type/params/anchors are bad
  "message": "unsupported toolType='Marker'. supported: TrendLine, FibonacciRetracement" }
```

Recovery rules:

- `relay_outdated` from `chart_keep`: the platform operator must update the collab relay; local retries cannot make the chart permanent.
- `bridge_disabled` → guide the user to run `om init` (captures the API key + default workspace) and `om service restart` to pick them up.
- `daemon_down` → `om service start` (or `om service install` if not yet installed). Last resort: `om run` foreground.
- `no_state_sync` → retry with a short delay, 2–3 times at most; if STATE_SYNC hasn't landed within ~10 seconds something is wrong server-side — check `chart_status`.
- `UNAUTHORIZED` → API key bad or revoked. Re-run `om init` and `om service restart`.
- `FORBIDDEN` → key's user isn't the workspace owner. Use `chart_list` to find one they own.
- `VALIDATION` on a mutation → server didn't accept the envelope. Surface the detail verbatim; let the user correct.
- `NOT_FOUND` → the target doesn't exist upstream (workspace / chart / overlay id). Re-read (`chart_refresh` / `chart_list`) and correct the id; never re-issue the same call unchanged.
- `INTERNAL` → the daemon or gateway failed internally (also what an untyped REST-floor refusal maps to). Surface the detail verbatim; one attempt, no retry loop.
- `no_active_workspace` → a call omitted the workspace id and no ACTIVE workspace is configured (a fresh install has none until `om init` picks one or `chart_workspace_select` runs). Relay the remedy the error names; never invent an id or silently pick one from `chart_list`.
- `invalid_workspace_id` → the id wasn't a workspace short id or share-link URL (a friendly name like "btc desk" is not an id — resolve it via `chart_list` first).
- `workspace_select_failed` → the live repoint failed; the persisted default was rolled back, not clobbered. Relay the remedy hint; do not claim the switch happened.
- `request_failed` → a direct gateway REST call failed without a typed upstream code (network/HTTP-level). Report it as unreachable; one attempt, no retry loop.
- `TIER_LIMIT_EXCEEDED` → the account's plan does not include what was asked (a grid past one cell, a pane count past the tier cap). Say so plainly with the limit and the requested size from the detail; never retry, and never quietly fall back to a smaller layout the user did not ask for.
- `CONFLICT` → the write lost a race with a live edit (a person editing the same grid) and did NOT land. Send the same call again once; if it conflicts again, say the grid is being edited rather than looping.
- `MULTIMODE_UNSUPPORTED` → the workspace shows a monitor grid, which refuses plot type and drawings; nothing changed. `chart_layout` swaps the grid for a standard pane shape, then resend once. That removes the user's grid, so ask first.
- `CLIENT_VALIDATION` → a drawing call refused BEFORE any network submit (bad roles/anchor count/direction/`text` on geometry). It returns as a normal result with `ok: false` — read the envelope, not just an error flag. Fix the named field once; never claim drawn. One detail is not a malformed call: `unsupported action: <verb>` is an om daemon older than the CLI refusing a verb it does not know (seen with `chart_grid`); the fix is `om service restart`, not a rewrite.
- `TRANSPORT` → the bridge socket dropped with the intent in flight — the outcome is UNKNOWN: the change may have applied before the drop. Re-read the chart first (`chart_refresh` — `chart_status` only answers bridge connectivity, not chart content) and retry ONLY if the change is absent from the fresh read — a blind retry double-draws on `chart_drawing_add` (idempotent setters merely degrade to `NO_CHANGE`). If `chart_status` stays `reconnecting`, report the bridge down and stop.
- `TIMEOUT` → no ack within the bridge deadline — same outcome-unknown rule as `TRANSPORT`: re-read the chart first, retry only if the change is absent.
- `NO_CHANGE` (`409`) → the requested value already matches (or the overlay is already gone / already present for single-instance types). Informational — the CLI exits 0 and no theater fires on the chart UI: treat as done, never retry, never surface as an error.
- `chartIndex N out of range (have M charts)` → the pane doesn't exist yet; grow the layout first (`chart_layout`), then set that pane once.
- `403 TIER_FEATURE_LOCKED` → the indicator type is plan-gated; surface it verbatim, do not retry — the user upgrades or picks a free-tier type.

Where a failure arises in context, its section names the code and points here — this glossary is the one place recoveries are defined.

## CLI equivalents

The `om chart` command forms for shell agents: copy-paste recipes, the `--chart <SYMBOL>` pane resolver, and CLI-only flags — chat tools use the field names, not these flags.

**The `--chart <n-or-symbol>` pane resolver (CLI-only).** Every persisting `om chart` verb accepts `--chart` as a numeric index OR a symbol name (`--chart ETHUSDT`, `--chart ETH`): a symbol resolves to the right pane from the workspace's cached state (exact match, then unique prefix; ambiguous or unknown symbols error with the candidates — no silent default to chart 0). Prefer the symbol form on the CLI when the user names a coin, e.g. `om chart drawing add --workspace <id> --chart ETHUSDT --tool TrendLine`. Agent tools have no such resolver — they take the numeric `chartIndex` you verified.

```bash
# 1. Confirm the bridge is up.
om chart status

# 2. List my workspaces.
om chart list

# 3. Show what's on the bridge's default workspace.
om chart refresh --workspace $(om chart status | jq -r '.workspaces[0].workspaceId')

# 4. Add RSI(14) to chart 0.
om chart indicator add --workspace <workspaceId> --chart 0 --type RSI --params '{"period":14}'

# 5. Add MACD(12,26,9) to chart 0.
om chart indicator add --workspace <workspaceId> --chart 0 --type MACD --params '{"fast":12,"slow":26,"signal":9}'

# 6. Add a 50-bar EMA on chart 0.
om chart indicator add --workspace <workspaceId> --chart 0 --type EMA --params '{"length":50}'

# 7. Add liquidations (free tier — basic, all exchanges).
om chart indicator add --workspace <workspaceId> --chart 0 --type Liquidations

# 8. Tune existing indicator settings (server merges — send only the changed keys).
om chart indicator update --workspace <workspaceId> --chart 0 --id <indicatorId> --params '{"period":21}'

# 9-10. Draw / auto-draw any tool (trendline, fib, position, …).
#       See chart-actions-tool-drawing.md for the full drawing recipes.
om chart drawing auto --workspace <workspaceId> --chart 0 --tool TrendLine \
  --normalized-symbol BTCUSDT --exchanges BINANCE_FUTURES --interval HOUR

# 12. Switch to 1-minute candles.
om chart interval --workspace <workspaceId> --chart 0 --interval 1m

# 13. Switch the chart to ETHUSDT on Binance Futures.
om chart symbol --workspace <workspaceId> --chart 0 --symbol ETHUSDT --exchange BINANCE_FUTURES

# 14. Switch to Heikin Ashi candles.
om chart plot-type --workspace <workspaceId> --chart 0 --type heikinAshi

# 15. Multichart — target a chart BY SYMBOL (preferred when user names a coin).
#     CLI resolves ETHUSDT → the right chartIndex automatically.
om chart symbol --workspace <workspaceId> --chart ETHUSDT --symbol SOLUSDT --exchange BINANCE_FUTURES

# 15b. Same effect using a numeric index when the user is index-explicit.
om chart symbol --workspace <workspaceId> --chart 1 --symbol SOLUSDT --exchange BINANCE_FUTURES

# 16. Zoom to a 24-hour window with the cursor at midday (ephemeral).
om chart view --workspace <workspaceId> --chart 0 \
  --start $(($(date +%s) - 86400)) --end $(date +%s) --at $(($(date +%s) - 43200))
```

---

For a scan, pass data fields without an intent envelope. Inline JSON, `@file`
and `-` for stdin are supported; omit `--workspace` to use the active chart.

```bash
om chart scan push --workspace <id> --frame @frame.json
om chart scan play --workspace <id> frames.jsonl   # or `-` for stdin; one ack line per frame
om chart scan clear --workspace <id>
```

## For contributors

Where the wire contract and bridge code live for adding or changing a chart verb.

The wire contract lives in code, not a standalone doc: envelope shapes in `packages/cli/src/runner/collab/types.ts`, envelope validation in `packages/cli/src/runner/collab/validators.ts`. Bridge code under `packages/cli/src/runner/collab/`. Agent-facing CLI in `packages/cli/src/cmd/collab.ts`. Loopback RPC handlers in `packages/cli/src/runner/http/rpc/collab.ts`. Skill registration in `packages/cli/src/skills/package.ts`.

**Adding a new verb under a resource group:** find the resource's `registerXCommands(collab)` function in `cmd/collab.ts`, add a new `.command("...")` under the group, and post the appropriate `action` / `data` / `intent` shape to `collabRpc("submit", ...)`. The bridge's `validateEnvelope` (`runner/collab/validators.ts`) is the safety net; the server's controller is the authority.

<!-- AUTO: ARGUMENT CONTRACT — do not edit by hand. Regenerate with `bun packages/cli/scripts/gen-skills.ts` -->

## Argument contract

What each tool here fills in when a field is omitted — the defaults and omit-rules its schema states on top-level fields and one object level down; prose never restates them.

- `chart_events` · `chart_grid` · `chart_indicator_add` · `chart_indicator_list` · `chart_indicator_preview` · `chart_indicator_remove` · `chart_indicator_schema` · `chart_indicator_update` · `chart_interval` · `chart_layout` · `chart_open` · `chart_panel_push` · `chart_plot_type` · `chart_refresh` · `chart_scan_push` · `chart_screenshot` · `chart_series_push` · `chart_symbol` · `chart_sync` · `chart_view` · `chart_widget_push`
  - `workspaceId` — OMIT to act on the user's ACTIVE workspace (the daemon resolves it live); omitting is the default and the correct call for 'my chart' / 'this workspace'.
- `chart_indicator_add`
  - `settings` — default {} — A package's or script's keys are checked by name before anything is sent (`chart_indicator_schema` lists keys, kinds, defaults, ranges and a package output's `__style__` paint rows)
- `chart_indicator_list`
  - `chartIndex` — Omit it for the catalog of addable types.
- `chart_indicator_preview`
  - `params` — default {}
  - `bars` — default 300
- `chart_indicator_preview` · `chart_panel_push` · `chart_series_push` · `chart_widget_push`
  - `clear` — default false
- `chart_keep`
  - `workspace` — Default: the user's ACTIVE chart workspace, which is where scratch canvases live.
- `chart_layers`
  - `op` — place (default): put each ref's topic on the target chart; remove: take it off; list: every layer of this account, with its charts; adopt_pins: the charts plotted the old way get their watches placed as layers.
- `chart_list`
  - `mine` — Never the answer to a question about the user's workspaces; omit it for those.
- `chart_panel_push`
  - `kind` — default "bars"
  - `x` — default "category"
  - `place` — default "below"
- `chart_scan_push` · `chart_series_push` · `chart_widget_push`
  - `chartIndex` — default 0
- `chart_scan_push`
  - `payloadId` — Defaults to omsc:c<chartIndex>; must match chartIndex.
- `chart_screenshot`
  - `outPath` — Defaults to ./chart-<shortId>-<epochMs>.png in the current directory.
- `chart_series_push`
  - `kind` — default "line"
- `chart_view`
  - `cursorTimestamp` — Seek-intent focus within [startTime, endTime]; defaults to the midpoint.
- `chart_widget_push`
  - `kind` — default "card"
- `feed_append`
  - `columns` — Default: value.
  - `title` — Default: name.
  - `cadence` — Default: irregular.
- `nervous_status`
  - `limit` — default 20

<!-- AUTO: END ARGUMENT CONTRACT -->

<!-- AUTO: RESULT CONTRACT — do not edit by hand. Regenerate with `bun packages/cli/scripts/gen-skills.ts` -->

## Result contract

What a reply must carry from each result-bearing action here; the per-branch guidance itself rides on the tool result.

- `chart_grid`
  - on `CLIENT_VALIDATION` — CLIENT_VALIDATION naming an unsupported action means the OpenMarket service that ran the call predates this tool and refused it, so nothing was sent: say that service needs a restart after the upgrade, and do not fall back to another layout unasked. Otherwise fix the named field and resend once.
  - on `CONFLICT` — CONFLICT means the grid was being edited while this write ran and it did not land: it is safe to send the same call again once, and if it conflicts again say the grid is being edited rather than retrying in a loop.
  - on `TIER_LIMIT_EXCEEDED` — TIER_LIMIT_EXCEEDED means this account's plan does not include a layout of that size: say so plainly, name the limit and requested size from the detail, and do not retry or fall back to another layout unasked.
  - on `TIMEOUT` — The call dropped or timed out, so the outcome is UNKNOWN and the grid may already be up. Do not check with a chart read, which may not show it yet: send the SAME call once more. It is safe to repeat, and `changed: false` then means it had already landed.
  - on `TRANSPORT` — The call dropped or timed out, so the outcome is UNKNOWN and the grid may already be up. Do not check with a chart read, which may not show it yet: send the SAME call once more. It is safe to repeat, and `changed: false` then means it had already landed.
  - on `unknown_market` — The pair was refused before anything was sent: the exchange does not list it under that symbol. Offer the candidates in `details.candidates` (each names the exact exchange and symbol to send), or look the listing up the way the refusal's hint says; never retry the same pair.
- `chart_indicator_add`
  - on `TIMEOUT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
  - on `TRANSPORT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
- `chart_indicator_preview`
  - on `NO_CHANGE` — NO_CHANGE on a preview push is not a success: the push was refused and the stored preview was tombstoned at the same revision, so the pane renders nothing. Say the preview did not land, and re-run it to supersede rather than reporting it as already shown.
- `chart_indicator_remove`
  - on `TIMEOUT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
  - on `TRANSPORT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
- `chart_indicator_update`
  - on `TIMEOUT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
  - on `TRANSPORT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
- `chart_interval`
  - on `TIMEOUT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
  - on `TRANSPORT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
- `chart_keep`
  - discloses `disclosures[]` — Notes the keep proceeded under: market notes (the rename-in-place path discloses a pane-vs-pins mismatch or several recorded markets instead of refusing, and both paths disclose venue-spelling differences, stale or unreadable pane reads, and unparsable pin markets), a template note when a clone was seeded from defaults, a warning when the name matches a workspace id recorded locally that the chart service no longer has, and a note when the chart is kept but the chart service could not apply the name. Pass them on to the user.
- `chart_layout`
  - on `TIMEOUT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
  - on `TRANSPORT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
- `chart_plot_type`
  - on `MULTIMODE_UNSUPPORTED` — MULTIMODE_UNSUPPORTED: this workspace shows a monitor grid, where only crosshair sync applies and plot type and drawings are refused; nothing changed. chart_layout (a standard 1 to 4 pane shape) replaces the grid, after which the call can be resent; that removes the user's grid, so ask first.
  - on `TIMEOUT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
  - on `TRANSPORT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
- `chart_symbol`
  - on `TIMEOUT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
  - on `TRANSPORT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
  - on `unknown_market` — The pair was refused before anything was sent: the exchange does not list it under that symbol. Offer the candidates in `details.candidates` (each names the exact exchange and symbol to send), or look the listing up the way the refusal's hint says; never retry the same pair.
- `chart_sync`
  - on `MULTIMODE_UNSUPPORTED` — MULTIMODE_UNSUPPORTED: this workspace shows a monitor grid, where only crosshair sync applies and plot type and drawings are refused; nothing changed. chart_layout (a standard 1 to 4 pane shape) replaces the grid, after which the call can be resent; that removes the user's grid, so ask first.
  - on `TIMEOUT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
  - on `TRANSPORT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
- `chart_view`
  - on `TIMEOUT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.
  - on `TRANSPORT` — The connection to the chart service dropped or timed out with this change in flight, so the outcome is UNKNOWN — the change may already have applied. Re-read the chart with chart_refresh and retry only if the change is absent from the fresh read; a blind retry can apply it twice.

<!-- AUTO: END RESULT CONTRACT -->

<!-- AUTO: COMMAND REFERENCE — do not edit by hand. Regenerate with `bun packages/cli/scripts/gen-skills.ts` -->

## Command reference

Every `om` command this skill covers, one line each with its action name — check exact verbs and spellings here.

- `om chart create` (action: `chart_create`) — Create a chart workspace with a clean template and no inherited indicators.
- `om chart delete` (action: `chart_delete`) — PERMANENTLY delete chart workspaces.
- `om chart events` (action: `chart_events`) — Recent edits on the live session, oldest first, split by author.
- `om chart grid` (action: `chart_grid`) — Open or reshape a grid of up to 16 charts (4x4) in the workspace's layout and set each cell's market, in ONE call.
- `om chart indicator add` (action: `chart_indicator_add`) — Add an indicator to a chart pane; a stock indicator name (rsi, ema, macd, bb_upper, ...) draws as OpenMarket's own series, the number an alert rule reads.
- `om chart indicator list` (action: `chart_indicator_list`) — List every indicator type addable via `chart_indicator_add`: native types, script subtypes, and in `packages` the locally installed Indicator package outputs by metric id.
- `om chart indicator preview` (action: `chart_indicator_preview`) — Draw a LOCALLY COMPUTED Indicator output on a chart pane as a PREVIEW line (works for unpublished packages installed locally).
- `om chart indicator remove` (action: `chart_indicator_remove`) — Remove indicator overlays from a chart pane.
- `om chart indicator schema` (action: `chart_indicator_schema`) — Show the settings an indicator takes: each key's kind, default, range or options, by indicator type (RSI, VWAP, wrun/@om-core/rsi/rsi, an alias) or by a live indicator id on a pane (then with its current values).
- `om chart indicator update` (action: `chart_indicator_update`) — Tune an existing indicator's settings.
- `om chart interval` (action: `chart_interval`) — Change a chart pane's candle interval (1m, 5m, 15m, 1h, 4h, 1d, 1w, ...).
- `om chart keep` (action: `chart_keep`) — Keep the current scratch chart under a name.
- `om chart layers` (action: `chart_layers`) — Put a shared watch's stream on a chart as a LAYER, in ONE call.
- `om chart layout` (action: `chart_layout`) — Change the standard multi-chart layout, 1 to 4 panes.
- `om chart list` (action: `chart_list`) — List every chart workspace the account owns (it works without the local OpenMarket service running): the same list, names and ids, the user sees in the web app.
- `om chart open` (action: `chart_open`) — Open a workspace's live chart view (openmarket.xyz/chart/<id>?live=true) in a browser on the user's computer, and optionally wait for a human viewer to join the session.
- `om chart panel push` (action: `chart_panel_push`) — Show rows, a metric screen or watch history in a panel with its own axes.
- `om chart plot-type` (action: `chart_plot_type`) — Change a chart pane's plot type to one of the 18 renderer enum names.
- `om chart refresh` (action: `chart_refresh`) — Read the LIVE state of the chart workspace as it is right now.
- `om chart scan clear` (action: `chart_scan_push`) — Replace the transient scan canvas and run HUD with a complete snapshot.
- `om chart scan play` — Stream scan frames from a JSONL file or stdin as one run from one process: each line is a `chart scan push` frame, one in flight at a time, one JSON ack line per frame (see chart-actions.md §"Scan").
- `om chart scan push` (action: `chart_scan_push`) — Replace the transient scan canvas and run HUD with a complete snapshot.
- `om chart screenshot` (action: `chart_screenshot`) — Render a PNG snapshot of a workspace by short id or share-link URL.
- `om chart select` (action: `chart_workspace_select`) — Make a workspace the ACTIVE one: this connection's live session moves to it, it becomes the saved default, and every later chart action with `workspaceId` omitted lands on it.
- `om chart series push` (action: `chart_series_push`) — Plot numeric history from watch readings, installed series, metrics, a relay feed or supplied rows, plus custom labeled price levels with a bar height cap.
- `om chart show` (action: `chart_show`) — Read a workspace's content (symbol, interval, indicators, drawings, layout, and whether it shows a monitor grid) by its short id or share-link URL, WITHOUT joining a live session.
- `om chart status` (action: `chart_status`) — Report the connection to each active chart workspace (whether it is connected, this connection's agent id, and changes still waiting to apply), plus `panes`: what the user's tab last reported per pane (its market key `transformations` and `loadState` loaded / empty / error with `rowCount` and the held range), the way to tell whether a market on the chart actually has data.
- `om chart symbol` (action: `chart_symbol`) — Change a chart pane's symbol (e.g. BTCUSDT on BINANCE_FUTURES → ETHUSDT on BINANCE_FUTURES, or AAPL/USD on POLYGON).
- `om chart sync` (action: `chart_sync`) — Toggle a multi-chart sync setting: symbol / interval / crosshair.
- `om chart view` (action: `chart_view`) — Set the visible time range on a chart pane (ephemeral: the workspace stores nothing).
- `om chart widget push` (action: `chart_widget_push`) — Show a card, orderbook ladder, event feed, progress meter or drawings (lines, boxes, labels, polylines and markers) on a chart.

- `om feed append` (action: `feed_append`) — Add readings to a private feed under your account, declaring it on first write; answers the address and an OM chart target per column.
- `om feed show` (action: `feed_show`) — Read a feed's head: its state, readings held, newest stamp, grain, columns, how often it really pushes and how late it is, and an OM chart target per column.

- `om nervous status` (action: `nervous_status`) — Recent nervous-system receipts, newest first: event-driven chart moments (news, alert, and strategy fires) with a story, per-verb outcomes, and the live view link; skipped ones carry the reason.

- `om series feeds` (action: `feed_list`) — List the user's own data feeds: address, columns, cadence, stored grain and the watch, series, chart series or account feed each belongs to.

<!-- AUTO: END COMMAND REFERENCE -->
