import { getRouteApi, Link } from "@tanstack/react-router";
import type { Gateway, ModelInfo, Settings } from "@/api/contract";
import { useGateways, useModels, useSaveSettings, useSettings } from "@/api/setup";
import { Dialog } from "@/components/Dialog";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { Problem } from "@/components/Said";
import { count } from "@/lib/time";
import { useIsPhone } from "@/lib/useMediaQuery";
import { useSearchText } from "@/lib/useSearchText";
import { NameModels } from "../gateways/NameModels";
import { OwnersOnly, useIsOwner } from "../OwnersOnly";
import setup from "../Setup.module.css";
import { inOrder } from "./ability";
import { ModelEvidence } from "./ModelEvidence";
import styles from "./Models.module.css";
import { ModelTable } from "./ModelTable";
import { Roles } from "./Roles";

const route = getRouteApi("/shell/setup");

export function Models() {
  const settings = useSettings();
  const models = useModels();
  const gateways = useGateways();
  return (
    <Loaded query={settings} reading="Reading your settings">
      {(current) => (
        <Loaded query={models} reading="Reading the lists of your gateways">
          {(all) => <Listed settings={current} models={all} gateways={gateways.data ?? []} />}
        </Loaded>
      )}
    </Loaded>
  );
}

function Listed({ settings, models, gateways }: { settings: Settings; models: readonly ModelInfo[]; gateways: readonly Gateway[] }) {
  const { q = "", model: wanted } = route.useSearch();
  const navigate = route.useNavigate();
  const phone = useIsPhone();
  const owner = useIsOwner();
  const save = useSaveSettings();
  const [text, setText] = useSearchText(q, (words) => void navigate({ search: (old) => ({ ...old, q: words || undefined }), replace: true }));

  if (models.length === 0) {
    return (
      <OwnersOnly>
        <p className={setup.lead}>
          There are no models yet. They come from a gateway, so{" "}
          <Link to="/setup" search={{ part: "gateways" }}>
            add one
          </Link>{" "}
          or see why it does not answer.
        </p>
        <NameModels />
      </OwnersOnly>
    );
  }

  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const matching = inOrder(
    models.filter((each) => words.every((word) => `${each.name} ${each.ref} ${each.gateway_name}`.toLowerCase().includes(word))),
    settings,
  );
  const open = models.find((each) => each.ref === wanted);
  const show = (next: string | undefined) => void navigate({ search: (old) => ({ ...old, model: next }), replace: true });

  return (
    <>
      <OwnersOnly>
        <Roles settings={settings} models={models} gateways={gateways} onChange={(next) => save.mutate(next)} />
        {save.error && <Problem error={save.error} />}
      </OwnersOnly>
      <div className={styles.columns} data-open={open !== undefined || undefined}>
        <Section title="Models">
          <div className={styles.search}>
            <input
              type="search"
              aria-label="Search models"
              placeholder={`Search ${count(models.length, "model")} by name or gateway`}
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
          </div>
          {matching.length > 0 ? (
            <ModelTable key={q} models={matching} settings={settings} searching={words.length > 0} open={open?.ref ?? null} onOpen={show} />
          ) : (
            <p className={setup.none}>No model has this name.</p>
          )}
          {owner && <NameModels />}
        </Section>
        {open && !phone && (
          <aside className={styles.beside} aria-labelledby="open-model">
            <h2 id="open-model">{open.name}</h2>
            <ModelEvidence key={open.ref} model={open} settings={settings} />
          </aside>
        )}
      </div>
      <p className={setup.elsewhere}>
        <Link to="/setup" search={{ part: "record" }}>
          How well the jobs went
        </Link>
        <Link to="/setup" search={{ part: "prompts" }}>
          What the models are told
        </Link>
      </p>
      {phone && (
        <Dialog open={open !== undefined} onClose={() => show(undefined)} title={open?.name ?? ""}>
          {open && <ModelEvidence key={open.ref} model={open} settings={settings} />}
        </Dialog>
      )}
    </>
  );
}
