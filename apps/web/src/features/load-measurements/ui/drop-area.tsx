import { UploadIcon } from "lucide-react";
import {
  type ChangeEvent,
  type DragEvent,
  type ReactNode,
  type Ref,
  useState,
} from "react";

import { MEASUREMENT_STRINGS } from "@entities/measurement";
import { ACCEPTED_EXTENSIONS } from "@shared/lib/read-file";
import { cn } from "@shared/lib/utils";

export interface FileDropHandlers {
  onFile: (file: File) => void;
  onSeveralFiles: () => void;
}

export const useFileDrop = ({ onFile, onSeveralFiles }: FileDropHandlers) => {
  const [dragging, setDragging] = useState(false);

  return {
    dragging,
    dropTarget: {
      onDragOver: (event: DragEvent) => {
        if (event.dataTransfer.types.includes("Files")) {
          event.preventDefault();
          setDragging(true);
        }
      },
      onDragLeave: () => {
        setDragging(false);
      },
      onDrop: (event: DragEvent) => {
        event.preventDefault();
        setDragging(false);
        const { files } = event.dataTransfer;
        const [file] = files;

        if (files.length > 1) {
          onSeveralFiles();
        } else if (file !== undefined) {
          onFile(file);
        }
      },
    },
  };
};

interface DropAreaParts {
  slotId: string;
  frame: string;
  dropTarget: ReturnType<typeof useFileDrop>["dropTarget"];
  icon: ReactNode;
  title: string;
  footer: ReactNode | undefined;
  input: ReactNode;
}

const TallDropArea = ({
  slotId,
  frame,
  dropTarget,
  icon,
  title,
  footer,
  input,
}: DropAreaParts) => (
  <div
    data-file-slot={slotId}
    className={cn(frame, "relative flex min-h-[132px] flex-col p-2.5")}
    {...dropTarget}
  >
    {/* The whole slot opens the file picker, but for a control in its foot. */}
    <label className="flex flex-1 cursor-pointer flex-col justify-between gap-2">
      <span className="flex items-center gap-2">
        {icon}
        <span className="min-w-0 text-[13px] font-semibold">{title}</span>
      </span>
      <span
        className={cn(
          "flex items-center gap-1.5 self-end text-xs text-muted-foreground",
          footer !== undefined && "pb-0.5",
        )}
      >
        <UploadIcon className="size-3.5" aria-hidden="true" />
        {MEASUREMENT_STRINGS.data.dropHint}
      </span>
      {input}
    </label>
    {footer !== undefined && (
      <div className="absolute bottom-2.5 left-2.5">{footer}</div>
    )}
  </div>
);

const WideDropArea = ({
  slotId,
  frame,
  dropTarget,
  icon,
  title,
  footer,
  input,
}: DropAreaParts) => (
  <div data-file-slot={slotId} className={frame} {...dropTarget}>
    <label className="relative flex cursor-pointer items-center gap-3 px-3 py-2.5">
      {icon}
      <div className="min-w-0 flex-auto">
        <div className="text-[13px] font-medium">{title}</div>
        <div className="text-xs text-muted-foreground">
          {MEASUREMENT_STRINGS.data.dropHint}
        </div>
      </div>
      <UploadIcon
        className="size-4 flex-none text-muted-foreground"
        aria-hidden="true"
      />
      {input}
    </label>
    {footer !== undefined && (
      <div className="border-t border-dashed border-[var(--color-zinc-300)] px-3 py-2">
        {footer}
      </div>
    )}
  </div>
);

/**
 * A `footer` sits below the picker's part, so a control there neither opens it nor shifts the slot.
 */
export const DropArea = ({
  icon,
  title,
  inputRef,
  slotId,
  footer,
  tall = false,
  ...handlers
}: FileDropHandlers & {
  icon: ReactNode;
  title: string;
  inputRef?: Ref<HTMLInputElement>;
  slotId: string;
  footer?: ReactNode;
  tall?: boolean;
}) => {
  const { dragging, dropTarget } = useFileDrop(handlers);
  const onChoose = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    // So that choosing the same file again, perhaps after editing it, reads it again.
    event.target.value = "";

    if (file !== undefined) {
      handlers.onFile(file);
    }
  };
  const input = (
    <input
      ref={inputRef}
      type="file"
      accept={ACCEPTED_EXTENSIONS.join(",")}
      className="sr-only"
      onChange={onChoose}
    />
  );
  const frame = cn(
    "rounded-lg border border-dashed border-[var(--color-zinc-300)] bg-[var(--color-zinc-50)] has-[input[type=file]:focus-visible]:outline-2 has-[input[type=file]:focus-visible]:outline-offset-2 has-[input[type=file]:focus-visible]:outline-ring",
    dragging && "border-ring bg-muted",
  );

  const parts = { slotId, frame, dropTarget, icon, title, footer, input };

  return tall ? <TallDropArea {...parts} /> : <WideDropArea {...parts} />;
};
