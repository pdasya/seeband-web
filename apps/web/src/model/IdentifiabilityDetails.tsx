import type { components } from "@seeband/api-client";

import { Subscripted } from "@/lib/subscripts";
import { parameterSymbol } from "@/model/parameters";
import { STRINGS } from "@/strings";

type Identifiability = components["schemas"]["Identifiability"];

const text = STRINGS.fit.diagnostics.identifiability;

function rounded(value: number): string {
  return value.toPrecision(2);
}

/**
 * The local identifiability of a converged fit (P23): what the Jacobian of all fitted data says
 * about each parameter, and the pairs correlated above 0.99. None of it says a value is right.
 */
export function IdentifiabilityDetails({ found }: { found: Identifiability }) {
  const values = found.singular_values;
  const largest = values[0];
  const smallest = values[values.length - 1];
  const strong: [string, string, number][] = [];
  found.assessed.forEach((first, i) => {
    found.assessed.slice(i + 1).forEach((second, offset) => {
      const value = found.correlations[i]?.[i + 1 + offset];
      if (value !== undefined && Math.abs(value) > 0.99) {
        strong.push([first, second, value]);
      }
    });
  });
  return (
    <>
      <p>{text.title}</p>
      {largest !== undefined && smallest !== undefined && largest > 0 && (
        <p>{text.condition(rounded(smallest / largest))}</p>
      )}
      {found.rank_deficient && <p>{text.rankDeficient}</p>}
      <p>
        {!found.errors_assessed
          ? text.exact
          : found.noise_model === "stated_errors_scaled_by_residuals"
            ? text.scaledNoise
            : text.noise}
      </p>
      {Object.entries(found.by_parameter).map(([name, parameter]) => {
        const finding = [
          text.identification[parameter.identification],
          ...(parameter.reasons ?? []).map((reason) => text.reasons[reason]),
        ].join(", ");
        const error =
          parameter.relative_error == null
            ? null
            : rounded(parameter.relative_error * 100);
        return (
          <p key={name}>
            <Subscripted
              text={text.parameter(parameterSymbol(name), error, finding)}
            />
          </p>
        );
      })}
      {strong.map(([first, second, value]) => (
        <p key={`${first}-${second}`}>
          <Subscripted
            text={text.correlated(
              parameterSymbol(first),
              parameterSymbol(second),
              value.toFixed(3),
            )}
          />
        </p>
      ))}
    </>
  );
}
