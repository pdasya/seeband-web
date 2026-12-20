// Written by hand, unlike schema.d.ts, which is generated.
import type { components } from "./schema";

/** A schema of the contract by its name, such as `Schema<"CalcRequest">`. */
export type Schema<Name extends keyof components["schemas"]> =
  components["schemas"][Name];
