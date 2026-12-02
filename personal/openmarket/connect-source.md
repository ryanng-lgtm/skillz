---
name: openmarket-connect-source
description: Turn a source the user owns or names (their inbox, their CI, a URL they point at, an internal webhook, a log pipe) into a first-class event feed through the daemon's inbound ingest door. Use when the information lives at the user's own place rather than in the world's public coverage ("watch my X", a URL plus watch intent, push/pipe/webhook/ingest language). Builds the watch and the glue, hands at most one paste, and is finished only when the first real event has arrived and classified; when the user wants followers, shares the watch and prints both doors (the local command and one relay mailbox link per named sender).
user-invocable: false
allowed-tools:
  - Bash(om *)
  - Bash(curl *)
  - Read
  - Write
  - AskUserQuestion
---

# Connected sources: the user's own places as feeds

Vendors carry the world's news. This skill carries everything else: information that lives at a place the user owns or names, delivered through the daemon's inbound ingest door into an ordinary event-watch, so classification, journals, delivery, charts, backtests, and shares all work exactly as they do for a vendor feed.

**The discriminator is one rule: does the information live at a place the user owns or names?** "Watch my IBKR emails" does (their inbox). "Watch our CI" does (their pipeline). "Watch this URL" does (a page they pointed at). "Watch TSLA" does not: that is the world's news, and it stays in the vendor lanes (`news.md`: an OpenFeed watch for a moment, a Topic for a subject, a Stream for a ready-made feed). Phrase cues ("watch my X", a URL plus watch intent, "pipe", "push", "webhook", "ingest") are hints only; test the discriminator, not the wording. Two traps the wording sets:

- **Possessives can lie.** "News about my portfolio companies" is world coverage OF things the user holds, not information AT a place they own, so it routes to the vendor lanes (one Topic per subject), not here.
- **A moment cue never overrides the place.** "Ping me the moment our CI goes red" is a connected source with an alerting goal, not a Fast alert: the vendor cannot see their pipeline, however alert-shaped the sentence is.

**Say the route back in one sentence before building anything.** ("Your inbox is the source here, so I will wire a mail rule into an inbound watch, not a news vendor.") A wrong lane must die in conversation, not in config.

Use this skill when:

- The user asks to watch, monitor, or be alerted on something of THEIRS: their emails, their CI or deploys, their server logs, their internal tools.
- The user names a specific URL, page, or endpoint and wants to know when it changes or posts.
- The user has something that can push (a webhook, a script, a forwarder) and wants it to land in a feed, on a chart, or in their pings.

## The spine every lane shares

One inbound watch is the destination for every lane. Create it first, with the goal distilled from the user's own sentence, because the goal IS the filter:

```bash
om watch create "CI failures" --inbound --goal "Fire on real CI failures on main. Do not fire on flaky reruns, scheduled jobs, or branch builds"
```

