---
name: openmarket-indicators
description: Build a custom sandboxed Indicator package from a plain description — `wrun_author` → `wrun_build` → preview → publish — with the metadata dialect, input pins, bindable odds inputs and chart styling an author must get right. Use this skill when the user asks for an indicator to be built, styled, or its metadata written; installing, mounting, binding, repointing or removing an Indicator package is the marketplace skill.
user-invocable: false
allowed-tools:
  - Bash(om *)
  - AskUserQuestion
---

# om indicator

Build a custom sandboxed indicator when no built-in metric or installable package covers the request.

### Guardrails

- A rule over stock indicators is a condition or a strategy, never a new Indicator: a level, a crossing or a band over `ema`, `rsi`, `macd` and the rest is a condition source (`watch.md §"Condition source"`), and a standing position, a target, a regime or an accumulation is a sizer mode or kind; pick the style in `strategy.md` first.
- Search with `package_search` before building; propose an existing match. If none fits, author and offer `package_publish` (`marketplace.md §"Rules"`).
- A draft named in this conversation is authorized for author, build, local install and preview. Return receipts; registry installs and publishing retain their approval gates.
- `@local` is reserved; publish under the user's own scope (§"The authoring loop").
- Use generated `p_<param>()`, `in_<input>()`, `out_<output>(value)` and `emitRow()`. Raw positional literals fail scaffold builds (§"The authoring loop"). Feed pins require `symbol` AND `exchange`; coarser `interval` pins align at candle close (§"Input pins").
- Publishing: `package_publish` with `dry_run=true` first, then publish only on the user's explicit go, through the chat approval card or `yes=true` over MCP (`marketplace.md §"Publishing and deleting"`).

### Routing

Build: §"The authoring loop" · sheet: §"Metadata dialect" · source declarations: §"Source-declared indicators (code-first)" · reference markets: §"Input pins" · per-use markets: §"Bindable odds inputs" · plot styles: §"Chart placement and styling" · frames, profiles, panels, HUDs and watch series: §"Snapshots, panels and pane placement" · a package that trades: §"A package that trades". Install: `marketplace.md §"Rules"` · mount, bind, repoint, list, remove: `marketplace.md §"Indicator packages"`.

| Ask | Call | Disclose |
| --- | --- | --- |
| Build an indicator | `wrun_author` → `wrun_build` | edit the scaffold through generated accessors and `./sdk/ta`; fix warnings before building |
| Style a plot | `wrun_author` | declare styles in metadata or source declarations (§"Chart placement and styling") |
| Reuse across Polymarket markets | `wrun_author`, `binding: "required"` | supply the market per use |

## The authoring loop
Build a sandboxed indicator from a description: `wrun_author` (scaffold, edit via accessors) → `wrun_build` (local install, no ask) → preview → publish on the user's go.

**The shape.** A scaffold workspace is `wrun/metadata.json` (what the module reads and writes) plus `src/indicator.ts` (the math) on top of two SDK layers `om wrun` maintains for you: `src/gen/{params,inputs,outputs}.ts`, GENERATED from the metadata on every `wrun_author` call and again before every build, one accessor per metadata name (`p_<param>(): f64` for `init`, `in_<input>(): f64` for `state`, `out_<output>(value: f64)` plus `emitRow()` for `finalize`); and `src/sdk/ta.ts`, stateful TA classes (`Sma`, `Ema`, `Stdev`, `Zscore`, `Rsi` (Wilder), `Roc`: `new X(period)`, `.update(x): f64` once per bar, NaN until warm, `.reset()`; `Cross.update(a, b): i32` is +1 when a crosses above b, -1 below, 0 otherwise). An Indicator is ONE file for now: helper functions, classes and constants go in `src/indicator.ts` too, and `wrun_build` refuses a workspace holding any other author file under `src/` (`wrun_single_file_only`, naming each file to move in). The `sma` template, verbatim (what a scaffold call returns; edit this shape):

```typescript
import { in_close } from "./gen/inputs";
import { emitRow, out_sma } from "./gen/outputs";
import { p_period } from "./gen/params";
import { Sma } from "./sdk/ta";

let sma = new Sma(20);
let value: f64 = NaN;

export function init(): void {
  sma = new Sma(i32(p_period()));
}

export function state(): i32 {
  value = sma.update(in_close());
  return isNaN(value) ? 0 : 1;
}

export function finalize(): void {
  out_sma(value);
  emitRow();
}

export function reset(): void {
  sma.reset();
  value = NaN;
}
```

A metadata name becomes its accessor by lowercasing and collapsing every run outside `[a-z0-9_]` to `_` (param `fast.len` → `p_fast_len()`, input `BTC-Close` → `in_btc_close()`, output `sma` → `out_sma(value)`); two names that escape identically are refused, duplicate param names are refused, and a style-only param (`style: {...}`) gets no accessor because it never reaches the module. Editing metadata moves the SLOT inside the accessor while your source keeps the NAME, so reordering params or inputs never changes what the module computes; a RENAMED entry renames its accessor, so rename it in the source too (the compiler names the missing import).

**Kit modules.** `src/sdk/ta.ts` has ten siblings, every scaffold ships them, and the compiler reads a module only when the source imports it. Same shape as the TA classes (construct in `init()`, `update()` once per bar, `reset()` from `reset()`), no allocation per bar, `f64` everywhere with NaN for nothing:

- `./sdk/fmt`: `TextBuilder`, the allocation-free line builder the generated `sb_*` calls write into; `price`, `pct`, `signed`, `compact`, `time`, `duration`, and `mask` (`sb_mask(x, "#.##")`: Pine's `str.tostring(x, mask)` as TradingView spells it).
- `./sdk/clock`: `Clock` (hour, weekday, day/week/month keys, is-new-period, bar index, inferred interval, named zones with DST; name the zone, `new Clock("UTC")` included) and `Session` (`"HHMM-HHMM"` in a zone on listed weekdays, Sunday = 0); a day with several windows (`"0900-1200,1300-1600"`) is `Sessions`, `window()` naming the one the bar is in.
- `./sdk/resample`: a higher timeframe from the chart's own bars, the built-ins' Timeframe semantics: `Resampler(tf.*, waitForClose)` fed `update(t, trade_date, o, h, l, c, v)` per bar (5m..4h rolling epoch keys, 1D/1W on `time.trade_date`; `closed()`, `last`, `forming`, `confirmed()`, `refused()`), `ClosedWindow` (push on `closed()`, `mean`/`wma`/`stdev`/`highest`/`lowest`/`sum`/`vwma`/`back` with the forming value as `x, withX`), `Smoothed("ema" | "rma", p)` (`commit`, `value`, `peek`). `refused()` blanks nothing: write NaN to every output while it is true. A higher-timeframe value of any TA class, with a live last bar: `Htf(tf.HOUR, new Ema(20), new Ema(20))` (`waitForClose` false adds the forming candle), `HtfHlc` for a class fed high, low and close (`Atr`, `Stoch`); `Stepped(main, scratch)` is the same commit-and-peek on the chart's own bars.
- `./sdk/color`: `ink.*` packed colors, `fromHex`, `alpha`, `mix`, `fromGradient` (Pine's `color.from_gradient`, alpha-weighted as TradingView blends), `lighten`, `darken` for drawing handles; `fromPacked(p_<name>())` reads a `param.color` into such a colour (never `i32(p_<name>())`, which paints purple or cyan); `ColorScale`, `Thresholds` for a `color_by` bucket.
- `./sdk/ta-plus`: 26 textbook indicators the catalog lacks (`Dema`, `Tema`, `Zlema`, `Trix`, `Kama`, `Ultimate`, `Vortex`, `Aroon`, `Choppiness`, `AccDist`, `Nvi`, `Pvi`, `Pvt`, ...).
- `./sdk/stats`: `stats.*` list math over a `StaticArray<f64>` (`mean`, `stdev`, `slope`, `correlation`, `median`, `percentile`, ...), `History` (`x[n]`: `push` first in `onBar()`, then `ago(n)`), `List` (Pine's `array` with its capacity fixed in `init()`: `push` refuses when full, `pushEvict` drops and returns the oldest, `pop`, `shift`, `unshift`, `get`/`set`/`insert`/`remove` with a negative index counting from the end, `sort`, `sum`/`mean`/`min`/`max`/`stdev`), `HandleRing` (the newest N drawing ids; `push(id)` returns the oldest id to delete, or -1) and `roundTo(x, decimals)` (halves away from zero, Pine's `math.round(x, n)`). For a class of your own, Pine's `array<UDT>` is `Pool<T>` (objects built once, `add()` recycles) and `x[n]` is `HistoryOf<T>` (`record()` once per bar, then `ago(n)`); the newest N drawings of one kind are `HandlePool<LineHandle>` (Pine's `max_lines_count`); Pine's `map<float, float>` is `FixedMap`, `matrix<float>` is `Matrix`. Compare two computed prices with `approxEq`, `approxGt`, `approxLt`, `approxGe`, `approxLe` or `withinTol` (Pine's 1e-10 slack), never `==`.
- `./sdk/orderflow`: `delta`, `deltaPct`, `Cvd`, `VolumeProfile` (POC, value area), `BookImbalance`, `Absorption`, `LiquidationBurst`.
- `./sdk/levels`: `PeriodLevels`, `SessionLevels`, `PivotPoints` (standard, fibonacci, camarilla, woodie), `roundLevels`, `SupportResistance`. `PeriodLevels` folds the chart's own bars, so its first period is the part the chart loaded (250 bars at first, under three days on 15m): a previous day or week level reads a pinned input (`{ interval: "1d" }` or `"1w"`), a month a `Periods` over a `candles.cells` input on `"1d"`, whose candles the host fetches.
- `./sdk/structure`: `Swings`, `MarketStructure` (BOS, CHoCH), `FairValueGaps`, `OrderBlocks`, `Divergence`, `candles.*` predicates.
- `./sdk/options`: `OptionsChain(maxStrikes)` loads an `options_chain` block on the live bar (`load(cells, count, nowMs, spot, nearest, windowPct)`: expiries after `nowMs`, the `nearest` soonest, strikes within `windowPct` of spot) and answers per strike `strike`, `callOi`/`putOi`, `callGex`/`putGex`/`netGex`, and for the chain `totalCallGex`/`totalPutGex`/`totalNetGex`, `zeroGamma`, `callWall`, `putWall`, `maxPain`, `putCallRatio`, the Strike Matrix template's math; `OPTIONS_TUPLE` (10) is the row width. Pine has no counterpart.

The public reference is `docs/indicators/functions/` (text-formatting, time-and-sessions-kit, colors-kit, extra-indicators, order-flow-kit, levels-kit, market-structure-kit, options-kit), one worked sample per class.

A kit class carries earlier bars, so a file holding one recomputes its whole history on every pan-back; math that needs nothing from earlier bars can stay per bar (values in `onBar()` locals, module values set only in `onStart()`), and once the compile proves it a pan-back computes only the new bars (the per-bar rule closes §"Source-declared indicators (code-first)").

The loop:

1. **`wrun_author`**: pick the closest `template`, then write the AssemblyScript `source` (and `metadata` if the inputs/outputs/params differ from the template). Write the file with `onBar()`: declarations at the top, no import lines (the build adds them), optional `function onStart(): void` (once before the first bar, params through `p_<param>()`), required `function onBar(): void` (once per bar: the chart's own candle through `bar.close()` and friends, declared feeds through `in_<input>()`, every value through `out_<output>(value)`, no `emitRow()`; an unwritten output is NaN and draws nothing). The four-function form (`export function init(): void`, `state(): i32` returning 1 when a row is ready, `finalize(): void` writing outputs then `emitRow()` LAST, `reset(): void`, with explicit import lines) is still accepted unchanged; ALL persistent state lives in module-level variables (`reset` clears them and calls `.reset()` on every TA object). WORKFLOW: call `wrun_author` once with just `name` + `template` and READ the returned `source`, then EDIT that shape rather than writing from memory. The tool lints submitted source at the write step and returns the deviations as `warnings`; fix every warning before building (the build's seven wrong-number warnings: §"Bar facts, choices, logs and warnings"). This is local scratch work, no approval needed. Two failure modes to know by name:
   - Redesigned signatures (`init(args: Array<f64>)`, `state(state, inputs)`, a `finalize` that returns the value) DO compile under asc; nothing stops them until the build's static ABI check refuses the module (`WRUN export 'init' has signature (i32) -> void; the wrun-1 contract requires init() -> void`). `wrun_author` already warns at the write step (`'init' must take NO parameters (found 'args: Array<f64>')`), so a warning-free author is the cheap fix.
   - Raw positional slot literals (`getFloat(0)`, `getInt(0)`, `wrun_arg_f64(0)`, `wrun_arg_i32(0)`, `setOutput(0, ...)`, `wrun_output_f64(0, ...)`) are refused BEFORE the compiler runs, because slots silently rebind when metadata params/inputs/outputs change: `wrun_author` warns `wrun_build will fail: src/indicator.ts:<line> uses positional getFloat(0); use in_close() from ./gen/inputs in state() or p_period() from ./gen/params in init()`, and `wrun_build` throws `scaffold build blocked: raw positional slot literals silently rebind when metadata params/inputs/outputs change` with one such line per finding. Variable indexes stay legal and comments are ignored; `src/sdk/sdk.ts` (the raw `getFloat`/`setOutput` wrappers) exists for variable-index access only.
