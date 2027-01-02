# Changelog

## Unreleased

- Web: a fit that settles but misses a curve says so beside its status, on the fit screen, on Results,
  in the comparison of runs and in the printed report: "S, ρ not described". It names each curve whose
  χ² per point is above 2 under the errors of the fit, or the documented errors for a verified fit. On
  162 saved fits of published samples it marks 124 of the 126 that miss S by more than 6 % or ρ by
  more than 8 % on average, and 9 of the other 36. No value changes.

- Web: the parameter table on Results has a value, its ±, a unit and a status for each parameter, and
  shows a value only to the digits its ± leaves. The ranges of Δ and m₂/m₁ are given as + and −; "χ²
  window" and "grid window" are gone, and a line under the table says what each ± is. What the fit
  took as given (m₁, N₁ and N₂, dΔ/dT, constant n − p) is listed under the table. The meaning and
  bounds of a parameter show on hover. The table fits a phone and a printed page, which cut off the
  bounds and the statuses. Exported files are as before.

- Core: a DPB fit gives the local error of μ(300 K) also where μ is not determined because n − p may
  be zero; until now it was dropped. The fitted values and the statuses do not change.

- Core and web: files with decimal commas load where the comma can be nothing else: with semicolons,
  tabs or spaces between the columns, or quotes around the numbers. Semicolons also work with decimal
  points. A file such as `100,5,45,3` is now refused with the reason; until now the app took it for
  four columns, and choosing 100 as T and 45 as S lost the decimals without a word. So is one whose
  numbers have both commas and points, or whose quoted commas may all mark thousands. A table of whole numbers between commas needs column names or
  another separator. Other files read as before.

- Core, experimental: Kane + parabolic bands take a held temperature slope of the band offset,
  Δ(T) = Δ₃₀₀ + α·(T − 300 K), as explicit DPB does (`BandStructure.band_offset_slope_ev_per_k`,
  within ±0.002 eV/K). It needs the chemical potential at 300 K. A fit never changes the slope and
  reports it with the result; an error in it passes into m₂/m₁. The default is 0, which changes no
  number. TPB refuses a slope. The API and the site do not take it for these bands yet.

- Web: on Results, the ranges of Δ and m₂/m₁ in DPB name the temperature slope of Δ the fit ran with,
  "for dΔ/dT = 0" where none was given. In 30 fits of synthetic curves with a hidden slope, chosen
  to be hard, the true Δ or m₂/m₁ lay outside its range in 22. The dΔ/dT row also shows the slope of the fit. No value changes.

- Web: on Results, the range of Δ in DPB with a valence and a conduction band says "for constant
  n − p". Synthetic curves of one band whose n − p grows with T gave a Δ and a closed range as well,
  so the range holds only under that assumption. No value changes.

- Core and web: a DPB fit with S and ρ that keeps band 2 always checks how far Δ and m₂/m₁ can move
  with S (and R_H) fitted as well, each side on its own; until now it did so only where a refinement
  had improved the net's proposal, and stopped at the first open side. The range shown ends at the
  last value that fits, not at the first that does not, and also covers answers with B far from 1.
  Δ and m₂/m₁ count as determined only if the range stays within 0.05 eV and a factor of 1.4 of the
  answer. The values, curves and χ² of a fit do not change. The answer is on the page while the
  check runs, and Stop keeps it; where the fit runs for both carrier types, the answer of the first
  can still change with the second.

- Core: where the time limit cut the layout of band 2 that a DPB fit is about to choose, the fit now
  refines it again, for up to 30 s in all, before it decides whether band 2 is needed. On a slow or
  busy machine a half-finished layout could look better than the finished one and keep band 2. If
  the longer limit cuts the chosen layout too, the result still says that the time ran out.

- Core: a DPB fit with two bands of one type takes about half the time it took since μ is
  limited to ±2 eV. It spent up to 40 s on each trial place of band 2 more than 0.4 eV past what μ
  can reach. Such a place is still tried, but no longer refined if it fits worse than one band.

- Web and core: every model takes the filling of the bands as the chemical potential at 300 K, μ, with
  default bounds of ±2 eV; in DPB they were ±3 eV. E_F is no longer an input: a fit reports it as
  μ(0 K) on Results and in the exports, without an error. Sessions are saved in format 6. Opening an
  older one converts its E_F to the μ with the same carriers, so the curves stay the same; the session
  keeps the original numbers. In TPB, Kane + parabolic and the single Kane band with a free E_K,
  bounds of E_F give way to the default ones of μ. With more than one band a held E_F becomes a held μ.
  The app says so. In the models that took E_F until now, a fit searches another variable and can end
  elsewhere than before.

- Core: with relative errors, the fit engine merges starts that end in one minimum when it
  recomputes the errors from the model. Until now only the best of them was refined with the new
  errors; the others kept their old parameters and could be listed as another solution, depending
  on how wide the bounds were. A two-step fit could then go on from the worse of the two, so a fit
  within narrower bounds could end with a higher χ² although the better answer lay inside them.

- API: E_F is no longer an input. Calculations, fits, start values, band diagrams and doping sweeps
  take the filling as `mu_300_k`, or for DPB as a fixed carrier excess; `fermi_energy`,
  `explicit_fermi_v1` and DPB with a signed mass are refused with `fermi_energy_input`.
  `POST /api/fermi-energy/convert` and `POST /api/dpb/migrate` still turn saved points into the
  chemical potential at 300 K. A fit request that names no `algorithm` uses `fit-engine-v1`; until
  now it used `verified-sequential-v2`, which does not fit the chemical potential.
  A DPB fit with a fixed carrier excess that names no algorithm therefore gives somewhat different
  values, now with standard errors; send `verified-sequential-v2` to repeat an earlier result.
  Valley counts of DPB are positive integers in every request.

- API: calculations, fits, start values, band diagrams and doping sweeps of SPB, SKB, TPB and Kane +
  parabolic bands, and the SPB estimate, accept the chemical potential at 300 K, `mu_300_k`, instead
  of E_F. A request with both is refused. `GET /api/models?filling=chemical_potential` describes the
  models with it, and a fit with it returns the chemical potential at 0 K. The new
  `POST /api/fermi-energy/convert` turns E_F of a saved point into the chemical potential at
  300 K with the same curves, for these models and explicit DPB.

- Core: TPB and Kane + parabolic curves, fits, band diagrams, doping sweeps and start values accept
  the chemical potential at 300 K, `mu_300_k`, instead of E_F, with the same curves for the same
  doping. Where electrons or holes could be the majority carriers, a nested fit tries both and says
  if the data cannot tell them apart or if the second search did not finish in 120 s. A fit with
  `mu_300_k`, in any model, also reports the chemical potential at 0 K, which is E_F.

- Core: SPB and SKB curves, fits, band diagrams, doping sweeps, start values and the SPB estimate
  accept the chemical potential at 300 K, `mu_300_k`, instead of E_F, with the same curves for the
  same band.

- Core: an explicit DPB fit refines the neural net's best proposals again, whatever the starts it
  adds to fill the bounds of Parameters give. Those with band 2 far away could take all the places,
  and a better fit with two bands was then missed. A DPB fit with almost equal numbers of electrons
  and holes beside a wide gap no longer stops with an internal error.

- Core and web: the first step of a two-step fit, which finds the bands from S, no longer takes
  B = 1, equal band weights or equal C and D where the bounds of Parameters exclude them, but the
  nearest values they allow; C and D stay equal if their bounds share a value. The fit log now says
  when held values or bounds keep the search from moving the bands, and shows the two steps of a
  two-step fit instead of one fit of all curves. Fits whose bounds contain 1
  and that hold no C, D or r do not change.

- Core and web: explicit DPB (S + ρ, with or without R_H), TPB and Kane + parabolic fits search the
  band offsets and mass ratios up to the bounds set in Parameters. Until now they cut them without
  saying so, to gaps of 0 (TPB and Kane + parabolic 0.03) to 1.3 eV, 0.7 eV into the band and 0.2 eV
  the other way for bands of one type, and mass ratios of 0.1 to 10. The default bounds of mass
  ratios are now 0.1 to 10 instead of 0.01 to 100, so a default fit searches the ratios it searched
  before, and the bounds show it. With the default bounds a fit can now end on overlapping bands.
  TPB and Kane + parabolic call a band's place "not determined" also when another, separate layout
  fits S as well, or when only E_F on its bound limits the place. An explicit DPB fit no longer
  drops, without saying so, a held offset or mass ratio past the default bounds that your bounds
  allow. Results of SPB and SKB do not change.

- Core and web: a fit's answer never leaves the bounds set in Parameters. TPB and Kane + parabolic
  returned a band that the data do not need 2 eV away, whatever its bounds; it now goes as far as
  the bounds of its offset, its mass ratio and E_F allow, and where it still changes the curves
  there, the fit says so and gives the best layout found inside the bounds, as DPB does. In both
  models a bound that cuts the grid is searched itself, and bounds between two grid values no
  longer stop the fit with an error. Every fit is now checked at the end: one that would leave the
  bounds or change a held value fails with a message and keeps the start values. This also fails
  old sessions with E_F(0) as the input where E_F leaves its bounds, as those bound μ(300 K), and says so. While
  a fit runs, the fields keep the last values inside the bounds when the search tries a band out
  of sight. SPB and SKB results do not change.

- Site: Conventions states the limits of several estimates more exactly: from which A the band
  picture is in doubt, the gap from the largest S, S of compensated and overlapping bands, and
  grain boundaries (what E_b and G mean in a degenerate sample, and the jump of S near n = p).
  The formula of κ_bip now cites Wang et al. 2015 and Thesberg et al. 2017 instead of Price 1956,
  which does not contain it. No calculated number changes.

- Core and web: the results show χ² and χ²/dof of the final curves, with errors from these same
  curves. Until now the errors were those from before the last refinement, so χ² was off by over
  10 % in 11 of 22 published DPB fits, mostly too large and through ρ. No fitted value, status or
  choice changes: those still read the χ² the fit minimised, which the iteration log shows. Other
  solutions list only their Δχ² of that χ². The API gives the new sums as
  `diagnostics.engine.curve_chi2`; a session saved before says that its χ² is the older one.

- Core and web: the neural net's explicit DPB fit with a valence and a conduction band searches
  gaps from 0 instead of 0.03 eV, so a narrow gap no longer ends on 0.03 eV. On 150 synthetic
  curves with a gap of 0 to 0.1 eV, from the site's own equations with acoustic phonons, the gap
  came within 5 meV of the true one in 87 instead of 46; a fitted gap under 0.03 eV stays "not
  determined". The 22 published fits of the benchmark with such bands keep their score; one,
  ZrNiSn, moves from 0.13 to 0.17 eV, not determined either way, with ρ fitted worse. Where a gap
  ends at 0, the fit log says that less was not tried.

- Web: energies show to 0.001 eV, and below that to two digits, as the sign of S of a narrow gap
  can turn within 0.01 eV. A number typed counts as typed, also where it is the one the field
  shows; a field only left still changes nothing.
- Web: when the curves have waited 0.6 s for the answer to the current values, or it failed, they
  and their legend show pale, and the new ones then come at once instead of gliding. A chart is
  saved, as a picture or as data, only once it shows the current values.
- Core and web: the neural net's DPB fit says when it starts to refine each of its best layouts
  and at each step of the range check, instead of nothing until the end. No fitted number changes.

- Web: Other solutions no longer points to the range of Δ and m₂/m₁ where the neural net's search
  has none to show.

- Core and web: where an explicit DPB fit does not determine Δ or m₂/m₁, the fit log and the note
  on Results say why, in place of one text for every cause: band 2 is not needed, the range was
  not checked, it stays open to the edge of the search or as far as it was checked, a fit on the
  way failed, or another layout has a lower or an equal χ². The core gives the reason as
  `diagnostics.engine.nested.open_reason`; no value, status or range changes. A tie of the carrier
  types now has its own text in the fit log too.

- Core: the neural net's start for explicit DPB stays inside the bounds of μ(300 K); before, with
  narrow bounds, it could leave them, and Run fit refused to start. m₁ from R_H is now read at the
  values proposed, held ones included, and with the start's own G, C and D. Where Δ or m₂/m₁ is
  held or on a bound, the net's n − p in that layout is tried beside its level. A scale A or F on
  its bound no longer passes it by a rounding step, and for every model with several bands an
  E_F(0) placed for the carrier type stays inside its bounds. The starts change where a value is
  held or a bound is active, and for disorder and mixed scattering with R_H. The nested DPB fit
  gets the same proposals without the refilled ones; the 60 published fits of the benchmark, where
  nothing is held, keep their results.

- Core and web: on loading data, explicit DPB fills its parameters from the
  neural net instead of a quick fit on five points. Of the net's samples, the
  one with the lowest χ² on S (and R_H) is taken, with ρ setting only the scale
  A (F for dislocations) in closed form; held values stay, and the answer is
  never worse on the points in the fit range than the start it was given. The
  button beside Fit reads "Neural net" for DPB and adds no badge. The other
  models keep the carrier type from S and the quick fit. The start endpoint's
  `source` gains `net`.
- Core and web: the mass of band 1 is 1 mₑ in size at the start in every model and fit mode.
  The demo no longer fills in the 1.4 mₑ its data were made with, so m₁ comes
  from its R_H as for a file, and SPB S and the single Kane band's S start at 1
  instead of the desktop's 1.01 (D37), which changes no curve. Clear demo data
  now also returns the parameters to their defaults, unless a file is loaded.
- Core 0.5.0 and web: the nested explicit DPB fit (S + ρ and S + ρ + R_H) places band 2
  from the layouts a neural net proposes from the curves, not from a grid of
  offsets and mass ratios. Each layout still starts the same two-step fit, and
  band 2 is kept by the same χ² test of S (+ R_H). Δ and m₂/m₁ are now called
  estimated when their χ² profiles close inside the search range and no other
  fit the search made is as good outside the range they bracket. The ± column
  shows that range as the χ² window, and where Δ and m₂/m₁ are not determined,
  the span of the fitted layouts as good as the result, open at both ends. On 480 synthetic windows from the net's own training
  generator it finds the best known minimum in 99.6 % against 89.8 % for the
  grid. On the 60 published DPB fits of the benchmark it is on a par with the
  grid (physics score 79.8 against 79.5, 4 hard failures against 4, no false
  confidence). It takes a median 23.5 s against 20.1 s, and
  there is no other search behind it. Results of these fits change. The fit log
  and the summary name the neural net. See
  `packages/seeband_core/docs/start-net.md`.

- Web and site: a dark theme. It follows the system's setting until the user
  chooses System, Light or Dark from the header's theme button, beside Feedback;
  the choice is kept in the browser and shared by the site and the app. The
  palette is checked against WCAG AA, axe finds no contrast fault in dark on the
  fit, results and site pages it was run on, and a page never shows the other
  theme first. Saved chart pictures, the report and
  printing stay light.

- Web: a slider's thumb is a 24 px target around the same 16 px dot, and a
  neutral badge's text is darker (7.0:1 instead of 4.4:1), as WCAG 2.2 AA asks;
  axe finds no other fault on the fit and results screens.

- Core: with grain boundaries, G and E_b count among the parameters that the ρ
  points of an SPB or DPB fit must outnumber, so a fit through as many points
  as parameters no longer calls them assessed.
- Core: a Kane band's density and transport moments (KPB, SKB) run as
  compiled loops with the numpy code's operations, its pairwise sums included,
  and numpy's own `tanh`; every number stays the same to the last bit, as the
  45-fit fingerprint shows, on macOS and on Linux arm64. A KPB fit takes about
  20 % less time and an SKB fit about a third less.
- API: the image holds the core's compiled loops, built for any CPU of its
  architecture, so the API no longer compiles them when it starts: the core
  imports in about 0.35 s instead of 3.1 s. The numbers are the same.

- Core: the Newton loop of the charge balance, μ(T) for explicit DPB and three
  bands without Kane bands or an intrinsic balance, runs as a compiled loop. An
  explicit DPB fit takes about 35 % less time and a three-band fit about 20 %;
  the API takes about 1.8 s longer to start. **Numbers change for three bands.**
  On Linux arm64 (production), explicit DPB and every other model give the same
  bits as before, as the 45-fit fingerprint shows; three-band roots μ(T) differ
  in their last bits (at most 2.9e-14 relative), because numpy adds three terms
  in another order. Three-band fits that stall or end undetermined are this
  sensitive to rounding: 8 of the 9 three-band fingerprint fits change, about as
  much as they already differ between Linux arm64, Linux x86-64 and macOS (for
  example 03_AWI32_SI seebeck: converged, χ² 157066, now not determined, χ²
  207672). The owner accepted the shift. The compiled loops now give inf or NaN
  for a division by zero, as numpy does, instead of raising.

