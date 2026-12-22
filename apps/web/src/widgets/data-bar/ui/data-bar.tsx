import { ChevronDownIcon } from "lucide-react";
import { memo, type RefObject, useEffect, useRef, useState } from "react";

import { fitModeOf } from "@entities/fit-model";
import { hasOpenUnitDoubt, MEASUREMENT_STRINGS } from "@entities/measurement";
import {
  readsFiles,
  type SessionState,
  useModels,
  useSessionStore,
} from "@entities/session";
import { SessionOpen } from "@features/open-session";
import { QUANTITIES } from "@shared/api";
import { Button } from "@shared/ui/button";

import { DataPanel } from "./data-panel";
import { FoldedBar } from "./folded-bar";

const { data: text } = MEASUREMENT_STRINGS;

// Whether the Data block is open, as the user left it: a preference of this browser only, never
// any data.
const OPEN_KEY = "seeband:data-open";

const storedOpen = (): boolean | null => {
  try {
    const value = localStorage.getItem(OPEN_KEY);

    return value === null ? null : value === "true";
  } catch {
    // Storage can be blocked, as in a private window: the block then opens as it would.
    return null;
  }
};

const storeOpen = (open: boolean) => {
  try {
    localStorage.setItem(OPEN_KEY, String(open));
  } catch {
    // Not kept, as above; the block still works.
  }
};

/**
 * Tables and unconfirmed units hold it open, as a user must check them; °C-like T ranges are only
 * a hint.
 */
const dataComplete = ({
  dataMode,
  mode,
  reading,
  data,
}: {
  dataMode: SessionState["dataMode"];
  mode: ReturnType<typeof fitModeOf>;
  reading: boolean;
  data: SessionState["data"];
}): boolean =>
  dataMode === "separate" &&
  mode !== undefined &&
  !reading &&
  mode.quantities.every((quantity) => data[quantity] !== undefined) &&
  !QUANTITIES.some((quantity) => hasOpenUnitDoubt(data[quantity]));

const useComplete = () => {
  const { data: models } = useModels();
  const data = useSessionStore((state) => state.data);
  const selection = useSessionStore((state) => state.selection);
  const reading = useSessionStore(readsFiles);
  const dataMode = useSessionStore((state) => state.dataMode);
  const mode = fitModeOf(
    models?.models.find(({ id }) => id === selection.model),
    selection.fitMode,
  );

  return { data, complete: dataComplete({ dataMode, mode, reading, data }) };
};

const useOpen = (complete: boolean) => {
  const [open, setOpen] = useState(() => storedOpen() ?? !complete);
  const choose = (next: boolean) => {
    setOpen(next);
    storeOpen(next);
  };
  // Data a user has just entered stay in view, so the panel folds only on Hide. It opens again as
  // the data stop being complete, as a user then needs them.
  const [wasComplete, setWasComplete] = useState(complete);

  if (wasComplete !== complete) {
    setWasComplete(complete);

    if (!complete) {
      setOpen(true);
    }
  }

  // Details and Hide are two buttons, so a press moves focus to the one that takes its place.
  const panelToggle = useRef<HTMLButtonElement>(null);
  const barToggle = useRef<HTMLButtonElement>(null);
  const pressed = useRef(false);
  useEffect(() => {
    if (pressed.current) {
      pressed.current = false;
      (open ? panelToggle : barToggle).current?.focus();
    }
  }, [open]);

  // As Hide does, so focus lands on Show in the folded row.
  const press = (next: boolean) => {
    pressed.current = true;
    choose(next);
  };

  return { open, press, panelToggle, barToggle };
};

const OpenToggle = ({
  buttonRef,
  open,
  onPress,
}: {
  buttonRef: RefObject<HTMLButtonElement | null>;
  open: boolean;
  onPress: () => void;
}) => (
  <Button
    ref={buttonRef}
    variant="secondary"
    size="sm"
    aria-expanded={open}
    onClick={onPress}
  >
    {open ? text.bar.hide : text.bar.details}
    <ChevronDownIcon
      aria-hidden="true"
      className={open ? "rotate-180" : undefined}
    />
  </Button>
);

const DataBarView = () => {
  const { data, complete } = useComplete();
  const { open, press, panelToggle, barToggle } = useOpen(complete);
  const toggle = (ref: RefObject<HTMLButtonElement | null>) => (
    <OpenToggle
      buttonRef={ref}
      open={open}
      onPress={() => {
        press(!open);
      }}
    />
  );

  return (
    <SessionOpen>
      {(openSession, sessionDetails) => (
        <>
          <div hidden={!open}>
            <DataPanel
              openSession={openSession}
              action={toggle(panelToggle)}
              onFinish={() => {
                press(false);
              }}
            />
          </div>
          {!open && (
            <FoldedBar
              data={data}
              openSession={openSession}
              toggle={toggle(barToggle)}
            />
          )}
          {/* In one place, open or folded, so its notes are not built again when it folds. */}
          {sessionDetails}
        </>
      )}
    </SessionOpen>
  );
};

export const DataBar = memo(DataBarView);
