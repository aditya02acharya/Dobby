import type { ErrorComponentProps } from "@tanstack/react-router";
import { Link } from "@tanstack/react-router";
import { Page, PageHead } from "@/components/Page";
import { Button } from "@/components/Button";
import { useTitle } from "./title";

/** When a view breaks. The rest of the page still works. */
export function RouteProblem({ error }: ErrorComponentProps) {
  useTitle("This page stopped working");
  return (
    <Page>
      <PageHead title="This page stopped working">
        <p>Your jobs are not affected: they run on the server.</p>
      </PageHead>
      <p>{error instanceof Error ? error.message : String(error)}</p>
      <p>
        <Button onClick={() => location.reload()}>Reload the page</Button>
      </p>
    </Page>
  );
}

export function NotFound() {
  useTitle("Nothing here");
  return (
    <Page>
      <PageHead title="There is nothing at this address" />
      <p>
        The link may be old, or the job may have been deleted. <Link to="/">Go to your desk</Link>, or{" "}
        <Link to="/archive">look through past jobs</Link>.
      </p>
    </Page>
  );
}