2. **`wrun_build`**: compile it. On a compile error it throws with the diagnostics: read them, rewrite via `wrun_author`, build again. Iterate until it builds. A successful build regenerates `src/gen`, runs the local AssemblyScript build (the CLI receipt prints `Compiler: assemblyscript (bun run build)`), checks the module statically against the wrun-1 export ABI, ALSO installs the draft locally, and returns the receipt (`installed.path`, `installed.removeCommand`, `metrics`, any `warnings`): the user commissioned this draft by name, so that commission IS the consent (do not ask again); state the receipt (installed path + `om wrun remove <package>` as the undo) instead of asking. `package_install` is NOT part of this loop: it is for REGISTRY packages, where someone else's code enters the user's daemon, and there the ask stays. Opaque builds (`om wrun build --wasm <module.wasm>` or `--compile-command`, CLI-only) skip the accessor lint, so their receipt carries `positionalAbi: true` (text: `ABI: positional (metadata order binds params and inputs)`): params and inputs bind by metadata POSITION, so never reorder the metadata entries of such a package; scaffold builds are name-attached and omit the flag.
3. **Preview**: straight after a green build, `metric_get` the new `wrun/...` metric on a symbol so the user sees a real value; `metric_series` (same selector, `bars` 1..500, default 30) when they want to see it MOVE, one `[barOpenSec, value]` pair per bar (CLI `om metric series` renders a sparkline; metrics.md §"Series"); and `chart_indicator_preview` draws the draft on their chart (no publish needed; `plot: "line"` outputs only, one output per preview).
4. **Publish**: `package_publish` the same `packageDir` once the user approves. The human always approves publishing. Before publishing, AUTHOR UNDER A PUBLISHABLE SCOPE: `@local` is reserved and the registry rejects it; re-author the same source/metadata under the user's own scope (their account scope, e.g. `@om-core` if they own it) so the publish can succeed. Publish is also what unlocks hosted charting (bindable packages excepted, §"Bindable odds inputs"): `chart_indicator_add` mounts registry packages only (`marketplace.md §"Indicator packages"`); the local preview never needs it.

Keep inputs to declared SDK sources; `series` inputs read a published feed by its address (`series.value` with `ref`) and, on the daemon, watch values or installed series snapshots (§"Snapshots, panels and pane placement"). The module has no network of its own. Every `inputSources` pin is fixed at authoring time and no pin is user-configurable after install (repointing a PINNED odds input is `om wrun source set` on the authoring workspace followed by a rebuild; a code-first workspace edits the `input(...)` declaration instead; the consumer-side write-up is `marketplace.md §"Indicator packages"`). Before publish, a wrong pin is fixed in the normal loop (re-author, rebuild, reinstall the preview); after publish it can only be fixed by publishing a bumped version.


<!-- AUTO: CODE-FIRST AUTHORING - do not edit by hand; source: docs/indicators-internal/code-first-grammar.md; regenerate with `bun packages/cli/scripts/gen-indicator-docs.ts` -->

## Source-declared indicators (code-first)
Declarations in the source, sheet derived at build: the grammar, the refusals, and the wrun-2 notes; read before editing a workspace whose sheet says `generated_from`.

How this mode enters the agent loop, beside (never instead of) the metadata-first loop above:

