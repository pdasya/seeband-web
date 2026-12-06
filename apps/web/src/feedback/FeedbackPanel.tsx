import { useMutation } from "@tanstack/react-query";
import { MessageSquareIcon, XIcon } from "lucide-react";
import { useId, useMemo, useRef, useState } from "react";
import { useLocation } from "react-router";

import { apiClient } from "@/api/client";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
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
  appState,
  feedbackRequest,
  formatBytes,
  generatedFiles,
  limitProblem,
  MAX_FILES,
  type ReportFile,
} from "@/feedback/report";
import { useSessionStore } from "@/session/store";
import { STRINGS } from "@/strings";

type Kind = "bug" | "idea" | "question";
const KINDS: readonly Kind[] = ["bug", "idea", "question"];

const text = STRINGS.feedback;

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    const known = text.errors as Record<string, string>;
    return known[error.code] ?? text.errors.fallback;
  }
  return text.errors.fallback;
}

function CheckRow({
  id,
  checked,
  onChange,
  label,
  hint,
  disabled = false,
}: {
  id: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  hint: string;
  disabled?: boolean;
}) {
  return (
    <div className="flex items-start gap-3">
      <Checkbox
        id={id}
        checked={checked}
        disabled={disabled}
        onCheckedChange={(value) => {
          onChange(value === true);
        }}
        aria-describedby={`${id}-hint`}
        className="mt-0.5"
      />
      <div className="grid gap-1">
        <label htmlFor={id} className="text-sm leading-none font-medium">
          {label}
        </label>
        <p id={`${id}-hint`} className="text-xs text-muted-foreground">
          {hint}
        </p>
      </div>
    </div>
  );
}

/** The header's feedback button and the panel it opens from the right. */
export function FeedbackPanel() {
  const id = useId();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<Kind>("bug");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [email, setEmail] = useState("");
  const [files, setFiles] = useState<ReportFile[]>([]);
  const [choices, setChoices] = useState({
    state: false,
    logs: false,
    bodies: false,
  });
  const fileInput = useRef<HTMLInputElement>(null);
  const mutation = useMutation({
    mutationFn: (body: Parameters<typeof apiClient.postFeedback>[0]) =>
      apiClient.postFeedback(body),
  });

  const page = location.pathname;
  const version = __APP_VERSION__;
  const origin = window.location.origin;
  // Taken when the panel opens and as ticks change, so that the preview is what is sent. Read
  // once rather than subscribed, so that the header does not draw again with every slider move.
  const generated = useMemo(
    () =>
      open
        ? generatedFiles(
            choices,
            appState(useSessionStore.getState(), page, version),
            feedbackRecorder.network,
            feedbackRecorder.console,
            origin,
            version,
          )
        : [],
    [open, choices, page, version, origin],
  );
  const all = [...files, ...generated];
  const problem = limitProblem(all);
  const ready =
    title.trim() !== "" && description.trim() !== "" && problem === null;

  async function addFiles(list: FileList | null) {
    if (list === null) {
      return;
    }
    const added = await Promise.all(
      Array.from(list).map(async (file) => ({
        name: file.name,
        bytes: new Uint8Array(await file.arrayBuffer()),
      })),
    );
    setFiles((current) => [...current, ...added]);
    if (fileInput.current !== null) {
      fileInput.current.value = "";
    }
  }

  function reset() {
    setTitle("");
    setDescription("");
    setFiles([]);
    setChoices({ state: false, logs: false, bodies: false });
    mutation.reset();
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!ready || mutation.isPending) {
      return;
    }
    mutation.mutate(
      feedbackRequest({ kind, title, description, email }, all, page, version),
    );
  }

  const problemText =
    problem === null
      ? null
      : problem.kind === "too_many"
        ? text.tooMany(MAX_FILES)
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
      <SheetContent closeLabel={text.close} className="gap-0">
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
            <Button variant="outline" onClick={reset} className="w-fit">
              {text.another}
            </Button>
          </div>
        ) : (
          <form
            onSubmit={submit}
            className="flex min-h-0 flex-1 flex-col"
            aria-label={text.title}
          >
            <div className="grid min-h-0 flex-1 content-start gap-5 overflow-y-auto p-4">
              <Alert variant="warning">
                <AlertDescription>{text.publicWarning}</AlertDescription>
              </Alert>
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
              <div className="grid gap-4">
                <CheckRow
                  id={`${id}-state`}
                  checked={choices.state}
                  onChange={(state) => {
                    setChoices((current) => ({ ...current, state }));
                  }}
                  label={text.attachState}
                  hint={text.attachStateHint}
                />
                <CheckRow
                  id={`${id}-logs`}
                  checked={choices.logs}
                  onChange={(logs) => {
                    setChoices((current) => ({
                      ...current,
                      logs,
                      bodies: logs && current.bodies,
                    }));
                  }}
                  label={text.attachLogs}
                  hint={text.attachLogsHint(
                    feedbackRecorder.network.length,
                    feedbackRecorder.console.length,
                  )}
                />
                <div className="pl-7">
                  <CheckRow
                    id={`${id}-bodies`}
                    checked={choices.bodies}
                    disabled={!choices.logs}
                    onChange={(bodies) => {
                      setChoices((current) => ({ ...current, bodies }));
                    }}
                    label={text.attachBodies}
                    hint={text.attachBodiesHint}
                  />
                </div>
              </div>
              <details className="rounded-md border p-3 text-sm">
                <summary className="cursor-pointer font-medium">
                  {text.preview}
                </summary>
                {all.length === 0 ? (
                  <p className="mt-2 text-muted-foreground">
                    {text.previewNothing}
                  </p>
                ) : (
                  <ul className="mt-2 grid gap-2">
                    {all.map((file, index) => (
                      <li key={`${file.name}-${String(index)}`}>
                        <div className="flex justify-between gap-2">
                          <span className="min-w-0 truncate font-mono text-xs">
                            {file.name}
                          </span>
                          <span className="text-xs text-muted-foreground">
                            {formatBytes(file.bytes.length)}
                          </span>
                        </div>
                        {generated.includes(file) && (
                          <pre className="mt-1 max-h-48 overflow-auto rounded bg-muted p-2 text-xs">
                            {new TextDecoder()
                              .decode(file.bytes.subarray(0, 20_000))
                              .trimEnd()}
                          </pre>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </details>
            </div>
            <SheetFooter className="border-t">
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
              <Button type="submit" disabled={!ready || mutation.isPending}>
                {mutation.isPending ? text.sending : text.send}
              </Button>
            </SheetFooter>
          </form>
        )}
      </SheetContent>
    </Sheet>
  );
}
