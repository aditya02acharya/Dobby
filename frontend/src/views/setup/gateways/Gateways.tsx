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
import { OwnersOnly, useIsOwner } from "../OwnersOnly";
import styles from "../Setup.module.css";
import { Connected } from "./Connected";
import { GatewayForm } from "./GatewayForm";
import { Renewal } from "./Renewal";
import { wantsNames } from "./trial";
import { TryModel } from "./TryModel";

export function Gateways() {
  const gateways = useGateways();
  const owner = useIsOwner();
  const [adding, setAdding] = useState(false);
  return (
    <OwnersOnly>
      <Section
        title="Gateways"
        aside={
          owner && (
            <Button size="lesser" look={gateways.data?.length === 0 ? "ink" : "plain"} onClick={() => setAdding(true)}>
              Add a gateway
            </Button>
          )
        }
      >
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

/** Its name and whether it works. Everything else about it is behind *Change*, except for trouble. */
function Row({ gateway }: { gateway: Gateway }) {
  const refresh = useRefreshGateway();
  const remove = useDeleteGateway();
  const presets = usePresets();
  const owner = useIsOwner();
  const [open, setOpen] = useState<"change" | "remove" | "models" | null>(null);
  const close = () => setOpen(null);
  const preset = presetOf(gateway, presets.data ?? []);
  const test = refresh.isPending ? (
    <Said>Testing it. This can take a minute.</Said>
  ) : (
    <TextButton onClick={() => refresh.mutate(gateway.id)}>Test it again</TextButton>
  );
  return (
    <li data-gateway={gateway.id}>
      <div>
        <h3>{gateway.name}</h3>
        <p className={`quiet ${styles.address}`}>
          <Address>{gateway.base_url}</Address>
        </p>
      </div>
      <div className={styles.lines}>
        <Status gateway={gateway} />
        {!gateway.is_demo && !gateway.no_training && <p>{privacyWords(gateway)}</p>}
        {gateway.sign_in.warning && (
          <p>
            <strong>{gateway.sign_in.warning}</strong>
          </p>
        )}
        {owner && gateway.status !== "ok" && !gateway.is_demo && test}
        {owner && wantsNames(gateway, preset) && <TextButton onClick={() => setOpen("models")}>Add a model by name</TextButton>}
        {refresh.error && open === null && <Problem error={refresh.error} />}
      </div>
      {owner && (
        <div className={styles.verbs}>
          {gateway.is_demo ? (
            <TextButton aria-label={`Remove ${gateway.name}`} onClick={() => setOpen("remove")}>
              Remove
            </TextButton>
          ) : (
            <Button size="lesser" aria-label={`Change ${gateway.name}`} onClick={() => setOpen("change")}>
              Change
            </Button>
          )}
        </div>
      )}
      <Dialog open={open === "change"} onClose={close} title={`Change ${gateway.name}`}>
        <Loaded query={presets} reading="Reading what Dobby knows about gateways">
          {(known) => <GatewayForm presets={known} gateway={gateway} onConnected={close} />}
        </Loaded>
        <div className={styles.facts}>
          <p>
            {count(gateway.model_count, "model")}
            {gateway.refreshed_at && (
              <>
                , listed <When at={gateway.refreshed_at} as="afterVerb" />
              </>
            )}
            . {gateway.no_training && privacyWords(gateway)}
          </p>
          {gateway.sign_in.renews && (
            <p>
              <Renewal gateway={gateway} brief={gateway.sign_in.detail === gateway.status_detail} />
            </p>
          )}
          <p className={styles.verbs}>
            {test}
            <TextButton onClick={() => setOpen("remove")}>Remove this gateway</TextButton>
          </p>
          {refresh.error && <Problem error={refresh.error} />}
        </div>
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
  if (gateway.is_demo) {
    return (
      <p>
        <strong>Demonstration.</strong> The answers are written in advance and are not real.
      </p>
    );
  }
  if (gateway.status === "ok") return <p>Working. {gateway.status_detail}</p>;
  return (
    <p>
      <strong>{gateway.status === "untested" ? "Not tested yet." : "Not working."}</strong> {gateway.status_detail}
    </p>
  );
}
