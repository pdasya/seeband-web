import { LoaderCircleIcon, XIcon } from "lucide-react";
import { type ReactNode, type RefObject, useState } from "react";

import {
  loadedAs,
  MEASUREMENT_STRINGS,
  type SessionData,
} from "@entities/measurement";
import { useSessionStore } from "@entities/session";
import type { LoadedQuantity, Quantity } from "@shared/api";
import { SHARED_STRINGS } from "@shared/config";
import { plainSubscripts } from "@shared/lib/subscripts";
import { cn } from "@shared/lib/utils";
import { Button } from "@shared/ui/button";

import { hallSignConflictOf, slotAnnouncement } from "../lib/slot-status";
import { type UploadState, useFileUpload } from "../model/use-file-upload";
import { DropArea, useFileDrop } from "./drop-area";
import { LoadedSlot } from "./loaded-slot";
import { SlotColumns } from "./slot-columns";
import {
  dataName,
  FailureAlert,
  FileName,
  fileSummary,
  ReadAs,
  Symbol,
} from "./slot-parts";
import { useSlotFocus } from "./use-slot-focus";

const { data: text } = MEASUREMENT_STRINGS;

interface Names {
  symbol: string;
  title: string;
}
type ChoiceState = Extract<UploadState, { status: "choose" }>;
type Upload = ReturnType<typeof useFileUpload>;

const cardRoles = (quantity: Quantity, entry: SessionData) =>
  ["temperature", loadedAs(quantity, entry)] as const;

const LoadingSlot = ({
  name,
  names,
  status,
  dropTarget,
  dropping,
  onRemove,
}: {
  name: string;
  names: Names;
  status: ReactNode;
  dropTarget: Record<string, unknown>;
  dropping: string | false;
  onRemove: () => void;
}) => (
  <>
    {status}
    <div
      className={cn(
        "flex items-center gap-3 rounded-lg border px-3 py-2.5",
        dropping,
      )}
      {...dropTarget}
    >
      <Symbol filled>{names.symbol}</Symbol>
      <div className="min-w-0 flex-auto">
        <FileName>{name}</FileName>
        <div className="text-xs text-muted-foreground">{text.reading}</div>
      </div>
      <LoaderCircleIcon
        className="size-4 flex-none animate-spin text-muted-foreground"
        aria-hidden="true"
      />
      <Button
        variant="ghost"
        size="icon-sm"
        aria-label={plainSubscripts(`${text.cancel} ${names.symbol}`)}
        onClick={onRemove}
      >
        <XIcon aria-hidden="true" />
      </Button>
    </div>
  </>
);

const ChoosingSlot = ({
  quantity,
  choice,
  readAs,
  names,
  status,
  firstSelect,
  upload,
  keepFocusIf,
  onRemove,
}: {
  quantity: Quantity;
  choice: ChoiceState;
  readAs: LoadedQuantity;
  names: Names;
  status: ReactNode;
  firstSelect: RefObject<HTMLButtonElement | null>;
  upload: Upload;
  keepFocusIf: (changing: boolean) => void;
  onRemove: () => void;
}) => (
  <div className="flex flex-col gap-1.5">
    {status}
    <div
      className="flex flex-col gap-2.5 rounded-lg border px-3 py-2.5"
      data-file-slot={quantity}
    >
      <div className="flex items-center gap-3">
        <Symbol filled={false}>{names.symbol}</Symbol>
        <div className="min-w-0 flex-auto">
          <FileName>{choice.name}</FileName>
          <div className="text-xs text-muted-foreground">
            {text.tableSize(choice.rows, choice.columns)}
          </div>
        </div>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={text.removeFileOf(names.title)}
          onClick={onRemove}
        >
          <XIcon aria-hidden="true" />
        </Button>
      </div>
      <SlotColumns
        expected={readAs}
        choice={choice}
        firstSelect={firstSelect}
        // A choice that reads the file may take this card away, so focus comes back.
        onRole={(column, role) => {
          keepFocusIf(upload.chooseRole(column, role));
        }}
        onUnit={(column, unit) => {
          keepFocusIf(upload.chooseColumnUnit(column, unit));
        }}
        onRetry={() => {
          keepFocusIf(upload.retryChoice());
        }}
      />
    </div>
  </div>
);

