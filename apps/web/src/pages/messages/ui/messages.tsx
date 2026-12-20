import { Link } from "react-router";

import { SHARED_STRINGS } from "@shared/config";
import { Button } from "@shared/ui/button";
import { PageHeading } from "@shared/ui/layout";

import { MESSAGES_STRINGS } from "../config/strings";

export function NotFoundPage() {
  const { notFound } = MESSAGES_STRINGS;

  return (
    <>
      <title>{`${notFound.pageTitle} · ${SHARED_STRINGS.appName}`}</title>
      <PageHeading
        title={notFound.title}
        subtitle={notFound.text}
        actions={
          <Button asChild variant="outline">
            <Link to="/fit">{notFound.action}</Link>
          </Button>
        }
      />
    </>
  );
}

function ErrorMessage() {
  const { error } = MESSAGES_STRINGS;

  return (
    <>
      <title>{`${error.pageTitle} · ${SHARED_STRINGS.appName}`}</title>
      <PageHeading
        title={error.title}
        subtitle={error.text}
        actions={
          <Button
            variant="outline"
            onClick={() => {
              window.location.reload();
            }}
          >
            {error.action}
          </Button>
        }
      />
    </>
  );
}

/** Neither view shows details of the error, whose message could quote a user's data. */
export function PageErrorView() {
  return <ErrorMessage />;
}

/** Uses nothing of the shell, or it would fail too. */
export function ShellErrorView() {
  return (
    <main className="mx-auto box-border max-w-[var(--layout-max-width)] p-6">
      <ErrorMessage />
    </main>
  );
}
