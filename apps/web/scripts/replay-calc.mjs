// Replays the requests the fit screen sends while the E_F slider moves, and times the answers.
// It measures network and server only; measure-latency.mjs times the screen itself (FS12, #56).
//   node apps/web/scripts/replay-calc.mjs --base https://seeband.example --label home
// Prints one JSON line per mode. A run with any non-2xx answer is marked invalid.
import { readFileSync } from "node:fs";
import { setTimeout as sleep } from "node:timers/promises";
import { parseArgs } from "node:util";

import { wholeNumberOption, withoutTrailingSlash } from "./lib/cli.mjs";
import { EXAMPLE, exampleFile } from "./lib/fit-screen.mjs";
import { ascending, percentile, percentileInterval } from "./lib/stats.mjs";

const SCREEN_DEBOUNCE_MS = 250;
const SCREEN_STUCK_AFTER_MS = 60_000;

const { values: options } = parseArgs({
  options: {
    base: { type: "string", default: "http://localhost:8000" },
    steps: { type: "string", default: "300" },
    warmup: { type: "string", default: "5" },
    "pause-ms": { type: "string", default: String(SCREEN_DEBOUNCE_MS) },
    "timeout-ms": { type: "string", default: String(SCREEN_STUCK_AFTER_MS) },
    label: { type: "string", default: "" },
  },
});
const BASE_URL = withoutTrailingSlash(options.base);
const STEPS = wholeNumberOption(options, "steps", 1);
const WARMUP_STEPS = wholeNumberOption(options, "warmup", 0);
const PAUSE_MS = wholeNumberOption(options, "pause-ms", 0);
const TIMEOUT_MS = wholeNumberOption(options, "timeout-ms", 1);

// The screen's defaults.
const MODEL = "dpb";
const SCATTERING = "acPh";
const FIT_MODES = ["dpb_s", "dpb_s_rho_rh"];
const MIN_TEMPERATURE_K = 50;
const MAX_TEMPERATURE_K = 800;
const BAND_DEGENERACY = 1;

const FILE_SUFFIX = { seebeck: "see", resistivity: "rho", hall: "hall" };
const POTENTIAL = "mu_300_k";
// μ goes up and back by one arrow-key step (1 K) at a time.
const STEPS_EACH_WAY = 10;
const HEALTH_PROBES = 20;
const MEDIAN = 50;
const P95 = 95;

const HEALTH_PATH = "/api/health";
const PARAMETERIZATION = "explicit_potential_v1";
const MODELS_PATH = `/api/models?parameterization=${PARAMETERIZATION}`;
const CALC_PATH = "/api/calc";
const BAND_DIAGRAM_PATH = "/api/band-diagram";

/** The points the screen sends: in the fit range, and not 0, as the RMSE is a percent of each. */
const measurement = (quantity) => {
  const rows = readFileSync(
    exampleFile(EXAMPLE.fe2val, FILE_SUFFIX[quantity]),
    "utf8",
  )
    .trim()
    .split("\n")
    .map((line) => line.trim().split(/\s+/).map(Number))
    .filter(
      ([temperatureK, value]) =>
        Number.isFinite(temperatureK) &&
        Number.isFinite(value) &&
        temperatureK >= MIN_TEMPERATURE_K &&
        temperatureK <= MAX_TEMPERATURE_K &&
        value !== 0,
    );

  return {
    temperature_k: rows.map(([temperatureK]) => temperatureK),
    values: rows.map(([, value]) => value),
  };
};

