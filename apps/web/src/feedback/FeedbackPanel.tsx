import { useMutation } from "@tanstack/react-query";
import { MessageSquareIcon, XIcon } from "lucide-react";
import { useId, useRef, useState } from "react";

import { apiClient } from "@/api/client";
import { ApiError } from "@/api/errors";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { feedbackRecorder } from "@/feedback/recorder";
import {
  allowedName,
  feedbackRequest,
  formatBytes,
  generatedFiles,
  limitProblem,
  MAX_FILE_BYTES,
  MAX_USER_FILES,
  type ReportFile,
  totalBytes,
} from "@/feedback/report";
import { STRINGS } from "@/strings";

type Kind = "bug" | "idea" | "question";
const KINDS: readonly Kind[] = ["bug", "idea", "question"];

const text = STRINGS.feedback;
// The server's check: something, an @, and a domain with a dot.
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    const known = text.errors as Record<string, string>;
    return known[error.code] ?? text.errors.fallback;
  }
  return text.errors.fallback;
}

export interface FeedbackPanelProps {
  /** The page the report is about, as its path. */
  page: string;
  /** What the app's state says about the problem, read when the report is sent. */
  state: () => object;
  /** Where the panel draws, for a page that holds it in a shadow root. The body by default. */
  container?: HTMLElement | null;
}

