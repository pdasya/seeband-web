import { MessageSquareIcon } from "lucide-react";
import { type RefObject, useId } from "react";

import type { Schema } from "@shared/api";
import { Button } from "@shared/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@shared/ui/sheet";

import { FEEDBACK_STRINGS } from "../config/strings";
import { type FeedbackForm, useFeedbackForm } from "../model/use-feedback-form";
import {
  DescriptionField,
  EmailField,
  FeedbackAlerts,
  FilesField,
  KindField,
  TitleField,
} from "./feedback-fields";

const text = FEEDBACK_STRINGS.feedback;

export interface FeedbackPanelProps {
  page: string;
  /** What the app's state says about the problem, read when the report is sent. */
  state: () => object;
  container?: HTMLElement | null;
  /** Open as it appears, as on the site, where a first click loads the panel. */
  openAtStart?: boolean;
}

const FeedbackSent = ({
  sent,
  onAnother,
}: {
  sent: Schema<"FeedbackResponse">;
  onAnother: () => void;
}) => (
  <div className="grid gap-4 p-4">
    <p className="text-sm">
      {text.sent}{" "}
      <a
        href={sent.issue_url}
        target="_blank"
        rel="noreferrer"
        className="font-medium underline underline-offset-4"
      >
        #{sent.issue_number}
      </a>
      .
    </p>
    {!sent.attachments_stored && (
      <p role="status" className="text-sm text-destructive">
        {text.filesNotStored}
      </p>
    )}
    <Button variant="outline" onClick={onAnother} className="w-fit">
      {text.another}
    </Button>
  </div>
);

const FeedbackFormBody = ({
  id,
  form,
  fileInput,
}: {
  id: string;
  form: FeedbackForm;
  fileInput: RefObject<HTMLInputElement | null>;
}) => (
  <form
    noValidate
    onSubmit={form.submit}
    className="flex min-h-0 flex-1 flex-col"
    aria-label={text.title}
  >
    <div className="grid min-h-0 flex-1 content-start gap-5 overflow-y-auto p-4">
      <KindField id={id} form={form} />
      <TitleField id={id} form={form} />
      <DescriptionField id={id} form={form} />
      <EmailField id={id} form={form} />
      <FilesField id={id} form={form} fileInput={fileInput} />
      <p className="text-xs text-muted-foreground">{text.attachedHint}</p>
    </div>
    <SheetFooter className="border-t">
      <FeedbackAlerts form={form} />
      <Button type="submit" disabled={form.mutation.isPending}>
        {form.mutation.isPending ? text.sending : text.send}
      </Button>
    </SheetFooter>
  </form>
);

export const FeedbackPanel = ({
  page,
  state,
  container,
  openAtStart,
}: FeedbackPanelProps) => {
  const id = useId();
  const { fileInput, ...form } = useFeedbackForm({ page, state, openAtStart });

  return (
    <Sheet open={form.open} onOpenChange={form.setOpen}>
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
        {form.mutation.isSuccess ? (
          <FeedbackSent sent={form.mutation.data} onAnother={form.reset} />
        ) : (
          <FeedbackFormBody id={id} form={form} fileInput={fileInput} />
        )}
      </SheetContent>
    </Sheet>
  );
};