- Core: the array Fermi integrals and their tables run as compiled loops
  (Numba 0.68.1), with the same floating-point operations as before, so every
  number stays the same to the last bit, as the 45-fit fingerprint shows. Fits
  of explicit DPB and three bands take about 40 % less time; the API takes
  about 1.5 s longer to start, as the loops compile once in each server.

- Fit screen: with more than 500 points of a loaded quantity, a moving slider
  asks for the curves alone, and the RMSE once the values rest, marked as not
  current meanwhile, so the curves follow the slider sooner. Fewer points
  behave as before. No calculated number changes.
- Site: each page loads about 22 KB (compressed) for the Feedback button
  instead of 126 KB. The panel, with React, loads when a visitor points at
  the button, focuses it or clicks it, and opens at once; console errors from
  before that are kept for the report.
- Feedback: the report's record of recent requests now holds their bodies,
  which it had left out for most requests, but without the measured values:
  each list holding a number is replaced by its count, and a file's text, its
  column names and a doping sweep's sample point are left out. When a report cannot be sent, the panel says that the text stays in
  the form and links to opening a GitHub issue by hand; a lost connection and
  a report too large have their own messages.

- Results: Earlier runs asks for the second run's curve once the first has
  its answer, so with the page's own curves it stays within the four
  calculations a client may have at once, and it no longer repeats a refused
  request at once; a fit running elsewhere no longer recomputes it.

- Fit screen: the tab's copy of the session holds each set of data once, so
  ten earlier runs on three files of 2000 rows take 0.63 M characters of the
  browser's 5.2 M rather than 4.6 M, and a reload keeps them. While the model
  descriptions have not loaded, nothing is kept, and a reload with files
  loaded now asks first.

- Fit screen: with more than 500 points of a loaded quantity the charts draw
  each new curve at once instead of gliding to it, as redrawing thousands of
  points about 30 times a second kept a slower computer from following the
  slider. Fewer points glide as before.
- Deploy: every answer asks browsers to use HTTPS only, for a day for now (HSTS),
  and the site's and the app's pages carry a Content-Security-Policy that
  allows scripts, data and fonts from the site itself only. The site's
  header script is now a file of its own rather than inline.
- Deploy: a merge to main deploys only once CI has passed on it, and not at
  all if a newer commit has reached main meanwhile, as a deploy ends the fits
  running then. While the API is down or starting, its requests get a 503 in
  the API's own error form with a time to try again, and a fit cut by a
  restart says the connection was lost, as when the server restarts for an
  update.
- Deploy: each image tag keeps the Compose file it ran with on the host, so
  a rollback by tag, from the workflow or by hand, runs it as it was rather
  than with the newest file, and the rollback inside a failed deploy pulls
  nothing, as its images are still on the machine.
- API: one client runs at most one fit fewer than the server's fit slots,
  `SEEBAND_API_FIT_MAX_RUNNING_PER_CLIENT`, so a client with two fits leaves
  a slot to another client's waiting fit; its second fit waits for its first.
  `POST /api/start` now counts as a fit of its client, without waiting behind
  that client's running fit, can answer the `client_fit_limit` its contract
  already listed, and ends its process at once when its client leaves. `python -m seeband_api` runs
  one process whatever `WEB_CONCURRENCY` says. Band diagram and DPB migration
  errors from the core answer a fixed message and log only the exception's
  type. A text of hundreds of thousands of lines before its table no longer
  holds up other requests while its warnings come back from the worker (about
  0.2 s before, 0.03 s after). No calculated number changes.
- API: a fit may run 300 s by default, up from 180 s, as a `fit-engine-v1`
  fit fitted again without the carrier type from S may search for 1.25 times
  its budget, 212.5 s at the largest, and then assesses its result. Such a fit
  now ends as `budget_reached` with its best point rather than as
  `fit_timeout`. The server warns at start when `SEEBAND_API_FIT_TIMEOUT_S` is
  below 272.5 s. No calculated number changes.
- DPB in the app takes the chemical potential at 300 K, μ, in place of the Fermi energy at
  0 K, for its fits, curves and estimates. The curves and the other parameters of a given
  filling do not depend on which is used. A saved session filled by E_F opens as it was,
  with E_F. Sessions with μ are saved as version 5, which an older app does not open.
- The gear of the DPB parameters has a new field, dΔ/dT, a temperature slope of the band
  offset, 0 by default. A fit never changes it. While it is not 0 it also shows under Δ, in
  the results and in the exported files, and the μ(T) chart draws band 2's edge as a curve.
  It goes back to 0 with another number or type of bands.
- The Result block says when n-type and p-type fit the data about equally well.
- Explicit DPB, S + ρ and S + ρ + R_H: the grid fit no longer stops at a grid point when a
  neighbouring one leads to a better fit. The refinement of the best grid point can end worse
  than the point itself, as it starts from equal band weights; the fit then returned the bare
  grid point. It now refines up to three next best grid points and keeps the first that beats
  it. Of 96 made-up samples this happened in 20: 3 of them now fit S better with E_F and 4
  with μ at 300 K, and none worse. Fits whose first refinement succeeds do not change; the
  others take up to about half as long again. No formula, weight or bound changes.

- Fit screen: within a model, the last value, bounds, hold or release you set
  on a parameter, a fit's values (also those a Stop keeps), and Reset, apply
  in every fit mode that has the parameter and takes that setting (a value
  within its range, bounds where they can be set, a hold where it is fitted),
  whatever modes you pass through; a fit changes no bounds or holds. After a
  fit in S + ρ, S + ρ + R_H had kept its old values, also when reached through
  S. Explicit DPB S + ρ with C and D held, then S, then S + ρ, had lost both
  holds and C's bounds, and A set in S + ρ + R_H, then S, which has no A, then
  S + ρ, showed the old A. Reset in one mode also clears its parameters'
  settings in the others. A Kane or Kane + parabolic mode keeps its default
  hold of the Kane gap when a hold first reaches it. Converted DPB sessions
  keep each mode's archived A–D; a change of model carries as before. No
  calculated number changes.

- Deploy: Caddy compresses the API's JSON answers (zstd or gzip), so the two
  models' lists the fit screen loads first shrink from 188 KB to 9 KB (zstd;
  10 KB with gzip), and still revalidate with a 304. A fit's event stream stays
  uncompressed, so its events still arrive one by one; CI checks all three.

- Model fit opens sooner and stays still while it loads: the model lists and
  the charts' library start loading with the app, the charts' library holds
  only the scatter trace they draw, the results page and the ZIP code leave
  the first download, and the panels keep their height until the models
  arrive, so nothing moves. Nothing the app shows or calculates changes.

- The API takes a temperature slope of the DPB band offset, `band_offset_slope_ev_per_k`,
  and a filling given by the chemical potential at 300 K, `parameterization:
"explicit_potential_v1"` with the parameter `mu_300_k`. The slope needs that filling or a
  fixed n − p; a fit holds it. All requests without them are unchanged.

- Valence + conduction band with a gap that opens with temperature (α > 0) and the
  chemical potential given: with no carrier type chosen, the fit now runs for both types.
  The type read from the sign of S in the coolest third can be wrong there, as the lighter
  band can give the sign, and the fit then converged in the wrong half (19 of 150 made-up
  samples whose edges cross within the data). χ² decides; where both types fit about
  equally well, the result says so and is not determined. Such a fit takes two to three
  times as long, within the same time limit. A chosen carrier type and all other fits are unchanged.

- Fits of TPB and Kane + parabolic with grain boundaries run. Every one, S + ρ and
  S + ρ + R_H, ended with an internal error, as the check of parameter names left out
  the G and E_b that the scattering law brings. The two also count now when a fit with
  as many parameters as points is marked not assessed. S and ρ often leave G and E_b
  poorly determined; the fit then says so.

- The Pisarenko chart's axis no longer reaches below n_H = 10¹⁵ cm⁻³, except to show
  the data point or a model wholly below it. A wide-gap model ran on to 10¹⁰ cm⁻³,
  which squeezed the part real samples reach. The cut is by the Hall density, not by
  n − p, and only the view is cut: the calculation and the saved CSV keep every point.

- Two-step fits (S + ρ, S + ρ + R_H on the engine): bounds you widen on a band
  parameter now hold in the second step too. That step holds the S-step values
  and checked them against the default bounds, so an SPB fit with the Fermi
  level bound widened past ±3000 K (a metal-like degenerate band) failed with
  "The start values do not fit the bounds" whenever S put E_F past 3000 K. The
  S step likewise checked the start of a held parameter, such as A past its
  default 10⁷ S/m, against the defaults instead of your bounds. With default
  bounds nothing changes.

- Fits with E_F(0) held (explicit DPB, TPB and Kane + parabolic, S + ρ and
  S + ρ + R_H) keep it. The grid fit these use placed E_F at the majority band's
  edge at every grid point, a held one too, and still reported it as held: 0.31 eV
  could come back as 2.31 eV. With the filling level held there is now no grid;
  the two-step fit runs instead, or one fit of all the data where one of its steps
  has nothing to fit. `diagnostics.engine` and the message say which. S with equal
  band weights then sets the free band parameters (ρ and R_H choose only between
  solutions S fits about equally well), where the grid of an S + ρ + R_H fit used
  R_H too, and their ± no longer come from the grid. Iterations still stream and the fit can be
  stopped. The core treats a held μ(300 K) the same way instead of refusing it.
  No number changes with the level free; a TPB fit with a held offset that already
  ran in two steps now streams its iterations too.

- Core, experimental: explicit DPB takes a held temperature slope of its band
  offset, Δ(T) = Δ₃₀₀ + α·(T − 300 K) (`ExplicitBands.band_offset_slope_ev_per_k`,
  0 by default, never fitted), with a status (unknown, zero or from a source) that
  the fit result repeats. It needs a new way to give the filling, the chemical
  potential at 300 K (`uses_chemical_potential`, parameter `mu_300_k`), or a fixed
  n − p, because E_F(0) needs the edges at 0 K, where a linear law does not hold.
  A fit in `mu_300_k` reports the physical μ and its n − p. The app and the API do
  not offer either, and every result without them is unchanged.
  Follow-ups: smart start and the nested fit's first start stay within the bounds
  of μ(300 K); bounds that rule out the chosen carrier type for every allowed band
  layout are refused with that reason; bounds that leave no one-band fit send a
  nested fit to the two-step one, as nothing then says whether band 2 is needed;
  a slope must be a real number.
- Core: a fit at a fixed n − p returns it and the μ(300 K) it gives
  (`FitResult.derived_mu_300_k`, neither fitted nor held). Fitted values are
  unchanged.
- Nested DPB fits: a grid start no longer falls outside bounds narrower than 2 K
  of E_F or μ(300 K), or 2 % of m₁. Fits with wider bounds are unchanged.

- API: `POST /api/calc/batch` answers several curve kinds of the same inputs
  in one request: the body of `POST /api/calc` with `kinds` instead of `kind`,
  and an item per kind with what `POST /api/calc` answers for it, so one kind
  that fails, crashes or has no time left to start leaves the others; an item
  is told apart by its `status`. It counts as one calculation of the client and
  runs as one job, whose kinds solve μ(T) once between them, and holds its
  worker at most about twice as long as one request. Every number is
  that of a separate `POST /api/calc`, to the bit; `POST /api/calc` is
  unchanged. The fit screen asks for all its derived charts in one batch, so a
  slider step with several derived tabs no longer meets the limit of 4
  calculations per client and its second's wait, and Results opens with three
  requests instead of about 12. No calculated number changes.

- API: `POST /api/fit/stability` (profiles and fit-range refits around a
  converged fit) and `GET /api/dpb/parameter-domain` (the interval of one
  manual DPB control) are removed, with the core code only they used
  (`seeband_core.fit_stability`, `seeband_core.carrier_domain`). No client
  called either (#419). Fits, calculations and their results are unchanged.

- Exports are short by default. "Data to file" (Text, CSV) holds the
  parameters as `#` lines and, for each quantity, the measured points and the
  fitted curve only, under a short header (model, mode, scattering, range, how
  the fit ended, RMSE and every caution). A "Full summary" switch in both
  export dialogs, with a hover text that says what each setting holds, gives
  today's full files, which now also carry every other curve against T (μ, S
  by band, σ, κ_e, κ_bip, L, n by band, power factor, mobilities) and the
  points made from the measurements. The ZIP is always full and now also holds
  the power factor, mobility, Pisarenko and Jonker charts as drawn.

- Model fit: the folded Data bar shows the sample's name, read from the data
  file name without its extension, after "Data". Separate S, ρ and R_H files
  give the part their names share before the quantity word, as BCSO858_S.csv and
  BCSO858_rho.csv give BCSO858; files of different samples show each name, so
  two samples never pass as one. The name takes only room the bar has free, is
  cut with "…", and the full file names show on hover. A saved chart picture
  shows the name above its legend, and its file name starts with it.

- Model fit: the hint icon of every parameter now gives a short text, its name,
  other names and unit, for example "Acoustic-phonon conductivity coefficient;
  also known as the transport coefficient σ_E0; in S/m". It covers all models
  (SPB, DPB, TPB, SKB, KPB) and follows the chosen scattering law; under grain
  boundaries A and F say they are the bulk part. Results, exports and the
  Conventions page keep the full meanings with formulas.

- Results now shows the derived charts of Model fit too: power factor S²σ(T),
  Hall mobility μ_H(T), weighted mobility μ_w(T), Pisarenko S(n_H) and Jonker
  S(σ), each with its picture and its data as a CSV. Pisarenko and Jonker have
  a T field (K), shared with Model fit. On Model fit these charts lose their
  CSV button, their notes under the chart and the labels on the chart: the SPB
  and Snyder comparison curves are named in the legend instead. The T field
  and Save image now stay on the chart's top line. The paired points of S²/ρ,
  |R_H|/ρ and Snyder's μ_w say so only when S or R_H was interpolated onto the
  ρ temperatures.
- Explicit DPB, VB + CB: a fit at exact compensation (n = p) now reports $E_F$
  at midgap again and draws the curves it fitted. The intrinsic μ(300 K) is a
  float, so n and p there differed by a rounding residue (about 10⁻¹⁴ of the
  carriers, up to 10⁹ m⁻³), which was read as doping: $E_F$ went onto a band
  edge and S at 50 K flipped sign (+2.45 → −3.26 mV/K at a 0.34 eV gap), while
  the 100 K and 300 K curves matched. An excess below the resolution of the
  float μ (about 3·10⁻¹⁴ of the carriers, no absolute floor) now counts as 0,
  also in the check that marks $E_F$ not determined across the intrinsic level.
  Weak doping down to 10⁻¹² of the carriers keeps its sign and value.
- Nested DPB fits: two conduction (valence) bands now always take n (p)
  carriers. The carrier type came from the coolest lobe of S, so CB + CB on S
  that is positive at low T started $E_F$ below both bands and ended with "The
  fit ended with an internal error"; it is now a poor fit. When the one-band
  (far) fit ends with $E_F$ or m₁ on a bound (one band cannot follow S, e.g. a
  bipolar S that bends over), each band 2 grid point is also fitted from the
  start values' $E_F$ depth and mass, keeps the lower χ² of S (+ R_H), and the
  whole grid is visited. Before, every point started from the collapsed far
  fit and band 2 was rejected. On a 209-fit check (Starrydata, ZEM-3,
  synthetic) 203 fits are unchanged and 6 have lower χ² of S (+ R_H): three
  synthetic bipolar sets now return the generating Δ and m₂/m₁ within 0.6 %
  (before: χ² 2–4·10⁵, or m₂/m₁ 25 % low). Those fits take about 1.5× longer.
- Nested DPB, TPB and KPB fits: a refined grid valley whose minimum sits on an
  inner side of its grid cell now moves on to the next cell (at most 3 moves
  per search; DPB has one search per fit, TPB and KPB up to four) instead of stopping
  at the cell wall. A refined DPB choice has the unvisited grid values around
  it evaluated, so the grid values that bound its window have been evaluated;
  a DPB minimum still on an inner cell side when the moves run out leaves the
  offset and the ratio not determined. The χ² valley of clean data can be
  narrower than a grid step: on the synthetic demo data (Δ = 0.069 eV, m₂/m₁ = 1.2, between grid
  values) the fit stopped at 0.06 eV × 2 with χ² 349, and now returns the
  generating values (Δ 0.069 eV, m₂/m₁ 1.199, B 1.00, m₁ 1.399, χ² 2.1).
