import { Navigate, Outlet, useRouter } from "@tanstack/react-router";
import { useState } from "react";
import { useSession, useSessionOfOtherTabs } from "@/api/session";
import { Loaded } from "@/components/Loaded";
import { Page } from "@/components/Page";
import { EventsProvider } from "@/events/EventsProvider";
import { Shell } from "./Shell";

/** Everything except the sign-in page. Leads there when the server wants to know who this is. */
export function SignedIn() {
  const session = useSession();
  useSessionOfOtherTabs();
  if (session.data === undefined) {
    return (
      <Page>
        <Loaded query={session} reading="Opening Dobby">
          {() => null}
        </Loaded>
      </Page>
    );
  }
  if (session.data.needs_sign_in && session.data.person === null) {
    return <ToSignIn />;
  }
  return (
    <EventsProvider>
      <Shell person={session.data.person}>
        <Outlet />
      </Shell>
    </EventsProvider>
  );
}

function ToSignIn() {
  // Taken once: while the sign-in page loads, the address is already that of the sign-in page.
  const router = useRouter();
  const [wanted] = useState(() => router.state.location.href);
  return <Navigate to="/sign-in" search={wanted === "/" ? {} : { next: wanted }} replace />;
}
