import { FIT_MODEL_STRINGS } from "@entities/fit-model";
import { SESSION_STRINGS, type SessionFile } from "@entities/session";
import { formatNumber } from "@shared/lib/numbers";
import { Button } from "@shared/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@shared/ui/dialog";
import { Input } from "@shared/ui/input";

import { type HallMassConvention } from "../lib/legacy-dpb";
import { useMigrationForm } from "../model/use-migration-form";

const text = FIT_MODEL_STRINGS.explicitDpb;

const HallMassNote = ({
  hallMass,
  savedN1,
  convention,
  busy,
  onConvention,
}: {
  hallMass: number;
  savedN1: number;
  convention: HallMassConvention | "";
  busy: boolean;
  onConvention: (convention: HallMassConvention | "") => void;
}) => (
  <>
    <p className="text-sm">
      {text.savedHallMass(formatNumber(hallMass), formatNumber(savedN1))}
    </p>
    {savedN1 !== 1 && (
      <label>
        {text.hallMassConvention}
        <select
          className="rounded-md border bg-background px-2 py-1"
          value={convention}
          disabled={busy}
          onChange={(event) =>
            onConvention(event.target.value as HallMassConvention | "")
          }
        >
          <option value="">{text.chooseHallMassConvention}</option>
          <option value="single_valley">{text.singleValleyMass}</option>
          <option value="all_valley">{text.allValleyMass}</option>
        </select>
      </label>
    )}
    <p className="text-sm text-muted-foreground">{text.hallMassHint}</p>
  </>
);

const NumberField = ({
  label,
  value,
  disabled,
  onChange,
}: {
  label: string;
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}) => (
  <label>
    {label}
    <Input
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value)}
    />
  </label>
);

const massText = (
  hallMass: number | undefined,
  massValue: number | null,
  typed: string,
): string => {
  if (hallMass === undefined) {
    return typed;
  }

  return massValue === null ? "" : formatNumber(massValue);
};

const MigrationActions = ({
  failed,
  busy,
  ready,
  onConfirm,
  onCancel,
}: {
  failed: boolean;
  busy: boolean;
  ready: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) => (
  <>
    {failed && (
      <p role="alert" className="text-sm text-destructive">
        {text.migrationFailed}
      </p>
    )}
    <Button disabled={busy || !ready} onClick={onConfirm}>
      {text.confirm}
    </Button>
    <Button variant="outline" disabled={busy} onClick={onCancel}>
      {text.cancel}
    </Button>
  </>
);

const convertArguments = (
  inputs: { mass: number; band1: number; band2: number },
  hallMass: number | undefined,
  convention: HallMassConvention | "",
): [number, number, number, HallMassConvention | undefined] => [
  inputs.mass,
  inputs.band1,
  inputs.band2,
  hallMass !== undefined ? convention || undefined : undefined,
];

interface LegacyMigrationProps {
  session: SessionFile;
  busy: boolean;
  failed: boolean;
  onCancel: () => void;
  onConvert: (
    mass: number,
    band1: number,
    band2: number,
    hallMassConvention?: HallMassConvention,
  ) => Promise<void>;
}

export const LegacyMigration = ({
  session,
  busy,
  failed,
  onCancel,
  onConvert,
}: LegacyMigrationProps) => {
  const {
    hallMass,
    savedN1,
    convention,
    setConvention,
    mass,
    setMass,
    n1,
    setN1,
    n2,
    setN2,
    massValue,
    inputs,
  } = useMigrationForm(session);

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) {
          onCancel();
        }
      }}
    >
      <DialogContent closeLabel={text.cancel}>
        <DialogHeader>
          <DialogTitle>{text.migrationTitle}</DialogTitle>
          <DialogDescription>{text.migrationHint}</DialogDescription>
        </DialogHeader>
        {hallMass !== undefined && (
          <HallMassNote
            hallMass={hallMass}
            savedN1={savedN1}
            convention={convention}
            busy={busy}
            onConvention={setConvention}
          />
        )}
        <NumberField
          label={text.mass}
          value={massText(hallMass, massValue, mass)}
          disabled={busy || hallMass !== undefined}
          onChange={setMass}
        />
        <NumberField
          label={SESSION_STRINGS.fit.degeneracyOf(1)}
          value={n1}
          disabled={busy}
          onChange={setN1}
        />
        <NumberField
          label={SESSION_STRINGS.fit.degeneracyOf(2)}
          value={n2}
          disabled={busy}
          onChange={setN2}
        />
        <MigrationActions
          failed={failed}
          busy={busy}
          ready={inputs !== null}
          onConfirm={() => {
            if (inputs !== null) {
              void onConvert(...convertArguments(inputs, hallMass, convention));
            }
          }}
          onCancel={onCancel}
        />
      </DialogContent>
    </Dialog>
  );
};
