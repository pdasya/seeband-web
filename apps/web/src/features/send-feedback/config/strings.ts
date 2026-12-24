import { SHARED_STRINGS } from "@shared/config";

export const FEEDBACK_STRINGS = {
  feedback: {
    button: SHARED_STRINGS.feedbackButton,
    title: "Send feedback",
    description:
      "Report a problem or suggest an idea. It becomes an issue in the project's GitHub repository.",
    close: "Close",
    kind: "Kind",
    kinds: { bug: "Problem", idea: "Idea", question: "Question" },
    titleLabel: "Title",
    titlePlaceholder: "What happened, in a few words",
    descriptionLabel: "Description",
    descriptionPlaceholder:
      "What you did, what you expected and what you saw instead.",
    email: "Email",
    files: "Files",
    filesHint:
      "Data, tables, logs, images or PDFs that show the problem. At most 5 files, 4 MB each and 5.5 MB in all.",
    chooseFiles: "Choose files",
    removeFile: (name: string) => `Remove ${name}`,
    attachedHint:
      "The report also holds the app's state, its recent requests to the server without your measured values or column names, and recent console errors, so that the problem can be traced.",
    send: "Send",
    sending: "Sending…",
    sent: "Thank you. Your feedback is issue",
    another: "Send more feedback",
    tooMany: (limit: number) => `At most ${String(limit)} files.`,
    tooLarge: (name: string) => `${name} is over 4 MB.`,
    tooLargeTotal: "The files are over 5.5 MB in all.",
    wrongType: (name: string) =>
      `${name} cannot be attached: only text, tables, logs, images and PDFs.`,
    unreadable: (name: string) => `${name} could not be read.`,
    missing: (fields: string) => `To send, fill in: ${fields}.`,
    missingTitle: "a title",
    missingDescription: "a description",
    missingEmail: "an email address such as name@example.org",
    filesNotStored:
      "The files could not be attached. The issue says so; we may ask you for them by email.",
    errors: {
      feedback_unavailable:
        "This server does not take feedback yet. Please open an issue on GitHub instead.",
      feedback_failed: "GitHub did not take the report. Try again in a minute.",
      rate_limited: "Too many reports for now. Try again later.",
      server_busy: "Other reports are being sent. Try again in a few seconds.",
      network_error:
        "The server could not be reached. Check your connection, and try again.",
      request_too_large:
        "The report with its files is too large. Remove a file, and try again.",
      fallback: "The report was not sent. Try again.",
    },
    /** After any failure to send: what was written stays, and another way to reach us. */
    failedHelp: {
      kept: "What you wrote stays in the form, so you can try again.",
      before: "If it keeps failing, copy your text and",
      link: "open an issue on GitHub",
      after:
        "yourself, with any files you want to show. Like this report, it is public.",
    },
    newIssueUrl: "https://github.com/pdasya/seeband-web/issues/new",
  },
} as const;
