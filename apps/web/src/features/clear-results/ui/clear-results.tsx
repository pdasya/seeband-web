import { EraserIcon } from "lucide-react";
import { useState } from "react";

import { isFitActive, useSessionStore } from "@entities/session";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@shared/ui/alert-dialog";
import { Button } from "@shared/ui/button";

import { CLEAR_RESULTS_STRINGS } from "../config/strings";

const { clearResults: text } = CLEAR_RESULTS_STRINGS;

/** Results can outlive the data they came from, as removing a file leaves the earlier runs. */
export const ClearResults = () => {
  const clear = useSessionStore((state) => state.clearResults);
  const something = useSessionStore(
    (state) =>
      state.runs.length > 0 ||
      state.restored !== null ||
      state.fit.status === "done" ||
      state.fit.status === "stopped" ||
      state.fit.status === "failed",
  );
  const active = useSessionStore((state) => isFitActive(state.fit));
  const [asking, setAsking] = useState(false);

  return (
    <>
      <Button
        variant="outline"
        size="sm"
        disabled={!something || active}
        onClick={() => {
          setAsking(true);
        }}
      >
        <EraserIcon aria-hidden="true" />
        {text.button}
      </Button>
      <AlertDialog open={asking} onOpenChange={setAsking}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{text.title}</AlertDialogTitle>
            <AlertDialogDescription>{text.description}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{text.cancel}</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                clear();
              }}
            >
              {text.confirm}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
};
