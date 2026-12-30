import { useState } from "react";
import type { Gateway } from "@/api/contract";
import { useGateways, usePresets } from "@/api/setup";
import { TextButton } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import styles from "./Provider.module.css";
import { wantsNames } from "./trial";
import { TryModel } from "./TryModel";

/** For gateways that do not list what they have: a way to add a model beside the list of all models. */
export function NameModels() {
  const presets = usePresets().data ?? [];
  const wanting = (useGateways().data ?? []).filter((each) => wantsNames(each, presets.find(({ key }) => key === each.preset)));
  const [open, setOpen] = useState<Gateway | null>(null);
  if (wanting.length === 0) return null;
  return (
    <p className={styles.others}>
      {wanting.map((each) => (
        <TextButton key={each.id} onClick={() => setOpen(each)}>
          Add a model of {each.name} by name
        </TextButton>
      ))}
      <Dialog open={open !== null} onClose={() => setOpen(null)} title={open ? `Add a model of ${open.name}` : ""}>
        {open && <TryModel gateway={open} preset={presets.find(({ key }) => key === open.preset)} />}
      </Dialog>
    </p>
  );
}
