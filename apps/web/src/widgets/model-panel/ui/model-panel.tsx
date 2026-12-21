import { AlertCircleIcon } from "lucide-react";
import { memo, useEffect } from "react";

import {
  firstModel,
  FIT_MODEL_STRINGS,
  modelLabel,
  modelName,
  offersExplicitDpb,
  settingsFor,
} from "@entities/fit-model";
import { useModels, useSessionStore } from "@entities/session";
import { Alert, AlertDescription } from "@shared/ui/alert";
import { Badge } from "@shared/ui/badge";
import { Panel } from "@shared/ui/layout";
import { Tooltip, TooltipContent, TooltipTrigger } from "@shared/ui/tooltip";

import { ModelControls } from "./model-controls";

const { model: text } = FIT_MODEL_STRINGS;

const ModelBadge = ({
  label,
  name,
}: {
  label: string;
  name: string | null;
}) => {
  const badge = (
    <Badge
      variant="outline"
      tabIndex={name === null ? undefined : 0}
      className="rounded-full font-mono text-xs text-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
    >
      {label}
    </Badge>
  );

  if (name === null) {
    return badge;
  }

  return (
    <Tooltip>
      <TooltipTrigger asChild>{badge}</TooltipTrigger>
      <TooltipContent>{name}</TooltipContent>
    </Tooltip>
  );
};

/** The default model's controls, kept free while they load, so that nothing below them moves. */
const PENDING_HEIGHT_PX = 458;

/** Which fit can run comes from the API's model descriptions alone. */
const ModelPanelView = () => {
  const { data, isPending, isError } = useModels();
  const models = data?.models;
  const selected = useSessionStore((state) => state.selection.model);
  const selectedBands = useSessionStore((state) => state.selection.bands);
  const setSelection = useSessionStore((state) => state.setSelection);

  useEffect(() => {
    const model = models === undefined ? undefined : firstModel(models);

    if (selected === null && model !== undefined) {
      setSelection({
        model: model.id,
        ...(offersExplicitDpb(model)
          ? {
              parameterization: "explicit_fermi_v1" as const,
              bandConfiguration: "vb_cb" as const,
            }
          : {}),
        ...settingsFor(model),
        minTemperatureK: model.default_min_temperature_k,
        maxTemperatureK: model.default_max_temperature_k,
      });
    }
  }, [models, selected, setSelection]);

  return (
    <Panel
      title={text.title}
      action={
        selected !== null && (
          <ModelBadge
            label={modelLabel(selected, selectedBands)}
            name={modelName(selected, selectedBands)}
          />
        )
      }
    >
      {isPending && (
        <>
          <p role="status" className="mt-3 mb-0 text-xs text-muted-foreground">
            {text.loading}
          </p>
          <div aria-hidden="true" style={{ height: PENDING_HEIGHT_PX }} />
        </>
      )}
      {isError && (
        <div className="mt-3">
          <Alert variant="destructive">
            <AlertCircleIcon aria-hidden="true" />
            <AlertDescription>{text.loadFailed}</AlertDescription>
          </Alert>
        </div>
      )}
      {models !== undefined && <ModelControls models={models} />}
    </Panel>
  );
};

export const ModelPanel = memo(ModelPanelView);
