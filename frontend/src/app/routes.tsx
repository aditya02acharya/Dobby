import { createRootRoute, createRoute, createRouter, lazyRouteComponent, redirect } from "@tanstack/react-router";
import { NotFound, RouteProblem } from "./RouteProblem";
import { SignedIn } from "./SignedIn";
import {
  approvalSearch,
  archiveSearch,
  jobSearch,
  learningMoved,
  newJobSearch,
  replaySearch,
  setupSearch,
  signInSearch,
  standingSearch,
} from "./search";

// Every address of the web app. A view reads its own params and search with
// `getRouteApi("/shell/jobs/$id")`, so that it never has to import this file.

const root = createRootRoute({ notFoundComponent: NotFound, errorComponent: RouteProblem });

const signIn = createRoute({
  getParentRoute: () => root,
  path: "/sign-in",
  validateSearch: signInSearch,
  component: lazyRouteComponent(() => import("@/views/sign-in/SignInView"), "SignInView"),
});

const shell = createRoute({ getParentRoute: () => root, id: "shell", component: SignedIn });

const desk = createRoute({
  getParentRoute: () => shell,
  path: "/",
  component: lazyRouteComponent(() => import("@/views/desk/DeskView"), "DeskView"),
});

const start = createRoute({
  getParentRoute: () => shell,
  path: "/start",
  component: lazyRouteComponent(() => import("@/views/start/StartView"), "StartView"),
});

const newJob = createRoute({
  getParentRoute: () => shell,
  path: "/new",
  validateSearch: newJobSearch,
  component: lazyRouteComponent(() => import("@/views/new-job/NewJobView"), "NewJobView"),
});

const job = createRoute({
  getParentRoute: () => shell,
  path: "/jobs/$id",
  validateSearch: jobSearch,
  staticData: { fillsWindow: true },
  component: lazyRouteComponent(() => import("@/views/job/JobView"), "JobView"),
});

const approval = createRoute({
  getParentRoute: () => shell,
  path: "/jobs/$id/approve/$actionId",
  validateSearch: approvalSearch,
  staticData: { fillsWindow: true },
  component: lazyRouteComponent(() => import("@/views/approval/ApprovalView"), "ApprovalView"),
});

const replay = createRoute({
  getParentRoute: () => shell,
  path: "/jobs/$id/replay",
  validateSearch: replaySearch,
  staticData: { fillsWindow: true },
  component: lazyRouteComponent(() => import("@/views/replay/ReplayView"), "ReplayView"),
});

const archive = createRoute({
  getParentRoute: () => shell,
  path: "/archive",
  validateSearch: archiveSearch,
  component: lazyRouteComponent(() => import("@/views/archive/ArchiveView"), "ArchiveView"),
});

const standing = createRoute({
  getParentRoute: () => shell,
  path: "/standing",
  validateSearch: standingSearch,
  component: lazyRouteComponent(() => import("@/views/standing/StandingView"), "StandingView"),
});

const setup = createRoute({
  getParentRoute: () => shell,
  path: "/setup",
  validateSearch: setupSearch,
  component: lazyRouteComponent(() => import("@/views/setup/SetupView"), "SetupView"),
});

const learning = createRoute({
  getParentRoute: () => shell,
  path: "/learning",
  beforeLoad: ({ search }) => {
    throw redirect({ to: "/setup", search: learningMoved(search), replace: true });
  },
});

// Under the shell, so that a wrong address still has the way to everything else.
const elsewhere = createRoute({ getParentRoute: () => shell, path: "$", component: NotFound });

const tree = root.addChildren([
  signIn,
  shell.addChildren([desk, start, newJob, job, approval, replay, archive, standing, setup, learning, elsewhere]),
]);

export function createAppRouter() {
  return createRouter({
    routeTree: tree,
    defaultPreload: "intent",
    scrollRestoration: true,
    defaultErrorComponent: RouteProblem,
    defaultNotFoundComponent: NotFound,
  });
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
  interface StaticDataRouteOption {
    /** The view lays out the whole window itself and its parts scroll, as the proof does. */
    fillsWindow?: boolean;
  }
}
