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
import { list } from "@/lib/words";
import { Steps } from "../setup/gateways/Steps";
import { stepsOf } from "../setup/gateways/trial";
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

const answers = (gateway: Gateway) => !gateway.is_demo && gateway.status === "ok";

function FirstRun() {
  const presets = usePresets();
  return (
    <Loaded query={useGateways()} reading="Reading what is set up">
      {(gateways) => (
        <>
          <PageHead title="Connect a model to work with">
            <p className={styles.lead}>
              Dobby works with language models that somebody else runs, or that run on your own machine. You choose which. A key from
              the company that makes them is enough, and you can change it later under Setup.
            </p>
          </PageHead>
          <div className={styles.columns}>
            <Loaded query={presets} reading="Reading the services">
              {(known) => (
                <>
                  <Sequence gateways={gateways} presets={known.filter(({ key }) => key !== "demo")} />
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

function Sequence({ gateways, presets }: { gateways: readonly Gateway[]; presets: readonly GatewayPreset[] }) {
  const [adding, setAdding] = useState(false);
  const [justConnected, setJustConnected] = useState(false);
  const connected = gateways.filter(answers);
  if (connected.length > 0 && !adding) {
    return (
      <Sheet className={styles.sheet}>
        {connected.map((each, index) => (
          <Step key={each.id} title={`${each.name} is connected`} takesFocus={justConnected && index === connected.length - 1}>
            <Steps steps={testOf(each)} />
          </Step>
        ))}
        <PickModel gateways={connected} presets={presets} />
        <p className={styles.another}>
          <TextButton onClick={() => setAdding(true)}>Connect another service beside {connected.length > 1 ? "them" : "it"}</TextButton>
          <span className="quiet small"> A model of another maker is a stricter judge of the work.</span>
        </p>
      </Sheet>
    );
  }
  // One that did not answer is stored all the same. It is corrected in place, not added twice.
  const stored = gateways.findLast((each) => !each.is_demo && !answers(each));
  return (
    <Sheet className={styles.sheet}>
      <ConnectForm
        presets={presets}
        stored={stored}
        onConnected={() => {
          setAdding(false);
          setJustConnected(true);
        }}
      />
      {connected.length > 0 && (
        <p className={styles.another}>
          <TextButton onClick={() => setAdding(false)}>Go on without another service</TextButton>
        </p>
      )}
    </Sheet>
  );
}

const testOf = (gateway: Gateway) => {
  const steps = stepsOf(gateway);
  return steps.length > 0 ? steps : [{ works: true, words: "Its address and key are stored. A question to a model will show whether they work." }];
};