const EmptySlot = ({
  quantity,
  state,
  readAs,
  names,
  status,
  input,
  onReadAs,
  handlers,
}: {
  quantity: Quantity;
  state: UploadState;
  readAs: LoadedQuantity;
  names: Names;
  status: ReactNode;
  input: RefObject<HTMLInputElement | null>;
  onReadAs: (value: LoadedQuantity) => void;
  handlers: { onFile: (file: File) => void; onSeveralFiles: () => void };
}) => (
  <div className="flex flex-col gap-1.5">
    {status}
    <DropArea
      tall
      slotId={quantity}
      icon={<Symbol filled={false}>{names.symbol}</Symbol>}
      title={names.title}
      inputRef={input}
      footer={
        quantity === "resistivity" ? (
          <ReadAs value={readAs} onChange={onReadAs} />
        ) : undefined
      }
      {...handlers}
    />
    {state.status === "failed" && (
      <FailureAlert name={state.name} messages={state.errors} />
    )}
  </div>
);

const announcementOf = (
  quantity: Quantity,
  state: UploadState,
  data: SessionData | undefined,
  title: string,
): string =>
  slotAnnouncement({
    state,
    data,
    title,
    texts: {
      reading: text.reading,
      noHeaderQuestion: text.noHeaderQuestion,
      loaded: (entry) => `${dataName(entry)}, ${fileSummary(quantity, entry)}`,
    },
  });

/**
 * A loaded file's header can say otherwise than the switch did, so the next file is read as what
 * the card shows, not as a switch that is hidden while a file is loaded.
 */
const useReadAs = (quantity: Quantity, data: SessionData | undefined) => {
  const [readAs, setReadAs] = useState<LoadedQuantity>(quantity);
  const shown = data === undefined ? null : loadedAs(quantity, data);

  if (shown !== null && shown !== readAs) {
    setReadAs(shown);
  }

  return [readAs, setReadAs] as const;
};

const useSlotStore = (quantity: Quantity) => {
  const confirmUnit = useSessionStore((state) => state.confirmUnit);
  const flipSign = useSessionStore((state) => state.flipSign);

  return {
    onFlip: () => {
      flipSign(quantity);
    },
    onConfirm: () => {
      confirmUnit(quantity);
    },
  };
};

const useSlotDrop = ({
  quantity,
  upload,
  keepFocusIf,
}: {
  quantity: Quantity;
  upload: Upload;
  keepFocusIf: (changing: boolean) => void;
}) => {
  const handlers = {
    onFile: (file: File) => {
      keepFocusIf(true);
      void upload.upload(file);
    },
    onSeveralFiles: () => {
      upload.fail(text.oneFile);
    },
  };
  const { dragging, dropTarget: drop } = useFileDrop(handlers);

  return {
    handlers,
    onRemove: () => {
      keepFocusIf(true);
      upload.remove();
    },
    dropTarget: { "data-file-slot": quantity, ...drop },
    dropping: dragging && "border-ring bg-muted",
  };
};

export const FileSlot = ({ quantity }: { quantity: Quantity }) => {
  const data = useSessionStore((state) => state.data[quantity]);
  const store = useSlotStore(quantity);
  const signConflict = useSessionStore((state) =>
    hallSignConflictOf(state, quantity),
  );
  const [readAs, setReadAs] = useReadAs(quantity, data);
  const names =
    SHARED_STRINGS.data.quantities[
      data === undefined ? readAs : loadedAs(quantity, data)
    ];
  const upload = useFileUpload(quantity, readAs);
  const { state } = upload;
  const focus = useSlotFocus(state, data);
  const { keepFocusIf } = focus;
  const actions = { store, ...useSlotDrop({ quantity, upload, keepFocusIf }) };
  const { handlers, onRemove, dropTarget, dropping } = actions;
  const status = (
    <div role="status" className="sr-only">
      {announcementOf(quantity, state, data, names.title)}
    </div>
  );
  const common = { quantity, names, status, dropTarget, dropping, onRemove };

  if (state.status === "loading") {
    return <LoadingSlot name={state.name} {...common} />;
  }

  if (state.status === "choose") {
    return (
      <ChoosingSlot
        choice={state}
        readAs={readAs}
        firstSelect={focus.firstSelect}
        upload={upload}
        keepFocusIf={keepFocusIf}
        {...common}
      />
    );
  }

  if (data !== undefined) {
    return (
      <LoadedSlot
        data={data}
        roles={cardRoles(quantity, data)}
        state={state}
        signConflict={signConflict}
        rereading={focus.rereading}
        removeButton={focus.removeButton}
        unitSelects={focus.unitSelects}
        {...common}
        onUnit={(role, unit) => {
          focus.focusUnitAfter(role);
          void upload.changeUnit(role, unit);
        }}
        {...actions.store}
      />
    );
  }

  return (
    <EmptySlot
      state={state}
      readAs={readAs}
      input={focus.input}
      {...common}
      onReadAs={setReadAs}
      handlers={handlers}
    />
  );
};
