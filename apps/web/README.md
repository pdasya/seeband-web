# apps/web

The application served at `/fit` and `/results`: Vite, React and TypeScript. It shows data and results and holds no physics formulas.

```sh
pnpm --filter @seeband/web dev      # http://localhost:5173/fit
pnpm --filter @seeband/web build    # into apps/web/dist, every asset under /assets/
pnpm --filter @seeband/web preview  # the production build
```

## Structure

`src` follows [Feature-Sliced Design](https://fsd.how/): `app` (entry points, routes, styles), `pages`, `widgets`, `features`, `entities` (`measurement`, `fit-model`, `session`) and `shared`. A module imports only from layers below its own, and another slice only through its `index.ts`, by the layer's alias such as `@entities/session`; inside a slice, and inside `shared`, imports are relative. `session` reads the other two entities through their `@x/session.ts`, and they never import it. `pnpm lint` checks this with Steiger (`steiger.config.ts`).

## Shell

| Path          | Shows                                                    |
| ------------- | -------------------------------------------------------- |
| `/fit`        | the fit screen                                           |
| `/results`    | the results screen                                       |
| `/`           | the public site. With no site, as in development, `/fit` |
| anything else | a not-found view, where the server sends it to the app   |

`src/app/routes/routes.tsx` holds the routes, and `src/widgets/app-shell` what screens share: the header and the skip link. The page heading with its slots for a status badge and actions, and panels, are in `src/shared/ui/layout.tsx`.

- **Overview and Conventions** are plain links to the public site, which does not exist before S1, so they lead nowhere in development.
- **The app has no path prefix, so a server must list its paths.** `deploy/Caddyfile` ([I1](https://github.com/pdasya/seeband-web/issues/53)) answers `/fit` and `/results` with `index.html`, as a reload there otherwise gets a 404, and serves `/assets/` and `/licenses/` from this build. `vite preview` answers any path with `index.html`. A new screen needs its path there, and in `APP_SCREENS` in `apps/site/src/strings.ts`, which writes `robots.txt` ([S6](https://github.com/pdasya/seeband-web/issues/68)); the site must not use these paths.
- **The error views show no details,** as an error's message could quote a user's data. An error in a page appears inside the shell, and one in the shell appears without it.
- **A move inside the app takes focus to `main`,** so that a screen reader follows it, without scrolling. A move by link starts the new screen at its top, and back and forward keep the scroll the browser gives them.
- **Headings on the fit screen follow its layout:** the data and charts on the left come before the `h1` of the fit panel on the right. V2 should check this with a screen reader.
- **All text is in the `config/strings.ts` of the slice that shows it** until [U3](https://github.com/pdasya/seeband-web/issues/36) brings i18n, and text that every layer shows in `src/shared/config/strings.ts`. Add new text there.
- **A symbol's index is written with `_` in the strings, such as `E_g` or `R_H`, and drawn lowered.** `Subscripted` in `src/shared/lib/subscripts.tsx` draws it in the page, `plotlySubscripts` in a chart, and `plainSubscripts` gives an `aria-label` or `alt` the same text a screen reader reads from the page, `Eg`. A new place that shows such text needs one of them. Exported files keep the `_`, and a column name from a user's file is shown as written.
- **The header comes from `packages/ui`,** shared with the site. `widgets/app-shell/ui/app-header.tsx` only gives it the app's links. The language switch stays hidden until [U3](https://github.com/pdasya/seeband-web/issues/36). The four-chart design of the fit screen has no Export button in the header, so exports are on the Result panel and the results page instead.

## Talking to the API

```sh
pnpm mock                             # in one terminal, the mock from the contract
pnpm --filter @seeband/web dev        # the app, with /api going to the mock on port 4010

uv run python -m seeband_api          # or the real API
pnpm --filter @seeband/web dev:api    # the app, with /api going to port 8000

pnpm --filter @seeband/site serve     # or with the site too: build it, preview it on port 4321
pnpm --filter @seeband/web dev:all    # the app, with /api to port 8000 and the site's paths to 4321
```

**The site and the app on one port.** In production Caddy serves both on one origin: the site at `/`, `/conventions/`, `/changelog/`, `/guide/` and `/_astro/`, the app at `/fit`, `/results` and `/assets/`. `dev:all` does the same on http://localhost:5173, so links between them work, by sending the site's paths, through `SEEBAND_SITE_TARGET`, to the built site. Not to `astro dev`, whose modules use Vite's own `/@fs` and `/@id` paths; a change to the site needs `serve` again. Without the variable, as in `dev` and the tests, the dev server serves the app alone.

**Earlier runs.** Each fit that ends with values is kept in memory as it was: the settings, data, interpolation, start, bounds and held parameters it was started with, which a change while it runs does not touch, and what it found, at most 10 a session. A change of values ends the current result, not these. Earlier runs, on the results page, compares two of them side by side: their mode, scattering, fit range, interpolation, method and status in the words of the fit screen, iterations, RMSE, parameters with their status, and their curves over the points each was fit to. Each run is named by its number, time, mode and scattering, and the one that is the result now on the fit screen is marked as such. It says when the two were fit to different points, from other data, another range or interpolation, and when a run is compared with itself. It is not printed, as the report is of the current result. Session to file keeps them, each with its own data, and opening the file brings them back; a file saved before runs were kept opens with none.

**Session files.** Session to file saves the session as `seeband-session.json`, which the ZIP also holds: the data with the full text of each file and how each column was read, the files of the other way of loading, the fit screen's choices, the last finished fit with the request that made it and where its start came from, the earlier runs, each with the data it was fit to, the versions, and a SHA-256 checksum of the content. The file holds the raw data, so it is shared only as the data files would be; nothing is kept on the server. Open session, under the data, loads one back in place of the session, and waits while a fit or a file is on its way. It refuses a file over 50 MB, not JSON, not a session, from a newer format, with any field the app reads of the wrong type or not finite, or whose content does not match its checksum, which shows damage or an edit but proves nothing, as anyone can work it out again. The restored fit shows as it was, and is not run again; its request is kept as it was when the session is saved again. If the inputs this server gives differ from those the fit used, as it can interpolate otherwise or no longer offer the mode, the fit is taken off the screen and the data panel says why, and it also says when the server's core differs from the fit's. Each new version of the format adds a migration in `entities/session/model/session-file.ts`, which must raise the version, so an older file still opens. Files before version 6 fill the bands by E_F at 0 K: `entities/session/lib/fermi-energy.ts` has the server turn it into μ at 300 K, so such a file opens only while the server answers. Where the browser has no Web Crypto, as on plain HTTP over a local network, a plain SHA-256 takes its place.

Exports and the report name the app's version with the commit it was built from: `SEEBAND_COMMIT` if set, as CI or an image build should, or git's, with `-dirty` for local changes.

The app always calls `/api` on its own origin, so there is no base URL to set, and `SEEBAND_API_TARGET` chooses where the dev server sends it. Neither the API nor the mock send CORS headers, so a browser would hide their errors from a client on another origin.

| File                              | Holds                                                                                                                                 |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `shared/api/client.ts`            | `apiClient`, an [openapi-fetch](https://openapi-ts.dev/openapi-fetch/) client typed by `paths` of `@seeband/api-client`, and `unwrap` |
| `shared/api/schema.ts`            | `Schema<"Name">`, a schema of the contract by its name, and the quantities                                                            |
| `shared/api/fit-stream.ts`        | `streamFit`, the events of `POST /api/fit`, over `fetch`                                                                              |
| `shared/api/errors.ts`            | `ApiError`: every failure, in the form of the server's errors                                                                         |
| `shared/api/query-client.ts`      | the TanStack Query client and its retry rule                                                                                          |
| `entities/session/model/store.ts` | the session in Zustand: data, selection, parameters, fit                                                                              |

- **Call a route by its path,** as in `await unwrap(apiClient.POST("/api/calc", { body, signal }))`. The path, body, query and answer all have their types from the contract, so there is no hand-written type of the API. A middleware turns a failure to reach the server and every answer that is not a success into an `ApiError`, and `unwrap` gives the data, or `unexpected_response` for a success whose body is empty or not JSON. An abort stays an abort.
- **Name a schema with `Schema<"CalcResponse">`,** from `@shared/api`, rather than an alias of it.
- **Show `ApiError.code` through i18n.** `message` is English text for developers. The client adds `network_error`, `unexpected_response` and `stream_ended`, a stream with no last event.
- **The model lists load once.** `main.tsx` asks for both, `explicit_fermi_v1` and `band_composition_v1`, as the app starts, before the first screen asks; the band cards need the second to offer a third band or a Kane band. They change only with a release, so a screen opened within the hour does not ask again (`staleTime` of 1 h); a tab kept open across a release takes the new list on a screen opened after that. A list that failed is asked again by the next screen that needs it.
- **The results page is not in the entry chunk** (the route's `lazy` in `app/routes/routes.tsx`). `main.tsx` loads it beside the first screen, so a move there draws at once, as before. The router moves only once it is in, so the fit screen stays mounted meanwhile, and a move back keeps what was typed there; a hard load of `/results` shows the shell around an empty page until then. A load that failed shows the error view and is asked again on the next visit, as after a release replaced the chunks. `fflate` loads with the first ZIP; if it cannot, the export says it failed.
- **Retries** are one, and only for a network failure or a 503. A 429 gives `retryAfterS`, for the screen to act on. A mutation never repeats by itself.
- **Each fit is a run.** `fitRequested` returns its id, which goes with each call after it, so that late events of an old fit cannot reach a new one.
- **Stop a fit by aborting** the signal of `streamFit`, then call `fitStopped`, which keeps the last values received. An abort throws an `AbortError`, so do not report it as a failure.
- **The tab keeps its session.** The session, as a session file has it, is kept in the tab's `sessionStorage` half a second after each change, and read back, with the checks of a session file, when the app opens in that tab: so a move to the site's pages and back, or a reload, loses nothing (the project owner's decision of 2026-12-13). The copy holds each set of data once, as earlier runs mostly hold the data still loaded: ten runs on three files of 2000 rows took 4.6 M characters of Chrome's 5.2 M as a session file, and take 0.63 M so. Runs that share data share them again when a session opens. The browser drops it when the tab closes; no other tab or site reads it, and nothing goes to the server. A link with `?demo=1` opens the demo instead. Where the tab cannot keep it, as with storage blocked or full, measurements stay in memory only, and the browser asks first before a reload while any file is loaded. The two ways of loading keep their own files, and only the open one counts. The store holds codes and numbers, and no text in any language.
- **The store does not call the API.** A change after a result clears it, but a change during a fit leaves it running, so FS8 decides whether to stop it.
- **`tests/contract.test.ts` runs the client against the real mock:** the fit stream, errors in the API's form with their hints, and a request that breaks the contract. The types cover each route and its answer.

## Data

`widgets/data-bar/ui/data-panel.tsx` holds a slot for each of S, ρ and R_H. A file goes straight to `POST /api/parse`, as parsing belongs on the server, and it took 6 ms for 1000 rows through a test client on one Mac. The result goes to the session store, and its text stays in memory, for interpolation.

- **A read can be cancelled** with the button on its card, which stops the request.
- **A new file replaces the old one,** and stops a read under way. If it fails, the old data go too, as a fit from them would look like a fit from the new file.
- **A file over 8 MB or 2000000 characters is refused before sending,** as a 413 for a large body can arrive as a network error.
- **Text in UTF-16 with a byte order mark is decoded here.** Anything else is read as UTF-8, and the server reports what that spoils.
- **A file with no column names waits for the user** to choose what its columns hold, as for a single file, as values alone cannot tell ρ from S. Only T comes chosen, and naming the quantity of a column loads the file, with no button, as for a single file. T's unit is chosen before, and the quantity's on the loaded file. A choice the server refuses waits with its problem and a Try again button, and a unit changed then reads it again. A name such as `_rho` in the S slot is shown, and leaves the choice to the user. Values below 0 in the ρ slot, as S has in an n-type sample, also leave the choice to the user. A choice of another quantity puts the file in that quantity's slot, if it is empty and has no file of its own on the way. The data keep the chosen columns, which interpolating sends again with the text. A header that does not fit the columns counts as none, and the question says so. A file whose header fits needs no choice, as the parser checks its names (D28).
- **σ can take the place of ρ** (D31). The ρ slot has a switch, Load σ instead, inside its drop area so the tops of the three slots stay level; turned on, a note says the fit uses ρ = 1/σ. After a load the switch follows what the card shows, as a header can say otherwise. It sends the choice for its next file as `expected`, and a file with no header asks for its columns naming σ. A header such as `sigma (S/cm)` loads as σ in either case, and a single file maps a column to σ. The server returns ρ = 1/σ with `loaded_as: "conductivity"`, and the client never inverts σ itself. The card, the chips and the bar then name σ and say that a fit reads it as ρ = 1/σ. The ρ chart names its points 1/σ, the σ chart shows them as the σ data, the RMSE of ρ is named ρ = 1/σ, and exports say so in their header and columns. A σ of 0 or below, or a table with both ρ and σ, is refused with its reason.
- **Only the slot's quantity is taken** from a file in a slot.
- **Where each unit came from shows** (FS22). A unit the server read in SI only because nothing named one, `unit_source: "default"`, has a dashed select whose name ends in "V/K, assumed" with its unit. Choosing a unit, even the same one, ends it: the select shows no value then, so any choice counts. `entities/measurement/lib/units.ts` `requestMapping` sends again only the units a user chose, so a header unit is read from the header again and a default stays marked. Each file card shows its first row exactly as the file writes it, from `preview_text`, and in SI from `preview_si`, so a user can find the value in their file. The column choice and the single-file preview show `preview_text` too.
- **A doubt about a unit names what to check for its quantity.** The server says whether values pass the quantity's upper or lower limit (`direction`). Read in SI by default, the text names the lab units that read as SI give that side, such as µV/K or mV/K for S far above, or S/cm for σ far below, and otherwise asks to check the column. Read in a unit the header named or the user chose, it asks to check that unit. An answer with no `direction` gets a text that claims no side. The folded data bar shows a warning in place of its check mark, and on the chip of that quantity.
- **A doubt about a unit stops a fit until the user fixes the unit or confirms the values** (FS24). With `Check the unit` showing for a quantity the fit mode uses, Run fit is disabled, with `unit_in_doubt` saying which quantities and what to do. Initial guess, which reads only S, waits for a doubt about S, and the guess a new S file starts comes once it is fixed or confirmed. `Values are right` in the alert, on a file card or a single table, sets `unitConfirmed`, as a size can be right, such as ρ above 1 Ω·m in a lightly doped sample. A new file or another unit gives new data, which need confirming again; a single table read again keeps the confirmation of a quantity whose column, unit and values did not change. Each button's name says whose values it confirms, as `Values are right for S`. The reason Run fit cannot run is its accessible description, in a status a screen reader reads as it changes, as is the confirmation. Confirmed data fold like any others.
- **Separate files whose T ranges look like K beside °C read as K** show a hint under the slots: both ends about 273.15 K apart, within 10 K. It names the lower file, and says that nothing needs to change if both are in K, as a low-temperature run beside a high-temperature one can look the same. Ranges that only meet, or do not overlap, are left alone. `entities/measurement/lib/temperature-ranges.ts` compares the ranges the server returned and changes nothing. It does not keep the data from folding, and the folded bar shows it as `T · check the unit`.
- **One file can hold them all,** under Single file. The server suggests the columns, and a change sends the text again, as the API keeps nothing, so the text stays in memory until the file goes. The server also says if a mapping will not do: `missing_temperature` and `repeated_role`. A repeated temperature is only a warning, as a real example file measures 100 K twice.
- **Interpolation has one switch,** for all the data. Values come from `POST /api/parse`, and sit beside the measured data, so that turning it off restores those exactly. Each change of the data or fit range asks again, after 300 ms, so the text of each file stays in memory. Use `fitData` for what a fit reads: with the switch on and no usable values, it gives null rather than quietly falling back to measured data. Its flags say when values are made up. It uses the fit range of the selection, or the default of `GET /api/models` until FS4 sets one. It runs in the shell, so moving between screens sends nothing again. If one file's request fails, the others stay, and the flags name it. With only one bound selected, the other is the default, so FS4 must set both together.
- **There is one source at a time.** Changing between separate files and a single file clears the data, as what the other way loaded no longer shows.

`e2e/examples.spec.ts` loads the 9 example files through a real API, and checks that a header-less example in SI is marked as assumed with no unit warning. It runs only when `SEEBAND_API_TARGET` is set:

```sh
uv run python -m seeband_api
SEEBAND_API_TARGET=http://127.0.0.1:8000 pnpm --filter @seeband/web exec playwright test examples
```

## Model

`widgets/model-panel/ui/model-panel.tsx` chooses which fit can run. All of it comes from `GET /api/models`, so a new model needs no change here. A fit mode's name comes from its quantities, and a model's from its id. `entities/fit-model/model/selection.ts` keeps a choice only where it still holds, so a disabled mode is never chosen.

- **While the models load, the Model, Parameters and Result panels keep the height the default model gives them,** so that nothing on the screen moves when they come (an `h-[…px]` spacer in each). A change of the default model's controls needs those heights measured again.
- **A disabled mode cannot be chosen,** and its reason shows under the options, from the text for its known issue. A new known issue that disables a mode needs a line in `strings.ts`, or it gets a general text.
- **Each model keeps its own mode, scattering and degeneracies,** as the design does. The fit range is shared.
- **A number being typed stays in its field.** It reaches the session on leaving the field or on Enter, and only if it holds, so the steps on the way to it send nothing and clear no result. N₁ and N₂ are any numbers above 0, and the two bounds of the range go together.

## Live curves

`entities/session/api/use-live-curves.ts` asks `POST /api/calc` for the current parameters and temperature range as soon as the selected fit mode is available. Measurements, when present, supply the points for comparison.

- **One request at a time.** `shared/lib/latest-only.ts` sends the latest values when the running request has its answer, so requests cannot pile up on a slower server. A change does not abort a running request, because the server cannot stop a calculation that has started. So an old answer cannot arrive after a newer one. Only leaving the page, or closing the last chart that draws a curve while no data are loaded, aborts one, and a request with no answer ends after 60 s. Removing data does not: the curves stay, and the hook drops the RMSE of measurements the current request no longer sends.
- **A request waits** for 250 ms of rest, or 300 ms at the latest during a long drag, one at a time with the latest values: on the local API a drag of μ on the demo gets an answer about every 350 ms: three calculations a second for the measured curves, and three more for all the derived charts shown together, against the server's limit of 10. The charts glide from each answer to the next, as during a fit, so a drag moves smoothly between answers; never with reduced motion, nor, for a drag or a fit's iterations alike, with more than 500 points of any loaded quantity or its interpolated values (`MAX_GLIDE_POINTS`), as Plotly draws every point again in each frame: with 3 × 2000 points a drag at four times slower CPU spent 27 s of 39 in long tasks with the glide and 12 s without. FS12 tunes this over a real network.
- **How long a user waits can be timed in the browser** (FS12, [#56](https://github.com/pdasya/seeband-web/issues/56)). Only with `?timing` in the address when the app opens, as the entries would otherwise pile up for the whole session. User Timing entries then hold durations only and stay in the tab; the browser's performance panel shows them:
  - `seeband:<curve>:request`, from sending to the answer, and `seeband:<curve>:failed`, from sending to a failure or the 60 s limit. `<curve>` is `measured`, `band_diagram`, `doping_sweep`, `derived` for the batch of derived curves, or one of those with `result_` on the results screen.
  - `seeband:<curve>:change-to-answer`, from the last change of the values to the answer for them, debounce and any earlier request included. A change of `waiting` alone, as when interpolated values arrive, does not restart it. An answer for values already left records none.
  - `seeband:chart:<tab>:draw`, one drawing of a chart, and `seeband:chart:<tab>:change-to-paint`, from the change of the values to the first frame after the chart drew them, once every curve it draws answers them. The start is when the new values reach the request queue, after React has rendered them, not the input event.
- **Two scripts measure it, against a deployed app and API, from each network to compare.** Both use DPB S and DPB S + ρ + R_H with acoustic phonons on the Fe2VAl0.9Si0.1 example, print one JSON line per mode with p50, p95 and its 95 % confidence interval, mark a run with any failure invalid, and take `--label` for the network.
  - `scripts/measure-latency.mjs --app <app>` opens the app with `?timing` in Chrome, steps the μ slider by key, waits until every chart on screen shows the step, and takes the step's settle time, the largest `change-to-paint`. A step that does not settle fails the run, as dropping it would hide the slow cases. It records Chrome's version and the machine.
  - `scripts/replay-calc.mjs --base <API>` sends what the screen sends per step with its default charts, `/api/calc` and `/api/band-diagram` at once, with bodies built as the screen builds them, after a warm-up. Only 2xx answers enter the percentiles; failures are counted by status. It reports the first request of a connection apart, and a probe of `/api/health` for the network's round trip. It is a network and server baseline: Node's fetch is not a browser.
  - Not yet covered: server time apart from the network (a `Server-Timing` header would change the API), pointer drags and held keys, layouts with derived charts, other debounce values, and the browser side of Pyodide.
  - Nothing has been measured yet. That needs the deployed prototype ([I3](https://github.com/pdasya/seeband-web/issues/55)) and a threshold agreed first; the numbers and the decisions on the debounce and on light curves in the browser go in #56.
- **A glide's frame renders the charts and nothing else.** The fit page holds no state: `LiveCurvesProvider` asks for the curves once for the charts and the Result panel, the glide lives in `ChartGrid`, and the panels are memoized, so a step renders the panels that show the values, and an answer only what reads it. All glides step on one clock, about 30 times a second, so their frame is one commit. A chart draws at most once a frame, with the latest values; when the drawings of a frame take longer than a frame, as on a slow machine, the charts left wait for the next frame and as long again is left to the browser, so the charts show fewer of a glide's frames and input keeps up. At rest every chart draws exactly the computed answer.
- **The derived curves of one set of values are one request.** Every derived kind a chart shows (μ, S by band, σ, κ, L, n by band, power factor and mobilities) goes in one `POST /api/calc/batch`, through one queue, so only the latest values are ever in flight and a step takes one of the client's 4 calculations however many tabs are open: the measured curves, the derived batch and a doping sweep stay within it, where one request per kind gave a 429 and a second's wait for four derived tabs. Results asks for its measured curves, all its derived curves and the sweep in three requests rather than about 12. Each kind's answer is matched to that kind's own request, so it shows, waits, fails and glides as it did when it was its own request; one kind that fails leaves the others, and a kind the answer lacks shows `unexpected_response` rather than waiting for ever. A batch holds only the kinds not yet answered for these values: a tab added to answered tabs asks for its kind alone, a tab removed sends nothing when the rest are answered, and the last batch stays the one to send while it holds every kind still unanswered. A tab added while a batch is on its way asks for that batch's kinds too, as the batch may still be waiting to be sent. A kind the API answers with an error is not asked again until the values change, as before.
- **With many points, the RMSE waits for rest.** Past 500 points of one quantity (`RMSE_AT_REST_POINTS`), each change asks for the curves alone, and the request with the data, for the RMSE and the points made from them, goes once the values have rested for 300 ms; meanwhile the RMSE shows as not current. With 3 × 2000 points a step sent 187 KB and took the server 355 ms, against 12 ms for the curves alone. Its timing entries are `measured` for the curves and `measured_rmse` for that request. Fewer points send one request, as before.
- **The chart keeps the last curve** while waiting and after an error, and the RMSE says then that it is not current. An indicator appears 600 ms after a change, as a quick answer would make it flicker.
- **A 429 with `Retry-After`** of up to 30 s holds requests back until then, and sends the latest values by itself. Any other error waits for the next change.
- **Interpolation stays within measured coverage.** Each quantity uses the overlap of its measured temperatures and the requested fit range, and the note names that range, as do the result subtitles and the export header. An overlap under 20 K, or under 40 K where the data narrow the range, is refused, and the note says why: no overlap, too short, or a polynomial that could not be fitted. With no measured point in the window, the note says every value comes from the polynomial alone.
- **Measured and interpolated points are two series.** Measured points always show. With the switch on, interpolated points show too, in another colour, as these are what the RMSE and a fit use.
- **Only points in the fit range** go with a request, for the RMSE, and the `extrapolated` flag goes with them. Points of ρ and R_H with a value of 0 stay out, as the API refuses a relative RMSE there, and the panel says so.

## Chart tabs

`entities/session/lib/chart-tabs.ts` says what each tab of the fit screen draws, in the units of its axis: S in µV/K, ρ in µΩ·m, R_H in m³/C and μ in K.

- **S, ρ and R_H** show the model curves offered by the selected fit mode. Loading a file overlays its points. Removing it clears those points and its RMSE. For a quantity outside the mode, the tab explains its availability and still shows any loaded measurements.
- **μ and band contributions** are other kinds of curve, which the API refuses to mix with measurements. So they are a second request, only while their tab is open, and also one at a time: one batch for all open derived tabs. They need no data. The contributions take their total S from the first request.
- **An answer shows only for its own curve.** It counts while the model, mode, scattering and kind match, so a new value keeps the curve while waiting, and a change of mode takes it away at once. A tab shows the state of a request only if it draws its curves.
- **Whether a mode offers a curve** comes from `curves` in `GET /api/models`, with its text from the reason. μ draws the band edges: band 2's comes from the parameter the mode names in `band_2_edge`, and a mode without one draws one band edge. The band diagram shows that parameter as E_g. No parameter name of a model is written in the client, so a two-band model with another name needs no change here.

## Fits

`features/fit/model/fit-run.ts` runs a fit through `POST /api/fit`, outside any component, so it goes on while another screen is open. `entities/session/lib/fit-request.ts` builds the request, or says why there can be none, which shows beside Run fit.

- **A fit moves the values on screen.** Each iteration's parameters go into the session in the store, so the sliders follow, the live curves redraw at their own pace, and a Stop keeps the last ones. Events that come in one frame go into the store together at the next frame, in order, so they render once; a Stop, a failure or the stream's end applies what waits first. The last answer's parameters do the same, so the curve on screen is the fitted one. A value that is not finite leaves the last one.
- **Parameters cannot be changed while a fit runs,** as it would overwrite them. A change of data, mode, scattering, degeneracies or range stops the fit, as it would be one of something no longer on screen.
- **Stop is closing the connection,** and a stream that ends by itself is a failure, not a Stop. A single-pass mode shows no counter.
- **Failures show in our own words,** as the server's text is for developers. Reset goes back to a mode's defaults, and stops a fit.

## Initial guess

`features/fit/model/guess-run.ts` asks `POST /api/guess` for start values, with every row of S, whatever the fit range. The Initial guess button does this, for a model with `has_initial_guess`, and so does each new file of S, as on the desktop.

- **Loading S estimates eligible starts in each mode of the selected model.** Manual starts, held and fixed values, fit bounds and valley counts are preserved. Click **Initial guess** to replace eligible free manual starts. A sign-only suggestion keeps the mass magnitude.
- **Edits made while waiting take priority.** A fit, a parameter edit or removing S makes the pending answer stale. Returning to a tab or remapping the same S does not start a new request.
- **The badge and fit history reflect the selected mode.** A mode that received a neural estimate shows its temperature range. A numerical estimate is labeled separately. Where no estimate can be used, the user can still enter starts and calculate curves.

## Demo data

`/fit?demo=1` loads `GET /api/demo` into the slots of S, ρ and R_H, and opens the fit the data were made for, as the link from Overview will (S2). The address then drops that, so that coming back cannot replace what the user did since. After a failure it stays, so a reload tries again.

- **The panel has a link to them,** Try demo data, while no file is loaded, so that they can be reached with no Overview.
- **They say what they are wherever they appear:** "Demo data" on each card, "Measurements (demo)" in the chart legend, and a notice for as long as any are in use. Results and exports must keep this (R1, R4).
- **They take the path of a file.** S starts the initial guess. m₁ starts at 1 mₑ as for a file, not at the value the data were made with. Interpolating sends their rows as text, because the API has no text of them, and a reload warns as it does for a file.
- **Files of the user's are never replaced, or mixed with the demo.** With one loaded or still being read when the demo arrives, the demo does not load, and the link is not offered. Clear demo data removes only the demo, and with no file left it also returns every parameter, bound and hold to its default. Removing the demo's cards one by one, or loading files over them, keeps the values, as with a file.

## Band diagram

The E(k) tab draws local parabolic bands and a flat Fermi level using
`POST /api/band-diagram`. It is a sketch of how the bands sit against each
other: in every model the k axis has its name but no units or values, and the
energies are in the selected display unit. The energy axis is cut to the
response's `energy_window_k` (the band edges and the level, with their spread, at
least 0.1 eV, above and below, the margin stopping at −5 and 10 eV), so one
very light band does not stretch it. The server sets the k extent from a
reference mass of 1 mₑ, so each mass, m₁ included, changes how steep its band
looks; only when every band is lighter than 0.25 mₑ is the reference 4 × the
lightest mass, and m₁ at fixed ratios then rescales k alone
(`seeband_core/diagram_window.py`). In modes without Hall data, a note gives
the assumed reference mass. It requests the current parameters while a diagram is
open and can draw without uploaded data.

## Bounds

`widgets/parameters-panel/ui/bounds-editor.tsx`, a dialog opened beside the title of the parameters, sets the bounds of a fit for each mode, where the description has `bounds_editable`. They go in `bounds` on `POST /api/fit` in core units, only those that differ from the description, and only for the scattering in use. The result table shows them, and the parameter's slider and field take them as their range, as on the desktop.

- **Values do not move with them,** unlike on the desktop (D27). A start outside its bounds stops Run, and says which, but does not stop a fit that runs, whose own values can read past them when N₂/N₁ is not 1 (D12). Only bounds the user set are checked here: a start outside the description's own is for the API to report.
- **The lower bound must be below the upper.** Both ends count together, and are checked as focus leaves the row, so a range can move past its old end. Otherwise the last valid bounds stay, and Done does not close the dialog on them. Escape and the corner button do, and a click beside it does not.
- **Reset restores them,** with the values. Default bounds restores only them.
- **The fit range** is in the model panel, shared by all modes, as on the desktop.

## Held parameters

A lock in the row of each fitted parameter holds it at its value in a fit, as the design's fix toggle (D30). Held parameters go in `held` on `POST /api/fit`, for each mode and only those of the scattering in use, and the fit finds only the others.

- **A held value stays editable,** as it is the value the fit keeps, and its row says "held". A change of what is held ends the last result, as for a value.
- **Holding every fitted parameter stops Run,** and says to release one. Reset releases them all, with the values and bounds.
- **Results, exports and the fit log** call them held, with no bounds, and the fit log leaves out a stage with all its parameters held.
- **A held value must lie within its bounds,** as a start must, and the errors of the others take it as exact. Holding m₁, or the SPB mass in S + ρ + R_H, leaves R_H unused, as the stage that reads it fits only that.

## Result

`widgets/result-panel/ui/result-panel.tsx` shows what the values on screen give, from `widgets/result-panel/lib/result-summary.ts`.

- **Metrics:** the RMSE of each measured quantity, and the iterations with their limit. A single-pass mode has no iterations, so it shows neither.
- **Parameters:** the values in use, with the bounds a fit uses, in the units the user sees. A parameter a fit does not change says so. A value at a bound is marked, unless the fit failed.
- **A fit that did not converge** says what the values are: last values, start values, or, after a failure, not a fitted result. The status badge stays beside the page title.
- **Known errors** show their text from `fit.knownIssueTexts`, never their id. The flags of the fit and of the curves count together, as curves from a fit carry its errors. One that changes a measured curve marks that RMSE and goes under the metrics. One about the fit alone goes under the parameters. A new id shows a general text until it has its own.

## Numbers

The app shows numbers with a decimal comma, in fields, labels, messages and charts, whatever the browser's region. `shared/lib/numbers.ts` holds this. Number fields are text fields, because `type="number"` shows the separator of the computer's region. They accept a comma or a point. Files and the API keep their points.

## Parameters

`widgets/parameters-panel/ui/parameters-panel.tsx` shows the parameters of the chosen fit mode and scattering type from their descriptions, so a new parameter needs no change here. Without a line in `strings.ts`, it shows its name.

- **Values are in core units, per fit mode.** `entities/fit-model/model/parameters.ts` holds the only conversion to what a user sees, and `parameterValues` gives every parameter of a mode for a request, with defaults from `core_range`.
- **Values follow a change of fit mode or model, by parameter name** (`entities/session/model/carry.ts`), with their bounds and holds: μ, A and F also from SPB to DPB and back. A name has one core unit and scale in every mode, so nothing is converted, though SPB counts μ from the band edge and DPB from the top of band 1. A parameter only the new mode has keeps its own value or default. Bounds go only to parameters whose bounds the new mode lets the user set, holds only to fitted ones, and a value outside the new mode's range stays behind. Within one model the user's change of a value, bounds or a hold, a fit's values (also those a Stop keeps, and μ and m₁ worked out by a change of bands), and Reset, are also written at once to every other mode that has the parameter and takes it (`modesSharing`): a value only within that mode's range, or the mode keeps its own. A fit changes no bounds or holds, and its values stay open to the next estimate in every mode they reach. So a visit to a mode that sets the parameter or lacks it brings back nothing older; a mode with no holds of its own starts from its default ones (`held_by_default`). Converted DPB sessions keep each mode's archived A–D. A default carried to a mode whose own default differs counts as no one's choice, so an automatic guess may replace it; it never replaces a fixed parameter, so SPB S + ρ now starts from the mass shown in S, not the desktop's −1. A change of model says under Parameters what it took along. A carry that changes nothing keeps the applied guess and its badge, and a guess on its way still fills what is not the user's, as a change of mode is not an edit.
- **The slider moves by whole control units,** as on the desktop. Arrow keys move by the description's `step`, and Page keys or Shift with an arrow by ten. `step` is not a grid, so values between steps stay as they are.
- **A field shows 6 digits,** with the full value on hover, as a fit's values have more than fit. The session and requests keep them all.
- **A typed number** counts on leaving the field or on Enter, and only within the range. It may lie between whole control units, unlike on the desktop (D26). Advanced ranges come in FS13.
- **Whole control units reach the core exactly,** as from the desktop's slider, so 2.55 at a display scale of 0.01 gives 255, not 254.99999999999997.
- **The SPB mass is one slider across negative and positive,** as on the desktop, where the sign sets the carrier type.

## Charts

`shared/ui/transport-chart/transport-chart.tsx` draws a quantity against temperature with Plotly: measurements, model curves, the area outside the fit range (where a model curve is thinner and faded), reference lines, a legend and a switch for the measurements. `shared/ui/transport-chart/figure.ts` turns those into Plotly's terms, and calculates no physics. All text comes in as props, for i18n, and is English for now.

- **Plotly loads on first use,** as it is 370 KB compressed, and an empty state does not load it. The app starts it at once only when it opens on `/fit`, whose charts need it from the start (`app/entrypoint/main.tsx`). It is built from `plotly.js/lib/core`, which holds the scatter trace, the only one the charts draw, and no bar, pie or world calendars as the `basic` bundle has. A chart with another trace type needs it registered in `load-plotly.ts`. Plotly's sources use Node's `global`, which `vite.config.ts` defines as `globalThis`.
- **Colours and fonts come from the tokens,** read from CSS when drawing, so a token change reaches the chart.
- **New data goes through `Plotly.react`,** which updates the drawing. Keep `curves` and the other props stable between renders, for example with `useMemo`, as new arrays draw again.
- **If Plotly cannot load or draw,** the chart shows a message rather than taking the page with it. It stays until the chart next appears.
- **The y axis ends on round ticks beyond the values,** so its top and bottom have labels: a largest value of 121 gives an axis up to 140.
- **A value of null leaves a gap,** and the switch for measurements is the chart's own state.

`e2e/` tests the chart in a browser with fixed data, through `pnpm --filter @seeband/web test`. It uses your Chrome, and in CI Playwright's Chromium. `test-results/chart.png` is a picture of it. Specs take `test` and `expect` from `e2e/support/test.ts`, which answers `POST /api/calc/batch` as the API does, from one `POST /api/calc` per kind sent by the page, so a spec mocks or watches `/api/calc` alone.

## Feedback on the site

Every page of the public site loads `/feedback/widget.js` (`app/entrypoint/feedback-widget.tsx`). It draws a plain Feedback button in a shadow root, with the app's styles and the button's classes (`shared/ui/button-variants.ts`) but no React, about 22 KB compressed with its shared chunk. React and the panel (`feedback-widget-panel.tsx`, about 115 KB) load when a visitor points at the button, focuses it or clicks it; the click then mounts the panel open in the button's place, and the recorder starts with it, taking the console errors the widget kept until then (at most 20).

## Base components

`src/shared/ui` holds Button, Input, Select, Switch, Slider, Tabs, Table, Badge and Alert. They are shadcn/ui as the CLI gives them, which build on Radix. **Style them through the tokens in `packages/ui`, not by changing their classes**, so that they stay easy to update.

They differ from upstream only here:

- **Badge** has the design's status variants, and **Alert** a `warning` variant.
- **Slider** puts `aria-label` and `aria-labelledby` on its thumb, which is what has the role of slider, and with no value it has one thumb, as Radix treats it. Upstream leaves the name on the root, where a screen reader does not find it, and draws a second thumb with no value.
- They import `cn` from `../lib/utils`.

So a few sizes differ a little from the design: for example, Switch is 32 × 18 px rather than 44 × 24, a button's padding is 16 px rather than 14, and tabs use 14 px text rather than 13.

## Adding a component

The `shadcn` skill in `.claude/skills/shadcn` is pinned to this version of the CLI. See [`THIRD_PARTY.md`](../../.claude/skills/THIRD_PARTY.md).

```sh
cd apps/web
pnpm dlx shadcn@4.23.0 add <name> --dry-run
```

With version 4.23.0, the registry's components import `cn` from the npm package `cn`, which shadcn publishes as a replacement for `clsx` and `tailwind-merge`, and the CLI installs it. This project keeps those two in `src/shared/lib/utils.ts`, as `cn` is at 0.5 and its last release was days old when this was written. So after adding, change the import to `../lib/utils`, as an import inside `shared` must be relative, and run `pnpm --filter @seeband/web remove cn`. To move to `cn` later, change that import in `src/shared/ui`, and remove `src/shared/lib/utils.ts`.

## Exports

"Data to file" and "Parameters to file", on the Result panel of the fit screen and on the results page, open a dialog with a choice of format and a "Full summary" switch, off by default, whose hover text says what each setting holds. Each additional graph of the results page has a download of its own.

By default (switch off) a file is short. Its `#` lines say:

- the app's version and the API's, and the date;
- whether the data are a demo;
- the model, fit mode, scattering and fit range;
- how the fit ended, and the RMSE of each quantity;
- each known issue that applies, with its severity and id.

The data files then hold the parameters as `#` lines, so that a program still reads the table below them, and for each quantity only the measured points and the curve of the values in use: the fitted curve, or with no fit the model's (`Model …, current values, not fitted`, curve `model` in the CSV).

With "Full summary" on, a file also has the core versions, the inputs and how they were read, interpolation, start values, bounds, held values and the fit's diagnostics, and the data files hold the interpolated values in use, the curve before the fit and every other curve against T that the mode offers (μ, S by band, σ, κ_e and κ_bip, L, n by band, power factor, mobilities), each with its own temperature column, plus the points made from the measurements alone (σ, S²/ρ, |R_H|/ρ, Snyder's μ_w). A ZIP is always full.

| Export             | Format           | Holds                                                                                                                                                                                                                                                                                                                                            |
| ------------------ | ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Data to file       | Text             | `seeband-data.txt`: for each quantity, pairs of temperature and value columns; by default the measured data and the fitted curve, with the full summary also as the desktop's (interpolated values, the curve before the fit) and every other curve against T                                                                                    |
|                    | CSV, one table   | `seeband-data.csv`: the same points, a row each, as `quantity,curve,temperature_k,value,unit`; another curve is named as the API names it, with its unit in the name                                                                                                                                                                             |
|                    | ZIP, a file each | `seeband-export.zip`: `metadata.txt`, `parameters.txt`, `data/<quantity>.txt`, `curves/pre-fit.txt`, `curves/fit.txt`, `graphs/<kind>.txt`, and as drawn `graphs/power_factor.csv`, `graphs/hall_mobility.csv`, `graphs/weighted_mobility.csv`, `graphs/pisarenko.csv` and `graphs/jonker.csv`; `metadata.txt` names any that is missing and why |
| Parameters to file | Text             | `seeband-parameters.txt`: each parameter as the screen shows it, with its meaning, unit and status (`fitted`, `fixed`, `fitted, at bound`, or `not fitted yet` with no fit), and N1, N2                                                                                                                                                          |
|                    | CSV, one table   | `seeband-parameters.csv`: the same, a row each, with N1 and N2 as rows of their own                                                                                                                                                                                                                                                              |
| Each graph         | Text             | `seeband-<graph>.txt`: its curves on one temperature grid, with the flags of those curves                                                                                                                                                                                                                                                        |

The server calculates the curves before and after the fit when a file is made. The curve before the fit uses the values the fit started from, which the session keeps, as the fit replaces those on screen.

**The ZIP's data and curves load again.** Their columns have the names the parser reads (`T [K]`, `S [V/K]`, `rho [Ohm*m]`, `R_H [m^3/C]`), and the `#` lines are comments to it. A test in `e2e/examples.spec.ts` parses them through the real API.

How these differ from the desktop's files:

- **Values are in SI and use a decimal point**, as the desktop's do, though the screen shows a decimal comma. The headings name the unit of each column. Parameters are as the screen shows them, such as A in its control's scale; the desktop writes them in the fit's scale.
- **The `#` lines are new.** The desktop's files have none, so it shows nothing of the fit or of known issues.
- **The parameters file has a line of headings and a status column,** where the desktop writes only `name\tvalue`.
- **Interpolated values and N1, N2 are new,** as is one file for each additional graph, where the desktop has one for each of its windows. CSV and ZIP are new.
- **The curves have the API's number of points,** not the desktop's 50.
- **The text data file does not load again,** as the desktop's does not: its columns differ in length and are named for people. Use the ZIP for that.

## Report

"Report (PDF)" on the results page opens the browser's print dialog, from which a user saves a PDF. No server makes it. The report is the results page as printed:

- a header with the date, the versions, and each data file with its points and range;
- the KPIs and the parameter table;
- every chart as a picture: the measured quantities of the mode with their fit, then the additional graphs, each with a legend and its note, and a line saying why for a chart the mode does not draw;
- the notes, with the known issues.

The site's header, the buttons, the fit log and the live charts are left off paper. Live charts do not resize to a page, so `shared/ui/transport-chart/chart-image.ts` draws each as a PNG of a fixed size from the same figure. The button waits until every curve the mode offers is in, so that no chart is left out unseen. Plotly leaves its promise open when a browser cannot make a picture, so after 10 s the report gives up and says so.

Checked by hand, by saving a real fit's report as a PDF from Chrome. The e2e tests check the page as print media shows it, with `window.print` stubbed, not a PDF. Firefox has not been checked yet, for V2.

## Scattering choices

SPB and DPB offer acoustic phonons, alloy disorder and ionized impurities,
including S-only modes. Ionized impurities use the approved power-law
approximation with lambda=2 and require Verified fitting. SPB starting
estimates follow the selected scattering; the DPB neural estimate is disabled
for ionized impurities. acPhDis and its C/D controls are no longer offered.