- Scaffold code-first with `template: "sma-codefirst"` on `wrun_author` (or `om wrun create @scope/name --template sma-codefirst`): a complete SMA in 13 non-blank source lines, sheet derived, same build and preview loop as any draft. For a celled input (a volume-profile block read through its view and its cell count into one line, the wrun-2 surface) scaffold `template: "vp-buy-share-codefirst"` instead and edit that shape. For a package that trades, scaffold `template: "strategy-ma-cross"` (a moving-average cross: `strategy({ ... })` declared beside the outputs, the order calls in `finalize()`) or `template: "strategy-risk-reversion"` (each entry sized so a trade stopped out loses `risk_pct` percent of the equity (`.qty(...)`, capped by the equity), an ATR-sized stop and target fixed when the order goes out, a `positionSize()` guard) and edit that shape (§"A package that trades"). For a complete chart Indicator, scaffold the cookbook template nearest the ask (`om wrun templates` lists them by picker group: On price, Order flow, HUDs, Beyond the time axis, Strategies, Feeds) and edit that shape.
- On a code-first workspace, `wrun_author`'s `metadata` argument is REFUSED with `wrun_metadata_generated`, and `wrun_source_set` (`om wrun source set` on the CLI) is refused with `wrun_source_set_generated`: the sheet is derived state, so pass updated `source` with edited declarations instead, and the build re-derives sheet + accessors together.
- A string slot named `debug` prints in the chart editor's Console; off the chart (the daemon, `om metric`) it is an ordinary string slot with no special treatment.
- The grammar below is the chart's (the public docs share it). Off the chart the daemon also serves: input options `binding` / `bindingClasses` (a market bound per use) and `token` (the `token_supply` source); `missing: "nan"` / `"zero"` on a non-candle first input densifying the request grid; celled `tape.cells` (`[offset_ms, price, size, side]`, 4; one floor REQUIRED, `min_value` (dollars) or `min_size` (stored size), `history` "0" = live prints only), a `symbol` + `exchange` pin on a `volume_profile` or `tape` input, and `block_size` / `max_depth` as the book fetch facets. Metric composition inputs have no declaration spelling and stay metadata-first (refused by name). A workspace with no declarations stays metadata-first: byte-identical to a hand-written sheet and the supported mode for languages without an extractor (Rust, Zig, a pre-built module); a sheet claiming generated provenance over a declaration-free source blocks the build naming both ways out (restore the declarations, or delete `generated_from` and `source_digest` to hand-edit). The chart's editor refuses a declaration-free source.
- `abi_version: "wrun-2"` is additive (scalar wrun-2 packages compute bit-identically to wrun-1). Celled inputs (`cellType: "array"` + required `max_cells`, counted in source tuples) read the celled source classes and FETCH LIVE for `volume_profile` ([low, high, buy, sell] cells) and `book` ([price, size, side] cells; `block_size` required, `om block-sizes` lists the venue's); `trade_volume_by_size` (`[bucket, buy_usd, sell_usd, buy_count, sell_count]` per USD trade-size bucket, one fill each, 5) is served by the chart only and refused by name here (`wrun_trade_volume_by_size_unsupported`). Backtests and screens refuse whole celled packages by name (`wrun_celled_metric_unsupported`); alerts, `metric_get`/`metric_series`, and chart previews are the supported consumers.
- wrun-2 sheets may also declare `string_slots` (byte-capped per-bar text written in `onBar()` via generated `str_<slot>` senders; slots are never metrics), `renderers` (`text`, `label`, `table`, `shape`, `stats_row`), `drawings` (`line`, `box`, `polyline`, `label`; coordinates from named outputs, x in epoch seconds), and per-bar `boxes` / `segments` (`box(...)` / `segment(...)` over declared outputs with bar offsets and an optional `when` gate; sheet-only, ABI-neutral). Modules read celled blocks through generated `in_<input>_cells()` / `in_<input>_read(ptr)` accessors; raw `wrun_arg_len` / `wrun_arg_bytes` / `wrun_output_str` literals are a scaffold build error like any positional access.

Declare params, inputs, and outputs as typed top-level statements of the
indicator's file (`src/indicator.ts` in the package), with nothing to
import; Run derives the sheet, `wrun/metadata.json`, from them:

```typescript
param("period", 14, { min: 2, max: 200, description: "Lookback window" });
param.bool("show_raw", true, { label: "Raw line" });
input("close", ohlcv.close);
input("btc_close", ohlcv.close, { symbol: "BTCUSDT", exchange: "BINANCE_FUTURES" });
output("value", line, lower, { unit: "score", label: "Score", format: "0.00" });
```

The build extracts the declarations statically (the code never runs at
build time), derives the sheet, and generates the readers and writers
(`p_*`, `in_*`, `out_*`, `str_*`; no import line, they are simply there)
from the same in-memory object, so the two cannot disagree. The grammar
is static and literal-only:

- `param(name, default, options?)` with options `required`, `min`, `max`,
  `description`: a number field, read from `onStart()` on through `p_<name>()`.
- `param.<kind>(name, default, options?)`, a typed setting: the kinds are
  `int`, `number`,
  `bool`, `choice`,
  `color`, `time`,
  `price`, `range`,
  `multi`, `list`,
  `source`, `timeframe`,
  `symbol`, `session` and
  `text` (`param.text` for one line,
  `param.text_area` for several), each
  naming the control the settings dialog draws and its literal default
  (a number; `true` or `false`; a string, the words for `text`; an
  array of strings, then the
  default string or strings, for `choice` and `multi`; `[lo, hi]` for
  `range`; an array of numbers for `list`; an `ohlcv.<field>` reference
  for `source`). Options, every key optional: `required`, `min`, `max`,
  `description`, `label`, `step`, `group` (`"Page"` or
  `"Page/Section"`), `row`, `hint`, `when` (the setting that opens the
  row: `"name"` on, `"!name"` off, `"name=v"`, `"name!=v"` or
  `"name in a,b"`, naming a `param.bool`, `param.choice`, `param.int`,
  `param.number` or `param.multi`; a toggle holds 0 or 1, a choice its
  option index; give one to every setting the code reads only inside a
  branch another setting decides, or the build warns),
  `hide` (with `when`), `slider` (needs `min` and `max`), `unit` (an
  array from `"price"`, `"ticks"`, `"%"`, `"atr"`), `unit_default`,
  `confirm`, `visible_by` (`{ size_unit: [codes] }`, the size units
  0 to 3 of the markets where the dialog shows the row, each once;
  sheet-only, and an `output(...)` takes it too: no row mounts on any
  other market), on `param.choice` only `style_values` (one word a
  choice, in the choices' order: the word the setting paints where a key
  takes words, so the choices stay the dialog's labels; sheet-only), on
  `param.session` only `tz` (one of the 42 session
  zones, `UTC`, `America/New_York`, `Asia/Kolkata`, `Europe/Paris` and
  `Pacific/Auckland` among them; Sessions and
  units lists each with its offset and
  daylight rule), and on `param.text` / `param.text_area` only
  `max_bytes` (1 to 4096 UTF-8 bytes, 256 when absent; the default must
  fit and carry no newline, control or invisible character) and, on
  `param.text`, `multiline` (keep newlines). `min`, `max`, `step`,
  `slider` and `unit` are
  refused on a kind that is not a number field. Readers, all readable
  from `onStart()` on: `p_<name>()` on every kind, `pb_<name>(): bool` on a `bool`,
  `p_<name>_lo()` / `p_<name>_hi()` on a `range`, `p_<name>(): f64[]` on
  a `list`, `p_<name>_start()` / `p_<name>_end()` / `p_<name>_tz()` on a
  `session`, `p_<name>_unit()` beside a number with `unit`, and
  `pt_<name>(): string` on a `text` (the typed words, cleaned of
  invisible and control characters, where `p_<name>()` reads their UTF-8
  byte count): read the words once in `onStart()` and keep them in a
  module variable (Setting kinds). A `text`
  setting moves the sheet to `abi_version: "wrun-5"`.
  `market.tick_size()`, `market.price_precision()`,
  `chart.interval_sec()`, `chart.bg_color()` and `chart.fg_color()`
  declare hidden settings the host writes before `onStart()`, 0 where it
  cannot know one, read through `p_market_tick_size()`,
  `p_market_price_precision()`, `p_chart_interval_sec()`,
  `i32(p_chart_bg_color())` and `i32(p_chart_fg_color())`
  (Chart context). `chart.derived_ratio()` declares the ratio a derived
  chain's strikes draw at, which the chart measures and holds, read
  through `heldRatio(p_chart_derived_ratio())` (`NaN` while nothing is
  placed; the chart's two lanes alone fill it, a hosted run refuses it by
  name). The market's facts ride the same way:
  `market.kind()` (`i32(p_market_kind())`: 1 crypto, 2 stock or ETF, 3
  forex, 4 metal, 5 index, 6 economic series, 0 unknown),
  `market.point_value()` (a futures multiplier, 1 per unit, 0 unknown),
  `market.zone()` (the exchange zone as its `SESSION_TZ_IDS` index, 0 UTC
  and unknown, passed straight to `inSession`),
  `market.quote_is_usd()` (1 US dollars, 2 another currency or coin, 0
  unknown) and `market.session_open()` (`p_market_session_open()`: the
  minute the trade day opens on the market's clock, 1020 on CME and on
  forex, 0 midnight elsewhere; with the zone it feeds `sessionDayOpen`,
  `sessionTradeDate`, `sessionWeekOpen` and `sessionGapBefore`).
  `market.dollar_multiplier()` (`p_market_dollar_multiplier()`) is the
  dollars one size unit is worth at one unit of price: a CME root's point
  value, 1 on a market priced in dollars or a dollar stablecoin, 0
  unknown.
  `market.size_unit()` declares the kind, the point value and the zone for
  `sizeUnit(kind, pointValue, zone)` (0 units, 1 coins, 2 shares, 3
  contracts: a multiplier other than 1 or the Chicago zone first, then
  the kind), `market.notional()` the point value and the zone for
  `notional(qty, price, pointValue, zone)` (`qty * price * pointValue`;
  `NaN` on the Chicago zone when the point value is 0 or 1, never a wrong
  number; elsewhere a point value of 0 read as 1); neither adds a setting,
  and a fact two words name is declared once. A row that exists on some
  markets only takes `visible_by: { size_unit: [codes] }` on its
  `param.<kind>` and its `output(...)` (the dialog and the chart leave it
  out elsewhere; the module still writes it, `NaN` where it has no
  number), and a `trades.*` or `volume_profile.cells` input takes
  `currency: "Auto"` (contracts on futures, dollars elsewhere, never
  beside a pin). A secondary scalar feed input whose rows only some
  markets need takes `needed_by: { size_unit: [codes] }` (its lane is
  never fetched elsewhere and it reads its fill there; a second
  `tape.cells` input takes it too and reads zero prints there; refused on
  the first input, a `time.*` input, every other celled input and a
  metric). A typed setting's `visible_by` and a tape's `needed_by` may
  also name one `param.choice` beside `size_unit` with its option indexes
  (`{ size_unit: [1], min_unit: [1] }`: both keys hold; the choice keys
  its own row by the size unit alone and reads its default where that row
  is hidden). A
  secondary `trades.*` input takes `follow: "coin"` beside `exchange`
  (never beside `symbol`): the host reads that venue's main market for the
  chart's coin, and a venue that lists none reads the input's fill. A
  secondary scalar feed fetched only while a setting is on takes `when`
  (a `param.bool`, or a `param.multi` with `when_bit` the option's bit;
  read the setting in code too), and so does a secondary `book.cells` or
  `volume_profile.cells` input (while the setting is off every bar reads a
  present empty block; every other celled class refuses the word by name);
  a `book.cells` input takes `bands` (1 to 8 ascending percent depths,
  each above 0 and at most 10: one `[bid_size, ask_size]` pair a band,
  `max_cells` the band count, which the build writes when it is left out;
  a heatmap's `cells` never names a banded input), and a `trades.*` input's `currency` may
  be `"@<param>"` naming a `param.choice` of `"USD"` and `"Coin"`. A
  `param.source` default may be any of its menu's words, the blends `hl2`,
  `hlc3`, `ohlc4` and `hlcc4` included.
  A `range` counts as two sheet params, a `session` as three, a `list` as
  `max` + 1, a `unit` list as one more, and the sheet holds at most 1,024; a
  setting cannot take a name the chart keeps (`symbol`, `exchange`,
  `interval`, `transformations`, `ticksPerBar`, `currency`, `runMode`,
  `devViewerTier` and the overlay's own keys) or one that starts with
  `__style__`.
- `"@<param>"` as the value of `color`, an entry of `colors`, or
  `line_style` (on an output, a `render.text`, a `render.label` or a
  `render.legend`) binds that spot to a `param.color` (or, for
  `line_style`, a `param.choice` whose choices, or whose `style_values`,
  are `solid`, `dashed`, `dotted`); as the
  value of `interval` or `symbol` on an input it binds the pin to a
  `param.timeframe` or a `param.symbol` (the exchange comes from the
  symbol's default unless the input names one). The build writes the
  setting's default in the reference's place before the compiler runs
  and records the binding on the sheet (`style_targets`,
  `interval_param`, `symbol_param`, `field_param`), so the module's bytes
  never depend on a setting. A data-only output refuses a paint binding
  (The Style page has the paint bindings,
  Picks, lanes, the cap the pins).
- `axis_look` (`"pill"`, the default, `"quiet"` or `"words"`) on a guide
  output (`role: "guide"`, `axis_label: true`) is the look of its axis
  tag, refused on any other output; `"@<param>"` there binds it to a
  `param.choice` whose choices, or whose `style_values`, are those words
  (the sheet records the target `["outputs", <name>, "axis_look"]`). A
  recipe or official package writes it only once the chart apps carry
  kit scaffold 102: Fork re-derives a package's archived source with the
  chart's installed kit, and an older kit refuses the word.
- `page(title)`, `section(title, { toggle?, collapsed?, when? })`,
  `divider()` and `note(text)` lay the settings dialog out in source
  order (settings before the first page land on "General"; `toggle` and
  `when` take a `param.bool` HANDLE bound with a top-level `const`;
  `note` text may hold `**bold**`); `presets({ Name: { param: value,
  ... } })` ships named settings sets (values as declared: numbers,
  `true` / `false`, a choice's label, a color string, a text setting's
  words within its `max_bytes`; a composite is set
  through its members, `band_lo`, `rth_start`); `legend({ title })` sets
  the legend's title template (`{{param}}` reads a setting). Sheet-only,
  compiled to nothing (Pages, sections, dividers, notes,
  Presets).
- `input(name, source.field, options?)` with options `exchange`, `symbol`,
  `interval` (`MINUTE`, `FIVE_MINUTES`, `FIFTEEN_MINUTES`,
  `THIRTY_MINUTES`, `HOUR`, `FOUR_HOURS`, `DAY`, `WEEK`, or the short
  spellings `1m`, `5m`, `15m`, `30m`, `1h`, `4h`, `1d`, `1w`, and on the
  chart only its custom timeframes `2m`, `3m`, `10m`, `45m`, `2h`, `6h`,
  `8h`, `12h`, `3d` (`TWO_MINUTES` to `THREE_DAYS`); the derived sheet
  always carries the long word), `view` (with `interval` only:
  `"confirmed"`, the default, the latest leg candle closed as of the row's
  close and carried; `"forming"`, the row's own leg bucket folded from the
  leg market's rows at the primary interval up to and including it (an
  own-market `ohlcv` leg folds the primary rows, a pinned-market `ohlcv`
  leg that market's rows, an own-market `oi` / `funding` leg folds its
  rows per component, the declared field's suffix picking the one it
  reads), legs up to `WEEK`;
  `"is_new_period"`, 1 on a delivered row whose confirmed leg
  candle differs from the one the previously delivered row held, the
  first delivered row reading 1 when a candle is held, else 0;
  `"offset"`, which the `offset` option writes for you; one input
  slot per view, read through the ordinary `in_<name>()`), `views` (with
  `interval` only, never beside `view`: the EXTRA readings of the leg as
  one comma-separated string of `forming` and/or `is_new_period`, each
  deriving one more input named `<name>_<view>` right after this one, the
  same source, field and pins, read through `in_<name>_forming()` /
  `in_<name>_is_new_period()`; the declaration itself stays the confirmed
  reading, and the derived sheet carries the three entries explicitly),
  `offset` (with `interval` only, 1 to 500: the leg candle that many
  candles before the confirmed one; the build writes `view: "offset"`
  beside it), `bars` (with `interval` only, or on a stream:
  `candles.cells`, `oi_candles.cells` or `volume_profile_candles.cells`, 1 to
  5000: the leg's fetch depth in its own candles, counted back from the
  newest; it only deepens), `currency` on `oi.*` (`"USD"`, the default, or
  `"Coin"`, the venue's own units: coins, or contracts on a venue that
  counts in contracts),
  `outcome`, `tenor`, `delta` (`skew` only: 5, 15, 25 or 35, 25 when
  absent), `side`, `fund` (the ETF feeds, required there: an ETF ticker,
  or `"all"` on `etf_flow` and `etf_holdings`), `venue` (on `options_oi`
  and `options_volume`: `"deribit"`, the default, or `"binance"`),
  `publisher` and `series` (`economic`, both required), `asset`
  (`treasury_balance`: an upper-case ticker, the chart's coin when
  absent), `token` (`token_supply`, required: the token's display name),
  `ref` (`series` only, required there: the published feed's address,
  `@scope/name`), `missing` (`"carry"`, `"nan"`, or `"zero"`; a feed
  takes `"carry"` or `"nan"`), `description`. Sources are
  bare member references to the feeds the chart serves: `ohlcv`,
  `trades`, `funding`, `oi`, `liquidations`, `long_short_ratio`,
  `implied_volatility`, `skew`, `volatility_index`, `options_oi`,
  `options_volume`, `etf_flow`, `etf_holdings`, `etf_premium`,
  `ethena_positions`, `bitfinex_funding`, `treasury_balance`,
  `token_supply`, `economic`, `dividends` (a US stock's; `ticker` names
  another), `odds`, `time`, and `series` (`series.value`:
  a published feed read by its address, never the first input). There is no
  input that reads another indicator's outputs: each indicator on a chart
  computes on its own.
- `output(name, plot?, panel?, options?)` with plots `line`, `bar`, `area`,
  `histogram`, `candle`, `shape`, `scatter`, `none` (data-only), panels
  `overlay`, `lower`, and options `description`, `unit`, `color`, `colors`
  (the color_by palette, an array of string literals), `width`, `opacity`,
  `line_style`, `color_by`, `shape_where`, `displacement_bars` (an integer
  in -500..500; negative literals such as `-26` are fine), `width_by`, and
  `widths` (the per-bar width ladder, an array of numeric literals;
  `width_by` and `widths` go together, like `color_by` and `colors`), and
  the presentation keys `label` (the legend and Style page name),
  `format` (`"price"`, `"%"`, `"si"`, `"int"`, `"0"`, `"0.0"`,
  `"0.00"`, `"0.000"`), `legend` (false keeps the output out of the
  legend), `hover_card` (false: the chart opens no hover card for the
  output, on its line or on its legend value, while the output still
  draws, keeps its legend row and prints its value in the header; on a
  candle group, false on any of the four outputs shuts the group's card;
  `range()`, `fill()`, renderers, tables and drawings refuse the word; an
  output drawn at `opacity: 0`, or a `fill()` side drawn in a transparent
  color, opens no card either), `visible` (false starts it hidden),
  `price_line`,
  `axis_label`, `tooltip` (a template: `{{label}}`, `{{value}}`,
  `{{value:format}}`, `{{<output or slot>}}`), `hover` (an array of
  `block.*` constructors), `badges` (ANOTHER output, a ladder whose
  labels become chips), `hint`, `glow` (px), `corner` (px). The
  presentation keys reach the sheet only: the build strips them from the
  literal before the compiler runs, so an output declared with them
  compiles to the same bytes as one without. `output(...)` returns a
  handle; bind it with a top-level `const` when a `box`, a `segment` or a
  `hover` needs to name it.
- `hover(handle, [block.value(label, output, { format?, delta?, tooltip?,
  hint? }), block.spark(label, output, { bars?, color? }),
  block.gauge(label, output, { min, max, format? }), block.pill(label,
  slot, { color_by?, colors? }), block.rows(label?, [[label, output or
  slot, format?], ...]), block.meter(label, output, { min, max, marks?
  }), block.chips(slot or ladder output)])` is the hover card of an
  output, the top-level form of the `hover` key (one per output, either
  form). Outputs and slots are named by a bound handle or by their name
  as a string. Erased before the compiler.
- `range(upper, lower, options?)` declares a sheet-level band between two
  rendered outputs with options `color`, `colors`, `color_by`,
  `edge_width`, `edge_line_style`, `smooth`, `gradient`, `gradientMode`
  (presentation only, and ABI-neutral: declaring one never flips the
  sheet to `"wrun-2"`). `gradient` lists 2 to 8 CSS color strings (an
  array of string literals) from the top of the pane to the bottom,
  evenly spaced, and the chart shades the band's interior with that
  vertical gradient instead of the flat tint (a faded band).
  `gradientMode` (the sheet's `gradient_mode`) names the span the stops
  are laid over: `"pane"` (the pane height, the default), `"fill"` (the
  band's own vertical bounding box) or `"line"` (per column from `upper`
  down to `lower`, a heatmap under the line); it is refused without
  `gradient`. Ranges never dedupe:
  repeat the declaration for several bands, the same pair included (the
  sheet schema imposes no uniqueness).
- `box(name, options)` and `segment(name, options)` declare per-bar
  shapes over output HANDLES (Drawing objects). Box
  options: `top`, `bottom` (handles, required), `from`, `to` (bar
  offsets: literals in -500..500, whole or fractional, or handles,
  default 0; a fraction places the edge inside its bar at that share of
  the bar interval, `from: -0.5, to: 0.5` one bar wide centred on it), `when`
  (a gate handle), `panel` (`"overlay"` or `"lower"`), `color`,
  `borderColor`, `opacity`, `borderWidth`. Segment options: `yFrom`,
  `yTo` (handles, required), `from`, `to`, `when`, `panel`, `color`,
  `width`, `lineStyle`. The derived sheet records output NAMES under the
  snake_case fields (`x_from`, `x_to`, `border_color`, `border_width`,
  `y_from`, `y_to`, `line_style`). ABI-neutral like `range`. A handle
  that binds no `output(...)` declaration, a string literal where a
  handle goes, an offset literal outside -500..500, or a `panel` outside
  the two names is a named build error.
- `alert(name, options)` declares an alert the script owns, over an output
  HANDLE: `when` (required, the handle of the output whose false-to-true
  edge fires it; any plot, a data-only `none` output included, so no 0/1
  line has to be drawn to get an alert), `message` (the fire text, with the
  delivery-time placeholders `{{symbol}}`, `{{close}}` and the rest, and
  `{{<output>}}` for a declared output's value on the fired bar) and
  `description` (the picker's sub-line), both up to 200 characters,
  `text` (a string slot, by its bound `const` or its name: the words the
  file writes into it on the fired bar are the message, over `message`,
  sent as one plain line of at most 200 characters) and `every_bar`
  (`true` fires on every bar `when` holds, once per bar at most; `false`,
  the default, fires on the false-to-true edge only). Write
  the output from `onBar()` like any other: `const cross =
  output("golden_cross", none); alert("golden_cross_up", { when: cross,
  message: "{{symbol}} golden cross at {{close}}" });` and
  `out_golden_cross(fast > slow && fastPrev <= slowPrev ? 1.0 : 0.0)`. The
  derived sheet records the output's NAME under `alerts[].when` and the
  slot's name under `alerts[].text` (Alerts). Sheet-only
  and ABI-neutral, and erased before the compiler like `range(...)`: the
  sheet is its only reader, so its options can never move a module's
  bytes. At most 64 per package; the name follows the output grammar and
  shares the chart-object namespace with outputs, boxes, segments,
  renderers and drawings. An unbound handle, a string literal where the
  handle goes, a missing `when` or a duplicate alert name is a named build
  error. On a published package the alerts engine checks every alert on
  the server on every price tick (a close-only choice: at the bar's close),
  reading `text` and applying `every_bar` there; the user's fire choice
  (once, once per bar, once per bar close, every time) says when a fire
  counts. A package whose runs keep failing there has its alerts paused
  (`paused_runtime`) and retried by itself, and keeps drawing on the chart.

The second runtime contract's vocabulary has declaration forms too, and
deriving a sheet that uses any of them stamps `abi_version: "wrun-2"`
automatically (scalar-only declarations keep the first contract):

- Celled inputs: `input(name, <class>.cells, options)` with the classes
  the chart serves and their tuple widths: `volume_profile` (`[low, high,
  buy, sell]`, 4), `book` (`[price, size, side]`, 3), `intrabar`
  (`[offset_ms, open, high, low, close, volume]`, 6: the finer bars
  inside each chart bar), `trade_volume_by_size` (`[bucket, buy_usd,
  sell_usd, buy_count, sell_count]`, 5: the bar's volume by USD order
  size, `bucket` 1 to 7), `options_chain`
  (`[strike, expiry_ms, side, oi, gamma, delta, mark_iv, underlying,
  multiplier, vega]`, 10: the chart market's option chain on the live row
  only) and `candles` (`[offset_ms, open, high, low, close, volume]`, 6:
  a timeframe's closed candles as a stream, the backlog on the first row
  and each candle on the row it closes with), the two streams on its rules
  `oi_candles` (`[offset_ms, open, high, low, close]`, 5: the timeframe's
  open interest candles, in the venue's own units unless `currency:
  "USD"`) and `volume_profile_candles` (`[offset_ms, low, high, buy,
  sell]`, 5: one tuple per price row of each closed candle, the rows of
  one candle sharing its `offset_ms`, ascending by price; `ticks_per_bar`
  and `currency` as on `volume_profile`), and `tape` (`[offset_ms,
  price, size, side]`, 4: the chart market's prints at or above the
  floor, side `+1` buy and `-1` sell; history from the large-print lane
  over the chart's window, then live prints).
  `tape` takes one floor (REQUIRED), `min_value` (dollars: `size` is then
  each print's dollar value), `min_size` (the stored size) or `min_coins`
  (coins, on a tape whose `needed_by` lists size unit 1 alone: `size` is
  the dollar value, coins are `size / price`, and the host asks each
  window at `min_coins x` its lowest price `x 0.9`), a numeric
  literal or a param handle, `const floor = param("min_value", 100000,
  { min: 1 }); input("prints", tape.cells, { max_cells: 20000, min_value:
  floor })`, the sheet recording the param's name (two or none:
  `wrun_tape_floor_invalid`), and
  `history` (`"0"` by default, live only, or a duration of digits then
  `s`, `m`, `h` or `d` up to `"30d"`). A second tape takes `needed_by`,
  so two tapes with different floors split the markets (a dollar floor on
  coins and shares, a contracts floor on futures, valued with
  `market.dollar_multiplier()`). The large-print lane keeps prints
  of $10,000 or more on markets quoted in USD or a dollar stablecoin and
  the contracts floor on CME Group futures (10 ES, 5 NQ, 20 CL, 10 GC), so
  a lower floor reads history at the lane's; a `1s` chart and a
  calendar interval refuse a tape input by name; `om metric` and watches
  serve live prints only, refuse any non-zero `history` by name, and
  price a dollar floor's print at price x size x point value on a
  dollar-quoted market, else `wrun_tape_value_unproven`.
  `max_cells` is REQUIRED, except on `candles` and `oi_candles`, where the
  build declares the larger of `bars` and 2 when it is left out
  (`volume_profile_candles` names it always, at least `bars`: the price
  rows one candle holds times `bars`); `block_size` (required
  on `book`) and `max_depth` are recorded in the sheet, while the chart
  serves the book it has stored for the chart row as it is;
  `description`. A `book`, `tape`, `volume_profile` or `intrabar` input
  and the three streams (`candles`, `oi_candles`,
  `volume_profile_candles`) may name another market with `symbol` and
  `exchange` together, and `trade_volume_by_size` reads the chart's own
  market (a pin on it is refused by name); for now the chart app serves a
  pinned `book` and refuses a pinned `volume_profile` or `tape` by name,
  until those lanes read another market. `intrabar` and the three streams
  alone take `interval`,
  REQUIRED and written to the sheet as the enum word: on `intrabar` the
  finer bars' span, a whole divisor of the primary grid from the
  interval words or their short spellings (`max_cells` must hold every
  finer bar of a row, a 1h row holds 60 1m bars); on a stream any
  interval word, with `bars` (1 to 5000) for the depth, and the streams
  alone take `chart_interval_below` (an interval word, written to the sheet as
  the enum word and stripped before the compiler: every host fetches the
  stream only on a chart finer than it and hands the input an empty block
  on every row of any other chart; never on the first input or beside
  `view: "forming"`). A `candles` input with no `view` and
  `volume_profile_candles` alone take `session: "extended"` (never the
  first input): the market's full session, so on a regular-hours chart
  the first regular row of a day carries the night (975 one-minute CME
  candles; size `max_cells` for it); an alert refuses it. `options_chain` alone takes
  `venue` (`"auto"` by default: the chart's own market when it is an
  options venue, else the coin's Deribit chain; or one venue's chain:
  `"deribit"`, `"cme"`, `"binance"`, `"okx"`, `"bybit"`, `"bullish"`,
  `"derive"`) and `expiries` (`"all"` by default or `"nearest:N"`), reads
  the chart's
  own underlying (no pin pair) and sizes `max_cells` for the chain (a BTC
  chain is about 1,500 contracts). The option classes read the chart's own
  underlying, never a pin, every tuple ending with its
  `present` mask (`hasBit(present, n)`, `isPartial(present)` for bit 14)
  and tickers riding as symbol codes (`decodeSymbol(code)`).
  `option_prints` (16 per print), `option_contract_flow` (17 per
  contract that traded) and `option_prints_v2` (19 per print: the prints
  with `block_key`, `rfq_key` and `legs` before `present`) read the chain
  the chart's underlying lists, a crypto or CME print's side the taker's.
  The contract classes take
  `expiries` (`"all"`, `"nearest:N"` or `"0dte"`), `strike_window_pct` (`option_contract_flow`,
  `option_contract_state`: above 0, at most 100), on the print classes `min_premium` (REQUIRED, USD), `history`
  (`"live"`, `"3d"`, `"90d"`) and `overflow` (`"refuse"` or `"largest"`),
  on `option_prints_v2` `structure` (`"all"`, `"blocks"` or `"rfq"`),
  and on `option_contract_flow` `min_volume`; the new knobs are written to
  the sheet and stripped before the compiler. The chain classes,
  `option_strikes` (12 per (expiry, strike) row, with the `options_chain`
  `expiries`), `option_contract_state` (13 per contract, the live row
  only), `option_surface` (9 per expiry), the three print and flow classes
  above and the scalar `option_daily` and
  `option_stats_10m`, read the chain their `venue` picks on crypto, CME and
  US stock charts (the `options_chain` words, `"auto"` by default; absent
  from the sheet until declared, except on `option_strikes`) and one book
  of it, `book` (`"auto"` by default: the book named like the coin, else
  the first; or one series name such as `"BTC_USDC"`), one chain per
  indicator across them; `book` is written to the sheet and stripped before
  the compiler (`venue` is an `InputOptions` field). `options_flow` takes
  `book` under `scope: "ticker"` alone. Every other scalar-feed
  knob (`side`, `missing`, `view`, `views`, ...) is refused on celled
  inputs.
- String slots: `string(name, { max_bytes, description? })`. The
  declaration is named `string`, and the type `string` keeps working
  beside it (String functions). A top-level `const s =
  string(...)` binds a handle a block, a tile or a legend entry may name
  the slot by; the build drops the binding before the compiler (the
  declaration returns nothing), so the bound form compiles to the bytes of
  the bare statement. A slot named exactly
  `debug`, written per bar in `onBar()` through its generated
  `str_debug(text)` sender, is the indicator's debug log: the chart
  editor shows its non-empty lines, oldest bar first, in its Console,
  capped to the newest 400 lines.
- Console lines: `log.info(text, a?, b?, c?, d?)`, `log.warning(...)` and
  `log.error(...)` (no import, no declaration) write one line each from
  `onBar()` (nothing in `onStart()`): `{0}` to `{3}` print the numbers
  passed, `{0:2}` the first with 2 decimals (0 to 9); 16 lines a bar,
  1,024 bytes a line (cut with the ellipsis), the newest 400 a run;
  `log.error` marks the line and the run goes on. A call stamps
  `abi_version: "wrun-7"`. Only the editor's draft run logs: a published
  indicator (its author included), the phone, the cloud and alerts skip
  the call.
- Renderers: `render.text(name, { y, text, color?, size?, style?,
  tooltip?, hover?, badges? })`, `render.label(name, { x, y, text, color?,
  size?, style?, tooltip?, hover?, badges? })`, `render.table(name,
  { rows, cols, cells, position?, ...look, styles? })` (the look keys and
  the per-cell `styles` entries are on Styled
  tables), `render.shape(name, { output, shape,
  where?, color?, color_by?, colors?, width? })` (`width` a positive
  number, the mark's size in pixels; absent, the chart's default), `render.stats_row(name, { output, title?, format?,
  polarity?, visible? })` (`visible` takes `true`, `false` or an
  `"@<param>"` reference to a `param.bool`; it rides the sheet only and
  leaves the compiled literal), `render.bgcolor(name, { where, color?, color_by?,
  colors? })`, `render.barcolor(name, { where, color?, color_by?,
  colors? })`. Numeric references name declared outputs; `text` and table
  `cells` name declared string slots. `style` is `"price_label"` on a
  text renderer and one of `"plain"`, `"price_label"`, `"pill"`,
  `"callout"`, `"badge"` on a label renderer; `style`, `tooltip`, `hover`
  and `badges` are presentation keys, stripped before the compiler like an
  output's. Two more words land under the sheet's `presentation` key
  instead of `renderers`, and are erased before the compiler:
  `render.legend(name, { text?, value?, format?, color?, color_by?,
  colors? })`, a legend entry (a string slot's words or an output's
  formatted value, colored by a ladder), and `render.hud(name, {
  position, title?, columns?, tiles })`, a card of `tile.*` constructors
  (the `block.*` vocabulary under its other name) at one of the nine
  anchors (Plotting). Batched sections, ABI-neutral: `plot.marks({ name,
  slots, size?, opacity_pct?, look?, text?, x?, colors?, tooltip?,
  panel? })`, `plot.spans({ name, slots, colors?, opacity?, border?,
  words?, tooltip?, panel? })` and `plot.rays({ name, slots, colors?,
  width?, line_style?, opacity?, words?, tooltip?, panel? })` hold
  `slots` records a bar on hidden outputs `<name>_<slot>_<field>`, 3 a
  slot on marks, 4 on spans and rays, 5 on a timed one. Marks: `size: {
  law: "sqrt" | "linear", unit > 0, scale 1..10 }`, `opacity_pct`
  10..80, `look` (0 bubble, 1 soft dot, 2 ring, 3 square, 4 diamond,
  5 glass, 6 solid; a choice whose `style_values` are these words binds
  it by word), `text: { mode (0 off, 1 the bar's largest mark, 2 all),
  field: "qty", format: "compact" | "price" | "int" | "usd" | "units",
  min_px (the smallest captioned diameter, default 22), place (0 inside,
  1 beside, 2 fit: inside where the size fits, else beside, 3 fit_short:
  as fit, rounded to a whole count of its tier inside when the full number
  does not fit, 4 fit_only: as fit_short, never beside; a choice whose
  `style_values` are these words binds it by word) }`, `x` (0 the bar's
  centre, 1 the mark's own time); `usd`
  prints "$12M", `units` a dollar `qty` over its price times the market's
  dollar unit (the contracts or coins). `colors` also take
  `theme.up_mark` and `theme.down_mark`: the up (down) candle colour
  stepped one tone so a mark stands off a candle of its own colour; the
  chart computes it. They are sheet colour tokens: never in a draw call or a
  handle colour (refused by name).
  Spans: `opacity` 0..1, `border: { width 0..4, opacity } | null`. Rays:
  `width` 0.5..8, `line_style`, `opacity`. A `tooltip` names record
  fields, `{{qty}}` or with a `text.format` word, `{{qty:compact}}`;
  `panel` is `"overlay"`; look keys but `text.field`, `words` and
  `tooltip` take `"@<param>"`. Writers and limits: §"Snapshots, panels
  and pane placement".
- Docked levels: `plot.levels({ name, frame, dock, ...style })` is
  erased before the compiler; its words are on Docked profiles.
  `tag_place` (`"inner"`, the default, or `"axis"`) moves the POC, VAH and
  VAL tags only, never the row labels or the lines. `label_overflow: true`
  shows a row's own `labels_text` on a row shorter than its font (centred,
  skipped where it would overlap another label); `label_limit` (0..20, 0 no
  limit) draws only the N rows in view with the largest values among those
  whose text comes from `labels_text`. Under `span: "time"`
  the frame is `{ spans }`, and each span may carry its own `labels_text`,
  `series` (one array per declared series, on every span or on none:
  none draws each span's rows whole, a mixed frame refuses as `every span
  carries series or none does`; never beside the span's own `colors`),
  `value_area`, `poc_price` and `poc_label_text` (the whole tag, as
  written); without them a span takes the level's own POC and no value
  area, and any other key refuses as `unknown span key`. `offset`,
  `width_px`, `beside`, `scale: "shared"` and `step` are pane dock words,
  refused by name under `span: "time"`.
- Drawings: `draw.line(name, { x1, y1, x2, y2, color?, width?,
  line_style? })`, `draw.box(name, { left, top, right, bottom, color? })`,
  `draw.polyline(name, { points, color?, width?, line_style? })` where
  `points` is a flat `["x0", "y0", "x1", "y1", ...]` list of output-name
  pairs, `draw.label(name, { x, y, text, color? })`.

Rules the extractor enforces, each as a named build error:

- Names are string literals; defaults and option values are literals; the
  code never runs at build time.
- Names may carry capitals (`param("fastLen", 12)`). Params, inputs,
  string slots and frames are stored lowercase (`fastlen`), with every
  option that names one (`"@lineColor"`, `when: "showBands"`, a preset's
  keys) and every `{{fastLen}}` placeholder in a legend title, tooltip or
  HUD title (only the name inside the braces); outputs keep their
  spelling. Each accessor also answers to the spelling the file uses
  (`p_fastLen()` reads `p_fastlen()`). Two params, inputs, string slots,
  frames, renderers, drawings, levels, panels or outputs that differ only
  by case are refused, naming both; boxes, segments and alerts keep their
  spelling, so `Zone` and `zone` are two boxes.
- Declarations are top-level statements of `src/indicator.ts` only; one
  anywhere else names the file and line.
- Indexes follow declaration order: the first `input(...)` is slot 0 (the
  primary input), and reordering declarations reorders slots while the
  generated accessors keep your source name-attached. A candle field read
  through `bar.<field>()` is served by a declared input that is exactly
  that feed (same source and field, no option but `description`), under
  that input's name and index; otherwise it is appended after the declared
  inputs under its own name, in the fixed order `open`, `high`, `low`,
  `close`, `volume`, `bar_t`. A file with no `input(...)` line gets `close`
  as slot 0 whether or not it reads `bar.close()`. `bar.isLast()`,
  `bar.count()`, `bar.index()` and `bar.isClosed()` read no input:
  `isLast` stamps `abi_version: "wrun-3"` (the last-bar signal), `count`
  `"wrun-6"` (the bars the run holds), `index` and `isClosed` `"wrun-7"`
  and are read in `onBar()` only (`onStart()` or module start refuses
  `wrun_bar_index_phase`, `wrun_bar_closed_phase`); a reference taken as a value
  (`const held = bar.count;`) stamps like the call.
- Box and segment coordinates are output handles bound by a top-level
  `const` (`let`, `var`, and `export const` bind too; a handle may be
  bound below the shape that uses it); the sheet records the output's
  name, never the handle. A section's `toggle` and `when` and a `hover`
  target are handles the same way.
- A typed setting's options belong to its kind, `when` names a declared
  `param.bool`, a `"@<param>"` reference names a setting of the kind the
  spot needs, a preset sets sheet params only, no setting takes a reserved
  name or collides with a name another setting derives (`band_lo`,
  `rth_tz`, `offset_unit`, `market_tick_size`), and the expanded sheet
  stays at or under 1,024 params.

The derived sheet records `generated_from: "declarations"` plus a
`source_digest` (sha256 of the source), serializes canonically (an
unchanged source rewrites nothing), and is DERIVED state from then on:
edit the declaration, never the sheet, and the next build derives the
sheet and the accessors again. In the chart's editor every indicator is
declared this way: a file with `onBar()` and no `output(...)` is refused
at Run ("a file with onBar() needs at least one output(...) statement:
declare what the Indicator draws, e.g. output("value", line, overlay),
and write it in onBar() with out_value(...)").

**Per-bar by default.** On a pan-back the chart computes only the newly
loaded bars when the compile proves that every bar's outputs come from
that bar's own inputs and the settings (the derived sheet then carries
`history_independent: true`). A file whose only memory is instances of
finite-window kit classes (`Sma`, `Wma`, `Hma`, `Bb`, `Stoch`,
`Highest`, `Donchian`, `Ichimoku`, a `History` pushed once per bar and
the rest of the warm-up table), built at the top of the file, at most
rebuilt from settings in `onStart()`, and updated once per bar in a
top-level statement of `onBar()`, settles within W bars instead (the
sheet carries `history_warmup`): the chart reruns only the new bars after
a running start of W bars, the instances' windows summed. A file that
keeps a second mode behind one select, a mode guard
(`atChart = p_timeframe() == 0.0;` first in `onStart()`, then
`if (atChart) { ... } else { ... }`, and `if (atChart) { ...; return; }`
first in `onBar()`), is proven on its first arm alone and settles within
W only while the select reads 0 (the stamp adds a window over the select
at multiplier `WRUN_WARMUP_MODE_UNBOUNDED`). Several selects share one
guard joined by `&&`, each a different select at its first option
(`atChart = p_timeframe() == 0.0 && p_smoothing_type() == pc_smoothing_type_none;`): the
window then holds a term per select, and W stands only while every select
reads 0. Any other file reruns
the whole loaded history on every pan-back, an `Ema`, `Rsi` or `Atr`
file included (a smoothing class remembers its start for good). When
the asked-for math needs nothing from
earlier bars (a reading of the bar's own candle, book, profile or trades),
write it in the shape the proof accepts:

- per-bar values are number or boolean `onBar()` locals, each declared
  with a value; a module `let` holds a number or a boolean, starts from a
  constant, is assigned only in `onStart()` (from settings, constants,
  `Math`, the helpers below and arithmetic, never a module `let`; a
  ternary, no `if`) and is only read in `onBar()`; a module `const` is a
  number or a boolean from literals, arithmetic, earlier constants and the
  kit helpers below (no `Math`); a module table of numbers is read only by
  index and `.length`;
- scratch is a `StaticArray` made inside `onBar()`; a module-level array,
  any kit class (`Sma`, `Cvd`, `History`, ...) or a class of your own
  carries bars (a finite-window kit class such as `Sma` gets the running
  start above instead);
- a celled input is read by index through a local
  `const cells = in_<name>_view();`, bounded by `in_<name>_cells()`;
  settings are read through `p_<name>()` and `pb_<name>()` on number and
  boolean kinds (a list setting's reader and `pt_<name>()` refuse);
- helpers take numbers (or a local array) and return a number or a
  boolean; the calls the proof admits are `isNaN`, `isFinite`, the `Math`
  functions `abs`, `floor`, `ceil`, `round`, `trunc`, `sqrt`, `pow`,
  `min`, `max`, `log`, `log2`, `log10`, `exp`, `sign`, `hypot`, `sin`,
  `cos`, `tan`, `asin`, `acos`, `atan` and `atan2` (no other `Math`
  member), and the kit's `rgba`, `rgb`, `isThemeToken`, `alpha`, `mix`,
  `fromGradient`, `lighten`, `darken`, `red`, `green`, `blue`, `opacity`,
  `transparency`, `toPacked`, `fromPacked`, `multiHas`, `unitToPrice`,
  `inSession`, `sessionDayOpen`, `sessionTradeDate`, `sessionWeekOpen`,
  `sessionGapBefore`, `sizeUnit`, `notional`, `delta`, `deltaPct`,
  `roundTo`, `roundToTick`,
  `epochSec` and the `candles.*` tests (any other kit function, `fromHex`
  included, refuses);
- no `bar.isLast()`, `bar.count()`, `bar.index()`, `bar.isClosed()` or
  `log.*`, no drawing handle or `draw.*`
  declaration, no string slot or string, none of the renderers
  `render.text`, `render.label`, `render.table`, `render.shape`,
  `render.stats_row`, `render.bgcolor` and `render.barcolor`, no frame,
  level, panel, alert, strategy or `displacement_bars`, no `switch`, arrow
  function or `onReset()` body; outputs, `range`, boxes, segments, a
  `render.legend` entry over an output, a `render.hud` card over outputs
  and a heatmap over the bar's cells are fine;
- a scalar feed other than the chart's own candles declares
  `missing: "nan"` (or `"zero"`), since carrying is its default; an
  `interval` or `view` leg, a stream (`candles`, `oi_candles`,
  `volume_profile_candles`) or `intrabar` and a tape
  `history` depend on where the run starts.

When the math needs earlier bars (moving averages and the other kit
classes, cumulative deltas, session profiles, swings, zones), keep the
kit classes and the module state it needs: that file correctly recomputes
its history on a pan-back, and bending it to win the proof is wrong. The
proof never outranks the request either: keep an alert, a drawing or a
note the user asked for, and the file simply recomputes on a pan-back
(Per-bar scripts).

<!-- AUTO: END CODE-FIRST AUTHORING -->

## Bar facts, choices, logs and warnings
Bar number and closed state, named choice constants, console log lines, company dividends, and the seven build warnings that mean a wrong number.

- **Named choices.** Each option of a `param.choice` has a constant `pc_<param>_<label>` (its option index; the label lowercased, every run outside `a-z0-9` an `_`), written once the source spells the prefix: compare `p_mode() == pc_mode_exponential` or `switch (i32(p_mode())) { case pc_mode_exponential: ... }`, never a bare number, so reordering the labels changes nothing.
- **Bar facts.** `bar.index()` (0 on the first row the run holds, every row counted: Pine's `bar_index`, never a hand counter) and `bar.isClosed()` (true once the candle is complete, false on each live run of the forming bar: act once per closed bar) answer only while a bar runs: read them in `onBar()` (`state()` or `finalize()` in the four-function form), never in `onStart()` or at module start (refused by name). Either one derives `abi_version: "wrun-7"` by itself; never write it. `bar.closeTime()` (the close the session gives the bar, epoch seconds, Pine's `time_close`), `bar.isLastRegularBar()` and `bar.isLastBarOfDay()` read the `time` feed like `bar.time()`, the build adding the input.
- **Log lines** (the Console lines above): `log.info("ratio={0:2} vol={1}", ratio, bar.volume())` shows in the chart editor's Console only; the daemon and every server skip it, so never carry a value through a log. The four-function form imports `log` from `./gen/log`.
- **Company dividends.** `input("div", dividends.amount)` (or `dividends.frequency`, the payments a year) reads a US company's cash dividends, one value on each ex-dividend bar (`missing: "carry"` holds the last, `"nan"` its own bar only), served by the chart's browser lane about 400 days back; `ticker: "KO"` names the company, so it works beside any chart. `market.dividend_next_ms()` and `market.dividend_next_amount()` declare the next ex-dividend date (`p_market_dividend_next_ms()`, epoch ms of its New York midnight) and its cash per share (`p_market_dividend_next_amount()`), 0 where unknown and on every host but the chart.
- **Wrong-number warnings.** Seven build warnings mean the file runs but computes a wrong number: fix each before presenting the indicator, as its message says.
  - `WRUN_DECL_UPDATE_IN_BRANCH`: a TA class updated only inside an `if`, a `? :` arm, the right of `&&` or `||`, or after an early return skips bars: update it on every bar outside the branch and use the result inside. Kept on purpose (Pine parity): `// om-allow update-in-branch: <reason of two words or more>` on the line.
  - `WRUN_DECL_UPDATE_SHARED`: one instance updated twice a bar (two sites, or a helper called twice; two `switch` cases or `onReset()` do not count): one instance per site, or `// om-allow update-shared: <reason>`.
  - `WRUN_DECL_SETTING_BEFORE_START`: a four-function file reads a setting at module start, where it is NaN: read it in `init()`.
  - `WRUN_DECL_TIME_PATTERN_UNKNOWN`: a time pattern holds letters the formatter prints as typed (`hh`, `a`, `yy`, `d`): spell it with `yyyy MM dd HH mm ss MMM EEE` and build a 12-hour clock by hand.
  - `WRUN_DECL_CHOICE_NUMBER`: a choice compared with a number: compare with its `pc_` name.
  - `WRUN_DECL_CLOCK_NO_ZONE`: `new Clock()` reads UTC: name the zone (`new Clock("America/New_York")`), or write `new Clock("UTC")`.
  - `WRUN_DECL_HISTORY_AGO_PAST_SIZE`: `h.ago(n)` on a `History` holding n values or fewer is always NaN: build it with `new History(n + 1)` or more.

## Metadata dialect
The `metadata` skeleton — `params` array, `inputSources` keyed by input name, `source` enum — validated at author, build, install and publish; read before writing any `metadata`.

**Metadata skeleton** (the dialect; the structural bullets below and the pin pair rule are validated at author, build, install, and publish; the rest of the pin block is authoring policy):
```json
{
  "id": "my-indicator", "name": "My Indicator", "abi_version": "wrun-1", "warmup_bars": 1,
  "params": [{ "name": "period", "default": 14, "min": 2, "max": 200 }],
  "inputSources": { "close": { "source": "ohlcv", "field": "close" } },
  "inputs": [{ "index": 0, "name": "close" }],
  "outputs": [{ "index": 0, "name": "value", "plot": "line", "panel": "overlay", "unit": "price" }]
}
```
- `params` is an ARRAY of `{name, default, min?, max?}` objects with unique names; each compute param is read in `init()` through its `p_<name>()` accessor (underneath, values reach the module positionally in declaration order and the accessor pins that slot; a style knob keeps its position zero-filled, so its neighbours never shift).
- `inputSources` is keyed BY INPUT NAME and each input must have a matching entry: `inputs[i].name` == the key. Feed sources need `field`. `inputs[i].index` is the slot `in_<name>()` reads; index 0 is the PRIMARY input and sets the grid every other input aligns to.
- Scalar `source` must be one of: `ohlcv`, `trades`, `funding`, `oi`, `liquidations`, `implied_volatility`, `skew`, `token_supply`, `odds`, `metric`, `time`, `series` (there is no "market"/"price" source; close prices are `ohlcv`+`close`), or a chart-only class: `etf_flow`, `etf_holdings`, `etf_premium`, `volatility_index`, `long_short_ratio`, `options_oi`, `options_volume`, `ethena_positions`, `economic`, `treasury_balance`, `bitfinex_funding`. The chart's browser lane serves those eleven; the daemon and the hosted alerts lane refuse each by name (`wrun_<class>_unsupported`) before any fetch, and §"Source-declared indicators (code-first)" spells their knobs. A `time` input carries a fact of the primary bar (field `bar_open_sec`, its open in epoch seconds, the default; `trade_date`, epoch seconds at 00:00 UTC of its exchange trade date; `session`, 1 regular, 2 pre-market, 3 after-hours, 0 closed; never the primary input); every host, the daemon included, reads `trade_date` and `session` on the venue's own calendar (CME's from the 17:00 Chicago open, New York's on US stocks, the UTC date on 24/7 venues) and refuses both by name (`wrun_time_facts_unsupported`) on a session venue whose calendar the shared session facts do not carry. A `series` input has `ref` instead of `field`, is never primary, and needs the daemon (§"Snapshots, panels and pane placement").
- Celled classes (`cellType: "array"` + `max_cells` on the input, the sheet at `abi_version: "wrun-2"`), nine, with their tuple widths: `volume_profile` (`[low, high, buy, sell]`, 4), `book` (`[price, size, side]`, 3, `block_size` required), `tape` (`[offset_ms, price, size, side]`, 4, one floor required, `min_value` (dollars: `size` is then the print's dollar value) or `min_size` (stored size), a number or a param handle; `history` `"0"` or up to `"30d"`: the chart seeds it from the large-print lane, the daemon serves live prints only and refuses a non-zero `history` by name; a second tape may take `needed_by` and reads zero prints off its markets), `intrabar` (`[offset_ms, open, high, low, close, volume]`, 6), `trade_volume_by_size` (`[bucket, buy_usd, sell_usd, buy_count, sell_count]`, 5, `bucket` 1..7 by the USD size of an order), `options_chain` (ten values per listed contract, the live row only), `candles` (`[offset_ms, open, high, low, close, volume]`, 6) and the two streams on the `candles` rules, `oi_candles` (`[offset_ms, open, high, low, close]`, 5: the leg's open interest candles in the venue's own units, coins or contracts, unless `currency: "USD"`) and `volume_profile_candles` (`[offset_ms, low, high, buy, sell]`, 5: one tuple per price row of each closed leg candle, the rows of one candle sharing its `offset_ms`, ascending by price; `ticks_per_bar` and `currency` as on `volume_profile`; `max_cells` REQUIRED, at least `bars`: the rows one candle holds times `bars`); the chart serves every class, and a `book`, `tape`, `volume_profile` or `intrabar` input and the three streams may name another market with a `symbol` + `exchange` pin (§"Input pins": for now the chart app refuses a pinned `volume_profile` or `tape` by name, and `trade_volume_by_size` and the option classes read the chart's own market); the daemon serves `intrabar`, the three streams (volume profiles in the venue's base buckets only: `ticks_per_bar` above 1 is refused by name, `wrun_volume_profile_ticks_unsupported`) and live `tape` and refuses `trade_volume_by_size` and `options_chain` by their own names; the hosted alerts lane refuses `oi_candles` and `volume_profile_candles` by their own names (`wrun_oi_candles_unsupported`, `wrun_volume_profile_candles_unsupported`). The option classes are the chart's browser lane's alone (the cloud, alerts and the daemon refuse each by its own name, `wrun_<class>_unsupported`, the strike rows by `wrun_options_chain_unsupported`). The chain classes `option_strikes` (12), `option_contract_state` (13, the live row only), `option_surface` (9 per expiry), `option_prints` (16, `min_premium` REQUIRED, `overflow: "largest"` keeps a busy bar's largest premiums), `option_contract_flow` (17), `option_prints_v2` (19: the prints with `block_key`, `rfq_key` and `legs`, `structure` `"all"`, `"blocks"` or `"rfq"`, its own refusal code) and the scalar `option_daily` and `option_stats_10m` read the chain their `venue` word picks on crypto, CME and US stock charts (the `options_chain` words; absent reads `"auto"`, the chart's own chain) and one book of it (`book`: `"auto"`, the book named like the coin, or one book's name such as `"BTC_USDC"`), one chain per indicator across all of them (`wrun_options_chain_one_venue`); the scalar `options_flow` reads the chart's own underlying on every plane, its scope words per plane and one book under `scope: "ticker"`; US listed options stay under the US options access rule; a crypto or CME print carries the taker's side; sizes are in coin on a crypto chain and in contracts on OPRA and CME, prices in USD per unit of the underlying, and `market.option_multiplier()` (100 on OPRA, the root's point value on CME, 1 on a crypto chain, 0 where the host does not know it: draw no premium then) turns size times price into USD. Every celled option tuple ends with a `present` mask (`hasBit`, `isPartial` for bit 14, the partial bar) and tickers ride as symbol codes (`decodeSymbol`). kScript `ltf()` -> `intrabar.cells`: `input("m1", intrabar.cells, { interval: "1m", max_cells: 60 })`, the `interval` REQUIRED and a whole divisor of the chart's from the eight interval words (finer than the chart's: a coarser leg is `ohlcv` with an `interval` and a `view`), the selector's own market or a `symbol` + `exchange` pin (kScript `ltf(interval, type, symbol, exchange)`), ohlcv only, `max_cells` at least the finer bars per chart bar (a 1h bar holds 60 1m bars, `wrun_intrabar_ratio_over_cap` names both numbers); the tuple carries `offset_ms` (kScript's `c[0]` = `in_time_sec() * 1000 + offset_ms`) and CLOSED finer bars only (an Indicator is FRESHER than the browser kScript lane, which froze `ltf` cells after the fetch); a covered bar with no finer bars reads 0 cells, a bar the finer history does not reach reads -1, blocks are never truncated. `candles.cells` is a leg's CLOSED candles as a stream: `interval` REQUIRED (any of the eight words: finer than, equal to or coarser than the chart's), `bars` the depth, the selector's market or a `symbol` + `exchange` pin; the first delivered row carries the backlog, each later one the candles that closed since; `max_cells` may be left out (the build declares max(bars, 2)); never index 0, so a lean file keeps a scalar `input` line above it. `oi_candles.cells` and `volume_profile_candles.cells` take the same `interval`, `bars`, `chart_interval_below` and pin, no `view` (read the forming hour from a scalar `oi` input or the bar's `volume_profile.cells`; a scalar `oi` input pinned with the same `symbol` + `exchange` carries that market's forming value live, while its `oi_candles` stay closed candles). A scalar `oi` input reads dollars by default, or the venue's own units under `currency: "Coin"`. v1 limits: the daemon clamps leg history to what the key's data plan serves (about 365 days; 167 hours on Free) and puts a note naming the served start on the run, while the chart reaches <!-- caps: chart_history_bars chart_history_bars_1h chart_history_bars_30m chart_history_bars_5s chart_history_bars_1s -->15,000 candles per interval, 25,000 candles on `1h`, 50,000 candles on `30m`, 34,560 candles on `5s` and 172,800 candles on `1s`<!-- /caps -->; backtests and screens refuse every celled package, `intrabar` and the three streams included; an intraday `candles` leg pinned to a 24/7 market over a session-market chart can carry more than `max_cells` on the first row after a weekend (raise `max_cells`, or read in-bar candles through `intrabar`).
- A `shape_where`/`color_by` gate must be a DIFFERENT output (usually `"plot": ""` data-only); an output cannot gate or color itself.

## Input pins
Fixed-market pins (`symbol` + `exchange` together, per class; the primary follows the selector); `interval` pins are legal, as-of, with views; and leg depth.

**Cross-symbol pins.** A non-odds, non-time FEED source may pin `symbol` and `exchange` TOGETHER so a secondary input reads a fixed reference market while the rest of the package follows the selector: `"btc_close": { "source": "ohlcv", "field": "close", "symbol": "BTCUSDT", "exchange": "BINANCE_FUTURES" }` gives any alt selector a BTC context input (ratios, cross-venue context). The pair rule is SCHEMA-ENFORCED: a lone `symbol` or a lone `exchange` is refused with the issue on the missing half (`feed sources pin a fixed market with symbol AND exchange together (never one alone: symbols are venue-native, so a lone symbol or a lone exchange names a market that does not exist on that venue); pin both, or omit both to follow the selector`). The rest is authoring policy the schema cannot check:
- Pin `symbol` and `exchange` together, never one alone: symbols are venue-native strings (`BTCUSDT` on BINANCE_FUTURES is `BTC` on HYPERLIQUID).
- Keep the PRIMARY input (index 0) selector-following; pins belong on secondary context inputs. A package with every input pinned computes the same value for every selector symbol (screens and chart legends mislabel it).
- Per class: the chart's hosts take a pin on a SECONDARY input of a feed class (`ohlcv`, `trades`, `oi`, `funding`, `liquidations`; `implied_volatility` and `skew` on `DERIBIT` alone, the coin as `symbol`) or a celled class (`book`, `tape`, `volume_profile`, `intrabar`, `candles`, `oi_candles`, `volume_profile_candles`). `trade_volume_by_size`, the polled chart-only classes (`etf_flow`, `options_oi` and the rest), the options chain, its strike rows and the option cells read the chart's own market or coin, and a pin on them is refused by name. Beside `ohlcv`, `trades`, `intrabar` and the streams, the chart app reads a pinned `book`, `oi`, `funding` or `liquidations` input, and for now it refuses a pinned `implied_volatility`, `skew`, `volume_profile` or `tape` input by name until those lanes read another market. A pinned scalar `oi` input with no `interval` carries that market's forming value live; its `oi_candles` stay closed candles. The daemon and the hosted alerts lane read a pin on every class they serve.
- Cross-symbol price/notional arithmetic is only dimensionally sane under the shared default USD quote (normalization covers ohlcv/trades/oi). Never mix with `quote: COIN`; avoid native-cross raw symbols (no per-source quote override).
- Exceptions: `odds` keeps its own rule (conditionId as `symbol`, exchange implicitly Polymarket); `time` takes no knobs; do not pin `metric` composition sources.
- Packages with cross-symbol pins are UNVERIFIED on hosted charts: keep them off `chart_indicator_add` until the chart lane verifies pins (odds-pinned packages chart as they always have), and a signal on a pinned-package metric must use `eval: "bar"` — `marketplace.md §"Indicator packages"`.

**Interval pins and the as-of clock.** `interval` is an independent pin on any feed source (odds included), and it is legal. A symbol/exchange pin alone still reads on the SELECTOR's interval and quote; an `interval` pin moves that one source onto its own grid, `"btc_4h": { "source": "ohlcv", "field": "close", "symbol": "BTCUSDT", "exchange": "BINANCE_FUTURES", "interval": "FOUR_HOURS" }`, and a bare `{ "source": "ohlcv", "field": "close", "interval": "DAY" }` reads the selector's own market on the daily grid. Causality is the engine's job, not the author's: a source COARSER than the primary grid (an explicit coarse pin, or an unpinned secondary that inherits the selector's interval when the primary input is pinned finer) contributes to a primary row only as-of its candle CLOSE, `candle.ts + sourceSec <= min(now, row.ts + primarySec)`: the value becomes visible on the first primary row whose own close is at or after the source candle's close, and never before evaluation time, so a forming 4h candle never leaks its final value into the 1h rows under it, live or historical; sparse coarse observations (odds) carry the latest CLOSED observation forward; an observation older than two source intervals before the window head reads as not-ready. Equal or finer sources align by bar open, row for row, exactly as an unpinned source does. Any interval validates; compatibility with the primary grid is resolved at runtime, not by schema. What it costs: a coarse leg needs its own history (the fetch widens by two source intervals) and its value steps once per source candle, so a `DAY` pin on a `MINUTE` primary is a step function. Hosted chart runs apply this same clock to interval-pinned inputs (the build writes the sheet's interval as the enum word, `FOUR_HOURS`, whatever the declaration spelled, so every host reads one spelling); the in-browser run of a pinned package is being brought onto it, so until then preview a pinned package on your machine.

**Views of a pinned leg.** An `interval`-pinned input carries one of three readings, chosen with `view` (absent = `"confirmed"`), each its own input slot read through the ordinary `in_<name>()` and each computed by the HOST at alignment, never by the module. `"confirmed"` is the rule above: the latest leg candle closed as of the row's close, carried forward, `NaN` before the first one under `missing`, gating readiness as today. `"forming"` is the row's own leg bucket folded AS-OF from the leg market's rows at the PRIMARY interval up to and including this row (open = the bucket's first primary open, high = max, low = min, close = the last joined row's close, this row's when the market has a row at its ts, volume = sum; the declared field picks the component; every row of the leg market inside the bucket with ts <= the row's ts joins, whether or not the primary grid has a row at that ts, and never-partial is judged on the fold source's own coverage): an own-market `ohlcv` leg folds the primary rows themselves, a pinned-market `ohlcv` leg (`symbol` + `exchange` beside `interval`) folds that market's rows at the primary interval as a second fetch beside the leg candles (the daemon preview reads that market's live bar off the same fetch), an own-market `oi` leg folds its rows per component the same way (open = the first real observation's open, high = max, low = min, close = the last close) and an own-market `funding` leg folds its `rate_*` (or `predicted_*`) family the same way, the declared field's suffix picking the component (`rate_close` = the bucket's last observation, `rate_high` = its max; `NaN` when none yet; a gap-fill row with no real observation never enters a fold); legs up to `WEEK`; it never gates readiness, and on the closing row it equals the confirmed value. `"is_new_period"` is `1` on a delivered row whose confirmed leg candle differs from the one the previously delivered row held (the first delivered row reads `1` when a candle is held), else `0` (`0` on the live forming row until its close lands the next candle); it never gates readiness, so a ring or a per-period reset keys on it instead of on bucket math. The rule to write by: inside your own handler you read `forming`, every other input reads `confirmed`. Code-first, `input("close_4h", ohlcv.close, { interval: "4h" })`, `input("close_4h_live", ohlcv.close, { interval: "4h", view: "forming" })`, `input("new_4h", ohlcv.close, { interval: "4h", view: "is_new_period" })`, or all three readings from ONE declaration with the `views` sugar: `input("close_4h", ohlcv.close, { interval: "4h", views: "forming,is_new_period" })` derives `close_4h` (confirmed), `close_4h_forming` and `close_4h_is_new_period`, in that order right after the base slot, same source, field and pins, read through `in_close_4h()`, `in_close_4h_forming()` and `in_close_4h_is_new_period()`; the sheet stays explicit (three `inputSources` entries, `views` never lands on it), so every host reads it unchanged. `views` is a comma string like `bindingClasses`, listing only the extra readings (`confirmed` is the declaration itself); it is refused beside `view`, without an `interval` pin, on a duplicate or unknown name, and a derived name that collides with a declared input refuses by name. In a hand sheet, `"view": "forming"` beside `"interval"`. Typed-feed interval pins (own-market `funding` / `oi`, coarser than the primary) bucket by the clock on every host: `"confirmed"` = the feed's last observation inside the latest CLOSED bucket (bucket end <= min(now, ts + P); an `oi` bucket folded per component, a `funding` bucket the same fold over its `rate_*` or `predicted_*` family, `rate_close` reading the last observation and `rate_high` the max), carried forward under `missing: "carry"` (abstaining before the first held bucket), `NaN` for a closed empty bucket under `missing: "nan"` (`0` under `"zero"`), `NaN` before the first closed bucket; `"forming"` = the row's own bucket folded from the observations up to and including the row, `NaN` when none yet; `"is_new_period"` = `1` on the delivered row whose held closed bucket differs from the previous delivered row's, so it fires on a bucket close with or without an observation; the feed is fetched at the primary interval and bucketed by the host (a typed feed pinned to a fixed market, or declared bindable, keeps the candle clock). `WEEK` legs open Monday 00:00 UTC on every host (every leg up to `DAY` floors from the epoch), and the whole-multiple rule reads seven days on them. Refused by name: a `view` without `interval`, on the primary input (it IS the forming bar), on celled, `time`, `metric` and `series` sources, beside `binding`, and `"forming"` off `ohlcv` or an own-market `funding` / `oi` leg (a pinned-market typed feed reads confirmed), past `WEEK`, or over a primary that is not own-market `ohlcv` or is bindable (`binding: "optional"`: a use could rebind the rows the bucket is folded from, so the plan checks the primary again after bindings resolve; the rule holds for every forming leg, pinned-market and typed-feed ones included). Four rules every host shares: a viewed leg must be a whole multiple of the primary interval and coarser than it (`FOUR_HOURS` over `HOUR`, `WEEK` over `DAY`; never equal: the primary bar is already the forming view, and an equal-span confirmed reading would expose the still-forming candle), refused by name at the sheet when the primary pins its interval and at plan time otherwise (a chart also reads the `confirmed` and `is_new_period` views of a finer leg, as of its candles' close: on a closed bar the last finer candle inside it, and a new period on each bar a finer candle closes in); the new-period signal compares delivered rows only (its cursor advances on every primary row whatever another input's readiness does), so a row another input abstains never swallows a landed candle and input order never moves the `1`; the forming fold keeps validity per component, so a `NaN` high on one bar never discards that bar's close, low or volume; and a bucket is never shipped partial: the fold's read reaches back to the bucket's start (the primary fetch for an own-market leg, the second fetch for a pinned-market one), and a bucket the data still does not reach from its start reads `NaN` in every component.

**Leg depth, offsets and history (scaffold 33).** `bars` (1..5000) on an interval-pinned leg or a stream input (`candles`, `oi_candles`, `volume_profile_candles`) is the leg's fetch depth in its own candles, counted back from the leg bucket holding now; it only deepens the automatic pre-roll (one leg span before the head, two on a coarser leg) and is refused on the primary and on any input that is not a leg. `offset: N` (1..500, with `interval` only) reads the leg candle N candles before the confirmed one; the build writes `view: "offset"` beside it, the input reads `NaN` (0 under `missing: "zero"`) until N + 1 candles are held, never gates readiness, and pre-rolls N more leg spans. The kScript map: `htf()` / `request()` confirmed -> the `confirmed` view; `mode: "developing"` -> `"forming"`; `offset: N` -> `offset: N`; `request(..., { bars: N })` -> a `candles` stream with `bars: N` (on a scalar pin `bars` deepens only the fetch, never what the module reads); calendar tokens `"1W"` / `"1M"` / `"1Q"` / `"1Y"` -> a `1d` `candles` stream through `./sdk/candles` `Periods(period.WEEK | MONTH | QUARTER | YEAR)` (`confirmed(n)` the closed periods newest first, `developing()` the current one; a `1w` stream reproduces the engine's weekly-backed `"1Q"` / `"1Y"` bit for bit when the `Periods` is told so with `period.WEEK` as its third argument (`new Periods(period.YEAR, 2, period.WEEK)`), which clocks on the row's week start and files a straddling week under the period it opens in; the leg is declared, never inferred from the candles); `vwap(anchor="quarter" | "year")` -> `Periods(...).developing()` `pv` / `pvVolume` plus the forming day's own bars; `requestBars(sym, tf, { bars: N + 1 })` -> a `candles` stream with `bars: N` read through `CandleList(N)` (N closed candles; kScript's last row is the forming candle, the `forming` view); a developing request's running open on any bar (Woodie pivots read it on a period's first bar) -> a `candles` input with `view: "forming_open"`, on every row the open of the leg candle holding it as `[offset_ms, open, NaN, NaN, NaN, NaN]` (settled once that candle trades, so it never looks ahead, the forming candle's rows included; an empty block where no leg candle holds the row; no `bars`, `max_cells` 1) beside the stream's folded periods; `ltf()` -> `intrabar`. A yearly VWAP, whole: `input("close", ohlcv.close); input("d", candles.cells, { interval: "1d", bars: 400 }); output("yvwap", line, overlay); const year = new Periods(period.YEAR); function onBar(): void { year.load(in_d_view(), in_d_cells(), bar.time()); out_yvwap(year.developing().vwap()); }`, feeding EVERY row's block (an empty one moves the period clock); a period that began before the stream's first candle reads `NaN`, never partial.

- Permissions: `read:openmarket` covers every feed source and is required whenever any FEED source follows the selector (metric and time sources need no permission), so the standard shape needs only `read:openmarket`; templates already carry it. Venue reads (`read:binance`, `read:bybit`, `read:hyperliquid`, `read:polymarket`) are a NARROWING option only for packages whose every feed source pins one of those four venue families; the check fires only when `read:openmarket` is absent, and a pin outside those families still requires `read:openmarket`.

## Bindable odds inputs
Per-use bindings: an odds input declared `binding: "required"` takes any Polymarket market; a feed or metric input declared `binding: "optional"` reads what the call names.

- Bindable inputs: a scalar feed or metric input may declare `binding: "optional"` with `bindingClasses` (the classes a use may bind it to, as one comma-separated string in code-first declarations: `input("close", ohlcv.close, { binding: "optional", bindingClasses: "ohlcv,funding,oi,metric" })`; `ohlcv`, `funding`, `oi`, `liquidations` and `metric` are the bindable classes; a sparse class such as `liquidations` on the primary input needs `missing: "zero"` or `"nan"` declared on that input, or the binding is refused). Unbound, the input reads its declared source; a use may bind it to a feed (`sourceBindings: { close: { source: "oi", field: "close" } }`, or by the feed metric's name, `{ close: { metric: "open_interest" } }`) or a metric (`{ close: { metric: "rsi" } }`). The stock `zscore`, `wma`, `sma` and `ema` declare `close` this way.
- Bindable markets: an odds input may declare `binding: "required"` INSTEAD of a pinned symbol: one published package then serves ANY Polymarket market, with the conditionId supplied per use (`sourceBindings` on the alert/signal operand or metric query, `om metric get --bind input=0x...`). Never both on one input; a bindable input's outcome comes from the binding (metadata `outcome` is refused); screens refuse bindable packages (no per-row market exists).

**Bindable odds metadata, the exact shape** (copy it; the schema refuses symbol+binding, outcome+binding, and exchange on odds; `panel: "lower"` puts a small-magnitude output in its own pane, where chart preview draws it on v2-aware charts; overlay outputs share the price axis; preview is a bindable package's only chart surface either way):
```json
{
  "id": "pm-mom", "abi_version": "wrun-1", "warmup_bars": 1,
  "params": [{ "name": "period", "default": 5, "min": 1, "max": 200 }],
  "inputSources": { "yes_odds": { "source": "odds", "binding": "required" } },
  "inputs": [{ "index": 0, "name": "yes_odds" }],
  "outputs": [{ "index": 0, "name": "momentum", "plot": "line", "panel": "lower" }]
}
```

## A package that trades
The door for an order builder, per-fill logic or a rule no condition or sizer expresses: an Indicator package whose source declares `strategy(...)`; read before authoring one.

- Pick: `strategy.md`'s intro is the menu; this door is for what its rows do not place.
- Replay: `backtest_run` or `backtest_spec` with `wrun_strategy: "@scope/name"`, `params` by declared name.
- Pages: `docs/indicators/strategies/`, starting at `overview.md`, `first-strategy.md` and `writing-strategies.md`; the tester's output reads with `reading-the-tester.md` and `stats-reference.md`.
- Templates: `strategy-ma-cross` (a moving-average cross: `strategy({ initialCapital, qtyType, qtyValue, commissionPercent, slippageBps })`, `Cross.update`, `strategy.long("L").send()` and `strategy.closeAll()` in `finalize()`, a `range(...)` ribbon and cross marks on price) and `strategy-risk-reversion` (an RSI reversion: `risk_pct` sizing each entry by the loss at its stop (`.qty(equity * risk_pct / 100 / (stopDistance * pointValue))`, `pointValue` from `market.point_value()` (1 where unknown), capped by the equity; a size is in contracts on a future), `strategy.exit("Protect").from("Dip").stop(stopPrice).limit(targetPrice).send()` re-armed while `strategy.positionSize() > 0`, both distances in ATR, each trade's rails as line handles); scaffold one on `wrun_author` and edit that shape.
- Declaration options, each off until set (a strategy that sets none behaves as before): `processOrdersOnClose: true` fills a market order at the signal bar's close instead of the next open; `bracketsOnEntryBar: true` makes stops and targets live from the entry fill's own bar; `commissionPerContract` and `commissionPerOrder` add a flat fee per contract and per order (spot); `allowEntryIn: "long"` or `"short"` lets only that side open a position (default `"both"`); `maxDrawdownPercent: 20` halts trading once the drawdown reaches 20 percent (0 off).
- Calls (any one derives `"wrun-7"` by itself): `strategy.tickSize()`; `.profitTicks(n)`, `.lossTicks(n)` and `.trailTicks(n, offsetTicks)` on an exit; `.stop(s).limit(l).sendStopLimit()` for a stop-limit entry; `strategy.closeQty(id, qty)` and `strategy.closePercent(id, percent)` close part of the trades under `id`, oldest first; `.comment(text)` on a builder or `strategy.comment(text)` labels the row's next order call in the Strategy Tester (at most 64 bytes; a comment no order call takes refuses). Read the trades in `onBar()`: `strategy.closedTrades.profit(i)` for `i` from `firstIndex()` to `count() - 1` (<!-- caps: strategy_trades_per_run -->10,000 closed trades kept per run (older ones trimmed)<!-- /caps -->, every total still counting them) and `strategy.openTrades.entryPrice(i)` from 0 (the oldest) to `count() - 1`; the fields are `entryPrice`, `entryTimeSec`, `entryBar`, `size`, `profit`, `fees`, `maxRunup`, `maxDrawdown`, plus `exitPrice`, `exitTimeSec` and `exitBar` on a closed trade; outside the range reads NaN.
- Build: the same loop (§"The authoring loop").

## Chart placement and styling
Declare numeric plot placement and styles in the sheet; use this section for palettes, gates and style knobs.

**Chart placement basics**, per output: `plot` is one of `line|bar|area|histogram|candle|shape|scatter|inset` (or `""` for data-only), `panel` is `overlay` (price chart) or `lower` (own pane), `unit` (`price`, `%`, else abbreviated) sets the axis format. Insets, frame panels and anchored handles have their own placement rules in §"Snapshots, panels and pane placement". `wrun_author`'s `display_name` names the package in chart legends and listings.

**Chart styling** for numeric outputs is declared in metadata: the module emits decisions and the sheet maps them to looks. Handle styling uses the generated drawing API (§"Snapshots, panels and pane placement"). Vocabulary:
- Static, on any output: `color`/`colors`, `width`, `opacity`, `line_style`.
- Per-bar coloring: emit the decision as an ordinary output (e.g. regime 0/1) marked `"plot": ""` (data-only, never drawn), then on the styled output set `color_by: "<that output>"` + a `colors` palette (at least 2 entries); each bar's floored value indexes the palette; a missing or out-of-range index falls back to entry 0. An output cannot color itself.
- Gated markers: a `plot: "shape"` output with `shape_where: "<gate output>"` renders only where the gate is nonzero.
- Line shape: `join_gaps: true` on a line joins it across bars with no value instead of breaking there; `show_last: N` draws an output (not an inset) on its last N bars only (the run still writes every bar and alerts read every bar; a fill draws only where both its sides draw, so keep a fill on every bar by filling between two outputs without `show_last` and drawing the visible line as its own output).
- Under the candles: `behind_candles: true` on a `range(...)` paints the band under the candles (the edge outputs stay above), `behindCandles: true` on a `box(...)` its boxes; price pane only, and an Indicator that homes below the chart may not put a range or fill under the candles (an overlay `box(...)` there still goes under).
- Shifted tints: `displacement_bars: N` (-500..500) on `render.bgcolor` or `render.barcolor` paints the tint computed on bar i on bar i + N, as on an output.
- Band declarations: `ranges[].upper/lower` (`range(...)` code-first) reference two rendered outputs and the browser draws a filled band between them (edge width, line style, palette, or a vertical `gradient` with its `gradient_mode` span in place of the flat tint; §"Source-declared indicators (code-first)" spells both). `fills[].between` is accepted but not drawn; a fill between two line handles has no object, so use per-bar `box(...)` slices for that shape.
- User style knobs: a param with `style: { "output": "<name>", "property": "color"|"width"|"opacity"|"lineStyle" }` never reaches the module (no `p_` accessor, its slot stays zero-filled), shows in the settings dialog (color knobs take string defaults like "#22c55e"), and redraws without recompute. Param names are lowercase (`line_color`).
Emit decisions in the module and declare plot styles here; author/build validation names broken references.

## Snapshots, panels and pane placement
Choose per-bar history, a run snapshot or a persistent drawing to match the requested view; use these words for profiles, panels, compact widgets and HUDs.

Name every dependency, match each frame's payload to its consumer, and preserve
missing values. Declare only the families the requested view needs.

### Frames and panels

Declare `frames[]` with `frame(name, { max_bytes })` from `./sdk/declare`.
Write UTF-8 JSON in `finalize()` through `./gen/frames`: a frame rebuilt per
bar or live tick is built with `fb_clear()`, `fb_text(s)`, `fb_str(s)`,
`fb_int(n)`, `fb_f64(x, decimals)`, `fb_num(x)` and sent with
`writeFrameBuffer(slot)` (allocation-free); a small one-shot string goes
through `writeFrame(slot, json)`. The slot is the bound `frame()` result or
generated `FRAME_<NAME>`.
Frames require `wrun-4`: each slot holds the latest snapshot for the whole run,
never a history row. An unwritten frame omits its view; malformed payloads refuse
selection. Up to 8 frames, 96 KiB each; frames and strings share 2 MiB in transport.

| View | Sheet and declaration | Payload and bounds |
| --- | --- | --- |
| Docked profile | `levels[]`; `plot.levels({ name, frame, dock, width_frac, poc, labels })` | Frame `{ prices, values, colors? }`: 1..512 strictly monotonic prices, matching values, null gaps; at most 4 profiles; left/right dock, width fraction 0.05..0.5. |
| Separate panel | `panels[]`; `panel.bars`, `panel.line`, `panel.scatter`, `panel.histogram`, `panel.pie`, `panel.heatmap`, `panel.table`, `panel.tiles` | Every declaration binds a frame and names `name`, `title`, `x` and `place`; frame `{ rows }`. At most 8 panels. |
| Price ladder | `drawings[]`, kind `ladder`; `draw.ladder({ name, frame, side, divider })` | Frame `{ rows, divider? }`: 1..64 `[price, value, fraction, color?]` rows; fraction 0..1, value nonnegative; side left/right. |
| Text feed | `drawings[]`, kind `feed`; `draw.feed({ name, frame, anchor, offset, z })` | Frame `{ lines }`: 1..50 `[time, text, color?]` lines; time in epoch milliseconds, text 1..80 characters. |

Panel `x` is time, index or category; `place` is below or side. Bars, line and table
declare 1..8 `series`; other kinds omit it. Histogram and heatmap use category x.
Bars/line rows carry a key followed by one value per series; table rows contain
only cells. Time keys use epoch seconds. The general cap is 2000 rows; table has
32 rows, pie and tiles 24. Styled table cells and tiles can carry 1..64-point sparks.

### Insets and compact widgets

`outputs[].plot: "inset"` plus `inset` is `out.inset(name, { dock, height_px, shape })`:
a per-bar numeric output, written through `out_<name>` and `emitRow()` like any
other output. Dock top/bottom, height 16..120 px, shape histogram/area/line.
Insets work on every ABI. Ordinary lines use `output(name, line, overlay)`;
`out.line` is not a declaration in this SDK.

`draw.card(name, { title, rows, anchor, offset, z })` declares a `drawings[]` card:
at most 8 cards, 12 rows each. A row's `spark: { output, window }` names a numeric
output and takes its last 2..64 ready values, oldest first, independently of text.
`draw.meter({ name, label, fraction: { output }, ramp, text, anchor, offset, z })`
reads the last ready fraction output: emit 0..1, use 2..5 ramp colors; text is a
literal or `{ slot }`. Cards and meters need no frame. All drawings share a
64-declaration cap; the expanded render selection has a separate 8 MiB cap.

### Anchored handles and watch series

Declare `handles.line`, `handles.box`, `handles.label` or `handles.polyline` with
an optional `anchor` default. These populate the sheet's `handles` map and require
wrun-3 or later. Runtime objects come from `draw` in `./gen/draw`; after `set`,
`.anchor(ANCHOR_TOP_LEFT)` places them in CSS pixels from that pane spot.
The nine corner/centre spots change both axes; top/bottom change only y,
left/right only x. Unanchored x is epoch seconds and y is price.
Right/bottom offsets point inward; negative offsets are allowed, with no implicit
inset. `ANCHOR_CHART` restores chart coordinates. A label handle also takes `align`
(`left`, `center`, `right`): the text edge that sits on x, (x, y) staying the anchor
point; `handles.label({ align: "left" })` is the default, `.align(ALIGN_RIGHT)` or
`style.align(label, ALIGN_RIGHT)` changes a live label, `ALIGN_DEFAULT` restores
centred text. A label's `style` also takes a pointer look, `"pointer_up"`, `"pointer_down"`,
`"pointer_left"` or `"pointer_right"` (`.style(LabelStyle.PointerUp)` live): a box whose notch
tip sits on the point, Pine's `label.style_label_up` and the rest. `handles.box({ behind_candles: true })`
paints every box handle under the candles. Reuse object ids across bars: <!-- caps: live_handles_per_kind live_handles_total draw_calls_per_row polyline_points polyline_points_per_run -->1,000 live handles per kind, 1,500 live handles in all, 4,096 draw calls per row, 100,000 points per polyline and 524,288 points across the live polylines<!-- /caps -->.

Drawings that land on most bars (prints, liquidations, flagged candles, a level set
on its own bar) are `plot.marks`, `plot.spans` or `plot.rays` sections, never a pool
of handles recycled across bars: no ids, no deletes, no live cap. Write them in
`onBar()` with the generated `out_<name>_mark(slot, price, qty, side, fills, offsetMs)`,
`out_<name>_span(slot, top, bottom, lengthBars, style, word, extend)` and
`out_<name>_ray(slot, y1, y2, lengthBars, style, word, extend)`. A span or ray that
starts before the bar writing it is timed:
`out_<name>_span_at(slot, top, bottom, startTs, endTs, style, word, extend)` or
`out_<name>_ray_at(slot, y1, y2, startTs, endTs, style, word, extend)`, both ends epoch
seconds the script stored from `bar.time()` (exact on the chart's grid, where a bar
count is not; a bar's close is `bar.closeTime()`; an end not after the start
reads the start), one writer kind per section. `side` or `style` picks a `colors`
entry, `word` one of `words`, `offsetMs` is ms after the bar's open (`x: 1`),
`lengthBars` counts bars after its own, a nonzero `extend` runs to the right edge.
Every bar starts empty; the four-function form calls `out_<name>_clear()` in
`finalize()` before its writes. Handles are for a few objects, long-lived or rare:
arbitrary text, polylines, objects updated by id later, anything off the price pane,
and objects that come a few times a chart (a finished
session's box, a broken zone, a swing-to-swing line): a section spends its slots on
every bar, record or not, so for tens of objects a chart handles paint cheaper
(measured; the three templates that tried timed spans stayed on handles). Limits: a
run-of-bars record starts at its own bar (a negative `lengthBars` or `offsetMs` reads
0); 1 to 64 `slots` a declaration, one record per slot per bar (a slot out of range
stops the run); 256 outputs a file (a slot is 3 on marks, 4 on spans and rays, 5
timed); 4 sections a kind; a mark's caption is its bare `qty` (no prefix, suffix or
plus sign); at most 16 `words`; colours from the section palette (2 to 4 on marks, 1
to 8 on spans and rays). Sections draw on both chart lanes: in the browser, and from
OpenMarket's servers for a Protected Indicator (the hosted wire carries the section
and its rows to a chart that draws them; a timed one needs a chart that advertises
`wrun-batched-v2`, an older chart keeps it off its hosted lane by name). The Enterprise
hosted pairs admit none.

Declare a series input in code: `input("aqi", series.value, { ref: "@scope/name",
missing: "carry" })`, `ref` a published feed's `@scope/name` or, on the daemon only,
`watch/<slug>/<key>`, and `missing: "carry"` (default) or `"nan"`. The derived sheet
entry is `{ source: "series", field: "value", ref, missing }`; a hand-written sheet
may leave `field` out. Series works on every ABI, is never the primary input and
reads the feed its `ref` names, never a market pin. Read it through `in_<name>()`. Values bucket to the primary
grid; the last reading wins and carry uses only an earlier or current bucket. Charts
read `@scope/name` feeds on 1m to 1W bars behind `wrun-feed-v1`, and a line-only
`chart_indicator_preview` does not prove any frame or HUD rendered.

<!-- AUTO: ARGUMENT CONTRACT — do not edit by hand. Regenerate with `bun packages/cli/scripts/gen-skills.ts` -->

## Argument contract

What each tool here fills in when a field is omitted — the defaults and omit-rules its schema states on top-level fields and one object level down; prose never restates them.

- `wrun_create`
  - `dir` — Defaults to the package short name.
  - `source_mode` — `open` (the default; the manifest carries no source block) ships the source entry beside the module, and the registry serves it to readers.

<!-- AUTO: END ARGUMENT CONTRACT -->

## CLI equivalents
The shell forms of the authoring loop — `om wrun create` scaffolds a workspace on disk, `om wrun build --install` compiles and installs it — and the command-to-action mapping.

`om wrun create <@scope/name> [dir] --template <id>` scaffolds an authoring workspace (the same template `wrun_author` returns as `source` when given the same `template`; the CLI defaults to `conviction-score`, both actions to `sma`); `om wrun build <dir>` compiles it and installs the draft locally only with `--install` (`om wrun install <dir>` does both in one step — the MCP `wrun_build` always installs); `om wrun remove <package>` is the undo. The four odds templates (`polymarket-odds`, `conviction-score`, `event-asset-divergence`, `escalation-risk`) are code-first: their placeholder market is repointed by editing the `symbol` of the `input(<name>, odds.close, { symbol: "0x...", outcome: "YES" })` declaration in `src/indicator.ts` and rebuilding; `om wrun source set` serves hand-written sheets only (`sma` and `series-address` are the two left). Opaque WRUN builds are CLI-only too: `om wrun build <dir> --wasm <module.wasm>` (a pre-built module) or `--compile-command "<cmd>"` (an external compiler writing the wasm as its last argument) export a package whose receipt says `ABI: positional (metadata order binds params and inputs)`; those packages must never have their metadata entries reordered. The command-to-action mapping:

<!-- AUTO: COMMAND REFERENCE — do not edit by hand. Regenerate with `bun packages/cli/scripts/gen-skills.ts` -->

- `om wrun create` (action: `wrun_create`) — Scaffold an Indicator authoring workspace.

<!-- AUTO: END COMMAND REFERENCE -->
