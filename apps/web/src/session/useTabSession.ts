import { useEffect, useRef, useState } from "react";

import { useModels } from "@/api/queries";
import { APP_VERSION } from "@/lib/version";
import { fitRequest } from "@/model/fitRequest";
import {
  readSessionFile,
  restoredSession,
  sessionFile,
} from "@/session/sessionFile";
import { holdsFiles, useSessionStore, type Restored } from "@/session/store";

/**
 * The session of this tab, kept in the tab's own storage, so that it survives a move to the site's
 * pages and back, and a reload. The browser drops it when the tab closes, and no other tab or site
 * reads it. Nothing goes to the server.
 */
export const TAB_SESSION_KEY = "seeband:tab-session";
// After the last change, so that a drag writes once when it rests.
const SAVE_AFTER_MS = 500;

interface Kept {
  /** The session, as a session file has it, so that it is checked as one when it is read. */
  file: string;
  /** What a restored session came from, or null for one built in this tab. */
  restored: Omit<Restored, "result"> | null;
  /** Whether the restored fit is still the one on screen. */
  restoredFitStands: boolean;
}

function read(): Kept | null {
  try {
    const text = sessionStorage.getItem(TAB_SESSION_KEY);
    return text === null ? null : (JSON.parse(text) as Kept);
  } catch {
    return null;
  }
}

function write(kept: Kept | null): boolean {
  try {
    if (kept === null) {
      sessionStorage.removeItem(TAB_SESSION_KEY);
    } else {
      sessionStorage.setItem(TAB_SESSION_KEY, JSON.stringify(kept));
    }
    return true;
  } catch {
    // Storage blocked or full: the session then lives in memory only, as before.
    try {
      sessionStorage.removeItem(TAB_SESSION_KEY);
    } catch {
      // Nothing to remove.
    }
    return false;
  }
}

/**
 * Restores the tab's session once, when the app opens on a fresh session, and keeps it after each
 * change. Returns whether the session as it is now is kept, which the leave warning reads.
 */
export function useTabSession(): boolean {
  const { data: models } = useModels();
  // What to restore, read once: nothing for a link with a demo, which asks for the demo instead,
  // or for a session already holding data, which wins.
  const [saved] = useState(() => {
    const stored = read();
    const demo = new URLSearchParams(window.location.search).has("demo");
    return stored === null || demo || holdsFiles(useSessionStore.getState())
      ? null
      : stored;
  });
  const [ready, setReady] = useState(saved === null);
  const [kept, setKept] = useState(true);
  const started = useRef(false);

  useEffect(() => {
    if (started.current || saved === null) return;
    started.current = true;
    void (async () => {
      try {
        const opened = await readSessionFile(saved.file);
        if ("session" in opened) {
          const { session } = opened;
          const store = useSessionStore.getState();
          store.restoreSession(restoredSession(session.content), {
            saved: session.saved,
            appVersion: session.appVersion,
            fitCoreVersion: session.content.fit?.result.core_version ?? null,
            serverCoreVersion: null,
          });
          // As it was in this tab: from a file, with that file's origin, or built here.
          const state = useSessionStore.getState();
          useSessionStore.setState({
            restored:
              saved.restored === null
                ? null
                : {
                    ...saved.restored,
                    result:
                      saved.restoredFitStands && state.fit.status === "done"
                        ? state.fit.result
                        : null,
                  },
          });
        } else {
          write(null);
        }
      } catch {
        write(null);
      } finally {
        setReady(true);
      }
    })();
  }, [saved]);

  useEffect(() => {
    if (!ready) return undefined;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let run = 0;
    const save = () => {
      run += 1;
      const mine = run;
      const state = useSessionStore.getState();
      void sessionFile(
        state,
        {
          appVersion: APP_VERSION,
          apiVersion: null,
          saved: new Date().toISOString(),
        },
        (inputs) => {
          const built = fitRequest(inputs, models?.models);
          return "request" in built ? built.request : null;
        },
      )
        .then((file) => {
          if (mine !== run) return;
          const { restored, fit } = useSessionStore.getState();
          setKept(
            write({
              file: JSON.stringify(file),
              restored:
                restored === null
                  ? null
                  : {
                      saved: restored.saved,
                      appVersion: restored.appVersion,
                      fitCoreVersion: restored.fitCoreVersion,
                      serverCoreVersion: restored.serverCoreVersion,
                      request: restored.request,
                      stale: restored.stale,
                    },
              restoredFitStands:
                restored !== null &&
                fit.status === "done" &&
                fit.result === restored.result,
            }),
          );
        })
        .catch(() => {
          if (mine === run) setKept(write(null));
        });
    };
    save();
    const unsubscribe = useSessionStore.subscribe(() => {
      if (timer !== null) clearTimeout(timer);
      timer = setTimeout(save, SAVE_AFTER_MS);
    });
    return () => {
      unsubscribe();
      if (timer !== null) clearTimeout(timer);
    };
  }, [ready, models]);

  return kept;
}
