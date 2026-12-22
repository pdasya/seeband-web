import { type SessionFile } from "@entities/session";

import { historicalSource, withoutLegacyDpb } from "./legacy-dpb";

type Content = SessionFile["content"];

/** A file of the old two-band model, as the model on screen. */
export const isLegacyDpbFile = (session: SessionFile): boolean =>
  session.content.selection.model === "dpb" &&
  session.content.selection.parameterization === undefined;

/** A file of another model that still keeps settings of the old two-band model. */
export const holdsDormantDpb = (session: SessionFile): boolean => {
  const content = session.content;

  return (
    content.selection.parameterization === undefined &&
    content.selection.model !== "dpb" &&
    ([
      content.parameters,
      content.customBounds,
      content.held,
      content.guessedParameters ?? {},
    ].some((modes) =>
      Object.keys(modes).some((mode) => mode.startsWith("dpb_")),
    ) ||
      content.savedModelSettings?.dpb !== undefined)
  );
};

/** The file without the old two-band model's settings, which are kept only as its source. */
export const withoutDormantDpb = (session: SessionFile): Content => ({
  ...session.content,
  selection: {
    ...session.content.selection,
    legacySource:
      session.content.selection.legacySource ?? historicalSource(session),
  },
  parameters: withoutLegacyDpb(session.content.parameters),
  guessedParameters: withoutLegacyDpb(session.content.guessedParameters ?? {}),
  customBounds: withoutLegacyDpb(session.content.customBounds),
  held: withoutLegacyDpb(session.content.held),
  savedModelSettings: Object.fromEntries(
    Object.entries(session.content.savedModelSettings ?? {}).filter(
      ([id]) => id !== "dpb",
    ),
  ),
});
