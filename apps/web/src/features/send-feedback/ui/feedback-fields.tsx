import { XIcon } from "lucide-react";
import { type RefObject } from "react";

import { Button } from "@shared/ui/button";
import { Input } from "@shared/ui/input";
import { Textarea } from "@shared/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@shared/ui/toggle-group";

import { FEEDBACK_STRINGS } from "../config/strings";
import { formatBytes } from "../model/report";
import {
  EMAIL,
  errorText,
  type FeedbackForm,
  type Kind,
  KINDS,
} from "../model/use-feedback-form";

const text = FEEDBACK_STRINGS.feedback;

interface FieldProps {
  id: string;
  form: FeedbackForm;
}

export const KindField = ({ id, form }: FieldProps) => (
  <div className="grid gap-2">
    <span className="text-sm font-medium" id={`${id}-kind`}>
      {text.kind}
    </span>
    <ToggleGroup
      type="single"
      variant="outline"
      value={form.kind}
      onValueChange={(value) => {
        if (value !== "") {
          form.setKind(value as Kind);
        }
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
);

export const TitleField = ({ id, form }: FieldProps) => (
  <div className="grid gap-2">
    <label htmlFor={`${id}-title`} className="text-sm font-medium">
      {text.titleLabel}
    </label>
    <Input
      id={`${id}-title`}
      value={form.title}
      maxLength={120}
      required
      aria-invalid={form.attempted && form.title.trim() === ""}
      placeholder={text.titlePlaceholder}
      onChange={(event) => {
        form.setTitle(event.target.value);
      }}
    />
  </div>
);

export const DescriptionField = ({ id, form }: FieldProps) => (
  <div className="grid gap-2">
    <label htmlFor={`${id}-description`} className="text-sm font-medium">
      {text.descriptionLabel}
    </label>
    <Textarea
      id={`${id}-description`}
      value={form.description}
      maxLength={10_000}
      required
      aria-invalid={form.attempted && form.description.trim() === ""}
      rows={5}
      placeholder={text.descriptionPlaceholder}
      onChange={(event) => {
        form.setDescription(event.target.value);
      }}
    />
  </div>
);

export const EmailField = ({ id, form }: FieldProps) => (
  <div className="grid gap-2">
    <label htmlFor={`${id}-email`} className="text-sm font-medium">
      {text.email}
    </label>
    <Input
      id={`${id}-email`}
      type="email"
      value={form.email}
      maxLength={254}
      required
      aria-invalid={form.attempted && !EMAIL.test(form.email.trim())}
      autoComplete="email"
      onChange={(event) => {
        form.setEmail(event.target.value);
      }}
    />
  </div>
);

export const FilesField = ({
  id,
  form,
  fileInput,
}: FieldProps & { fileInput: RefObject<HTMLInputElement | null> }) => (
  <div className="grid gap-2">
    <span className="text-sm font-medium">{text.files}</span>
    <p className="text-xs text-muted-foreground">{text.filesHint}</p>
    {form.files.length > 0 && (
      <ul className="grid gap-1">
        {form.files.map((file, index) => (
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
                  form.setFiles((current) =>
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
        void form.addFiles(event.target.files);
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
);

export const FeedbackAlerts = ({ form }: { form: FeedbackForm }) => (
  <>
    {form.attempted && form.missing.length > 0 && (
      <p role="alert" className="text-sm text-destructive">
        {text.missing(form.missing.join(", "))}
      </p>
    )}
    {form.fileProblem !== null && (
      <p role="alert" className="text-sm text-destructive">
        {form.fileProblem}
      </p>
    )}
    {form.problemText !== null && (
      <p role="alert" className="text-sm text-destructive">
        {form.problemText}
      </p>
    )}
    {form.mutation.isError && (
      <div role="alert" className="grid gap-1 text-sm">
        <p className="m-0 text-destructive">{errorText(form.mutation.error)}</p>
        <p className="m-0 text-muted-foreground">
          {text.failedHelp.kept} {text.failedHelp.before}{" "}
          <a
            href={text.newIssueUrl}
            target="_blank"
            rel="noreferrer"
            className="font-medium underline underline-offset-4"
          >
            {text.failedHelp.link}
          </a>{" "}
          {text.failedHelp.after}
        </p>
      </div>
    )}
  </>
);
