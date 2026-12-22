import { useMutation } from "@tanstack/react-query";
import {
  type Dispatch,
  type RefObject,
  type SetStateAction,
  useRef,
  useState,
} from "react";

import { apiClient, ApiError, type Schema, unwrap } from "@shared/api";

import { FEEDBACK_STRINGS } from "../config/strings";
import { feedbackRecorder } from "./recorder";
import {
  allowedName,
  feedbackRequest,
  generatedFiles,
  type LimitProblem,
  limitProblem,
  MAX_FILE_BYTES,
  MAX_USER_FILES,
  type ReportFile,
  totalBytes,
} from "./report";

export type Kind = "bug" | "idea" | "question";
export const KINDS: readonly Kind[] = ["bug", "idea", "question"];

const text = FEEDBACK_STRINGS.feedback;
// The server's check: something, an @, and a domain with a dot.
export const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export const errorText = (error: unknown): string => {
  if (error instanceof ApiError) {
    const known = text.errors as Record<string, string>;

    return known[error.code] ?? text.errors.fallback;
  }

  return text.errors.fallback;
};

const problemText = (problem: LimitProblem | null): string | null => {
  if (problem === null) {
    return null;
  }

  if (problem.kind === "too_many") {
    return text.tooMany(MAX_USER_FILES);
  }

  return problem.kind === "too_large"
    ? text.tooLarge(problem.name)
    : text.tooLargeTotal;
};

const missingFields = ({
  title,
  description,
  email,
}: {
  title: string;
  description: string;
  email: string;
}): string[] => [
  ...(title.trim() === "" ? [text.missingTitle] : []),
  ...(description.trim() === "" ? [text.missingDescription] : []),
  ...(EMAIL.test(email.trim()) ? [] : [text.missingEmail]),
];

/** Sizes and names first, so that a large file is never read into memory. */
const refusalText = (chosen: readonly File[]): string | null => {
  const refused =
    chosen.find((file) => !allowedName(file.name)) ??
    chosen.find((file) => file.size > MAX_FILE_BYTES);

  if (refused === undefined) {
    return null;
  }

  return allowedName(refused.name)
    ? text.tooLarge(refused.name)
    : text.wrongType(refused.name);
};

const readFiles = (chosen: readonly File[]): Promise<ReportFile[]> =>
  Promise.all(
    chosen.map(async (file) => ({
      name: file.name,
      bytes: new Uint8Array(await file.arrayBuffer()),
    })),
  );

const addChosenFiles = async ({
  list,
  fileInput,
  setFiles,
  setFileProblem,
}: {
  list: FileList | null;
  fileInput: RefObject<HTMLInputElement | null>;
  setFiles: Dispatch<SetStateAction<ReportFile[]>>;
  setFileProblem: Dispatch<SetStateAction<string | null>>;
}): Promise<void> => {
  const chosen = Array.from(list ?? []);

  if (fileInput.current !== null) {
    fileInput.current.value = "";
  }
  const refusal = refusalText(chosen);

  if (refusal !== null) {
    setFileProblem(refusal);

    return;
  }
  try {
    const added = await readFiles(chosen);
    setFileProblem(null);
    setFiles((current) => [...current, ...added]);
  } catch {
    setFileProblem(text.unreadable(chosen[0]?.name ?? ""));
  }
};

/** Built at send time, so that the report holds what happened until it was sent. */
const reportRequest = ({
  fields,
  files,
  state,
  page,
  version,
  origin,
}: {
  fields: { kind: Kind; title: string; description: string; email: string };
  files: ReportFile[];
  state: () => object;
  page: string;
  version: string;
  origin: string;
}): Schema<"FeedbackRequest"> => {
  const generated = generatedFiles({
    state: state(),
    network: feedbackRecorder.network,
    consoleEntries: feedbackRecorder.console,
    origin,
    version,
    userBytes: totalBytes(files),
  });

  return feedbackRequest(fields, [...files, ...generated], page, version);
};

export const useFeedbackForm = ({
  page,
  state,
  openAtStart = false,
}: {
  page: string;
  state: () => object;
  openAtStart?: boolean | undefined;
}) => {
  const [open, setOpen] = useState(openAtStart);
  const [kind, setKind] = useState<Kind>("bug");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [email, setEmail] = useState("");
  const [files, setFiles] = useState<ReportFile[]>([]);
  const fileInput = useRef<HTMLInputElement>(null);
  const mutation = useMutation({
    mutationFn: (body: Schema<"FeedbackRequest">) =>
      unwrap(apiClient.POST("/api/feedback", { body })),
  });

  const [fileProblem, setFileProblem] = useState<string | null>(null);
  const [attempted, setAttempted] = useState(false);

  const version = __APP_VERSION__;
  const origin = window.location.origin;
  const problem = limitProblem(files);
  const missing = missingFields({ title, description, email });

  const addFiles = (list: FileList | null) =>
    addChosenFiles({ list, fileInput, setFiles, setFileProblem });

  const reset = () => {
    setTitle("");
    setDescription("");
    setFiles([]);
    setFileProblem(null);
    setAttempted(false);
    mutation.reset();
  };

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    setAttempted(true);

    if (missing.length > 0 || problem !== null || mutation.isPending) {
      return;
    }
    mutation.mutate(
      reportRequest({
        fields: { kind, title, description, email },
        files,
        state,
        page,
        version,
        origin,
      }),
    );
  };

  return {
    open,
    setOpen,
    kind,
    setKind,
    title,
    setTitle,
    description,
    setDescription,
    email,
    setEmail,
    files,
    setFiles,
    fileInput,
    mutation,
    fileProblem,
    attempted,
    missing,
    problemText: problemText(problem),
    addFiles,
    reset,
    submit,
  };
};

export type FeedbackForm = Omit<
  ReturnType<typeof useFeedbackForm>,
  "fileInput"
>;
