import { CSPProvider } from "@base-ui/react/csp-provider";
import type { ReactNode } from "react";
import { useState } from "react";
import { createRoot } from "react-dom/client";
import type { CheckStatus, LimitsInput } from "@/api/contract";
import { pictureUrl } from "@/api/deliverables";
import { Button, TextButton } from "@/components/Button";
import { Confirm } from "@/components/Dialog";
import { Choices, SelectField, TextArea, TextField, Tick } from "@/components/Field";
import { Hatching, MoneyGauge, TimeGauge } from "@/components/Gauge";
import { Leader } from "@/components/Leader";
import { LimitsSentence } from "@/components/LimitsSentence";
import { Manuscript } from "@/components/Manuscript";
import { Page, PageHead, Section } from "@/components/Page";
import { Panel, PanelBar } from "@/components/Panel";
import { Patch, PatchStrip, RequirementStrip } from "@/components/Patches";
import { Popover } from "@/components/Popover";
import { RegistrationMark } from "@/components/RegistrationMark";
import { Problem, Said } from "@/components/Said";
import { Sheet } from "@/components/Sheet";
import { Stamp, StampButton } from "@/components/Stamp";
import { Tabs } from "@/components/Tabs";
import { CHECK_STATUSES, checkWord } from "@/lib/checks";
import { passageWords } from "@/lib/evidence";
import "@/styles/index.css";
import { defaultLimits, passage } from "./build.ts";
import { jobs } from "./jobs/index.ts";
import { depot } from "./jobs/depot.ts";
import { partial } from "./jobs/finished.ts";
import styles from "./specimen.module.css";

// Every mark and control in every state on one page, to look at and to test. Development only.

const report = partial.contents[0]!;
const paper = depot.contents.find((each) => each.deliverable_id === "del_paper" && each.version === 6)!;