- `--inbound` means there is no vendor stream: the watch IS the endpoint. The create prints the door once: the `/ingest/v1/<watch>` endpoint plus a bearer token, shown exactly once (only its hash is stored). Losing or leaking the token has one answer, `om watch rotate-token <watch>`, and rotation is revocation.
- The default classifier (`llm_every_event`) judges every push against the goal under the watch's normal daily budgets, so a chatty source still yields a clean journal. `--classifier-mode accept_all` journals everything and is the user's explicit opt-out, same doctrine as `news.md`.
- Delivery, channels, muting, and noise tuning are ordinary watch mechanics (`watch.md`); find the saved feed with `om watch list`.
- Numbers alone (a sensor, a meter, a script's readings) take the rows door beside the event door, with no event, no classifier and no daily cap; anything to read or judge stays on the event door. Set them up per §"Stream your own numbers".

Then build the glue that feeds the door. Build everything you can reach yourself (the watch, the goal, the glue script, the test push); the user's hands are for the one thing only they can touch.

## Stream your own numbers

A sensor, a script or a price that posts numbers on a clock: declare the stream on the watch, hand one command, then chart it.

- From chat: `watch_kit` with the sentence, then the composer's handoff, which carries the create.
- Create the watch with `readings`: `cadence_s` (1, 5, 15, 30, 60 and up, 0 irregular) and its `columns` in order, each `{key, unit?, combine?}`. `om watch create "Meter" --inbound --cadence 5s --column temp:°C --column hum:%`.
- Hand one command from the result's `stream_setup`: `push_command` for a script on this machine (no token), or `token_command` run in a terminal, which prints the rows curl with the token once.
- A row is `[ts or null, v1, ...]` in declared order; `columns` may be left out.
- From chat: `reading_push` with `watch` and `rows`; never `event_push` for numbers.
- Stored grain: the coarser of the cadence and the plan (Free 1h, Plus 1m, Pro and Business 1s on 10 or 50 feeds). `stored` says when the plan is coarser; an open chart shows every push live on any plan.
- Columns named `open`, `high`, `low`, `close`, `volume` take first, max, min, last, sum by name; other columns take `last` unless they name a rule.
- An edit with new columns starts a new feed version, earlier rows keep theirs; a unit, rule or cadence updates in place. `stream_setup.change` says which.
- Chart it from `stream_setup.layout`: the `next` steps add each pane through `chart_indicator_add` (chart-actions.md §"Own data"). Three or more columns: write the layout at create (watch.md §"Feed layout"). OHLC columns draw as `plot: "candles"`, `fold: "ohlc"`, open, high, low, close, volume in that order.

## The six lanes

One inbound watch, six ways to feed it, and the same share branch at the end of each; pick by where the information lives and who can reach the daemon.

1. **Vendor-covered.** Check before building: a named PUBLIC place a vendor already carries (government releases, agency feeds, big public accounts) is a vendor feed wearing a URL. `om news catalog` and a follow/add beat any glue, and the result is maintained by someone else. Glue for a covered source is waste; route it back to `news.md`. Share it: the vendor's coverage is theirs; what the user shares is a watch of their own that reads it (§"Share it").
2. **Public poller.** A public page or endpoint no vendor carries: first check the declared poller below (a well-formed RSS, Atom, or JSON feed needs no glue at all); otherwise write the poller yourself (a few lines that fetch, diff against the last seen marker, and push only what is new via `om event push <watch> --text ...`), and put it on a cadence with the machine's own scheduler (cron, a launchd or systemd timer) on a box that can reach both the page and the daemon. Pass `occurred_at` and a stable `id` per item so retries dedupe and history lands in source-time order. Share it: the poller stays on the user's box and pushes through the local door, so every accepted row carries `push` and reaches followers (§"Share it").
3. **Webhook, one paste.** The source can already POST (CI systems, internal scanners, SaaS webhook settings): the door IS the webhook target. Hand one paste for their settings page: the endpoint URL and the `Authorization: Bearer <token>` header, complete, nothing to assemble. Share it: the sender keeps posting to the same door; followers receive what the goal accepts (§"Share it").
4. **Email rule.** The information arrives in their inbox: hand one paste for their mail provider's rule or script box that turns a matching message into a door POST (subject or sender filter, body as `text`). A provider that can only forward, never POST, gets local glue below (a small fetcher on the user's side of the mailbox) instead of a rule. Share it: the rule keeps firing into the door; the share forwards the accepted rows, never the mail (§"Share it").
5. **Local glue.** Anything already on their machine (a log, a folder, a process, a pipe): a few lines that tail or scan and push. Local glue needs no token at all: `om event push` authenticates as the operator, and with the daemon down an `accept_all` push is still written through the same store path. Share it: local glue is the owner's door, so its rows carry `push` and reach followers with nothing further to switch on (§"Share it").
6. **Relay mailbox.** The sender runs on someone else's servers and can never reach this Mac (TradingView alerts, Zapier, a GitHub Action, an email bridge): the relay holds a mailbox for the watch, one private link per named sender, and the daemon collects the mail (§"The relay mailbox"). Needs the share first, because the mailbox is a door on the shared topic. Share it: a new sender starts off; switch its forwarding on, or a share whose every named sender is off refuses (§"Share it").

## Share it: the branch at the end of every lane

Every lane ends with the same offer once the first event arrived; read this when the user wants followers for a connected source.