- Start values come from the data, for every model but legacy DPB
  (`POST /api/start`, `seeband_core.smart_start`). On each new file of S, ρ or
  R_H, and on **Initial guess**, the carrier type comes from the sign of S in
  its coolest lobe (or the one chosen): a one-band mass and its $E_F$ take that
  sign, and a multiband $E_F$ goes 100 K past the innermost band of that type
  and every band of the other type, so that only that type holds carriers at
  $T = 0$, also where a VB and a CB overlap ($E_F$ already there stays).
  Then a short fit of the selected mode on 5 points of each quantity in the fit
  range refines the start. The answer is the lowest χ² of the given start, the
  start with the carrier type and the pre-fit, on every point in the fit range,
  so it is never worse there than what was on screen. Held values, and values
  the user typed for an automatic run, stay. The web app no longer calls the
  neural-net or numerical SPB guess.
- When S gives the carrier type and the bands are all of one type, R_H whose
  coolest lobe has the other sign shows a notice on its card, "R_H > 0, S says
  n-type" or the reverse, with **Flip sign**. One-type bands cannot fit that,
  and often the file holds |R_H|. Bands of both types can give S and R_H
  opposite signs, so there is no notice for them. A flip negates the values
  but keeps the file text, and the run record says so; reading the file again
  gives the values as written.
