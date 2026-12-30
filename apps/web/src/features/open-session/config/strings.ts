export const OPEN_SESSION_STRINGS = {
  session: {
    archivedDpb:
      "Historical DPB settings are archived with the original session. Switching to DPB starts fresh explicit bands; the active SPB settings and result stay in use. To convert a historical DPB state, save that state with DPB selected in the original application, then open that file here.",
    open: "Open session",
    openHint:
      "Load a session file saved with Session to file, in place of this session",
    waitFirst:
      "A fit or a file is on its way. Let it finish, or stop it, before opening a session.",
    opening: "Opening the session file…",
    problems: {
      too_large: "This session file is too large to open.",
      not_json: "This file is not a session file: it is not JSON.",
      not_a_session: "This file is not a SeeBand session file.",
      newer_version:
        "This session file comes from a newer version of SeeBand Web. Open it there.",
      invalid:
        "This session file is damaged, or misses parts, so it was not opened.",
      checksum:
        "The contents of this session file do not match the checksum stored with them, so it is damaged or was edited, and was not opened.",
      read_failed: "This file could not be read.",
      no_answer:
        "The server did not answer, so the session was not opened. Try again.",
      server_failed:
        "The server could not read the bands of this session, so it was not opened. Try again.",
      session_changed:
        "The session on screen changed while the file was read, so the file was not opened. Open it again to replace that session.",
    },
    restored: (saved: string, app: string) =>
      `Opened from a session file saved ${saved} with SeeBand Web ${app}.`,
    restoredFit: (core: string) =>
      `Its fit is shown as it was, from core ${core}; nothing was fitted again.`,
    otherCore: (core: string) =>
      `This server runs core ${core}, which draws the curves. Run the fit again to compare.`,
    coreUnknown:
      "The server did not say which core it runs, so whether it draws the curves with the fit's own is not known.",
    fermiEnergy: {
      converted:
        "This session had E_F at 0 K. It now has the chemical potential at 300 K, μ, with the same curves.",
      convertedSome:
        "This session had E_F at 0 K. It now has the chemical potential at 300 K, μ.",
      held: (models: string) =>
        `${models}: E_F was held, now μ is. This is another condition, so a new fit can end elsewhere.`,
      bounds: (models: string) =>
        `${models}: your bounds of E_F could not be carried over to μ. μ has the default bounds, ±2 eV.`,
      empty: (models: string) =>
        `${models}: with its E_F the bands had no carriers at 0 K. μ has the default start value.`,
    },
    stale:
      "The fit in the file used other inputs than this server gives now, as it can interpolate otherwise or no longer offer the mode, so it is not shown. Run the fit again.",
  },
} as const;