const timed = async (path, body) => {
  const started = performance.now();
  try {
    const response = await fetch(`${BASE_URL}${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    const answer = new Uint8Array(await response.arrayBuffer());

    return {
      ms: performance.now() - started,
      status: response.status,
      bytes: Number(
        response.headers.get("content-length") ?? answer.byteLength,
      ),
      encoding: response.headers.get("content-encoding") ?? "identity",
    };
  } catch (error) {
    return { ms: performance.now() - started, status: error.name, bytes: 0 };
  }
};

const isSuccess = (status) => status >= 200 && status < 300;

const potentialOffsetK = (step) => {
  const position = step % STEPS_EACH_WAY;
  const goingUp = step % (2 * STEPS_EACH_WAY) < STEPS_EACH_WAY;

  return goingUp ? position : STEPS_EACH_WAY - position;
};

const loadModels = async () => {
  const response = await fetch(`${BASE_URL}${MODELS_PATH}`, {
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });

  if (!response.ok) {
    throw new Error(`GET ${MODELS_PATH} answered ${response.status}`);
  }

  return response.json();
};

const fitModeOf = (models, fitMode) => {
  const mode = models.models
    .find(({ id }) => id === MODEL)
    ?.fit_modes.find(({ id }) => id === fitMode);

  if (mode === undefined) {
    throw new Error(`The API has no fit mode ${MODEL}/${fitMode}`);
  }

  return mode;
};

const replay = async (mode) => {
  const defaults = Object.fromEntries(
    mode.parameters.map(({ name, core_range }) => [name, core_range.default]),
  );
  const potential = mode.parameters.find(
    ({ name }) => name === POTENTIAL,
  ).core_range;
  const measurements = Object.fromEntries(
    mode.quantities.map((quantity) => [quantity, measurement(quantity)]),
  );
  const stepMs = [];
  const failures = {};
  let calcAnswer = { bytes: 0, encoding: "identity" };
  for (let step = 0; step < WARMUP_STEPS + STEPS; step += 1) {
    const potentialK = Math.min(
      potential.maximum,
      Math.max(potential.minimum, potential.default + potentialOffsetK(step)),
    );
    const shared = {
      model: MODEL,
      parameterization: PARAMETERIZATION,
      band_configuration: "vb_cb",
      fit_mode: mode.id,
      parameters: { ...defaults, [POTENTIAL]: potentialK },
      band_1_degeneracy: BAND_DEGENERACY,
      band_2_degeneracy: BAND_DEGENERACY,
    };
    const calcBody = {
      ...shared,
      scattering: SCATTERING,
      min_temperature_k: MIN_TEMPERATURE_K,
      max_temperature_k: MAX_TEMPERATURE_K,
      extrapolated: false,
      measurements,
    };
    const [calc, diagram] = await Promise.all([
      timed(CALC_PATH, JSON.stringify(calcBody)),
      timed(BAND_DIAGRAM_PATH, JSON.stringify(shared)),
    ]);

    if (step >= WARMUP_STEPS) {
      const failed = [calc, diagram].filter(({ status }) => !isSuccess(status));
      for (const { status } of failed) {
        failures[status] = (failures[status] ?? 0) + 1;
      }

      if (failed.length === 0) {
        stepMs.push(Math.max(calc.ms, diagram.ms));
        calcAnswer = calc;
      }
    }
    await sleep(PAUSE_MS);
  }

  return { stepMs: ascending(stepMs), failures, calcAnswer };
};

const roundedOrNull = (sorted, value) =>
  sorted.length ? Math.round(value) : null;

// The first request opens the connection, so it is reported apart.
const cold = await timed(HEALTH_PATH);
const healthMs = [];
for (let probe = 0; probe < HEALTH_PROBES; probe += 1) {
  healthMs.push((await timed(HEALTH_PATH)).ms);
}
const models = await loadModels();

for (const fitMode of FIT_MODES) {
  const { stepMs, failures, calcAnswer } = await replay(
    fitModeOf(models, fitMode),
  );
  const failureCount = Object.values(failures).reduce((sum, n) => sum + n, 0);
  console.log(
    JSON.stringify({
      label: options.label,
      base: BASE_URL,
      mode: `${MODEL}/${fitMode}/${SCATTERING}`,
      steps: STEPS,
      answered_steps: stepMs.length,
      failures,
      valid: failureCount === 0,
      step_p50_ms: roundedOrNull(stepMs, percentile(stepMs, MEDIAN)),
      step_p95_ms: roundedOrNull(stepMs, percentile(stepMs, P95)),
      step_p95_ci_ms: stepMs.length ? percentileInterval(stepMs, P95) : null,
      step_max_ms: roundedOrNull(stepMs, stepMs.at(-1)),
      calc_answer_bytes: calcAnswer.bytes,
      calc_answer_encoding: calcAnswer.encoding,
      cold_ms: Math.round(cold.ms),
      health_rtt_p50_ms: Math.round(percentile(ascending(healthMs), MEDIAN)),
      node: process.version,
    }),
  );
}
