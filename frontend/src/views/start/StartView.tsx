import { Navigate } from "@tanstack/react-router";
import { useState } from "react";
import type { Gateway, GatewayPreset } from "@/api/contract";
import { useDesk } from "@/api/desk";
import { useSession } from "@/api/session";
import { useGateways, usePeople, usePresets } from "@/api/setup";
import { useTitle } from "@/app/title";
import { TextButton } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Page, PageHead } from "@/components/Page";
import { Sheet } from "@/components/Sheet";
import { count } from "@/lib/time";
import { list } from "@/lib/words";
import { ConnectForm } from "./ConnectForm";
import { Demonstration } from "./Demonstration";
import { PickModel } from "./PickModel";
import styles from "./StartView.module.css";
import { Step } from "./Step";

/** Shown until there is a model to work with. One page: a service, a key and a model. */
export function StartView() {
  useTitle("Set up Dobby");
  const me = useSession().data?.person;
  return (
    <Page wide>
      <Loaded query={useDesk()} reading="Reading what is set up">
        {(desk) => {
          if (desk.ready) return <Navigate to="/" replace />;
          return me?.role === "owner" ? <FirstRun /> : <AskAnOwner />;
        }}
      </Loaded>
    </Page>
  );
}

function AskAnOwner() {
  const owners = (usePeople().data ?? []).filter(({ role }) => role === "owner").map(({ name }) => name);
  return (
    <PageHead title="Dobby is not ready yet">
      <p>{`It has no model to work with. ${owners.length > 0 ? list(owners) : "An owner"} can connect one here.`}</p>
    </PageHead>
  );
}

const answers = (gateway: Gateway) => !gateway.is_demo && gateway.status === "ok" && gateway.model_count > 0;

function FirstRun() {
  const presets = usePresets();
  return (
    <Loaded query={useGateways()} reading="Reading what is set up">
      {(gateways) => (
        <>
          <PageHead title="Connect a model to work with">
            <p className={styles.lead}>
              Dobby works with language models that somebody else runs, or that run on your own machine. You choose which. It takes
              one key, and you can change it later under Setup.
            </p>
          </PageHead>
          <div className={styles.columns}>
            <Loaded query={presets} reading="Reading the services">
              {(known) => (
                <>
                  <Steps gateways={gateways} presets={known.filter(({ key }) => key !== "demo")} />
                  <Demonstration preset={known.find(({ key }) => key === "demo")} stored={gateways.find((each) => each.is_demo)} />
                </>
              )}
            </Loaded>
          </div>
        </>
      )}
    </Loaded>
  );
}

function Steps({ gateways, presets }: { gateways: readonly Gateway[]; presets: readonly GatewayPreset[] }) {
  const [changing, setChanging] = useState(false);
  const [justConnected, setJustConnected] = useState(false);
  const connected = gateways.find(answers);
  if (connected && !changing) {
    return (
      <Sheet className={styles.sheet}>
        <Step title={`${connected.name} is connected`} takesFocus={justConnected}>
          <p>
            {`It answered, and offers ${count(connected.model_count, "model")}.`}{" "}
            <TextButton onClick={() => setChanging(true)}>Use another service</TextButton>
          </p>
        </Step>
        <PickModel gateway={connected} />
      </Sheet>
    );
  }
  // One that did not answer is stored all the same. It is corrected in place, not added twice.
  const stored = connected ?? gateways.findLast((each) => !each.is_demo);
  return (
    <Sheet className={styles.sheet}>
      <ConnectForm presets={presets} stored={stored} onConnected={() => { setChanging(false); setJustConnected(true); }} />
    </Sheet>
  );
}
