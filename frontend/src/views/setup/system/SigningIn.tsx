import { useGateways } from "@/api/setup";
import { Section } from "@/components/Page";
import { Renewal } from "../gateways/Renewal";
import styles from "./System.module.css";

/** Gateways that take tokens stop working within the hour when Dobby gets no new ones. Only trouble is said. */
export function SigningIn() {
  const troubled = (useGateways().data ?? []).filter(({ sign_in: { renews, renewal_works, warning } }) => renews && (renewal_works === false || warning));
  if (troubled.length === 0) return null;
  return (
    <Section title="Signing in to gateways">
      <dl className={styles.parts}>
        {troubled.map((each) => (
          <div key={each.id}>
            <dt>{each.name}</dt>
            <dd>
              {each.sign_in.renewal_works === false && <Renewal gateway={each} />}
              {each.sign_in.warning && <strong> {each.sign_in.warning}</strong>}
            </dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}