/** The header's feedback button and the panel it opens from the right. */
export function FeedbackPanel({ page, state, container }: FeedbackPanelProps) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<Kind>("bug");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [email, setEmail] = useState("");
  const [files, setFiles] = useState<ReportFile[]>([]);
  const fileInput = useRef<HTMLInputElement>(null);
  const mutation = useMutation({
    mutationFn: (body: Parameters<typeof apiClient.postFeedback>[0]) =>
      apiClient.postFeedback(body),
  });

  const [fileProblem, setFileProblem] = useState<string | null>(null);
  // Set by a try to send, after which each missing field says so.
  const [attempted, setAttempted] = useState(false);

  const version = __APP_VERSION__;
  const origin = window.location.origin;
  const problem = limitProblem(files);
  const missing = [
    ...(title.trim() === "" ? [text.missingTitle] : []),
    ...(description.trim() === "" ? [text.missingDescription] : []),
    ...(EMAIL.test(email.trim()) ? [] : [text.missingEmail]),
  ];

  async function addFiles(list: FileList | null) {
    const chosen = Array.from(list ?? []);
    if (fileInput.current !== null) {
      fileInput.current.value = "";
    }
    // Sizes and names first, so that a large file is never read into memory.
    const refused =
      chosen.find((file) => !allowedName(file.name)) ??
      chosen.find((file) => file.size > MAX_FILE_BYTES);
    if (refused !== undefined) {
      setFileProblem(
        allowedName(refused.name)
          ? text.tooLarge(refused.name)
          : text.wrongType(refused.name),
      );
      return;
    }
    try {
      const added = await Promise.all(
        chosen.map(async (file) => ({
          name: file.name,
          bytes: new Uint8Array(await file.arrayBuffer()),
        })),
      );
      setFileProblem(null);
      setFiles((current) => [...current, ...added]);
    } catch {
      setFileProblem(text.unreadable(chosen[0]?.name ?? ""));
    }
  }

  function reset() {
    setTitle("");
    setDescription("");
    setFiles([]);
    setFileProblem(null);
    setAttempted(false);
    mutation.reset();
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setAttempted(true);
    if (missing.length > 0 || problem !== null || mutation.isPending) {
      return;
    }
    // Built now, so that the report holds what happened until it was sent.
    const generated = generatedFiles(
      state(),
      feedbackRecorder.network,
      feedbackRecorder.console,
      origin,
      version,
      totalBytes(files),
    );
    mutation.mutate(
      feedbackRequest(
        { kind, title, description, email },
        [...files, ...generated],
        page,
        version,
      ),
    );
  }

  const problemText =
    problem === null
      ? null
      : problem.kind === "too_many"
        ? text.tooMany(MAX_USER_FILES)
        : problem.kind === "too_large"
          ? text.tooLarge(problem.name)
          : text.tooLargeTotal;

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button variant="outline" size="sm" className="sb-header__feedback">
          <MessageSquareIcon aria-hidden="true" />
          {text.button}
        </Button>
      </SheetTrigger>
      <SheetContent
        closeLabel={text.close}
        className="gap-0"
        container={container}
      >
        <SheetHeader className="border-b">
          <SheetTitle>{text.title}</SheetTitle>
          <SheetDescription>{text.description}</SheetDescription>
        </SheetHeader>
        {mutation.isSuccess ? (
          <div className="grid gap-4 p-4">
            <p className="text-sm">
              {text.sent}{" "}
              <a
                href={mutation.data.issue_url}
                target="_blank"
                rel="noreferrer"
                className="font-medium underline underline-offset-4"
              >
                #{mutation.data.issue_number}
              </a>
              .
            </p>
            {!mutation.data.attachments_stored && (
              <p role="status" className="text-sm text-destructive">
                {text.filesNotStored}
              </p>
            )}
            <Button variant="outline" onClick={reset} className="w-fit">
              {text.another}
            </Button>
          </div>
        ) : (
          <form
            noValidate
            onSubmit={submit}
            className="flex min-h-0 flex-1 flex-col"
            aria-label={text.title}
          >
            <div className="grid min-h-0 flex-1 content-start gap-5 overflow-y-auto p-4">
              <div className="grid gap-2">
                <span className="text-sm font-medium" id={`${id}-kind`}>
                  {text.kind}
                </span>
                <ToggleGroup
                  type="single"
                  variant="outline"
                  value={kind}
                  onValueChange={(value) => {
                    if (value !== "") setKind(value as Kind);
                  }}
                  aria-labelledby={`${id}-kind`}
                >
                  {KINDS.map((option) => (
                    <ToggleGroupItem key={option} value={option}>
                      {text.kinds[option]}
                    </ToggleGroupItem>
                  ))}
                </ToggleGroup>
              </div>
              <div className="grid gap-2">
                <label htmlFor={`${id}-title`} className="text-sm font-medium">
                  {text.titleLabel}
                </label>
                <Input
                  id={`${id}-title`}
                  value={title}
                  maxLength={120}
                  required
                  aria-invalid={attempted && title.trim() === ""}
                  placeholder={text.titlePlaceholder}
                  onChange={(event) => {
                    setTitle(event.target.value);
                  }}
                />
              </div>
              <div className="grid gap-2">
                <label
                  htmlFor={`${id}-description`}
                  className="text-sm font-medium"
                >
                  {text.descriptionLabel}
                </label>
                <Textarea
                  id={`${id}-description`}
                  value={description}
                  maxLength={10_000}
                  required
                  aria-invalid={attempted && description.trim() === ""}
                  rows={5}
                  placeholder={text.descriptionPlaceholder}
                  onChange={(event) => {
                    setDescription(event.target.value);
                  }}
                />
              </div>
              <div className="grid gap-2">
                <label htmlFor={`${id}-email`} className="text-sm font-medium">
                  {text.email}
                </label>
                <Input
                  id={`${id}-email`}
                  type="email"
                  value={email}
                  maxLength={254}
                  required
                  aria-invalid={attempted && !EMAIL.test(email.trim())}
                  autoComplete="email"
                  onChange={(event) => {
                    setEmail(event.target.value);
                  }}
                />
              </div>
              <div className="grid gap-2">
                <span className="text-sm font-medium">{text.files}</span>
                <p className="text-xs text-muted-foreground">
                  {text.filesHint}
                </p>
                {files.length > 0 && (
                  <ul className="grid gap-1">
                    {files.map((file, index) => (
                      <li
                        key={`${file.name}-${String(index)}`}
                        className="flex items-center justify-between gap-2 rounded-md border px-2 py-1 text-sm"
                      >
                        <span className="min-w-0 truncate">{file.name}</span>
                        <span className="flex shrink-0 items-center gap-1 text-xs text-muted-foreground">
                          {formatBytes(file.bytes.length)}
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon-xs"
                            aria-label={text.removeFile(file.name)}
                            onClick={() => {
                              setFiles((current) =>
                                current.filter((_, at) => at !== index),
                              );
                            }}
                          >
                            <XIcon aria-hidden="true" />
                          </Button>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
                <input
                  ref={fileInput}
                  id={`${id}-files`}
                  type="file"
                  multiple
                  className="sr-only"
                  tabIndex={-1}
                  aria-label={text.files}
                  onChange={(event) => {
                    void addFiles(event.target.files);
                  }}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="w-fit"
                  onClick={() => fileInput.current?.click()}
                >
                  {text.chooseFiles}
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                {text.attachedHint}
              </p>
            </div>
            <SheetFooter className="border-t">
              {attempted && missing.length > 0 && (
                <p role="alert" className="text-sm text-destructive">
                  {text.missing(missing.join(", "))}
                </p>
              )}
              {fileProblem !== null && (
                <p role="alert" className="text-sm text-destructive">
                  {fileProblem}
                </p>
              )}
              {problemText !== null && (
                <p role="alert" className="text-sm text-destructive">
                  {problemText}
                </p>
              )}
              {mutation.isError && (
                <p role="alert" className="text-sm text-destructive">
                  {errorText(mutation.error)}
                </p>
              )}
              <Button type="submit" disabled={mutation.isPending}>
                {mutation.isPending ? text.sending : text.send}
              </Button>
            </SheetFooter>
          </form>
        )}
      </SheetContent>
    </Sheet>
  );
}
