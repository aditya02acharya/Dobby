import { useState } from "react";
import type { Connection } from "@/api/contract";
import { useAddConnection, useConnections, useDeleteConnection, useRefreshConnection } from "@/api/setup";
import { Address } from "@/components/Address";
import { Button, TextButton } from "@/components/Button";
import { Confirm, Dialog } from "@/components/Dialog";
import { TextField } from "@/components/Field";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { Problem, Said } from "@/components/Said";
import { OwnersOnly, useIsOwner } from "../OwnersOnly";
import setup from "../Setup.module.css";
import styles from "./Connections.module.css";
import type { ToolState } from "./ToolReview";
import { stateOf, ToolReview } from "./ToolReview";

export function Connections() {
  const connections = useConnections();
  const [adding, setAdding] = useState(false);
  const owner = useIsOwner();
  const add = owner && (
    <Button size="lesser" onClick={() => setAdding(true)}>
      Connect a system
    </Button>
  );
  return (
    <OwnersOnly>
      <Loaded query={connections} reading="Reading what is connected">
        {(all) =>
          all.length === 0 ? (
            <Section title="Nothing is connected">
              <p className={setup.none}>
                Dobby can work with other systems through an MCP server. It uses a tool only after an owner has read what it does, and stops
                when the tool changes.
              </p>
              {add}
            </Section>
          ) : (
            <>
              {all.map((connection) => (
                <System key={connection.id} connection={connection} />
              ))}
              {owner && <p className={styles.another}>{add}</p>}
            </>
          )
        }
      </Loaded>
      <Dialog open={adding} onClose={() => setAdding(false)} title="Connect a system">
        <ConnectionForm onDone={() => setAdding(false)} />
      </Dialog>
    </OwnersOnly>
  );
}

const groups: { state: ToolState; title: string }[] = [
  { state: "changed", title: "Changed since it was accepted, so Dobby stopped using it" },
  { state: "new", title: "Waiting for you to read them" },
  { state: "accepted", title: "In use" },
];

function System({ connection }: { connection: Connection }) {
  const refresh = useRefreshConnection();
  const remove = useDeleteConnection();
  const owner = useIsOwner();
  const [removing, setRemoving] = useState(false);
  return (
    <Section
      title={connection.name}
      aside={
        owner && (
          <span className={setup.verbs}>
            <TextButton aria-label={`Ask it again: ${connection.name}`} onClick={() => refresh.mutate(connection.id)}>
              Ask it again
            </TextButton>
            <TextButton aria-label={`Disconnect ${connection.name}`} onClick={() => setRemoving(true)}>
              Disconnect
            </TextButton>
          </span>
        )
      }
    >
      {connection.status !== "ok" && (
        <p className={styles.status}>
          <strong>Not working.</strong> {connection.status_detail} It is at{" "}
          <span className={setup.address}>
            <Address>{connection.url}</Address>
          </span>
        </p>
      )}
      {refresh.isPending && <Said>Asking it for its tools</Said>}
      {refresh.error && <Problem error={refresh.error} />}
      {groups.map(({ state, title }) => {
        const tools = connection.tools.filter((tool) => stateOf(tool) === state);
        return (
          tools.length > 0 && (
            <div key={state} className={styles.group}>
              <h3>{title}</h3>
              <ul>
                {tools.map((tool) => (
                  <ToolReview key={tool.name} connection={connection.id} tool={tool} />
                ))}
              </ul>
            </div>
          )
        );
      })}
      <Confirm
        open={removing}
        onClose={() => setRemoving(false)}
        title={`Disconnect ${connection.name}?`}
        action="Disconnect it"
        busy={remove.isPending}
        error={remove.error}
        onConfirm={() => remove.mutate(connection.id, { onSuccess: () => setRemoving(false) })}
      >
        <p>Dobby can no longer use its tools, and its token is deleted. If you connect it again, you read its tools again.</p>
      </Confirm>
    </Section>
  );
}

function ConnectionForm({ onDone }: { onDone: () => void }) {
  const add = useAddConnection();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [token, setToken] = useState("");
  const [tried, setTried] = useState(false);
  const problems = {
    name: name.trim() === "" ? "Give it a name, so that you know it in approvals." : null,
    url: /^https?:\/\/\S+$/.test(url.trim()) ? null : "Paste its address, beginning with https://.",
  };
  return (
    <form
      className={setup.form}
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        setTried(true);
        if (add.isPending || problems.name || problems.url) return;
        add.mutate({ name: name.trim(), url: url.trim(), token: token === "" ? null : token }, { onSuccess: onDone });
      }}
    >
      <TextField label="Name" value={name} onChange={(event) => setName(event.target.value)} problem={tried ? problems.name : null} />
      <TextField
        label="Address"
        hint="Of its MCP server"
        inputMode="url"
        spellCheck={false}
        value={url}
        onChange={(event) => setUrl(event.target.value)}
        problem={tried ? problems.url : null}
      />
      <TextField
        label="Token"
        type="password"
        autoComplete="off"
        value={token}
        onChange={(event) => setToken(event.target.value)}
        hint="Leave this empty if it asks for none. It is stored encrypted, and never shown again. Give it no more rights than this work needs."
      />
      {add.error && <Problem error={add.error} />}
      <Button type="submit" look="ink" busy={add.isPending}>
        {add.isPending ? "Asking it for its tools" : "Connect it"}
      </Button>
    </form>
  );
}
