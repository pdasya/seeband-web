import { useEffect, useRef, useState } from "react";

import {
  fitRequest,
  holdsFiles,
  readSessionFile,
  type Restored,
  restoredSession,
  uncheckedSessionFile,
  useModels,
  useSessionStore,
  withoutFermiEnergies,
} from "@entities/session";
import { APP_VERSION } from "@shared/lib/version";

import { type PackedFile, packFile, unpackFile } from "../lib/tab-copy";

/**
 * In the tab's own storage, so it survives a reload and the site's pages; gone when the tab closes,
 * read by no other tab or site, never sent to the server.
 */
const TAB_SESSION_KEY = "seeband:tab-session";
// After the last change, so that a drag writes once when it rests. A page that goes writes at once.
const SAVE_AFTER_MS = 500;

type KeptOrigin = Omit<Restored, "result">;

interface Kept {
  /**
   * The session, as a session file has it with each set of data once, so that it is checked as one
   * when it is read. A copy written before this was packed holds the file's text instead.
   */
  packed?: PackedFile;
  file?: string;
  restored: KeptOrigin | null;
  restoredFitStands: boolean;
}

type ModelList = ReturnType<typeof useModels>["data"];

const isString = (value: unknown): value is string => typeof value === "string";
const orNullString = (value: unknown) => value === null || isString(value);

const isKeptOrigin = (origin: Record<string, unknown> | null): boolean =>
  origin === null ||
  (typeof origin === "object" &&
    isString(origin.saved) &&
    isString(origin.appVersion) &&
    orNullString(origin.fitCoreVersion) &&
    orNullString(origin.serverCoreVersion) &&
    typeof origin.stale === "boolean" &&
    (origin.request === null || typeof origin.request === "object"));

const keptOrNull = (value: unknown): Kept | null => {
  if (typeof value !== "object" || value === null) {
    return null;
  }
  const { packed, file, restored, restoredFitStands } = value as Record<
    string,
    unknown
  >;
  const originOk = isKeptOrigin(restored as Record<string, unknown> | null);
  const fileOk =
    isString(file) ||
    (typeof packed === "object" &&
      packed !== null &&
      typeof (packed as Partial<PackedFile>).file === "object" &&
      Array.isArray((packed as Partial<PackedFile>).dataSets));

  return fileOk && originOk && typeof restoredFitStands === "boolean"
    ? (value as Kept)
    : null;
};

const read = (): Kept | null => {
  try {
    const text = sessionStorage.getItem(TAB_SESSION_KEY);

    if (text === null) {
      return null;
    }

    return keptOrNull(JSON.parse(text));
  } catch {
    return null;
  }
};

/** Whether `text` is now the tab's copy. A failed write leaves the last good copy as it was. */
const write = (text: string): boolean => {
  try {
    sessionStorage.setItem(TAB_SESSION_KEY, text);

    return true;
  } catch {
    // Storage blocked or full: the last copy stays, and the leave warning says the rest may go.
    return false;
  }
};

const forget = (): void => {
  try {
    sessionStorage.removeItem(TAB_SESSION_KEY);
  } catch {
    // Nothing to remove.
  }
};

// What to restore, read once: nothing for a link with a demo, which asks for the demo instead,
// or for a session already holding data, which wins.
const savedToRestore = (): Kept | null => {
  const stored = read();
  const demo = new URLSearchParams(window.location.search).has("demo");

  return stored === null || demo || holdsFiles(useSessionStore.getState())
    ? null
    : stored;
};

const keptText = (saved: Kept): string | null => {
  if (saved.packed === undefined) {
    return saved.file ?? null;
  }
  const file = unpackFile(saved.packed);

  return file === null ? null : JSON.stringify(file);
};

const FIRST_RETRY_MS = 2_000;
const MAX_RETRY_MS = 60_000;

/** False if the server could not convert a copy with E_F: the copy stays as it is. */
const restoreSaved = async (saved: Kept): Promise<boolean> => {
  const text = keptText(saved);

  if (text === null) {
    forget();

    return true;
  }
  const opened = await readSessionFile(text, {
    verifyChecksum: false,
  });

  if (!("session" in opened)) {
    forget();

    return true;
  }
  const { session } = opened;
  const converted = await withoutFermiEnergies(session).catch(() => null);

  // A file loaded while the copy was read wins over it.
  if (holdsFiles(useSessionStore.getState())) {
    return true;
  }

  // The answer of a file still being read would be lost, so the copy waits for it.
  if (
    converted === null ||
    useSessionStore.getState().slotsReading.length > 0
  ) {
    return false;
  }
  useSessionStore.getState().restoreSession(
    restoredSession(converted.content),
    {
      saved: session.saved,
      appVersion: session.appVersion,
      fitCoreVersion: session.content.fit?.result.core_version ?? null,
      serverCoreVersion: null,
    },
    converted.notes,
  );
  const state = useSessionStore.getState();
  useSessionStore.setState({
    restored:
      saved.restored === null
        ? null
        : {
            ...saved.restored,
            ...(saved.restoredFitStands && state.fit.status === "done"
              ? {
                  result: state.fit.result,
                  // As the copy had it, with μ in place of an E_F.
                  request: state.restored?.request ?? null,
                }
              : { result: null }),
          },
  });

  return true;
};

