import { useGateways } from "@/api/setup";
import { Section } from "@/components/Page";
import { Renewal, signInWords } from "../gateways/Renewal";
import setup from "../Setup.module.css";
import styles from "./System.module.css";

/** Gateways that take tokens stop working within the hour when Dobby gets no new ones. */
export function SigningIn() {
  const renewing = (useGateways().data ?? []).filter((each) => each.sign_in.renews);
  if (renewing.length === 0) return null;
  return (
    <Section title="Signing in to gateways">
      <dl className={styles.parts}>
        {renewing.map((each) => (
          <div key={each.id}>
            <dt>{each.name}</dt>
            <dd>
              {signInWords(each)}. <Renewal gateway={each} />
              {each.sign_in.warning && <strong> {each.sign_in.warning}</strong>}
            </dd>
          </div>
        ))}
      </dl>
      <p className={`quiet ${setup.note}`}>The web page and the worker each get tokens of their own. They are kept in memory only.</p>
    </Section>
  );
}