function Specimen() {
  const [claim, setClaim] = useState<number | null>(3);
  const [limits, setLimits] = useState<LimitsInput>({ budget_usd: "8.00" });
  const [tab, setTab] = useState("paper");
  const [asking, setAsking] = useState(false);
  const [verdict, setVerdict] = useState<"yes" | "no" | null>(null);
  const [panel, setPanel] = useState<"margin" | null>(null);
  return (
    <Page>
      <PageHead title="Specimen">Every mark and control, in every state.</PageHead>

      <Section title="Stamps">
        <Row>
          {jobs.map(({ detail }) => (
            <Stamp key={detail.id} job={detail} />
          ))}
        </Row>
        <Row>
          <Popover trigger={<StampButton job={depot.detail} />} title="Not finished">
            <PatchStrip checks={depot.detail.checks} />
          </Popover>
          <Stamp job={depot.detail} size="small" />
        </Row>
      </Section>

      <Section title="Checks">
        <Row>
          {CHECK_STATUSES.map((status: CheckStatus) => (
            <span key={status} className={styles.pair}>
              <Patch status={status} /> {checkWord(status)}
            </span>
          ))}
        </Row>
        <Row>
          <PatchStrip checks={depot.detail.checks} />
          <RequirementStrip met={3} total={7} failedChecks={1} />
        </Row>
      </Section>

      <Section title="Registration marks">
        <ul className={styles.marks}>
          {[
            passage(1, "a"),
            passage(1, "b", { support: "not_judged" }),
            passage(1, "c", { support: "partial" }),
            passage(1, "d", { support: "overstated" }),
            passage(1, "e", { located: "near" }),
            passage(1, "f", { located: "not_found", support: "not_judged" }),
          ].map((each) => (
            <li key={each.id}>
              <RegistrationMark passage={each} /> {passageWords(each)}
            </li>
          ))}
          <li>
            <RegistrationMark calculation="agrees" /> The calculation was done again and agrees
          </li>
        </ul>
      </Section>

      <Section title="Money and time">
        <Row>
          <MoneyGauge spend={depot.detail.spend} />
          <TimeGauge time={depot.detail.time} />
          <span className={styles.pair}>
            <Hatching /> Work has stopped until you decide
          </span>
        </Row>
      </Section>

      <Section title="A sheet">
        <div className={styles.sheet}>
          <Sheet className={styles.paper}>
            <Manuscript
              text={paper.text ?? ""}
              marks={paper.marks}
              claims={depot.detail.claims}
              locked={depot.detail.deliverables[0]!.locked}
              currentClaim={claim}
              relatedClaims={new Set([4, 5])}
              onClaim={setClaim}
              headingLevel={3}
            />
            <Manuscript text={depot.drafting!.text} headingLevel={3} drafting />
          </Sheet>
          <svg width="120" height="120" aria-hidden="true">
            <Leader name="specimen" from={{ x: 0, y: 20 }} to={{ x: 118, y: 80 }} />
          </svg>
        </div>
      </Section>

      <Section title="Data and pictures">
        <Sheet className={styles.paper}>
          <Manuscript
            text={report.text ?? ""}
            marks={report.marks}
            claims={partial.detail.claims}
            onClaim={setClaim}
            headingLevel={3}
            pictureAddress={(name) => pictureUrl("job_timetable", "del_late", 2, name)}
          />
        </Sheet>
      </Section>

      <Section title="Exactly as sent">
        <div className={styles.crops}>
          <Sheet crop="proposed" className={styles.paper}>
            Proposed
          </Sheet>
          <Sheet crop="approved" className={styles.paper}>
            Approved
          </Sheet>
        </div>
      </Section>

      <Section title="Limits">
        <LimitsSentence value={limits} onChange={setLimits} defaults={defaultLimits} organisation={{ max_job_usd: "40.00", permissions: {} }} />
      </Section>

      <Section title="Controls">
        <Row>
          <Button look="ink">Send this email once</Button>
          <Button>Do not send</Button>
          <Button size="lesser">Pause</Button>
          <Button busy>Sending</Button>
          <TextButton onClick={() => setAsking(true)}>Delete this job</TextButton>
        </Row>
        <Confirm
          open={asking}
          onClose={() => setAsking(false)}
          onConfirm={() => setAsking(false)}
          title="Delete this job?"
          action="Delete this job and its files"
        >
          <p>Two versions and three files are deleted for good.</p>
        </Confirm>
        <div className={styles.fields}>
          <TextField label="Name" hint="As it appears to others" />
          <TextField label="Address" problem="Write an address that starts with https." defaultValue="ftp://" />
          <SelectField label="Role" value="a" options={[{ value: "a", label: "Approver" }]} onChange={() => undefined} />
          <TextArea label="What to change" />
          <Choices
            legend="Is this answer correct?"
            value={verdict}
            onChange={setVerdict}
            options={[
              { value: "yes", label: "Yes" },
              { value: "no", label: "No", hint: "Say what is wrong" },
            ]}
          />
          <Tick label="Learn from finished jobs" />
        </div>
        <Said>Confirmed. Clause 5 is now yours, not an assumption.</Said>
        <Problem error={new Error("The gateway refused the key. Check it and try again.")} onRetry={() => undefined} />
      </Section>

      <Section title="Tabs">
        <Tabs
          label="Deliverables"
          tabs={[
            { id: "paper", label: "Board paper" },
            { id: "book", label: "Workbook", mark: <Patch status="failed" /> },
          ]}
          current={tab}
          onChange={setTab}
        >
          {(bar, content) => (
            <>
              {bar}
              {content(<p>{tab === "paper" ? "The paper" : "The workbook"}</p>)}
            </>
          )}
        </Tabs>
      </Section>

      <Panel title="A margin" open={panel === "margin"} onClose={() => setPanel(null)}>
        <p>On a phone this covers the lower part of the sheet.</p>
      </Panel>
      <PanelBar label="Margins" items={[{ id: "margin", label: "Margin", note: "1 to confirm" }]} open={panel} onOpen={setPanel} />
    </Page>
  );
}

function Row({ children }: { children: ReactNode }) {
  return <div className={styles.row}>{children}</div>;
}

createRoot(document.getElementById("root")!).render(
  <CSPProvider disableStyleElements>
    <main>
      <Specimen />
    </main>
  </CSPProvider>,
);