const useRestore = (
  saved: Kept | null,
  setReady: (ready: boolean) => void,
): void => {
  const started = useRef(false);

  useEffect(() => {
    if (started.current || saved === null) {
      return;
    }
    started.current = true;
    const attempt = async (wait: number): Promise<void> => {
      const settled = await restoreSaved(saved).catch(() => {
        forget();

        return true;
      });

      if (settled) {
        setReady(true);
      } else {
        window.setTimeout(
          () => void attempt(Math.min(2 * wait, MAX_RETRY_MS)),
          wait,
        );
      }
    };
    void attempt(FIRST_RETRY_MS);
  }, [saved, setReady]);
};

const keptOrigin = (restored: Restored | null): KeptOrigin | null =>
  restored === null
    ? null
    : {
        saved: restored.saved,
        appVersion: restored.appVersion,
        fitCoreVersion: restored.fitCoreVersion,
        serverCoreVersion: restored.serverCoreVersion,
        request: restored.request,
        stale: restored.stale,
      };

// Writes happen at once, so a later one always lands after an earlier one.
const save = (models: ModelList): boolean => {
  const state = useSessionStore.getState();
  const list = models?.models;
  const file = uncheckedSessionFile(
    state,
    {
      appVersion: APP_VERSION,
      apiVersion: null,
      saved: new Date().toISOString(),
    },
    (inputs) => {
      const built = fitRequest(inputs, list);

      return "request" in built ? built.request : null;
    },
  );
  const { restored, fit } = state;
  const copy: Kept = {
    packed: packFile(file),
    restored: keptOrigin(restored),
    restoredFitStands:
      restored !== null &&
      fit.status === "done" &&
      fit.result === restored.result,
  };

  return write(JSON.stringify(copy));
};

const useSaveRef = (models: ModelList) => {
  // The latest models, for the request of a fit, read when a save runs.
  const latestModels = useRef(models);
  useEffect(() => {
    latestModels.current = models;
  }, [models]);

  const saveLatest = (): boolean => save(latestModels.current);
  const saveRef = useRef(saveLatest);
  useEffect(() => {
    saveRef.current = saveLatest;
  });

  return saveRef;
};

const useSaveLoop = (
  canSave: boolean,
  saveRef: { readonly current: () => boolean },
  setKept: (kept: boolean) => void,
): void => {
  useEffect(() => {
    if (!canSave) {
      return undefined;
    }
    let timer: ReturnType<typeof setTimeout> | null = null;
    const now = () => {
      if (timer !== null) {
        clearTimeout(timer);
        timer = null;
      }
      setKept(saveRef.current());
    };
    now();
    const unsubscribe = useSessionStore.subscribe(() => {
      if (timer !== null) {
        clearTimeout(timer);
      }
      timer = setTimeout(now, SAVE_AFTER_MS);
    });
    // A page that goes, as to the site's pages or on a reload, writes what is pending at once.
    const leaving = () => {
      if (timer !== null) {
        now();
      }
    };
    window.addEventListener("pagehide", leaving);

    return () => {
      unsubscribe();
      window.removeEventListener("pagehide", leaving);

      if (timer !== null) {
        clearTimeout(timer);
      }
    };
  }, [canSave, saveRef, setKept]);
};

/**
 * Saves after each change and at once when the page goes. Returns false while the tab cannot keep
 * the session, which the leave warning reads.
 */
export const useTabSession = (): boolean => {
  const { data: models } = useModels();
  const [saved] = useState(savedToRestore);
  const [ready, setReady] = useState(saved === null);
  const [kept, setKept] = useState(true);
  useRestore(saved, setReady);
  const saveRef = useSaveRef(models);

  // Not before the descriptions are in, as a fit's request is built from them.
  useSaveLoop(ready && models !== undefined, saveRef, setKept);
  // Nothing is kept without them, or while an older copy waits for the server, so files loaded
  // meanwhile would go with a reload.
  const unsaved = useSessionStore(
    (state) => (models === undefined || !ready) && holdsFiles(state),
  );

  return kept && !unsaved;
};