- KPB (Kane + parabolic) S + ρ (+ R_H) in the app now fits with
  `band_parameters_from` "nested" (project owner, 2026-12-16), as DPB and TPB:
  the band of the majority carrier type alone, then the other band placed on the
  DPB grid of offset × mass ratio and kept only if it lowers the χ² of S (and
  R_H) by 3 ln N × max(1, χ²/ν). E_K is not on the grid: it stays at the
  researcher's value (held by default), or, freed, is fitted from S at each grid
  point; a Kane band that is not kept has E_K not determined. The TPB nested
  code now takes two or three bands (`fit_nested_bands`). When the band of the
  majority type is band 2, band 1 is the one searched, and the fit log, search
  line, Other solutions and export name it. On 52 KPB fits added to the
  published-data benchmark (p-PbTe, SnTe, PbSe:Na, Sn₀.₉₄Mn₀.₀₆Te as Kane L +
  parabolic Σ valence bands; n-PbTe/PbSe as Kane + parabolic conduction bands;
  E_K held at literature gaps): physics score 65.4 → 79.1, hard fails 22 → 4,
  false confidence 9 → 1, trustworthy 10 → 17, median χ²/ν 11.0 → 6.2, median
  23 s per fit (10 s before). Most of the gain is the fit admitting what it does
  not know: 44 of 52 fits end not determined (38 on main). The strict merge
  gate fails: 31 improvements, 11 regressions, one of them new false confidence
  (SnTe 5919: converged at χ²/ν 32 with a Σ mass a third of the literature's).
  On p-PbTe without Hall data S still prefers a light band 2 at the ratio
  grid's edge (not determined), Zhao 159 and 199 end converged with m_Σ/m_L = 1
  against 1.8–4, and on n-PbTe a light second conduction band is kept in place
  of the L band's mass and E_K rising with T, which a constant-E_K model cannot
  follow: a kept band is kept by the χ² of S, not shown to exist.
- Nested fits (DPB, TPB, KPB), review fixes that change statuses only: a band
  is bracketed when its grid neighbours bracket the choice even if no grid point
  lies within the χ² window (as DPB already did); the far bands of TPB and KPB
  stay 2 eV away instead of being clipped to narrow bounds; with the anchor not
  band 1, an unbracketed band 1 leaves E_F, m₁ and A not determined; a freed E_K
  of an unbracketed Kane band is not determined; a window is open toward a
  skipped grid point (overlapping bands, outside the bounds); a choice on a grid
  point within rounding is bounded by its neighbours. The 52 KPB benchmark fits
  are unchanged by these. Two-band texts write KPB's offset as E₂ − E₁, and the
  export no longer lists grid-chosen offsets and ratios as taken from S alone.
- Conventions adds "Typical values": the usual ranges of band masses, mass
  ratio, valley count, carrier density, gap, offset, A, F, bᵢ, rᵢ and $E_K$,
  with what a value far outside usually means. It is guidance only: no new
  warning or bound, and no number changes. The guide adds "Hall data, even one
  point": S and ρ do not set the size of a mass, and one room-temperature $R_H$
  point fits it in S + ρ + $R_H$.

- TPB S + ρ (+ R_H) in the app now fits with `band_parameters_from` "nested"
  (project owner, 2026-12-16; fit log, search line and running badge say so,
  with no new controls): the single band of the majority type
  first, then bands 2 and 3 placed on the DPB grids of offset × mass ratio one
  at a time, each kept only if it lowers the χ² of S (and R_H) by 3 ln N ×
  max(1, χ²/ν) (`nested_three_band_fit`). On the 16 TPB fits of the
  published-data benchmark: physics score 72.5 → 84.3 (B5) and 56.9 → 78.1
  (T11), trustworthy 2 → 7, no hard fails at bounds, the same answer from three
  different starts on 16 of 16 samples (the joint multistart changed on 6), at
  35–86 s per fit (each grid point under 2 s). The DPB grid search is shared
  code now (`adaptive_grid`, `grid_valleys`, `grid_window`): 59 of 60 nested DPB
  fits are unchanged, and a refined value that stops at a grid end within
  rounding now counts as reaching it (PbSe:Na 73 vb_vb: m₂/m₁ = 10.0 at the
  grid end is not determined instead of estimated). `NestedGrid` gains
  `bands_kept`.
- New charts in the Model fit selector, computed from the current bands and
  parameters: power factor S²σ(T) with S²/ρ of the data (S interpolated onto the
  ρ temperatures), Hall mobility μ_H = σ|R_H| with each band's drift mobility
  (and its phonon and disorder parts under acPhDis), weighted mobility μ_w of each
  parabolic band from σ_E0 beside Snyder's estimate from S and ρ, and Pisarenko
  S(n_H) and Jonker S(σ) plots at a chosen temperature (300 K by default), where
  only the doping changes, with a single-parabolic-band curve for comparison.
  Mobilities take acPh, dis or acPhDis only; μ_w is not defined for a Kane band.
  Core kinds `power_factor`, `hall_mobility`, `weighted_mobility`
  (`derived_curves.py`) and `POST /api/doping-sweep` (`doping_sweep.py`);
  `measured_points` adds the same quantities from the data. Every chart other
  than S, ρ, R_H and the band diagram saves its numbers as CSV beside its image.
  Pisarenko and Jonker sweep E_F on a grid that is logarithmic in the 0 K
  density, so the nondegenerate and bipolar range is resolved. No existing curve
  or fit changes; a log y axis now also makes room for measured points.
- The band diagram (E(k)) now shows every band mass. Before, the k axis was
  sized to the heaviest band, and all masses scale with m₁, so changing m₁ left
  the picture exactly as it was (and in TPB/KPB changed only the k numbers);
  changing the heaviest band's mass ratio moved the other bands instead. Now one
  rule serves every model (`diagram_window.py`): the energy axis runs from the
  lowest band edge or E_F minus h to the highest plus h, h = max(spread, 0.1 eV),
  the margin stopping at −5 and 10 eV (a level past them stays in view), and
  curves past it are cut, so a very light band no longer stretches it over tens
  of eV; a band of 1 mₑ (or of 4 × the lightest mass, when every band is lighter
  than 0.25 mₑ; a Kane band in SKB and KPB) rises by h at the end of the k axis,
  so a degenerate E_F still meets a band of that mass.
  The k axis carries no numbers in any model, as the diagram is a sketch. The
  response gains `energy_window_k`. No transport number changes; SPB and SKB
  without R_H still draw |m| = mₑ.

- Parameter hints of A, F, B, G, C, D and the TPB/KPB bᵢ, rᵢ use the textbook
  names (Askerov, Fistul, Ravich), with the Kang–Snyder name where one exists:
  A is the acoustic-phonon conductivity coefficient (the transport coefficient
  σ_E0), the coefficient without disorder under acPhDis and the ionized-impurity
  coefficient at 300 K (3σ_E0) under ionized; F the short-range-disorder
  coefficient per kelvin, now labelled S/(m K); B, G and bᵢ relative scattering
  factors; C, D and rᵢ disorder-to-phonon ratios at 300 K. Texts that depend on
  the law come as meaning-only overrides (`parameter_meanings.py`); symbols,
  values, bounds and roles are unchanged, and no number changes. Conventions
  "Names of the scattering parameters" gives the derivations and sources.

- Explicit DPB fits with $E_F$ on `fit-engine-v1` search μ(300 K) instead of
  $E_F$ and still report $E_F$. Lightly doped samples, whose $E_F$ sits a
  fraction of a kelvin from a band edge, are now found: n-Si (MBRT data)
  χ²/ν 253 → 3.5, Fe₂VAl:Ta,Si 9500 → 11–21. The $E_F$ bounds now bound
  μ(300 K), so a reported $E_F$ can lie past them; its error is carried over
  from μ(300 K) and minima are compared in $E_F$. On 394 ZEM-3 samples (S, ρ)
  340 fits are unchanged, 39 reach a lower χ² and 6 a higher one; on the
  published-data benchmark 53 of 60 DPB fits are unchanged. Curves for given
  parameters are unchanged; SPB, TPB, SKB and legacy DPB are untouched.

- Explicit DPB with a valence and a conduction band and no carrier type given
  takes it from the sign of S in its coolest lobe (the coolest run of one sign
  whose largest |S| is above three times a robust point-to-point noise; no type
  from a weaker lobe, fewer than four points or interpolated S). A μ(300 K)
  across the intrinsic level stands for the same excess with that sign, so the
  search folds there; the lone band of the other type is not tried. A type from
  S whose best fit has no net excess is dropped and the fit done again without
  it; the termination text says which. A carrier type the user gives now folds
  the search the same way instead of failing trials of the other sign. The
  rule assumes a gap well above k_B·T and an extrinsic coolest point, and can
  be wrong for overlapping bands. Published-data benchmark against the μ(300 K)
  search alone: no regressions, 15 improvements, physics 79.0 → 81.3; p-SnTe
  and PbSe:Na no longer end with the CB 1–2.8 eV below the VB. 394 ZEM-3
  samples (S, ρ): gap in the literature window 218 → 279, gap below −0.3 eV
  84 → 4, mass ratio at a bound 87 → 34, χ²/ν ≤ 2 with the gap in the window
  50 → 52; but χ² higher on 131 fits and χ²/ν ≤ 2 on 54 instead of 99 (30 of
  those lost had a gap below −0.3 eV, 16 a small band overlap, such as n-Bi₂Te₃
  now at a 0.13 eV gap with χ²/ν 5–28); 19 fits report that S fits several
  band solutions.

- Grain-boundary scattering: new laws `acPhGB`, `disGB` and `acPhDisGB` add
  Seto's thermionic boundary mobility to acoustic phonons, alloy disorder or
  both by Matthiessen's rule in each band, with two new parameters,
  `gb_ratio` (G, band 1's bulk mobility prefactor over μ_GB at 300 K) and
  `gb_barrier_k` (E_b, K), one pair for all bands. Bands of the net carriers'
  type see the barrier; bands of the other type, which the same band bending
  gives a well, get no boundary term.
  Band i's ratio is G·b_i/M_i². Offered in the modes with ρ of SPB, explicit
  DPB, three bands and Kane + parabolic; legacy DPB and SKB do not have it. At
  E_b = 0 the term is alloy disorder; the S step of a two-step fit runs with
  G = 0. They fit with fit-engine-v1 only: the staged verified algorithm
  refuses them. Existing laws and fits are unchanged (`grain_boundary.py`,
  Conventions "Grain boundaries").

- Charts no longer add a "model curve unavailable" note for a curve gap that
  lies wholly outside the fit range, such as the 1 K end of ρ and R_H. The gap
  stays in the curve; a gap inside the fit range keeps its note.

- The SPB initial guess uses every row. It no longer drops rows below
  E_F,max / 700 (about 4.29 K) with the warning `low_temperature_omitted`, which
  is gone from the API: that cutoff guarded an F0 overflow the scaled Fermi
  integrals removed (S is finite and within 2·10⁻⁶ of the Mott value at 2 K and
  E_F = 3000 K). Data from 2 to 4 K, which used to return
  `too_few_temperatures`, now give an estimate. Starting values change only for
  files with rows below 4.29 K; fits are unchanged.

- SKB's L chart draws the nondegenerate limit of a Kane band at the current
  $E_K$ and each temperature, a grey curve, in place of the parabolic
  $2(k_B/e)^2$ line: the curve `lorenz_number_nondegenerate_limit_w_ohm_per_k2`
  of SKB now holds the η → −∞ limit of the Kane L (1.80 $(k_B/e)^2$ at 0.3 eV and
  300 K, 2 as $E_K\to\infty$; new `kane_band.nondegenerate_lorenz`, checked
  against an independent quadrature). Kane + parabolic keeps the parabolic
  line, now labelled "nondegenerate limit, parabolic band", with its own note.
  L, κ_e and every fit are unchanged.

- Documentation and cautions only, from the project owner's combined report of
  2026-12-15. The cautions `kane_gap_below_bipolar_limit` and
  `kane_gap_fitted_below_bipolar_limit` also say that the Kane band's Hall factor
  passes 2 below about 4.5 $k_BT$ with acoustic phonons alone and is then not
  reliable; $r_H$ is not clipped. Conventions now give A as 3σ_E0 for ionized
  impurities and as the phonon part with mixed scattering; add interband
  scattering near band crossings, weights near 1 after a two-step fit and the
  mass ratio from S at the held B to Model limitations, and the Kane Hall
  factor to SKB's; and Conventions and the guide no longer say that a physicist
  has not confirmed TPB's equations (its $b_i$ stay empirical factors; the project owner, 2026-12-15, after the formula check against
  Kireev and Askerov). The SPB S and Hall docstrings measure $E_F$ from the band
  edge, not its maximum. No calculated value changes.

- Explicit DPB S-only now weighs band 2 by the B (G for alloy disorder) and C, D the
  researcher enters, as the modes with ρ and TPB and KPB S-only do, instead of
  ignoring them for every mechanism but ionized impurities. The values are held,
  never fitted from S; the defaults 1, 0 and 0 give the same curves and fits as
  before, and session files saved earlier open with those values.

- Kane + parabolic bands of both types (a Kane band and a parabolic band of
  the other type, its edge within 6 $k_BT_{\max}$ of the Kane band's) with
  $E_K<6\,k_BT_{\max}$ now carry the caution
  `kane_parabolic_partner_band` in place of `kane_gap_below_bipolar_limit`
  (project owner, 2026-12-14). The old text said the carriers across the gap
  are left out, but there the parabolic band carries them; the error is that
  this band, if it is the one across the Kane gap, should be nonparabolic too
  (S at 800 K +86 against −40 µV/K with both bands Kane, 0.3 eV gap, synthetic).
  With $E_K$ fitted, `kane_gap_fitted_below_bipolar_limit` is added beside it,
  and its core explanation says that only a band of the other type near the
  Kane band holds the carriers across the gap.
  No calculated value changes.

- Documentation only, from the project owner's five model reviews of
  2026-12-14 (DPB, SKB, SPB, Kane + parabolic, TPB on main `049ea41`), which
  found no formula errors. Conventions now say that $\kappa_e$ leaves out
  $\kappa_\mathrm{bip}$ in explicit DPB too, as the code always did (also fixed in
  `ionized-impurities.md` and the transport-physics skill), give the
  $\kappa_\mathrm{bip}$ of any number of bands over the total σ, draw a Kane band
  with its own dispersion and SPB and SKB with the density-of-states mass, say
  that the nondegenerate grey L line is a parabolic band's, and that Chasapis
  et al. refitted their band ratio at every temperature. Model limitations now
  have a section per model with the reviews' synthetic numbers: offsets,
  $E_K$ and masses constant in T, the constant Brooks–Herring logarithm, bands
  found from S at weight 1, the parabolic partner of a Kane band of the other
  type, K = 1 and isotropic valleys. `spb-hall-fit.md` no longer describes the
  η > 700 cutoff that P14 removed; stale k_B and `band_composition` docstrings
  are corrected. The caution `kane_parabolic_weight_unconfirmed` adds the
  Chasapis sentence. A new test holds three-band $\kappa_\mathrm{bip}$ to the
  total σ. No calculated value changes.

- Explicit DPB S + ρ + R_H now fits m₁ by default (project owner,
  2026-12-13); its padlock still holds it. With E_F as the parameter, m₁ moves
  neither S nor ρ, only n and so R_H: held at 1 mₑ, the second step of the
  two-step fit could match R_H only through B (G for disorder; C and D too for
  acPhDis), which also shape S. The fitted m₁ holds for the valley count N₁,
  scattering law and E_F used. S and S + ρ still hold m₁. Sessions saved with
  the flag off, including demos and conversions saved before this change, keep
  m₁ held; archived fixed-density sessions, where m₁ also moves μ(T), keep it
  held unless released. The core, the API and every formula are unchanged.
  On 49 two-step acoustic-phonon fits (34 Starrydata samples, Fe₂VAl, Si:P,
  AWI32), χ²/dof as reported (σ from the fitted curve) fell in 35 and rose in
  5, median ratio 0.61; with σ from the data (approximate, without point
  weights) it fell in 38 and rose in 1 (SD51259_91841 vb_vb, ×1.6), median
  ratio 0.39. R_H χ² per point fell from a median 119 to 6.2. The band
  parameters from S are unchanged except in 9 fits where ρ and R_H chose
  another S solution. m₁ reaches its upper bound of 100 mₑ in 9 fits, 5 of
  them samples whose R_H has the opposite sign to S (|R_H| in the source):
  there m₁ shrinks |R_H|, which lowers χ² with σ from the data but raises it
  with σ from the curve. Fe₂VAl: χ²/dof 55.6 → 34.6 (acPh) and 40.6 → 2.05
  (acPhDis), m₁ ≈ 2.4 mₑ. Results no longer derives the DOS mass of N₁ valleys
  from an m₁ at its bound, which the bound set.
- The bipolar caution `data_suggest_bipolar` now also judges a fall of |S| in
  the hottest quarter against the scatter of the S points themselves (at least
  0.5 % of |S| and 1 µV/K), as well as against the stated errors, and fires if
  either test does. The default 5 % error is mostly a scale error that every
  point shares, so it hid real turnovers: a 12 % fall of S past 771 K on
  Pb0.98Na0.02Te (Zhao et al. 2013) carried no caution. On every S(T) curve in
  Starrydata (35,708), the caution now fires on 7,609 instead of 6,184. The
  1,425 new ones fall a median 10 % from their peak (5th percentile 3 %), and 3
  of them have S dipping and rising again rather than a single peak. 14 of 395
  ZEM-3 lab files are added, and none is lost anywhere. On a flat S with 1 %
  noise the new test fires on 3–5 % of draws, more on short files (synthetic).
  The scatter test is skipped where temperatures repeat. No fit, fitted value
  or χ² changes.
- The RMSE of S is a percent of each measured value, as those of ρ and R_H
  were, in place of µV/K (project owner, 2026-12-13): one unit for every
  quantity. A measured S of 0 now has no RMSE, as a measured ρ or R_H of 0
  had none, and near a sign change of S the points with small values dominate
  it. Fits, χ² and every fitted value are unchanged; only the RMSE shown and
  exported for S changes.
- The Kane gap cautions `kane_gap_below_bipolar_limit` and
  `kane_gap_fitted_below_bipolar_limit` now fire below 6 k_B·T_max instead of
  10, the lower end of the 6–10 k_B·T range (Gibbs et al. 2015), as the
  project owner chose. At 6 k_B·T carriers across the gap change S by under 2 %
  in a degenerate sample (η ≥ 0) but by 7–25 % at η = −1, so a lightly doped
  sample between 6 and 10 k_B·T_max is no longer flagged. At 10 every n-PbTe
  and PbSe fit held at a literature gap of 0.30–0.36 eV was flagged; on the 20
  test samples a gap held at 0.35–0.36 eV is no longer flagged, 0.30 eV still
  is on the 14 measured to 580–604 K (5.8–6.0 k_B·T), and every fitted gap of
  0.02–0.23 eV still is (the one free gap that ended at the 5 eV bound never
  was). No formula, bound or fitted number changes.
- E_F and the band offsets of explicit DPB, TPB and Kane + parabolic are
  bounded to ±3 eV (about ±34813 K) by default, for the slider, the bounds
  dialog and a fit alike (D36, project owner, 2026-12-12). This narrows E_F
  from ±38000 K (D34) and the offsets from ±35000 K: with band 2 above about
  2.74 eV, E_F now reaches less than 0.26 eV into it, so a fit of such a sample
  may end at the bound, which Result marks. Single-band and legacy DPB bounds
  are unchanged, and bounds stay editable. A physicist has not confirmed this
  range. No formula changes; a fit whose E_F and offsets stayed within ±3 eV
  is unchanged.
- Two-band fits (explicit DPB with E_F, Kane + parabolic) now also start from
  each band alone, and TPB from band 1 alone besides its two-band subsets, so a
  fit started in a band overlap can reach the one-band basin. In two-step fits,
  where S fits several band solutions about equally well (refined minima within
  the fit's Δχ² window), ρ and R_H choose among the best three by the χ² of
  every quantity, scored with σ from the data, and the result says so with the
  S χ² given up (project owner, 2026-12-12). That choice depends on the
  scattering law and, in Kane + parabolic, on the unconfirmed constant weight
  b₂. No formula, bound or datum changes; a negative gap stays allowed.
- DPB, explicit DPB, TPB and Kane + parabolic now report the bipolar thermal
  conductivity κ_bip = σT·Σwᵢ(Sᵢ − S)² beside κ_e = LσT (#312), so κ_e + κ_bip
  is the open-circuit electronic thermal conductivity, the desktop's two-band
  κ_e. The core computed the two-band term since #308 but did not return it.
  κ_e, L and every fit are unchanged. The bipolar Lorenz number L_bip is not
  reported (the project owner's choice). The Conventions page no longer says
  that κ_e includes the bipolar part, which it has not since #311.
- Engine fits now add cautions that a converged status cannot give: a quantity
  with one or two points, which the fit matches exactly (`few_points_<q>`); on a
  converged result, a quantity the model misses systematically, with χ² per
  point above 2 and residuals of one sign over long runs (`misses_trend_<q>`);
  and, in SPB and SKB, data that add carriers with temperature: |R_H| falling
  more than twofold, |S| turning over or S or R_H changing sign beyond the
  stated errors (`data_suggest_bipolar`). A fitted Kane gap below
  6 k_B·T_max now carries `kane_gap_fitted_below_bipolar_limit`, which says it
  may stand in for a mass or gap that changes with temperature, in place of the
  held gap's caution. No formula, bound or fitted number changes. On the 80
  n-PbTe/PbSe test fits, the single Hall point shows on 32 and the bipolar
  caution only on Pb1.01Te; in 110 SPB and SKB fits of synthetic data with noise
  as stated, the trend caution fired once and the bipolar caution never.
- SKB and Kane + parabolic results now carry the known issue
  `kane_gap_below_bipolar_limit` when E_K is below 6 k_B·T at the highest
  temperature (first 10, lowered as above): the single Kane band leaves out
  carriers across the gap, which matter below about 6–10 k_B·T (Gibbs et al.
  2015). The E_K bounds stay 0.02–5 eV. The flag is a rough guide: the
  effect depends on doping. The Kane + parabolic weight issue now also states
  the literature form, b₂ = (Ξ₁/Ξ₂)², for isotropic valleys with fixed masses
  and gap (Chasapis et al. 2015), and its limit; it is still not confirmed by a
  physicist. SKB fits now also report `interpolation_extrapolates`, as the
  other engine models do.
- SPB, TPB, SKB and Kane + parabolic fits of S + ρ and S + ρ + R_H now run in
  two steps too, as explicit DPB has since #375 (desktop SeeBand's order): S
  alone sets the band parameters with every band scattering alike, then ρ (and
  R_H) set the rest with those held. Band parameters: E_F (SPB); E_F and the Kane
  gap when unlocked (SKB); E_F, both band edges and both mass ratios, with
  b₂ = b₃ = 1 and equal rᵢ in the S step (TPB); E_F, the offset, m₂/m₁ and the
  Kane gap when unlocked, with b₂ = 1 (Kane + parabolic). The band-1 mass, which
  only sets n, comes from R_H; ionized impurities keep their started bᵢ, and a
  held weight keeps its value. In one band the scattering does not enter S, so
  the S step is the S-only fit exactly; with more bands it is the S-only fit at
  equal weights. The note under the results table now names the parameters that
  came from S, and says "with the band weights as started" for ionized
  impurities, whose band parameters then depend on the started bᵢ (equal
  impurities in isotropic valleys would mean bᵢ = Mᵢ², #247; left to a
  physicist, as for DPB). A held crossover (C or D, rᵢ) sets the free ones of its
  group in the S step. A fit with every non-band parameter held, which leaves ρ
  nothing to set, is one joint fit instead, so that ρ and R_H are never left out.
  The S step's band-offset ranges are now scanned after the second step, from a
  refit of S that starts at its solution with its other minima: during the S
  step they had left the live feed silent mid-fit for up to 18 s on TPB
  (Starrydata SnTe); now the wait comes after the result, as in a joint fit.
  Reduced χ² is left out when no degrees of freedom remain (DPB had clamped them to 1). The app sends
  `band_parameters_from: seebeck` for these modes on the engine; the API accepts
  it for every S + ρ (+ R_H) engine fit (explicit DPB only, for DPB), and the
  code is shared (`two_step_fit`). On seven Starrydata samples (SnTe, PbSe,
  Mg₂Si₀.₃Sn₀.₇, S, ρ, R_H): SPB and SKB E_F moved by at most 0.005 eV from the
  joint fit, and their fits took 0.5–1.8 s instead of 1–5 s; TPB and Kane +
  parabolic band parameters moved a lot, with S fitted closer but ρ and R_H far
  worse than in the joint fit (ρ χ² up to 100 times higher), as bands fixed by S
  alone must.

- New model Kane + parabolic bands, `kpb` (#284): two bands through
  band_composition_v1, one Kane and one parabolic, each VB or CB with its own
  valley count, acoustic phonons only, fitted on fit-engine-v1 in S, S + ρ and
  S + ρ + R_H. Band 2 is weighed by a constant b₂ as B in explicit DPB (held at
  1 in S only, fitted 0.1–10 with ρ); this weight is not yet confirmed by a
  physicist, and every result carries that as a known issue. In the app, with
  two bands, Kane can be chosen on either band (shown as SKB + SPB); three
  bands stay parabolic only. Sessions of it save as version 3, with each band's
  shape. Also fixed: a session with an SKB fit by the engine was refused on
  opening.
- Band compositions (TPB, Kane + parabolic) with a wide gap and no net
  doping no longer fall back to the slow chemical-potential solve at every
  temperature where n and p both underflow: the fast solve now checks such a
  root in logarithms, as the exact one does. At 2000 temperatures from 10 K
  across a 20000 K gap the solve fell from about 0.8 s to 0.26 s; μ agrees with
  the exact solve to 4e-12 K, so curves are unchanged within the tolerance.
- New model SKB, single Kane band (P37, part of #283): one non-parabolic band
  with E(1 + E/E_K) = ħ²k²/2m and acoustic-phonon scattering with equal
  deformation potentials of the coupled bands (Lin and Liu 2022), fitted on
  fit-engine-v1 in S, S + ρ and S + ρ + R_H. The Kane gap E_K is held by default
  at the user's value and can be unlocked (fit bounds 0.02–5 eV). In the app,
  Model now lists the bands as rows, one line per band (type VB/CB, shape
  "Par."/Kane, valley count N), with Add band and Remove last band; one band is SPB or SKB, two
  explicit DPB and three TPB (parabolic only). Explanatory lines under the Model controls were removed. Model ids and
  saved sessions are unchanged. Not yet confirmed by a physicist.
- Explicit DPB fits of S + ρ and S + ρ + R_H now run in two steps, in desktop
  SeeBand's order: S alone sets m₂/m₁, the band offset and E_F, with both
  bands scattering alike (B = 1, equal C and D; ionized impurities keep the
  start's B), as the S-only mode assumes; then all quantities set A, B, C, D
  (and m₁ when free) with those held. Desktop SeeBand reaches much the same by
  bounding B to 0.9–1.1. In one joint fit, ρ's temperature dependence, which
  grain boundaries, porosity or contacts can set, could move the gap far from
  what S says: on YbMgZnBi₀.₂Sb₁.₈ (acPhDis, 400–800 K) the joint fit ended at
  Δ = −0.11 eV and m₂/m₁ = 0.04, the two-step fit at Δ = 0.295 eV and
  m₂/m₁ = 3.1, with ρ's RMSE 6 % instead of 3.6 %. Across nine
  YbMg₂₋ₓZnₓBi₀.₂Sb₁.₈ samples its gaps are within 0.05 eV of the desktop's
  (local runs on 700c48a). That shows agreement with the desktop, not that the
  data pin the gap: the gap range below still applies. Weights the user holds
  keep their value in the S step. The band parameters take the S step's status,
  error, spread between solutions and gap range, the others' errors are
  conditional on them (`conditional_on`), the degrees of freedom count them,
  and a note under the results table says so. The S step shows
  in the live feed as the quick pass, and exports say "Two steps". The API's
  `band_parameters_from` chooses `seebeck` or `joint` (the API default, and
  the only choice for the verified fit).
- Engine fits (explicit DPB, TPB) now report the range of a band offset the data
  allow when they do not fully determine it, in the results table's "± or range"
  column in place of a local error. The engine scans the offset's χ² profile
  after the fit: it holds the offset at values stepping out from the best (and
  from the other solutions within Δχ²), refits every other free parameter at
  each, and keeps those within the same Δχ² as the other solutions. An end that
  reached the offset's bound, the model's domain or the scan's 20 s limit is
  shown open (≤ or ≥). Two bands of one type with equal valleys scan only the
  canonical side of 0, and a scan that finds a lower χ² than the fit says so. Parameters, χ² and statuses are unchanged; the scan adds
  a few seconds to such fits (3.6 s on a measured DPB S + ρ acPhDis fit of
  YbMgZnBi₀.₂Sb₁.₈, whose Δ the joint fit's data allow from −1.56 eV up to the
  3.02 eV bound), and the live feed waits while it runs.
- Engine fits (SPB, explicit DPB, TPB) no longer sit still on screen while
  the engine refines a start that is worse than an earlier one. The engine now
  sends, besides every iteration that lowers its stage's χ², any other
  iteration at most 20 times a second, and a TPB fit's two-band subset runs
  show their refinements on every point too (as the quick pass, each on its
  own line). In one run each, the longest time without an update fell from
  19.8 s to 0.3 s on Fe₂VAl (explicit DPB, S + ρ + R_H, acPh) and from 7.5 s
  to 0.2 s on a TPB test fit. Solver iterations, χ² and results are unchanged
  for fits that finish within their time budget; a fit the budget cuts can, as
  before, end at a slightly different point, as reports take a little of it. χ² on screen now
  rises where such a start begins, and the iteration log, which lists these
  iterations too, draws its rows only while it is open. On engine fits, Stop
  keeps the iteration with the lowest χ² so far in the last one's stage and
  run (as before, when every update lowered χ²), not the worse start being
  refined when stopped, and says so; the Fit header shows that iteration's χ²
  outside the quick pass. Other iterative fits keep their last values. The
  quick-pass tooltip and the log note name TPB's two-band runs.
- Default mass bounds follow the project owner's window of 0.01–100 mₑ (D35):
  a fitted SPB mass (S + ρ + R_H) is bounded to ±100 mₑ (was ±3), on the sign
  of its start and at least 0.01 mₑ from 0 (was 0.005), and a fitted DPB m₁,
  legacy and explicit, to 0.01–100 mₑ (was 0.1–10). Mass ratios, held masses'
  sliders and the legacy m_eff bounds are unchanged. TPB's ionized-impurity bᵢ
  now has the default bounds 0.1–10 of the other scattering laws (was
  10⁻⁴–10⁴), which hold the equal-impurity benchmark bᵢ = Mᵢ² only for mass
  ratios of about 0.32–3.2; explicit DPB's ionized B keeps 10⁻⁴–10⁴. Bounds stay
  editable.
- TPB fits: E_F's default bounds are ±38000 K, as in explicit DPB (were ±3000 K,
  which held degenerate samples such as SnTe at the bound). The engine also
  starts TPB from the best fits of its two two-band subsets (band 2 or band 3
  moved 30·T_max out and held, 30 % of the budget together); their iterations
  show as the quick pass under "without band 2/3". On 8 SnTe and Na-doped PbSe
  samples TPB had ended worse than explicit DPB on 5; it now ends at or below
  DPB's χ² on 7 and within 0.6 % on the 8th. A band 1 the curves do not see now
  leaves E_F, the offsets, m₁, the mass ratios, weights and amplitude not
  determined. For every engine model, an energy (E_F, an offset) that another
  minimum puts more than a tenth of max(|E|, T_max) away is not determined; the
  tenth of the bound interval no longer also has to be exceeded.
- TPB: band 1's single-valley mass m₁ now ranges 0.01–100 mₑ (slider and,
  with Hall, the default fit bounds; was 0.1–10), the project owner's window
  for masses, matching the mass ratios mᵢ/m₁ (0.01–100). bᵢ (0.1–10) and rᵢ
  (0–10) are unchanged. SPB and DPB bounds are unchanged.
- With C or D at its upper bound, the fit engine now tests the trade-off its
  partners have with it before reporting them: (A, C) × k, with B / k when B is
  free or D × k when B is held and D is at its upper bound too; (B, D) × k for
  D. If k = 1/2 raises χ² by less than 1, the partners are not determined
  (`partner_at_bound`); if only k = 0.9 does not, they are weakly determined
  (`partner_loose_at_bound`),
  with no error, since any error there is conditional on the bound. Before, A
  was flagged whenever C sat at 10³ and 300 K·C passed 10 T_max, also when B was
  held and band 2's σ, which goes with A·B, still pinned A, and never below
  that threshold, where a user bound of C ≤ 100 gave A and B errors of 2 %
  though the data leave them loose by tens of percent (reviews of #364 and
  #369). On noise-free data with C = 10³ and B held, A now comes back estimated
  (within 0.1 % of the truth; its error is conditional on C's bound and on B).
  With B free, A and B stay not determined. A probe that cannot be calculated
  flags the partners, the cautious side.

- While a fit runs, the charts' model curves and the parameter values and
  sliders glide to each new iteration instead of jumping (an exponential glide,
  time constant 0.3 s, ending exactly on its target within 1.5 s). The charts
  glide on to the result when the fit ends; the parameter controls show the
  stored values as soon as they unlock. Frames between two iterations blend the
  two computed states for the eye only. The Result panel and RMSE show only
  computed answers, so a chart's RMSE can belong to the curve it is still
  gliding to. With reduced motion the page jumps as before. Layout and engine
  are unchanged.
- A fit on interpolated data no longer shows the χ²/dof tile, from the engine or
  the verified method: interpolation fits a smooth polynomial through the
  measurements, so χ² against it stays well below 1 for a correct model (0.13
  to 0.39 per counted point in a synthetic 5 %-noise simulation, where 1 is expected) and
  does not test the noise. Other solutions' χ²/n per quantity reads "not tested"
  there too. The API still reports χ².
- Legacy DPB results (and any fit with the verified method) show the χ²/dof
  tile that engine fits have, with χ² under the documented 5/5/10 % errors
  (σ from the measured values) and a sentence that the fit minimised its own
  step objectives, not this χ². The compensated-data corner that still reads
  as converged shows χ²/dof in the hundreds, Fe2VAl S+ρ+R_H about 3 × 10⁶.
  The API gains `diagnostics.stated_errors`. The verified method now takes
  `measured_points` too: interpolated data count as their measured points in
  that χ², the standard errors and the band 2 probe, as on the engine, where
  before every interpolated point counted and the errors were too small.
- Explicit DPB fits may put E_F anywhere within ±38000 K of band 1, the
  band-offset range plus 3000 K, instead of ±3000 K, and their C and D, each
  band's τ_ac/τ_dis at 300 K, range from 10⁻³ to 10³
  instead of 0.5–2 (D34). In a two-band comparison of the example samples
  (2026-12-07; own fitter, website and desktop with the same gap windows),
  ±3000 K kept n-type samples with a gap above 0.26 eV out of their
  conduction band (Si:P: χ²/dof 161 at the iteration limit, 3.3 with E_F at the
  CB edge), and 0.5–2 kept both mechanisms in both bands where the data want
  one band purely acoustic or purely disordered: on one common objective,
  Fe₂VAl acPhDis 7.3 against 1.5 and BiCuSeO 856–874 3.0–7.4 against
  0.14–1.7. Under acPh, where no C or D applies, the engine reached the
  independent fitter's minimum within 20 % in 69 of 76 fits. Legacy DPB keeps
  the desktop's C and D. A value at either end is reported at its bound, as
  before. A band 1 more than 15 k_B·T_max from E_F on its empty side, as in an
  n-type fit with E_F in the
  conduction band, is probed like band 2: E_F and the offset move together
  100 k_B·T_max further, and both are reported not determined if χ² rises by
  less than 1, each quantity scaled as its errors are. Where C ends at its
  upper bound with 300 K·C above 10 T_max, band 1 fixes only A/C, so A is
  reported not determined (`partner_at_bound`), and so is B, since band 2's σ
  goes with A·B; with D there, B is. This holds for SPB acPhDis too (A with C).
  With B free, just inside the bound the assessment already finds them not
  determined; with B held, A can be fixed by band 2 and the rule is cautious. Known
  limit: on noise-free p-type acPhDis data with C = 10³, D = 10⁻³ the engine
  settles at E_F 34900 K inside band 1 with a 35000 K band overlap (χ²/dof
  5.5), where the true point is inside the bounds and fits to χ² 0 from a
  narrower E_F box. How deep E_F may lie in a band depends on the material, so
  no limit is built in: narrow the E_F bounds to the expected range, as for the
  gap (decided 2026-12-08).

- A verified fit with more than one quantity (legacy DPB, and SPB or
  explicit DPB on the verified method) whose stages undo one another is
  reported stalled (`stages_conflict`) instead of converged, with the last
  sweep's values: at the end of each sweep the fit keeps χ² over all
  quantities under the documented 5/5/10 % errors, and an audited end more
  than 2× the best earlier sweep end (plus 1) means a later sweep undid a
  better one. On the Examples (153 legacy DPB fits from the default start)
  this changed 6 results: Fe2VAl S+ρ+R_H under acPh, dis and acPhDis, and
  BCSO 856, 858 and 873 S+ρ under acPhDis; the recorded golden D1 call on
  Fe2VAl changed too. A fit that settles poorly from its first sweep is still
  converged. The compensated-data test accepts each outcome its
  rounding-sensitive fit reaches, with a named stop reason, and checks the
  E_F-in-gap issue on the plateau and the active bounds off it.

- A fitted parameter's slider spans the bounds the next fit uses, the user's or
  the default fit bounds, instead of the desktop's control range. Since the
  default bounds follow the physical ranges (D33), B and G are fitted in
  0.1–10 and A in 0.1–10⁷ S/m, but their sliders still showed 0.9–1.1, 0.5–2
  and 1000–10⁶, so a fit could end at its bound (B = 10) with the slider stuck
  at 1.1. A value can now also be typed anywhere within those bounds.

- Verified-fit standard errors (legacy DPB, and SPB or explicit DPB fitted
  with the verified method) use the documented default errors (5 % S and ρ,
  10 % R_H, with the engine's floors), scaled up by the residuals and never
  down, instead of the residuals alone: on smooth data every error used to
  shrink with the residuals, so a gap at 11000 K came back ±10⁻⁶ K. The
  stability profiles use the same errors. A legacy band 2 more than
  15 k_B·T_max beyond E_F on its empty side is moved 100 k_B·T_max further
  out (30 and 15 if that cannot be calculated); if χ² rises by less than 1,
  each quantity's part scaled as its errors are, E_g, m₂/m₁, B, G and D are
  reported not determined (`band_unseen`), and where no move can be
  calculated, not assessed (`band_probe_failed`). The engine's own far-band
  check uses the same per-quantity scaling, its details panel now agrees with
  the status, and a probe it cannot calculate leaves the offset not assessed
  instead of counting it as seen. On the demo, E_g of the S-only fit has a
  2.6 % error instead of below 1 %. Known limit: verified fits on
  interpolated data still count every interpolated point.

- Default fit bounds follow each parameter's physical range (D33, from the
  physical limits report of 2026-12-07). A is 0.1–10⁷ S/m in every model (A is
  σ_E0 ≈ 302 S/m × the weighted mobility in cm²/(V·s)) and F 3×10⁻⁴–10⁵
  S/(m·K); the TPB and exploration amplitudes no longer span 16 decades, and
  DPB's A and F no longer start at 0. DPB B and G are 0.1–10, as TPB's bᵢ
  (the squared ratio of deformation or alloy potentials), in place of 0.9–1.1
  and 0.5–2. The explicit ionized B starts at 10⁻⁴ instead of 0. On one carrier
  branch an SPB band mass keeps at least 0.005 mₑ, an SPB Fermi energy keeps
  the mass's sign from 0.1 K (a start off that branch still fails as having no
  μ(T) root), and a legacy |m_eff| at least 0.001. These positive intervals
  are searched on the engine's log coordinate. The legacy DPB gap is
  ±12000 K (about ±1 eV) instead of ±3000 K; the legacy DPB E_F is
  ±0.3 eV (±3481 K) instead of ±3000 K, so an n-type legacy fit with a gap
  above about 0.3 eV needs wider E_F bounds. C, D and rᵢ keep their bounds. A held or start value outside the new bounds is
  refused as before, and every control value lies inside them. On the legacy
  DPB the floor ends the escape of shrinking band 2 to 0: the Si:P golden fit
  now stops at its iteration limit (S error 0.62, was 0.18 with band 2
  removed, and B or G and the gap at their bounds), and compensated legacy
  fits report the gap and E_F as not determined instead of stalling. In the
  review's S13b case, near bipolar onset, sequential S fits from the net start
  now push the gap to about 10000 K, where band 2 changes no curve: none of 40
  draws is recovered (38 were with ±3000 K), and each reports the gap as not
  determined or stops at its iteration limit. A
  floor replaces only a bound at or across 0: a bound the user puts on the
  branch below it stays, and a start nearer 0 than the floor keeps its branch
  from there, so bounds stay editable and `collapsed_m_eff` still reports a
  band 2 the user lets collapse. Engine fits search an interval of one sign
  over a decade in log|v|, negative ones too, so p- and n-type data get the
  same search.

- Engine fits (SPB, explicit DPB, TPB) report a free band offset as not
  determined when its band lies more than 15 k_B·T_max on its empty side of
  the 0 K Fermi energy and moving it 100 k_B·T_max further out raises χ² by
  less than 1. Distance alone does not settle it: with a shallow E_F, μ(T)
  moves several k_B·T into the gap, and a heavy or strongly weighted band's
  tail still changes the curves by percent; such a band stays determined.

- The Results page shows, folded under the fit parameters, which
  temperatures set each parameter of a converged engine fit: for five
  temperature ranges (geometric between the lowest and highest measured
  temperature), how much each standard error would grow without that range's
  points (∞ only for a parameter the rest cannot set), and the range's share
  of the fit's information. Ranges with fewer points than parameters join a
  neighbour; interpolated data get none, as each value depends on every
  measurement. It comes from the same local, conditional assessment as the ±
  values, says nothing about how well the model fits, and changes no fit.
  Fits keep every point.
- Charts of temperature draw the model curve from 1 K to the last measured
  temperature (or the fit range's top, if higher), so the model's behaviour
  beyond a restricted fit range is visible (#353). The part outside the fit
  range is thinner and faded; the fitted part stays a solid 2 px line. The
  fit, the RMSE and every reported number still use only the fit range. With
  more than the fit range to cover, a curve has the density of the model's
  default points in the fit range, up to 400 points in all, so a fit range
  narrower than about an eighth of the curve has fewer. The y axis includes
  the whole curve. Points with no representable carriers at low T stay gaps
  with their existing note. For TPB, which had no per-temperature retry, a
  curve that fails as a whole is now retried one temperature at a time with
  the same kernels, so a few kelvin deep in a gap leave a gap marked
  `no_carriers` instead of failing the chart; no value changes. Its flags are
  those of every temperature with a value. The `no_carriers` note now says
  "representable transport values", as a TPB gap blanks every curve there. Exports and
  run comparisons keep curves over the fit range.

- Fits on the shared engine (SPB, explicit DPB, TPB) show their iterations
  live. The engine reports each solver iteration that lowers its stage's χ²
  (the quick pass on a few points of each curve, then all points, then the
  best again with errors from its own curves), with the parameters, χ² and
  time and the start it refines; where rescoring, relabelling or a time cut
  makes the result differ from the last iteration, a last "result" update
  follows. The fit itself is unchanged. An error of the iteration callback
  now reaches the caller instead of failing the fit. The charts, parameters
  and Result panel follow each update, the Fit header shows χ² by iteration
  on a log scale (broken at each stage and start, and "Quick pass" instead of
  a χ² on a few points), and the Result panel keeps a folded iteration log:
  χ², Δχ² within a stage and start, time and the largest relative move in
  its unit. Stop keeps the last values.
- TPB fits run 4–10× faster. Inside a fit only, the model solves μ(T) by
  warm-started, bracketed Newton steps to the same charge tolerance (falling
  back to the exact Brent solve wherever a step fails), and takes the
  transport moments from piecewise Chebyshev tables of the scaled Fermi
  integrals (within 1e-13 of the quadrature; tested). The fit's forward model
  agrees with the exact one to about 1e-10, so the final refinement stops at a
  relative change of 1e-9 instead of 1e-12; SPB and DPB engine fits, whose
  fit model is exact, keep 1e-12. Drawn curves keep the exact model; the
  fit's χ², standard errors, correlations and residual checks use the fast
  one, which moves standard errors by under 1e-7 relative (independent check). On the eight TPB blind sets
  (this container, 4 cores) fits took 5–25 s instead of 33–107 s; seven reach
  the same χ² as before to 6 digits or, on exact synthetic data, below 1e-23.
  On E6, whose χ² surface is flat over many basins, the best fit lands in
  another basin, Δχ² = 0.011 above the previous best, which is statistically
  indistinguishable; it was and stays not identified.
- Explicit DPB fits run 2–6× faster with the same fast fit model: μ(T) by
  `band_composition`'s Newton solve, now polished two steps past the charge
  tolerance so that a root depends on its warm start only at rounding
  (at most about 4e-11 of T, at 1 K in deep degeneracy), the transport from the same Fermi-integral tables,
  each quantity at its own temperatures as before, and roots reused to the
  bit when their inputs do not change (E_F inside a gap). Explicit DPB fits
  stop at 1e-9, like TPB; SPB keeps the exact model and 1e-12. On the 11
  DPB blind sets fits took 6–19 s instead of 19–60 s (4-core container, two
  at once) with the same χ² to 7 digits and the same statuses; on Q11 the
  one alternative is now
  reported in the canonical band labelling, so no parameter is flagged as
  varying between minima for a label swap.
- A fit no longer fails with "array must not contain infs or NaNs" when a
  trial point gives finite but huge residuals (seen on GeSn data with a full
  search): residuals at or above 1e100 count as outside the model's domain,
  like non-finite ones.
- A final refinement whose χ² is higher than the best's only by rounding no
  longer marks an exact fit as stalled.

- Charts draw the model curves above the measured and interpolated points, so
  the hollow markers, filled with the background, no longer cut the curve
  where the data are dense. Marker and line styles are unchanged, so the
  points now lie under the curves, Run B's own points under its dashed orange
  curve in a run comparison included. This applies to every chart and to the
  exported PNG; no value changes.

- The app sends explicit DPB fits to the shared fit engine, `fit-engine-v1`,
  as it does SPB and TPB, now that the explicit μ(T) solve fits the 150 s
  budget (in #348's rerun of the 11 DPB blind sets of phase 0, every engine fit
  finished in 21–68 s). Their results show the χ²/dof tile, the ± or range column and Other
  solutions, and with interpolation on the request names the measured points of
  each quantity. DPB in the legacy parameters (m_eff, band gap) stays on
  `verified-sequential-v2`, which the engine refuses, and so keeps the profile
  and fit-range stability check. No curve changes, but explicit DPB fitted
  values and their standard errors do, for the same reason as SPB's below:
  one joint χ² under the stated errors, scaled up by the residuals and never
  down. The engine's linear coordinates for bounds that start at 0 (DPB A, F
  and ionized B) are still open, so a result near such a bound is not yet
  certified for that parameter. Engine fits no longer show an iteration count
  and limit, which the engine does not have; the fit log no longer lists the m₁
  that explicit DPB holds for itself as found; and Other solutions rounds a
  Δχ² that χ²/dof scaled. The Guide's Fe₂VAl DPB walkthrough and its
  screenshots are from a new run on the engine, with m₁ released: S RMSE
  5.68 µV/K, χ²/dof 6.9, B and m₁ at their upper bounds.

- Faster explicit DPB: μ(T) is solved at every temperature at once, each with
  its own brackets and Brent steps, and gives the per-temperature solve's
  roots, offsets, populations and errors to the last bit; where a temperature
  would fail, or the caller traps floating-point errors or their warnings, the
  per-temperature solve runs instead. A 25-point explicit DPB curve takes about
  16 ms instead of 71 ms, so no calculated number changes, and on the engine
  fewer DPB fits run out of their 150 s budget. The known limitation of the
  engine's linear coordinates for bounds that start at 0 stays open.

- The app sends SPB fits to the shared fit engine, `fit-engine-v1`, so their
  results show the χ²/dof tile, the ± or range column and Other solutions, as
  TPB results do. With interpolation on, an SPB request names the measured
  points of each quantity, as TPB's does. DPB fits stayed on
  `verified-sequential-v2` until the explicit DPB μ(T) solve was fast enough for
  the 150 s budget. Session files with an SPB or explicit DPB fit by the engine
  open with their result; a legacy DPB file naming the engine is still
  refused. No curve changes, but SPB fitted values and their standard errors
  do: the engine fits all quantities together under the stated errors (5 % S,
  5 % ρ, 10 % R_H, with floors), and those errors are scaled up by the
  residuals, never down. On blind set P02 (synthetic SPB, S, ρ and R_H, 2 %,
  2 % and 5 % noise, core of #346) m goes from 0.3901 ± 0.0042 to
  0.3908 ± 0.0107, E_F from 253.0 ± 2.1 K to 252.6 ± 5.9 K and A from
  19 590 ± 260 to 19 680 ± 690. Engine fits now show their own diagnostics: the
  fit log has one joint step instead of the stages, the termination names the
  start of the best solution, the effort line counts starts outside the
  model's domain instead of recoveries, the noise note says the stated errors
  are scaled by the residuals, and "Settled at a bound" means lifting the bound
  lowers χ² by at least 1. The profile and fit-range stability check, which
  refits stage by stage, is offered only on verified fits.
- Fit redesign, phase 2: SPB and explicit DPB can be fitted with
  `fit-engine-v1`, the engine three bands use, by sending
  `algorithm: "fit-engine-v1"`; `verified-sequential-v2` stays the default and
  the app still sends it. The engine gets the same forward curves (each
  quantity from the verified fit's own kernels, to the bit), the same bounds,
  limited to the start's carrier branch, and the same start checks, so no
  calculated curve changes. Two explicit bands of one type are exact twins
  under a swap: with equal valley counts each solution is put in one order
  (band 1 the edge nearest the gap), and with different counts the twin is an
  alternative, so which band has the extra valleys is not determined. Legacy
  DPB is refused on the engine (422 `unsupported_algorithm`), as its
  relabelling is not derived. The part of the result the engine reports, from
  status and identifiability to χ²/dof and alternatives, moved from TPB to
  `seeband_core.engine_fit` and is shared; TPB results are the same to the bit.
  On the 20 blind sets of phase 0 (synthetic, 25 points, 2 %/2 %/5 % noise on
  the noisy ones): SPB is exact on clean data and within 1–2 s; the four clean
  DPB sets the default verified fit missed (χ²_rel 2.6 to 3 632) are fitted
  exactly; every DPB fit returns within the 150 s budget (the verified fit took
  up to 595 s); in-gap noisy data (Q10) give a result with E_F not determined
  instead of an internal error; and no parameter is reported as determined
  more than 2 standard errors from the truth. Six of 11 DPB fits end
  `budget_reached`, because the explicit μ(T) solve takes about 0.1 s per
  curve; their parameters are then not assessed. Known limitation, from the
  numerics review: the engine's unit coordinates are linear for bounds that
  start at 0 (DPB A, F and ionized B, the SPB band-mass branch), so a value
  near such a bound is screened by few starts and its stationarity is barely
  tested; a converged result there is not yet certified for that parameter.
  This is to be fixed before the app moves SPB and DPB to the engine. After
  review: a non-domain error during the fit (such as a μ(T) that cannot be
  certified) now fails it, as in the verified fit, instead of being skipped;
  and every parameter an exact twin moves is not determined, also when there
  are no standard errors, for TPB as well.

- App: the results of a TPB fit from `fit-engine-v1` show χ²/dof with what it
  says about the stated errors, a "± or range" column with each parameter's
  local standard error or its range across solutions where they disagree, and
  an "Other solutions" panel that puts the best beside every other minimum
  within Δχ², marks the parameters that differ and whether each is refined,
  not refined or an exact twin, and says how the search went. Other fit
  methods show what they did before. No calculated number changes.

- Fit redesign, phase 1: three bands are fit by `fit-engine-v1`, the shared
  fit engine (`seeband_core.fit_engine`) that SPB, DPB and SKB will move to.
  It replaces `joint-least-squares-v1`, which the API now refuses; saved
  results of it stay readable. Each point's error is relative by default,
  5 % for S and ρ and 10 % for R_H with a floor at 1 % of the quantity's
  largest value, from round-robin ranges, not from a sample; absolute errors
  stay available. The fit refines the researcher's start and 8 Latin-hypercube
  starts (fixed seed), first on a coarse subset of points and then the best
  three on every point, within a 150 s budget, and reports `budget_reached`
  with its best point when time cuts the best solution; starts it leaves out
  are counted and named in the message, and then no parameter is better than
  weakly identified. A parameter that differs between minima reports their
  range instead of a standard error. `bound_limited` is the #325 test. The first
  pass is a short screening (40 evaluations, tolerance 1e-6), and μ(T) is
  reused when only weights, crossovers or A change, so all 9 starts of the
  blind sets are refined in 45–115 s. After review: σ² = (ε·ŷ)² + a², with
  ŷ the model's value (one reweighting of the best result) and an absolute
  floor a of 1 µV/K for S and 2 % of the largest |R_H|; interpolated data
  count as their measured points (`measured_points`, sent by the app); two
  bands of one type and different valley counts are reported as an exact
  twin, so which carries the extra valleys is not determined; and a bound is
  limiting only when lifting it would lower χ² by at least 1. Bands of the same type and valley
  count are put in one canonical order, so twin solutions are one result;
  other minima within Δχ² are reported, and parameters that differ between
  them are not determined. Results report χ²/dof, residual sign runs and
  local standard errors. The app shows "Time budget reached" as a warning.
  No forward formula or calculated curve changes.
- Core, API and app: TPB offers ionized impurities, with the weight
  $(N_i/N_1)(b_i/M_i)$ of explicit DPB (#247) for every band. With ρ, $b_2$ and
  $b_3$ have the default fit bounds 10⁻⁴ to 10⁴, searched in log space, which
  hold the equal-impurity benchmark $b_i = M_i^2$ over the mass-ratio range
  0.01 to 100; S-only holds them at the researcher's value, 1 by default, and A
  is the amplitude. The new test `test_three_band_ionized.py` checks the core
  against an independent SI Boltzmann calculation with its own μ(T) (TDD §11),
  relabelling with another reference band, and the reduction to two bands. The
  API no longer answers `three_band_ionized_unavailable`. The Guide and
  Conventions say that the wide bᵢ range lets bᵢ and the mass ratio trade off
  without Hall. The fit engine starts bᵢ from the researcher's value and from
  Latin-hypercube points spread in log space over the bounds. Existing results
  do not change.

- App, Guide and Conventions: three parabolic bands are now called TPB
  (triple parabolic band) instead of 3 SPB, and the model `tpb` is named
  "Triple parabolic band" next to "Single parabolic band" and "Double
  parabolic band". The model id `tpb`, sessions and exports are unchanged. No
  calculated number changes.

- Core: the three-band (TPB) μ(T) solve, `band_composition.chemical_potentials`,
  also solves all temperatures at once with `lane_roots.brentq_lanes`, and
  sums its populations with a row form of SciPy's `logsumexp` that gives the
  same bits without its per-call overhead. Roots, offsets, populations and
  errors are the same to the last bit; a 25-point three-band curve takes about
  11 ms instead of 82 ms. `brentq_lanes` failures now carry the exact
  `brentq` exception and message.

- Core: μ(T) is solved at all temperatures of a curve at once. Each
  temperature keeps its own bracket, and the new `lane_roots.brentq_lanes`
  takes the steps of `scipy.optimize.brentq` in the same floating-point
  operations, with the Fermi integrals of all open temperatures evaluated
  together (`scaled_fermi_integrals`). Every root, residual, curve and fit is
  the same to the last bit; a DPB fit of the Fe₂VAl example takes about 26 s
  instead of 71 s, and SPB fits about half their time.

- P36 (#282), review fixes: three bands of both types with a 0 K Fermi energy
  that fills none of them, edges included, give the caution
  `three_band_fermi_energy_in_gap`. Every such E_F gives the same curves, so a
  fit with E_F free there marks E_F `not_determined`, whatever its status, as
  DPB does, and a converged one also ends `not_determined`. The joint fit now marks every
  free parameter `not_assessed` when its points, all quantities together, are
  no more than its free parameters. The 3 SPB Lorenz note gives
  L = w₁L₁ + w₂L₂ + w₃L₃, and the relative carrier note says n uses the m₁ you
  set. In the app, 3 SPB's band 3 is drawn in its own purple, not the blue of
  the total, the legends of S by band, L and n name each band's type, as
  "band 2 (CB)", and μ(T) has a line at each band's edge, "band 1 top (VB)",
  "band 2 bottom (CB)" and "band 3 top (VB)", instead of DPB's two. No
  calculated curve changes.

- Core and tests: the desktop's total and lattice thermal-conductivity chain
  (`PB_fit.spb_thermCond_calc`, `PB_fit.dpb_thermCond_calc` and their six
  `math_module` kernels) is removed; the app never called it. The app's κ_e =
  L·σ·T and the separate bipolar curve are unchanged. The golden regression
  now replays every desktop curve call against one frozen file,
  `golden_expectations.json`, taken unchanged from the reviewed P8 to P26
  expectations, instead of a chain of twelve per-correction fixtures, and the
  scripts that captured them are removed. Unit-conversion tests compare the
  parsed arrays instead of running full fits, and the extended core
  regressions run nightly and on main instead of on every core pull request.
  No calculated number changes.

- Core, API and app: the legacy fitting method, `legacy-sequential-v1`, is
  removed. Every SPB and DPB fit uses `verified-sequential-v2`, whose results
  do not change. The API refuses `legacy-sequential-v1` with 422, its fit
  responses no longer have `last_changes`, fit modes no longer describe the
  legacy stop `threshold`, which no fit used, and the known issue
  `dpb_loop_degeneracy`, which only the legacy fit raised, is gone. The app no
  longer shows a fitting method choice or the method under a fit, and exports
  name the method of a fit that ran. A session file whose fit was legacy, or
  names no method, opens with its values and settings but without that fit
  result. The desktop golden files keep their recorded legacy fit calls as
  inputs; only their curve calls are replayed now.

- Web: the sliders of 3 SPB's masses, mass ratios, weights bᵢ and crossover
  ratios rᵢ move by 0.01, as SPB and DPB masses already do, instead of by 1.
  A slider now never moves by more than its parameter's step. No other slider
  and no calculated number changes.

- P36 (#282), app: Model offers **3 SPB**, three parabolic bands, with a row
  per band for its type (VB or CB) and valley count Nᵢ, by default VB, CB,
  VB with one valley each. Live curves, per-band S, n and L, the band diagram
  (k to scale, bands named by type) and fits use the three-band API; three
  bands always fit by joint least squares, with the default error scales. A
  valley count that is not a positive integer stops curves and fits instead
  of being rounded. Sessions with three bands save as version 3, which older
  builds refuse. SPB and DPB are unchanged.

- Web: the SPB mass control is labelled m*/mₑ and shows a CB or VB badge
  that follows its sign (m* > 0 conduction band, m* < 0 valence band, as the
  core reads it), blue for a conduction band and red for a valence band. Its
  hint says so. Exports, results and calculations keep the symbol m and are
  unchanged.

- P36 (#282), three-band fit after review against the SeeBand paper: S-only
  now weighs the bands by the same conductivity fractions as the modes with
  ρ, so one set of parameters gives one S(T) in every mode; with acPh + dis
  S-only holds bᵢ and the crossover ratios rᵢ instead of ignoring them. The
  default fit bounds are numerical search presets: bᵢ 0.1–10 (in its
  logarithm, was 0.9–1.1) and rᵢ 0–10 (was 0.5–2), so pure acoustic
  scattering, rᵢ = 0, is inside them. Fits take `error_scales`, the absolute
  error of one point of each quantity in SI units, by default the former fixed
  scales (1 µV/K, 0.01 µΩ·m, 10⁻¹⁰ m³/C); the result records them and reports
  each quantity's own χ² sum, Σ (residual / error scale)², beside the joint χ².

- P36 (#282), API: three parabolic bands are the model `tpb`, offered through
  `parameterization=band_composition_v1` with a type and valley count for
  each band. Calculations, curves of each band, the band diagram, RMSE at the
  measured temperatures and a new fit, `joint-least-squares-v1`: one bounded
  least-squares problem over every fitted quantity with the fixed SI residual
  scales of the verified fit. A fit whose identifiability assessment finds a
  parameter not determined now ends with the new status `not_determined`
  ("Parameters not uniquely determined") rather than as converged, and a
  solver exit that fails the verified fit's stationarity check is `stalled`. On
  noise-free synthetic three-band data with Hall and b₂, b₃ held it recovers
  every free parameter to 10⁻⁸ relative; on an exactly flat case (three CB bands at one edge with
  m₁, M₂ and b₂ free) it reports `not_determined` with the near-coincident
  caution. Ionized impurities answer 422 `three_band_ionized_unavailable`.
  `GET /api/models` without that parameterization is unchanged, and the app
  does not list three bands yet, so no existing result changes.

- P36 (#282), core only: `seeband_core.band_composition` computes one to
  three explicit parabolic bands from one zero-temperature Fermi energy, with
  one μ(T), the channel weight $(N_i/N_1)(b_i/M_i)$, and S, ρ, R_H and the
  Lorenz number by band. Acoustic phonons, alloy disorder and acPh + dis are
  supported for three bands; ionized impurities are refused for three bands
  until the two-band weight (#247) has an independent three-channel check.
  Two bands reproduce the explicit two-band core to within 10⁻¹² relative,
  and the band-composition design's synthetic reference values (S-only flat
  profile at 90.00638, 73.35137, 98.67239 µV/K with outside probes 62.98315
  and 216.80619 µV/K; μ shift −123.23 K at 800 K) are now asserted by tests.
  No model, fit, API or app path uses it yet, so no existing result changes.

- P23 (#180): **Numerical diagnostics** now offers, after a converged verified
  fit, a check of profiles and fit-range stability (`POST /api/fit/stability`).
  It runs as a fit does, in the same queue and time limit, and stops early
  enough to report what it finished. It refits from the returned values, then
  refits on the lower and upper two thirds of the temperatures and marks a
  parameter `range_dependent` when it moves by more than 3 of the sub-range
  fit's own standard errors (not judged on a part where another parameter
  ends at a bound). For each weakly determined or undetermined parameter it
  draws a profile of the joint χ² of all fitted data, with the noise level of
  the identifiability assessment fixed, out to Δχ² = 3.84 or a bound. These
  are diagnostics, not confidence intervals (#182). When a profile finds a
  point where all the data fit better than the result by more than 3.84, it
  offers that point as a start for a new fit. On the review's s13b case
  (synthetic, E_F = −50 K in band 1, start and result in the gap) the E_F
  profile finds such a point in all 40 draws, and the verified fit from
  there converges out of the gap every time, within 5 % of all three true
  values in 39 (in the other, E_F = −52.6 K, 5.2 % off), which meets the
  issue's 38 of 40. Fitted values, objectives, bounds and
  tolerances of the fit itself do not change.

- P35 follow-up (#325): a converged verified fit now says when a bound holds
  it back. For each fitted parameter at a bound, the gradient of its stage's
  objective is measured as the convergence test measures it, without the
  projection onto the bounds; if it points outside the bounds and is above
  the test's stationarity tolerance (ε^¼ ≈ 1.2 × 10⁻⁴), the parameter is
  listed in the new `diagnostics.bound_limited`. The app then shows **Settled
  at a bound** as a warning, with a note naming the bounds, in place of
  **Numerically settled**. On #265's noise-free acPhDis sample from ±5 %
  starts, B and D (D alone with the signs swapped) are listed, with gradients
  of 0.019 and 0.15; a fit whose truth lies on B's bound lists nothing, with
  gradients of about 10⁻¹¹ (noise-free data; with noise, noise alone can make
  a bound active). The flagged endpoint is where the bound holds the fit, not
  necessarily the best fit inside the bounds: there the truth lies inside
  them, and bounds of 20–300 % recover it. The criterion does not use the residual size,
  since the data's noise is not known (#179). The convergence certificate,
  termination labels, parameter statuses and fitted values do not change.
- P35 (#265): verified DPB fits with resistivity under ionized and acPhDis
  scattering no longer drift away from their own solution where it can be
  reached from their start. A fit alternates
  an S stage and a ρ stage (and R_H), and its result is the point where every
  stage is conditionally optimal. On #265's noise-free sample each plain sweep
  enlarged the distance to that point by 1.046× under ionized and about 2.6×
  under acPhDis, against 0.35× under acPh and 0.58× under dis. So ionized
  fits ran out of budget, or stopped with B at a bound, and acPhDis stopped
  with B and D or C and D at their bounds. When a sweep step grows, or two in
  a row shrink by less than 0.9×, the next sweep now starts from an Anderson
  combination of the recent sweeps. Objectives, bounds, tolerances, budgets
  and the stage audits are unchanged, and a converged result is an audited
  sweep output, as before. On the 48-run matrix of #265 (13 points,
  100–850 K, starts ±0.1 % and ±5 %, bounds 60–140 % of truth or the wide
  preset), all 8 displaced ionized fits now converge to truth within
  5.5 × 10⁻⁷ (before: 8 budget stops, up to 36 % off), and 6 of 8 acPhDis fits
  do (before: all 8 converged at bounds). From ±5 % with the narrow bounds,
  acPhDis still returns `converged` with B and D at their bounds and relative
  residuals of 1.7 % (S), 1.3 % (ρ) and 2.3 % (R_H); with the start signs
  swapped it converges with D at its bound and a 1.9 % S residual. Such a
  result is not a recovery. The step ratios were measured on this one
  synthetic sample, not derived from the scattering laws. acPh and dis fits
  give the same numbers as before where their sweeps contract, as on this
  sample. Results of DPB ionized and acPhDis fits with resistivity
  can change.
- P31 follow-up (#261): tests now check the wide exploration envelope for
  accuracy: Fermi integrals against 60-digit references for η ≤ 3·10⁵, μ(T) and
  the band quadrature's S and L against their degenerate limits, and a band
  5 eV away leaving the SPB S. Model limits records these and a study of
  19,488 curves at the preset's corners, which found no failure outside the
  known no-carrier domains. Near-compensated two-band μ, cancelling band
  contributions and two-band κ and L were checked only for crashes and
  non-finite values, so no η threshold is set. A Fermi energy beyond about 1 eV
  is unphysical for a semiconductor in a parabolic band, which no check
  reports. No calculated
  values change.
- P23 (#180): a converged verified fit now assesses how well the data determine
  each fitted parameter at its result, under
  `diagnostics.identifiability` of `POST /api/fit` and in **Numerical
  diagnostics**. It takes the Jacobian of the residuals of all fitted
  quantities together (central differences, relative step 10⁻⁷), each
  quantity divided by a noise level estimated from its own residuals, and
  reports singular values, local Gauss–Newton standard errors and correlations,
  conditional on parameters at a bound or held. E_F and E_g are scaled by at
  least the highest measured temperature, as their origin is arbitrary.
  These are not confidence intervals (#182). A new parameter status,
  `weakly_identified`, marks a relative standard error above 10 %, one above
  half the bound width, or |correlation| above 0.99; `not_determined` now also
  covers a rank-deficient direction (s_min/s_max < 10⁻⁸) or an error above
  100 %. On the synthetic demo data, DPB S+ρ under acPh now shows m₂/m₁ and B as weakly
  determined (correlation 0.997). Parameters at a bound, and fits that did not
  converge, are not assessed. Fitted values do not change.
- P32 (#262): the SPB/DPB transport and fit audit is now a maintained
  regression check. Every registered mode and scattering law, 132 public curves
  on 11 synthetic cases (hole and electron bands, gap, overlap, exact and near
  compensation, two valence bands, unequal masses, N₁ = 2 and N₂ = 6), agrees
  with an independent quadrature and charge-balance reference to 8.2 × 10⁻¹³
  of the curve scale or better; the check allows 10⁻⁹. Tests also cover the
  degenerate and nondegenerate limits of each law, parallel-channel and
  cross-mode identities, sensitivity to every fitted parameter, the outcome of
  known invalid and unrepresentable domains, and a one-parameter conditional
  fit in each of the 24 combinations. Results are versioned in
  `p32.json`; joint all-free recovery is recorded, not claimed (#265). No
  calculated values change.
- P31 (#261): **Edit bounds** offers **Wide exploration bounds** for every
  public SPB and DPB fit mode, and `GET /api/models` describes them under each
  parameter's `exploration_bounds`: band-edge separation ±5 eV (the historical
  ±3000 K is ±0.25852 eV), E_F ±8 eV, |m| and m₁ 0.005–100 mₑ, |m₂/m₁|
  0.001–1000, A 10⁻⁶–10¹⁰ S/m, F the same divided by 300 K, B and G
  10⁻⁴–10⁴. These are numerical allowances, not bounds for a sample. A signed
  mass takes them on the branch of its start (`exploration_by_branch`), and
  start values, holds and N₁, N₂ stay as they are; Default bounds and Reset
  restore the historical bounds. SPB A and F now take a researcher's bounds,
  never below 0 (`negative_bound`), and a fixed SPB mass may be typed up to
  100 mₑ of either sign, while its slider keeps ±3 mₑ. Default bounds and the
  control ranges are unchanged, so the SPB estimate still keeps samples below
  133 K and the DPB net its range. Deep Fermi-integral tails (#105) and the
  μ(T) solve limit parts of this envelope, and it awaits a physicist's
  confirmation before a scientific release. Fits on the default bounds give
  the same numbers as before.
- P26 (#249): the recorded `acPhDis` desktop calls are replayed against expected
  values again, for the first time since #230 removed the option in core 0.3.0.
  A new P26 overlay records the 90 calls with the current core and CODATA 2022
  constants. Against their last expectations, curves move by at most
  1.9 × 10⁻⁵ relative, at a zero crossing of R_H, and otherwise by at most
  4.9 × 10⁻⁶. Fit parameters move by at most 2.2 × 10⁻⁵, in an SPB fit whose A
  stops at its bound. On 03_AWI32_SI band 2 no longer underflows at
  50 K, as P14 fixed for `acPh` and `dis`; those values match an independent
  60-digit reference to 10⁻¹³. No calculated values change.
- P30 (#260): a fit no longer runs on server-default bounds and N₁ = N₂ = 1
  that nobody looked at. `POST /api/fit` now refuses a request that leaves out
  the bounds of a fitted parameter that is not held (`missing_bounds`), or, in
  a mode with valley multiplicities, `band_1_degeneracy` or
  `band_2_degeneracy` (`missing_degeneracy`). A bound the mode fixes may be
  sent as it stands. The result echoes the accepted bounds and N₁, N₂ under
  `accepted`. In the app, the first Run fit of a mode shows them as starting
  assumptions to change or accept, and asks again after a change of a bound or
  of N₁ or N₂, not after a change of start values; the model curves do not
  wait. Accepting is not recorded in session files. Fits that accept the
  defaults give the same numbers as before.
- P34 (#264): a two-band μ a few kelvin from a distant occupied band edge is now
  solved and certified as μ − E_g in that band's own coordinate, and S, ρ and
  R_H read that offset. One float of absolute μ there can move the density by
  more than the 1e-12 tolerance, so legacy and explicit DPB failed at some low
  temperatures, such as the VB+VB case in #264 at 2.75 K. The tolerance is
  unchanged. The certified offset agrees with a 40-digit polylogarithm root to
  1e-13. #264 quotes δ = 2.174044255934925 K from the interpolation table that
  #243 retired; the current quadrature gives 2.1740440003 K. Elsewhere only
  the last bits move: in 300 random legacy DPB curves with E_F near E_g the
  largest change was 3 × 10⁻¹³ relative.
- P33 (#263): the intrinsic VB+CB root at 2 K with both populations below
  binary64, fixed in #243, now has regression tests at 2, 50 and 300 K, 3 and
  5 eV and N₁ = 2, N₂ = 6. μ and S match the Boltzmann closed form for acPh,
  dis and ionized, and ρ and R_H stay `no_carriers` at 2 K instead of a
  clipped value. No calculated values change.
- P20 (#177, PH-12): the core's constants come from one set, CODATA 2022.
  k_B is now the exact SI 1.380649 × 10⁻²³ J/K instead of the CODATA 2014
  value, and mₑ is 9.1093837139 × 10⁻³¹ kg. Calculated curves change by at most
  7 × 10⁻⁷ relative and fitted parameters by at most 2.2 × 10⁻⁶ in the golden
  replays, which a new P20 overlay records. The eV display constant is now
  k_B/e from the same set, 1.7 × 10⁻¹¹ above the old literal. The synthetic
  demo dataset was regenerated. `acPhDis`, no longer a public choice since
  #230, had no recorded-value replay then; P26 added one (above).
- A verified fit whose stage start, or searched start, has a derivative that
  cannot be certified now stops as `stalled` with `derivative_search_stall` at
  its last valid parameters, instead of failing. Near exactly compensated bands
  whether this happens depends on the machine's last bits, so the same fit
  failed on some CI runners and not on others. No tolerance changes.
- #247: legacy signed-mass DPB results with ionized impurities now carry the
  caution `dpb_ionized_acoustic_weight`. Their band-2 weight is the
  acoustic-phonon law B·N/R, and B's default bounds 0.9–1.1 keep it near 1
  (S-only fixes B at 1), while equal Coulomb scattering in both bands gives
  N·R, that is B = R². Widen B's bounds or use explicit DPB to reach it. Explicit DPB keeps its weight N·B/M, where B = M² is
  that benchmark, and a new test checks it against direct Boltzmann integrals.
  No calculated values change.

- P20 (#177, PH-13): the scale factor of the ported two-band thermal
  conductivity now multiplies its bipolar term too, so κ(s) = s·κ(1). Every
  caller passes 1, so no calculated value changes.
- P20 (#177, PH-09, PH-10, PH-14): DPB mass parameters now say that they are
  single-valley masses; the Hall m₁ is not the density-of-states mass
  N₁^(2/3)|m₁|. In DPB S, m₂/m₁ is described as also setting band 2's
  conductivity weight, because S alone assumes equal scattering prefactors.
  The carrier-concentration graph and export say that hole densities are
  negative. No calculated value changes.
- P16 (#107): explicit DPB, the model the app uses, now flags a mass ratio
  below 10⁻⁵ with `collapsed_m_eff`, as legacy DPB already did for \|m₂/m₁\|.
  A fit whose data pull band 2 towards zero, or that started in the wrong band
  configuration, ended there as `converged` with no caution. A calculation
  retried point by point now keeps its explicit known issues; it lost the
  in-gap Fermi-energy caution before. No calculated values change.
  Conventions record the shared zero-mass and branch policy of both
  parameterizations.

- Fits of compensated two-band data no longer end as failed. In legacy DPB, an
  S stage that removes band 2 (m₂/m₁ → 0, where R_H is not finite) now stops
  the fit as `stalled` with the termination `non_finite_prediction`, keeping
  the last parameters every quantity accepts. In explicit VB+CB, μ(T) of a
  neutral pair is solved as log(n/p) = 0 around the gap midpoint at binary64
  resolution, so it is continuous through mirrored bands and still exact at
  the midpoint. A fit that cannot certify a derivative next to that point now
  reports an uncertified stage instead of failing.
- The explicit carrier balance is solved at binary64 resolution instead of a
  fixed 10⁻¹¹ K. Degenerate bands a few kelvin deep now solve below 1 K, for
  example CB+CB with n = 10²² m⁻³ at 0.05 K, which failed certification
  before. Elsewhere explicit roots move by at most 1.5 × 10⁻¹¹ K on a grid of
  the three configurations from 5 to 800 K.
- Where the carrier density underflows binary64, as for a 3000 K intrinsic gap
  at 2 K, resistivity and R_H are null with the reason `no_carriers` in both
  parameterizations, and explicit S stays available. A partial explicit
  calculation now also passes the band-2 valley count to its per-quantity
  retry, which failed before.
- Ionized-impurity S and band weights no longer depend on a zero amplitude A.
  They were NaN at A = 0 and now equal the A > 0 values, as for acoustic
  phonons and disorder. The total Lorenz number at A = 0 stays undefined.
  The study behind these fixes is in
  [packages/seeband_core/docs/model-limits.md](packages/seeband_core/docs/model-limits.md).

- P15 (#106): a fit that starts with no finite chemical potential names the
  domain in its message, as calculations already do: an SPB Fermi energy
  outside the band, or a Fermi energy at or above the higher edge of two
  valence bands. A zero start `m_eff` in the verified DPB fit now reports a
  start outside its carrier branch instead of an internal error. For two
  explicit bands of one type, the Parameters panel shows the admissible E_F
  under its control: below max(0, Δ) for VB+VB and above min(0, Δ) for CB+CB.
  No calculated value or fit result changes.

- Two-band L and κ_e leave the bipolar part out (#292 follow-up). L is now
  w₁L₁ + w₂L₂ and κ_e = LσT, and the bipolar part w₁w₂(S₁ − S₂)² is not
  reported for now. The core keeps it for checks: κ_e + κ_bip equals the
  former κ_e and the desktop's. The demo DPB fit's L now peaks near
  1.6 × 10⁻⁸ W·Ω/K² instead of 7.8 × 10⁻⁸. The degenerate limit line is
  labelled without L₀, and the nondegenerate label sits under its line.

- L(T) and κ_e graphs (#292 follow-up): every L graph shows one band's degenerate limit (π²/3)(k_B/e)² and
  nondegenerate limit (λ + 2)(k_B/e)² as lines. The κ_e graph adds
  κ_e = L₀σT with the constant Sommerfeld L₀ for comparison. The values of L
  and κ_e do not change; the new curves are also exported.

- P39 (#292): show the absolute model Lorenz number on a 10⁻⁸ W·Ω/K² scale and
  export the total and per-band values directly in W·Ω/K². SPB and DPB now
  return L directly from the model moments, and κ_e = LσT from the same L, so
  the two cannot drift apart.

- A file chosen in a data slot from the keyboard leaves focus on the slot's
  Remove button again when the page redraws for another reason before the
  read starts; it fell to the page before. The e2e test that a quick live
  curve shows no "Updating…" now holds the page's clock, so a slow CI runner
  no longer fails it.

- Symmetric compensated DPB models give exact zero Seebeck and Hall
  coefficients when both bands also have equal transport weights. The core
  uses the exact midpoint for the chemical potential, removing roundoff
  that appeared as spikes on the Fit plots.

- P29 (#259): the Fit page previews the selected model curves before data are
  loaded. Adding or removing measurements updates their points and RMSE.

- P27 (#257): Fit and Results show the finite points from a partial calculation.
  Curve gaps and unavailable RMSE values identify the affected quantity,
  temperatures and reason.

- Core 0.4.2 restores combined acoustic-phonon and alloy-disorder scattering for parabolic bands (#249). S-only uses the desktop structural Seebeck curve. Fits with resistivity use the mixed lifetime for each band. [Model and independent evidence](docs/physics/acphdis.md).

- Core 0.4.1 (#247): explicit DPB ionized fits accept a researcher-held relative B in S-only and permit fitting B across the conditional Coulomb benchmark in modes with resistivity.

- U8 (#277): every page of the site and the app has the same favicon, as
  SVG, ICO and an Apple touch icon, drawn from the header's logo by
  `pnpm --filter @seeband/site icons`. The logo and the name in the header
  are one link to the overview, named "SeeBand, overview" for screen readers.

- I4 (#69): UptimeRobot watches `/api/ready` and the site every 5 minutes
  and e-mails the owner on an outage and on recovery; a test outage reached
  the owner. A log sample on the host showed no measurement data, client
  address or user agent. `deploy/README.md` has a runbook for alerts, failed
  deploys, rollback, updates, a full disk and restore.

- I3 (#55): the prototype runs at `https://seeband.duckdns.org` on an Oracle
  Cloud Always Free machine (arm64, 2 OCPUs, 12 GB) at no cost, in place of
  the Hetzner CX23 while F6 is open. It stays out of search engines, takes
  daily security updates with a reboot at 04:00 UTC when needed, refuses SSH
  passwords and root, and backs up its disk weekly. `deploy/host-setup.sh`
  sets up the updates and SSH, and saves the firewall without Docker's
  chains. The steps are in `deploy/README.md`.

- I2 (#54): each merge to main builds the images, pushes them to GHCR as
  `sha-<commit>` and, once a host is configured, deploys them over SSH.
  `deploy/deploy.sh` checks that the public health route answers with the
  new commit and otherwise starts the previous tag again, with the previous
  Compose file. It keeps the images of those two tags and removes the rest. A
  run of the Deploy workflow with a tag rolls back by hand. Only main deploys.
  Deploy secrets live only in the repository's `production` environment,
  limited to main. The first host is a temporary Oracle Cloud Always Free
  machine (arm64), so the images are built for amd64 and arm64.

- P17 (#108), core `0.3.3`: draw local parabolic bands, E = ħ²k²/(2m),
  with k in nm⁻¹, signed single-valley masses and a flat Fermi level, in
  place of the desktop's sketch, and drop the `band_diagram_formula` flag.
  The band diagram API returns `wavevector_nm_inv`, and
  `reference_mass_assumed` for every mode without Hall data, SPB or DPB,
  where the curvature takes a band-1 mass of mₑ because no data set its
  size.

- P16 (#107), core `0.3.2`. Verified Fit: when only the DPB gap is free in
  the Seebeck stage, from its upper bound, with the Fermi energy held at or
  below that bound, it first searches the bounded gap interval with the true
  objective. Fits that stopped at the bound or in the onset layer below it
  now reach a lower minimum: on the demo with E_F held at 799.9 K, 61.12
  instead of 63.14 µV/K. A fit with E_F held exactly at the bound, which
  failed derivative validation, now converges. The derivative there comes
  from the zero-target plateau and equals the true one-sided limit. A gap
  with no finite lower bound is refused. The search is finite and certifies
  no global optimum.

- I1 (#53): run everything with one command, `docker compose -f
deploy/compose.yaml up --build`. The API image installs exactly `uv.lock`
  and runs as a user on a read-only file system; Caddy serves the site at
  `/`, the app at `/fit` and `/results`, and proxies `/api` with the fit
  stream unbuffered. New `GET /api/ready` answers once the calculation
  workers have started; the API's health check uses it. CI builds and
  starts the stack and checks it through Caddy.

- Core `0.4.0` adds explicit VB+VB, VB+CB and CB+CB double parabolic bands
  with carrier excess derived from a supplied or fitted Fermi energy. Band masses,
  valley counts and the trial energy determine the conserved electron excess.
  Model has no carrier polarity or density fields. Converting a signed-mass
  session carries its saved Fermi energy into Parameters. Already-saved
  fixed-density sessions replay with their archived carrier balance. Historical
  signed-mass requests retain their versioned behavior. See [P18](https://github.com/pdasya/seeband-web/blob/d61e5a7c1448ebf82c8a8dab9a879e250ff7d30e/docs/superpowers/specs/2026-11-20-p18-explicit-dpb-bands-design.md).

- P18: correct the band-edge quadrature for the acoustic and alloy-disorder
  Hall moments in explicit DPB curves. The previous rule biased the magnitude
  of the CB+CB disorder Hall coefficient by 1.17 parts per million at 800 K
  in the reference case.

- Results ZIP exports calculate one curve at a time and retry temporary
  capacity errors. This lets an archive finish while the Results page is
  still calculating its plots.

- P28 (#258): loading Seebeck data preserves manual starting values. Both
  automatic and requested estimates respect held and fixed parameters in
  each fit mode. Use **Initial guess** to replace eligible manual starts.

- P14 (#105), core `0.3.1`. Stable Fermi integrals extend SPB Hall above the
  former reduced-potential cutoff. Dilute bands give corrected Seebeck
  contributions and finite Seebeck, Lorenz and electronic thermal values
  where intermediate operations previously failed. Intrinsic DPB density
  balance remains certifiable at lower temperatures and preserves exact
  compensation for symmetric bands.
- P14 changes some fitted endpoints. Verified Fit uses the same sequential
  objectives with a stable profiled resistivity derivative. The recorded D1
  fit now reaches conditional stationarity with a large Hall residual. The
  recorded Si:P fits give smaller Seebeck errors and larger resistivity
  errors with a collapsed mass ratio. The existing legacy D1 collapse
  warning still applies after its endpoint moves. Compare runs using both
  the method and the reported core version.
  See [validation and regression notes](packages/seeband_core/docs/golden-results.md#stable-fermi-integrals-p14).

- FS12 (#56), tooling only: with `?timing` in its address, the fit screen
  records User Timing entries for how long live curves take, from a change
  to its answer and to each chart's painted frame, and
  `apps/web/scripts/replay-calc.mjs` and `measure-latency.mjs` measure them
  against a deployed app and API. No measurement or decision yet; results
  are unchanged.

- S6 (#68): add the site's search-engine base. A build with
  `SEEBAND_SITE_URL` gets canonical links, `og:url`, a sitemap and a
  `robots.txt` that keeps search engines out of `/fit`, `/results` and
  `/api/`; a build without it, for the prototype host, keeps every page out
  with `noindex` and `Disallow: /`. Every page has Open Graph tags, and the
  overview a schema.org `SoftwareApplication` description.

- S5 (#67): add worked examples at /examples/ on the three example sets of
  the desktop SeeBand, with screenshots and numbers from runs of this
  version: choosing the scattering mechanism for Fe2VAl0.9Si0.1, a gap
  outside the default bounds for Si:P, and AWI32, which no single mechanism
  describes. Each page states its limits and how to reproduce it.

- S4 (#66): add the user guide at /guide/, adapted from the desktop SeeBand's
  PDF guide (MIT) to the web app, on the Fe2VAl0.9Si0.1 example, with
  screenshots and numbers from runs of this version. It corrects the desktop
  guide's 641 K = 0.059 eV to 0.055 eV, uses κ_e throughout instead of also
  λ_e, and gives its references in full where they could be identified.

- Verified Fit: use an equivalent in-bounds plateau reference when both
  DPB energies are free and meet at the upper gap bound. Check that the
  residuals match before using the reference for the derivative or as a
  starting point. Keep the original endpoint on ties.

- Verified Fit: check the free DPB gap derivative on the intrinsic side of
  the conduction edge when that stencil fits the bounds. For joint fits
  of the gap and Fermi energy, try a bounded restart across the gap from a
  near-edge endpoint. Reject failed exploratory trials and certify the
  retained solution through the final conditional audit.

- DPB Hall fits and curves include the absolute valley multiplicity of
  band 1. The fitted `m1` is a mass per valley. Absolute carrier densities
  in the Hall mode use the same multiplicities. A mass from the previous
  Hall normalization maps to the new convention by dividing it by
  `N1^(2/3)` at the same band shapes.

- Verified Fit: search both permitted sides when a free DPB Fermi energy
  remains in a positive gap after a stage solve. Probe toward each edge,
  polish candidates with lower stage cost, and repeat the search in the
  final conditional audit. Fits constrained to the gap still report the
  Fermi energy as undetermined.

- P16 (#107): flag a DPB Fermi energy in a positive valence–conduction gap,
  including either edge, where transport cannot locate E_F within the gap.
  The warning changes no calculated values or fit behavior.

- P15 (#106): distinguish zero mass and the SPB and DPB Fermi-energy
  constraints in curve failures. The API returns HTTP 422 with a
  reason-specific detail. Fit failures distinguish the finite-root domain
  from numerical certification failures.

- R11 (#187): add the Lorenz number L(T) = kappa_e/(sigma*T) as a derived curve
  in modes with rho, in W*Ohm/K^2 and in units of L0 = pi^2/3 (k_B/e)^2, with
  export. For DPB, show the effective L with its bipolar part, and each band's
  own L. It is made from the existing kappa_e and sigma, so no other number
  changes; their known issues carry over.

- Core `0.3.0`: replace public acPhDis with ionized impurity scattering for
  SPB and DPB, including S-only. Use the approved tau(E) proportional to E^(3/2)
  approximation with lambda=2, consistent longitudinal, Hall and electronic
  thermal moments, and explicit immutable scattering exponents. Retain acPh/dis
  behavior and historical mixed-scattering captures. Ionized fits require
  Verified; SPB estimates follow scattering and DPB neural estimates are
  unavailable for this mechanism. See [the model contract](packages/seeband_core/docs/ionized-impurities.md).

- Reuse certified chemical potentials for exact repeated physical inputs within
  a verified fit. Preserve prediction budgets and fresh terminal audits. Avoid
  duplicate demo/API fits in tests while retaining their assertions; run golden,
  core and API CI test groups independently behind the required Python gate.

- Allow 180 seconds by default for API fits, configurable as before, after
  verified demo fitting exceeded 60 seconds on hosted Linux. Concurrency and
  input limits remain in force; numerical certification criteria are unchanged.

- P19/P6 (#176, #85), core `0.2.0`: default to `verified-sequential-v2`;
  preserve `legacy-sequential-v1` by explicit selection. Profile free inverse
  amplitudes, scale and validate remaining stage derivatives, and check
  conditional optimality at the same final vector. Verified DPB fitting uses
  public R coordinates and converts R/N once at evaluation. Preserve staged
  absolute objectives, physical kernels, input data, user bounds and held values.
  Add algorithm provenance and numerical/consistency/residual/identifiability
  diagnostics across API, session and exports. Numerical settlement does not
  establish physical adequacy or uncertainty. Built-in preview RMSE evaluates
  directly at measured temperatures; pointwise percentages are unavailable at
  measured rho/Hall zeros. See [verified sequential fitting](packages/seeband_core/docs/verified-sequential-fit.md).

- P13 (#104), core `0.1.4`: use positive mass-magnitude weights for
  longitudinal DPB transport in S-only, single-scattering and mixed-scattering
  modes, including band contributions. Keep signed mass coordinates, carrier
  density and Hall carrier signs; Hall uses the corrected resistivity. DPB fits
  retain the signed-start branch, exclude zero without adding a mass floor, and
  intersect bounds with that branch. Density solving, fit objectives and
  tolerances are unchanged. Remove `negative_m_eff_weight`; P6 iterative
  nonunit-degeneracy bounds, P16/P19, and numerical underflow remain open.
  P18 explicit band types and CB+CB are deferred. Focused physical-limit tests and synthetic fit recoveries cover both mass
  signs. These checks are not measurements or validation of neural guesses. Human physicist
  confirmation and desktop parity remain separate release gates. See
  [positive DPB weights](packages/seeband_core/docs/dpb-positive-weights.md).

- P11 (#102), core `0.1.3`: retain the temperature-dependent acPhDis band
  weight in total DPB Seebeck, consistently with the weighted band contributions.
  Fits, curves and RMSE use the corrected pointwise expression. C/D conversion,
  least-squares residual scales, bounds and stopping thresholds are unchanged.
  Remove only `acphdis_band_weight`; preserve desktop/P8 evidence and record
  affected results separately. Restore the independent example-03 outer-loop
  check. Human scientific acceptance and desktop parity remain separate.

- P9 (#88), core `0.1.2`: choose the DPB neural network from the actual minimum and
  maximum temperatures, then sort paired temperature/Seebeck rows before
  preparing its input. Reversed or shuffled distinct-temperature rows now use
  the same network and prediction as sorted data. Keep the unsorted-input provenance warning,
  with corrected wording. Legacy no-net first/last fields now report actual
  minimum/maximum coverage. Network weights, range priority, polynomial
  degree and fit criteria are unchanged. Preserve original desktop captures
  and record the corrected reversed-row expectation separately.

- P8 (#87), core `0.1.1`: solve the signed carrier balance independently at
  each temperature with a checked bracketed method. Use the same negative-tail
  Fermi approximation in a stable algebraic form. Reject analytically invalid
  optimizer trial points without hiding numerical failures at valid parameters;
  invalid starts and uncertifiable density roots still fail explicitly. Keep
  desktop compatibility tests alongside separate P8 regression expectations.
  No bounds, fit weights or conservation tolerance are relaxed.

- Documentation review: correct the signed SPB Hall cutoff and clarify DPB
  convergence timing, interpolation coverage, degeneracy cancellation and the
  open negative-weight interpretation. No calculation behavior changed.

- P10: expose the installed `seeband_core` version (`0.1.0`) in health,
  calculation and fit API responses, and record separate server, fit and curve
  provenance in shared export headers. This is result metadata only; it changes
  no formulas or fit behavior. Older results without a recorded version remain
  unknown and are not assigned a version retroactively. This is not release
  approval; scientific confirmation and the desktop parity work remain open.

- FS18: preserve a conductivity file's source quantity when requesting
  interpolation without an explicit column mapping. Explicit mappings and
  chosen units remain in use. Browser regressions cover conductivity upload,
  headerless column choice, S/cm units and the resistivity sent to a fit.

- P7 (#86): evaluate interpolation only on the overlap of each quantity's
  measured temperature range and the requested fit range. Unsupported or
  too-short overlaps fail explicitly instead of extrapolating synthetic
  points into the fit. Show when measured coverage limits the range; retain
  legacy extrapolation provenance warnings. The polynomial degree and fit
  criteria are unchanged, with separate corrected regression expectations.
  An overlap the data narrow needs 40 K, so that the grid has two points;
  each refusal says why (`interpolation_failure_reasons`); a window with no
  measured point says that the polynomial alone sets it; and results and
  exports name the range a fit used.

- P6 (#85, S-only scope): use the same degeneracy-weighted mass in DPB S
  fitting and drawing. Public mass coordinates, bounds and uncertainties
  stay unchanged; the low-level model receives R/N on both paths. Add
  nonunit-degeneracy synthetic regression results and remove only the
  S-only mismatch warning. The iterative-mode mass/bounds warning remains.

- P5 (#84): require both parameter groups to converge in DPB acPhDis fits.
  Zero-valued parameters no longer cause division by zero, and nonfinite
  changes cannot be reported as converged. Unchanged zeros have zero change;
  leaving zero requires another iteration. Preserve historical desktop
  captures and record corrected fit expectations separately. The independent
  acPhDis Seebeck grid-dependence issue (#102) remains flagged. A parameter
  that is not finite now fails the fit at once. NUM-2 of #84 is not fixed: a
  fit from E_F = 0 still converges at its start values (#106, #176).

- P4/P12 (#83, #103): enable SPB S + ρ + R_H after correcting signed
  mass initialization, bounds and recovery, the mass control scale, and the
  mixed-scattering C return scale at 300 K. SPB Hall curves and fits now use
  the chemical potential at each temperature, conserving carrier density.
  Hall factors recover the degenerate limit 1 and nondegenerate limit 3π/8.
  Synthetic regression results replace no historical desktop captures.
  Every fit now sorts its points by temperature, so an API client's order
  gives the result a sorted file does; a Hall point with signed reduced
  potential x = sign(m) μ(T)/T above 700 is NaN rather than a failed curve;
  a start mass of 0, on an empty branch, or of the wrong sign for R_H fails with
  its reason. The band-mass error is conditional on E_F.
  Human physicist confirmation and parity/author review remain pending;
  enabling this mode is not scientific release approval.

- P3 (#82): convert acPhDis C and D from dimensionless ratios at 300 K
  to temperature scales in SPB/DPB conductivity, thermal conductivity and
  per-band curves, consistently with resistivity. Corrected σρ equals 1.
  Remove the obsolete scale warning and add corrected golden expectations.
  The separate grid-dependent total-Seebeck error (#102) remains flagged.

- P2 (#81): correct the DPB Hall prefactor for acPh, dis and acPhDis.
  R_H doubles at fixed parameters. At fixed measured R_H, unconstrained m₁
  increases by 2^(2/3) and inferred carrier density doubles. Regenerate the
  synthetic demo and remove the `dpb_hall_prefactor` warning. Original desktop
  captures are preserved, with separate P2 regression expectations.

- Initial guess now targets the selected SPB or DPB model. SPB estimates its
  Fermi energy numerically from S(T), preserves absolute mass magnitude, and
  chooses the carrier sign. Previously, automatic loading always guessed DPB
  and the SPB button was unavailable. DPB network weights and predictions are
  unchanged. The API adds `numerical_guess` as an initial-guess response.
