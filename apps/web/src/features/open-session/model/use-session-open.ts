import { useState } from "react";

import { NEW_DPB, offersExplicitDpb } from "@entities/fit-model";
import {
  MAX_SESSION_BYTES,
  readSessionFile,
  restoredSession,
  type SessionFile,
  type SessionFileProblem,
  useModels,
  useSessionStore,
} from "@entities/session";
import { apiClient, type Schema, unwrap } from "@shared/api";

import {
  convertedSession,
  type HallMassConvention,
  legacyVector,
} from "../lib/legacy-dpb";
import {
  holdsDormantDpb,
  isLegacyDpbFile,
  withoutDormantDpb,
} from "../lib/session-content";

const EXPLICIT_DPB = {
  params: { query: { parameterization: NEW_DPB } },
};

export type Problem = SessionFileProblem | "read_failed" | "migration_failed";

type Catalog = Schema<"ModelsResponse"> | undefined;

const offersExplicit = async (catalog: Catalog): Promise<boolean> =>
  (
    catalog ?? (await unwrap(apiClient.GET("/api/models", EXPLICIT_DPB)))
  ).models.some(offersExplicitDpb);

const serverCoreVersion = async (): Promise<string | null> => {
  const server = await unwrap(apiClient.GET("/api/health")).catch(() => null);

  return server?.core_version ?? null;
};

/** The file's text read and checked, or why it cannot be opened. */
const readSession = async (
  file: File,
): Promise<SessionFile | SessionFileProblem> => {
  if (file.size > MAX_SESSION_BYTES) {
    return "too_large";
  }
  const read = await readSessionFile(await file.text());

  return "problem" in read ? read.problem : read.session;
};

/** The old two-band model's file, converted with what the user confirmed. */
const migratedSession = async ({
  pending,
  m1,
  band1,
  band2,
  convention,
}: {
  pending: SessionFile;
  m1: number;
  band1: number;
  band2: number;
  convention: HallMassConvention | undefined;
}) => {
  const content = pending.content;
  const legacyModels = await unwrap(apiClient.GET("/api/models"));
  const description = legacyModels.models
    .find((model) => model.id === "dpb")
    ?.fit_modes.find((mode) => mode.id === content.selection.fitMode);

  if (!description) {
    throw new Error("Legacy mode unavailable");
  }
  const vector = legacyVector(content, description);
  const fermiEnergyK = vector.fermi_energy;

  if (fermiEnergyK === undefined) {
    throw new Error("Legacy EF unavailable");
  }
  const converted = await unwrap(
    apiClient.POST("/api/dpb/migrate", {
      body: {
        parameters: vector,
        m1,
        band_1_degeneracy: band1,
        band_2_degeneracy: band2,
      },
    }),
  );
  const serverCore = await serverCoreVersion();

  return {
    restored: restoredSession(
      convertedSession({
        session: pending,
        point: converted,
        band1,
        band2,
        fermiEnergyK,
        hallMassConvention: convention,
      }),
    ),
    serverCore,
  };
};

const fileVersions = (session: SessionFile, serverCore: string | null) => ({
  saved: session.saved,
  appVersion: session.appVersion,
  fitCoreVersion: session.content.fit?.result.core_version ?? null,
  serverCoreVersion: serverCore,
});

/** The server's core is asked once, so the fit screen can say when it differs from the file's. */
export const useSessionOpen = () => {
  const restore = useSessionStore((state) => state.restoreSession);
  const { data: catalog } = useModels();
  const [pending, setPending] = useState<SessionFile | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [archivedDpb, setArchivedDpb] = useState(false);

  const openSession = async (session: SessionFile) => {
    if (isLegacyDpbFile(session) && (await offersExplicit(catalog))) {
      setPending(session);

      return;
    }
    const dormantDpb =
      holdsDormantDpb(session) && (await offersExplicit(catalog));
    const content = dormantDpb ? withoutDormantDpb(session) : session.content;
    setArchivedDpb(dormantDpb);
    restore(
      restoredSession(content),
      fileVersions(session, await serverCoreVersion()),
    );
  };

  const open = async (file: File) => {
    setBusy(true);
    setProblem(null);
    setArchivedDpb(false);
    try {
      const read = await readSession(file);

      if (typeof read === "string") {
        setProblem(read);

        return;
      }
      await openSession(read);
    } catch {
      setProblem("read_failed");
    } finally {
      setBusy(false);
    }
  };

  const convert = async (
    m1: number,
    band1: number,
    band2: number,
    convention?: HallMassConvention,
  ) => {
    if (pending === null) {
      return;
    }
    setBusy(true);
    try {
      const { restored, serverCore } = await migratedSession({
        pending,
        m1,
        band1,
        band2,
        convention,
      });
      restore(restored, {
        ...fileVersions(pending, serverCore),
        fitCoreVersion: null,
      });
      setPending(null);
    } catch {
      setProblem("migration_failed");
    } finally {
      setBusy(false);
    }
  };

  return {
    open,
    busy,
    problem,
    pending,
    archivedDpb,
    cancel: () => {
      setPending(null);
      setProblem(null);
    },
    convert,
  };
};