Share the watch from one card, `watch_share` (`om watch share <ref>`), with three choices the user makes in prose: `share_mode: "fires_only"` (`--fires-only`; the manifest plus the signed fire history ships, and the recipe, the script, the glue and the sources never do, so a private signal stays private; the default `recipe` mode ships the inbound recipe as a template the installer connects their own sender to), the `door` (`public`, `knock` or `private`; `--door <policy>`), and the price when they want one (`pricing` with `price_usd`; `--price 5` or `--price 20/month`; the seller rules and what each share mode can carry: `marketplace.md §"Paid listings"`). `dry_run: true` shows the card first; the yes publishes and mints the topic.

Then print both doors, complete: the local command, `om event push <ref> --text "..."` (the operator's own door; from a shell on this Mac it needs no token, and a script on another box uses the `/ingest/v1/<ref>` endpoint with the bearer token the create printed), and one mailbox link per sender the user named, `om watch relay-door <ref> --sender <name>` (each printed exactly once). What forwards: a row through the local door carries `push` and reaches followers (the implicit sender `local`, always forwarding, never a link); mailbox mail reaches them only from a sender that is named and switched on (`om watch senders <ref>`; a new name starts off); a share whose every named sender is off refuses with the exact `om watch senders <ref> --forward on <sender>` that fixes it, so switch one on, or push once through the local door, before the card. `om relay trace @scope/name` (`relay_trace`) is then the creator's own view of the topic: head, followers, last fire. Followers cannot tell a cron push from a TradingView alert: every fire arrives signed by this daemon and numbered.

## The declared poller: lane 2 without the glue

When the public place is already a well-formed feed (RSS, Atom, or a JSON list of records), do not write lane-2 glue: declare the feed on the watch itself and the daemon's own fixed fetcher polls it. Create the watch with a `poller` source instead of `--inbound`:

```json
{ "adapter": "poller", "stream_ref": { "adapter": "poller", "channel": "feed",
  "extra": { "url": "https://example.com/releases.atom", "format": "atom", "every_sec": "900" } } }
```

- `format` is one of `rss`, `atom`, `json`; `every_sec` is the cadence, an integer from 60 to 86400. When the feed's field names are nonstandard, add a field map: `title_key`, `time_key`, `id_key`, `body_key`, `items_key` (element names for RSS and Atom, dot paths into the document for JSON, for example `items_key: "data.rows"`).
- The poller emits only ids it has not seen. To catch a known item changing in place (a trial's status), list several comma-separated paths in `id_key`, one of them a field that changes on every update such as a revision timestamp (`id_key: "id,updated_at"`): each new combination is a new item. A status-only composite catches states the item has not had before, never A to B to A. An item missing a component keeps its link, else a content hash, as its id.
- No script exists and none travels: a shared or installed pack that carries this source is run by the SAME fixed fetcher on every installer's daemon, which is why the consent card says it "fetches from your machine". Pass `occurred_at`-style timestamps through `time_key` so items land in source-time order; items older than the live window (six hours, or twice the cadence if longer) journal quietly as catch-up instead of pinging.
- The fetcher is deliberately narrow, and the limits route for you: https only, private and link-local hosts refused on every poll and every redirect, no cookies and no auth headers ever (sec.gov hosts get SEC's declared user agent), one document per poll capped at 2 MiB. A feed behind a login is not a public source (lane 4 or 5); a page that is not one of the three formats needs lane-2 glue, because the declared poller never scrapes HTML.
- First open sweeps the feed's current items silently so a fresh watch does not ping on the backlog; history enters on request via `om watch backfill`.

## The relay mailbox: lane 6 for senders that cannot reach the Mac

Lane 6 in full: one private link per named sender, forwarding per sender, rotation, and what the relay holds; read this for TradingView, Zapier or any sender off the user's box.

TradingView alerts, Zapier, a GitHub Action and an email bridge POST from someone else's servers, so they can never reach a laptop's loopback door; the relay holds a mailbox for the watch instead, one private link per named sender, and the daemon collects the mail.

```bash
om watch relay-door ci-failures --sender tradingview
```

- The link prints exactly once (only its hash is stored at the relay); paste it into the sender's webhook box. Re-running the verb rotates: the old link stops accepting mail the instant the new hash lands, and the sender is re-keyed by hand. Rotation is normally per sender: replace only that sender's link. Read `rotates_every_sender` in the result; only when it is true does this relay require replacing every sender's link. Rotation is revocation; a leaked link is junk on this one watch until rotated, never a key, an account or another watch. A link minted without `--sender` is a link for nobody: its mail is journaled and never forwards.
- One name per sender, one line per sender. `om watch senders <ref>` (`watch_senders`) lists the implicit `local` sender (the owner's own pushes through the local door, always forwarding, never a link) and each named sender with whether it forwards, whether it holds the live link, its last push and its 7-day count; `om watch senders <ref> --forward on|off <sender>` flips one switch. A new name starts off. Mail from a link nobody named, or from a sender switched off, is judged and kept locally and never reaches followers, so a leaked link cannot publish under the creator's name. A sender name is lowercase letters, digits, `-` and `_`, at most 32 characters, the way its dashboard spells it (`tradingview`, `zapier`, `github`); `local` is reserved.
- The body is the same JSON the local door takes (`text` required, unknown keys refused, 64KB cap). TradingView interpolates its placeholders before sending, so a complete paste is `{"text": "{{ticker}} crossed {{close}}", "kind": "tradingview", "market": "{{ticker}}"}`. A row arrives stamped `inbound` with the sender's name, which is what `watch_history` and the ai steps see.
- The relay only holds mail (about 30 messages per minute per mailbox, kept up to 72 hours). The daemon collects it on the stream drain cadence, judges each message against the watch's goal under the normal budgets, and only then signs and forwards. A malformed message is skipped and counted, never forwarded and never wedging the queue.
- Requires the watch to be shared live over a topic first: an unshared or room-shared watch is refused with the exact share command to run. A relay that does not offer mailbox doors answers with a typed hint; the share itself is unaffected.
- Verification is unchanged: fire a test alert at the sender, then read the row back (`om watch history <ref>`, `watch_history`) after the next collect pass and say what the classifier did with it.

Use the mailbox only for senders that cannot reach the daemon. A source on the user's own machine or network takes lanes 2 through 5: the local door is judged immediately, needs no share, and holds nothing at a third party.

## The one-paste contract

Hand at most ONE paste, and only when the source sits behind the user's own account (their CI's webhook settings, their mail provider's rule box): places only they can touch. The paste block is complete and final: destination, header, body shape, all filled in. The token appears exactly once, inside that paste block, and is never repeated in a later message (only its hash is stored, so there is nothing to reprint; a lost token is a rotate, not a search). If the plan needs a second paste, the lane is wrong: go back one step and pick again.

## Verified means the first event arrived

The word "configured" is banned as an endpoint. Nothing here is done because it is set up; it is done when the first real event arrived and classified as intended, and completion is reported as exactly that: "first event arrived, classified irrelevant, as intended." Wait for the first natural event when the cadence makes that reasonable; otherwise send a test push yourself (`om event push <watch> --text "test: ..."`), read it back (`om watch history <watch>`, `watch_history`), and say what the classifier did with it. A test event the goal rejects as `irrelevant` is the filter PASSING, not the pipe failing; say it that way.

## Failure modes, named out loud

- **The source cannot reach the daemon port.** The door lives on the daemon's HTTP bind, loopback by default: a CI webhook aimed at a laptop's localhost will simply never arrive. A remote sender needs a reachable door: the always-on VPS install, an SSH tunnel (`ssh -L`), or a TLS-terminating proxy in front of the daemon. Never a bare non-loopback bind: that sends the bearer token in cleartext.
- **No event within the expected cadence.** Recheck the glue, not the watch: is the poller actually running, did the rule match anything, what status did the sender log? 401 is the token (rotate and re-key the sender), 409 is a paused watch (`om watch resume`), 422 is a missing or oversized `text`.
- **The daily ingest cap.** Accepted pushes are bounded per watch per UTC day (default 2000, `--ingest-daily-cap`); past it the door answers 429 with `retry_at`. A source that hits it needs the cap raised, the glue made choosier, or its numbers moved to the rows door, which spends none; duplicates never spend the cap.
- **Daemon down.** `om status`, then `om service start` (or `om service install` if none exists): fires only flow while the daemon runs, and saying so beats letting the user wait on pings that cannot arrive.
