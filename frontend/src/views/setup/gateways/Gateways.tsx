import { useState } from "react";
import type { Gateway, GatewayPreset } from "@/api/contract";
import { useDeleteGateway, useGateways, usePresets, useRefreshGateway } from "@/api/setup";
import { Address } from "@/components/Address";
import { Button, TextButton } from "@/components/Button";
import { Confirm, Dialog } from "@/components/Dialog";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { Problem, Said } from "@/components/Said";
import { When } from "@/components/When";
import { privacyWords } from "@/lib/models";
import { count } from "@/lib/time";
import { OwnersOnly } from "../OwnersOnly";
import styles from "../Setup.module.css";
import { Connected } from "./Connected";
import { GatewayForm } from "./GatewayForm";
import { Renewal, signInWords } from "./Renewal";
import { wantsNames } from "./trial";
import { TryModel } from "./TryModel";

export function Gateways() {
  const gateways = useGateways();
  const [adding, setAdding] = useState(false);
  return (
    <OwnersOnly>
      <p className={styles.lead}>
        Dobby has no models of its own. It reaches them with your key at the company that makes them, through a gateway to
        many of them, or on a server that you run.
      </p>
      <Section title="Gateways" aside={<Button size="lesser" look={gateways.data?.length === 0 ? "ink" : "plain"} onClick={() => setAdding(true)}>Add a gateway</Button>}>
        <Loaded query={gateways} reading="Reading your gateways">
          {(all) =>
            all.length === 0 ? (
              <p className={styles.none}>None yet. Without one, Dobby cannot work on anything.</p>
            ) : (
              <ul className={styles.gateways}>
                {all.map((gateway) => (
                  <Row key={gateway.id} gateway={gateway} />
                ))}
              </ul>
            )
          }
        </Loaded>
      </Section>
      <Adding open={adding} onClose={() => setAdding(false)} />
    </OwnersOnly>
  );
}

/** The form, and in its place what the test found once the gateway has answered. */
function Adding({ open, onClose }: { open: boolean; onClose: () => void }) {
  const presets = usePresets();
  const [connected, setConnected] = useState<Gateway | null>(null);
  const close = () => {
    setConnected(null);
    onClose();
  };
  return (
    <Dialog open={open} onClose={close} title={connected ? `${connected.name} is connected` : "Add a gateway"}>
      <Loaded query={presets} reading="Reading what Dobby knows about gateways">
        {(known) =>
          connected ? (
            <Connected gateway={connected} preset={presetOf(connected, known)} onDone={close} />
          ) : (
            <GatewayForm presets={known.filter((each) => each.key !== "demo")} onConnected={setConnected} />
          )
        }
      </Loaded>
    </Dialog>
  );
}

const presetOf = (gateway: Gateway, presets: readonly GatewayPreset[]) => presets.find((each) => each.key === gateway.preset);

function Row({ gateway }: { gateway: Gateway }) {
  const refresh = useRefreshGateway();
  const remove = useDeleteGateway();
  const presets = usePresets();
  const [open, setOpen] = useState<"change" | "remove" | "models" | null>(null);
  const close = () => setOpen(null);
  const preset = presetOf(gateway, presets.data ?? []);
  return (
    <li data-gateway={gateway.id}>
      <div>
        <h3>{gateway.name}</h3>
        <p className={`quiet ${styles.address}`}><Address>{gateway.base_url}</Address></p>
      </div>
      <div className={styles.lines}>
        <Status gateway={gateway} />
        {refresh.isPending ? (
          <Said>Testing it. This can take a minute.</Said>
        ) : (
          <TextButton onClick={() => refresh.mutate(gateway.id)}>Test it again</TextButton>
        )}
        {wantsNames(gateway, preset) && <TextButton onClick={() => setOpen("models")}>Add a model by name</TextButton>}
        {refresh.error && <Problem error={refresh.error} />}
      </div>
      <p>{gateway.is_demo ? "Nothing leaves this computer." : privacyWords(gateway)}</p>
      <div className={styles.key}>
        <p>{signInWords(gateway)}</p>
        {gateway.sign_in.renews && <p className="quiet small"><Renewal gateway={gateway} brief={gateway.sign_in.detail === gateway.status_detail} /></p>}
        {gateway.sign_in.warning && <p className="small"><strong>{gateway.sign_in.warning}</strong></p>}
      </div>
      <div className={styles.verbs}>
        {!gateway.is_demo && (
          <Button size="lesser" aria-label={`Change ${gateway.name}`} onClick={() => setOpen("change")}>
            Change
          </Button>
        )}
        <TextButton aria-label={`Remove ${gateway.name}`} onClick={() => setOpen("remove")}>
          Remove
        </TextButton>
      </div>
      <Dialog open={open === "change"} onClose={close} title={`Change ${gateway.name}`}>
        <Loaded query={presets} reading="Reading what Dobby knows about gateways">
          {(known) => <GatewayForm presets={known} gateway={gateway} onConnected={close} />}
        </Loaded>
      </Dialog>
      <Dialog open={open === "models"} onClose={close} title={`Add a model of ${gateway.name}`}>
        <TryModel gateway={gateway} preset={preset} />
      </Dialog>
      <Confirm
        open={open === "remove"}
        onClose={close}
        title={`Remove ${gateway.name}?`}
        action="Remove it and its key"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => remove.mutate(gateway.id, { onSuccess: close })}
      >
        <p>
          {gateway.model_count > 0 ? `Its ${count(gateway.model_count, "model")} can no longer be used. ` : ""}
          Jobs that use one of them stop and ask for another.
        </p>
      </Confirm>
    </li>
  );
}

function Status({ gateway }: { gateway: Gateway }) {
  if (gateway.is_demo) return <p><strong>Demonstration.</strong> The answers are written in advance and are not real.</p>;
  if (gateway.status === "ok") {
    return (
      <p>
        <strong>Working.</strong> {count(gateway.model_count, "model")}
        {gateway.refreshed_at && (
          <>
            , listed <When at={gateway.refreshed_at} as="afterVerb" />
          </>
        )}
        . {gateway.status_detail}
      </p>
    );
  }
  if (gateway.status === "untested") return <p><strong>Not tested yet.</strong> {gateway.status_detail}</p>;
  return (
    <p>
      <strong>Not working.</strong> {gateway.status_detail}
    </p>
  );
}
