import { createRootRoute, createRoute, createRouter, Link, notFound, useLocation } from "@tanstack/react-router";
import { lazy, Suspense, useEffect } from "react";
import { Markdown } from "./components/Markdown";
import { Empty, ErrorBox, PageSkeleton } from "./components/ui";
import { useResearchDoc } from "./data";
import { DesignPage, DesignsPage, Home, PointPage, ResearchPage, StudiesPage, StudyPage } from "./pages/browse";
import { ALL_TABS, RunLayout, validateRunSearch, type TabId } from "./pages/run";
import { RunsPage, validateRunsSearch } from "./pages/runs";
import { ComparePage, validateCompareSearch } from "./pages/compare";
import { NewRunPage } from "./pages/newrun";
import { Shell } from "./shell";
import { Compare } from "./views/Compare";
import { DesignSpace } from "./views/DesignSpace";

const RtlEditor = lazy(() => import("./views/RtlEditor").then((m) => ({ default: m.RtlEditor })));

function NotFound() {
  return <Empty title="Nothing at this address">It may have moved. <Link to="/">Home</Link> · press <span className="kbd">⌘K</span> to search.</Empty>;
}

function RouteError({ error }: { error: unknown }) {
  return <ErrorBox error={error instanceof Error ? error.message : String(error)} what="this page" />;
}

const root = createRootRoute({ component: Shell, notFoundComponent: NotFound, errorComponent: RouteError });

const index = createRoute({ getParentRoute: () => root, path: "/", component: Home });

const designs = createRoute({ getParentRoute: () => root, path: "/designs", component: DesignsPage });
const design = createRoute({
  getParentRoute: () => root, path: "/designs/$design", validateSearch: validateRunsSearch,
  component: function D() { const { design: d } = design.useParams(); return <DesignPage design={d} search={design.useSearch()} />; },
});

const studies = createRoute({ getParentRoute: () => root, path: "/studies", component: StudiesPage });
const study = createRoute({
  getParentRoute: () => root, path: "/studies/$study",
  component: function S() { return <StudyPage study={study.useParams().study} />; },
});
const point = createRoute({
  getParentRoute: () => root, path: "/studies/$study/points/$point",
  component: function P() { const p = point.useParams(); return <PointPage study={p.study} point={p.point} />; },
});

const runs = createRoute({
  getParentRoute: () => root, path: "/runs", validateSearch: validateRunsSearch,
  component: function R() { return <RunsPage search={runs.useSearch()} />; },
});
const run = createRoute({
  getParentRoute: () => root, path: "/runs/$runId", validateSearch: validateRunSearch,
  component: function Run() { return <RunLayout key={run.useParams().runId} runId={run.useParams().runId} tab={null} search={run.useSearch()} />; },
});
const runTab = createRoute({
  getParentRoute: () => root, path: "/runs/$runId/$tab", validateSearch: validateRunSearch,
  beforeLoad: ({ params }) => { if (!ALL_TABS.some((t) => t.id === params.tab)) throw notFound(); },
  component: function RunTab() {
    const p = runTab.useParams();
    return <RunLayout key={p.runId} runId={p.runId} tab={p.tab as TabId} search={runTab.useSearch()} />;
  },
});

const compare = createRoute({
  getParentRoute: () => root, path: "/compare", validateSearch: validateCompareSearch,
  component: function C() { return <ComparePage search={compare.useSearch()} />; },
});
const newRun = createRoute({
  getParentRoute: () => root, path: "/runs/new",
  validateSearch: (s: Record<string, unknown>): { design?: string } => ({ design: typeof s.design === "string" && /^[\w-]{1,80}$/.test(s.design) ? s.design : undefined }),
  component: function N() { return <NewRunPage design={newRun.useSearch().design} />; },
});

const research = createRoute({ getParentRoute: () => root, path: "/research", component: ResearchPage });
const researchDoc = createRoute({
  getParentRoute: () => root, path: "/research/$",
  component: function Doc() {
    const name = researchDoc.useParams()._splat ?? "";
    if (!name) return <ResearchPage />; // "/research/" matches the splat with an empty name
    return <ResearchDoc name={name} />;
  },
});

function ResearchDoc({ name }: { name: string }) {
    const doc = useResearchDoc(name);
    const { hash } = useLocation();
    useEffect(() => {
      if (doc.data && hash) document.getElementById(hash)?.scrollIntoView({ block: "start" });
    }, [doc.data, hash]);
    if (doc.error) return doc.error.startsWith("404") ? <Empty title={`No note ${name}`}><Link to="/research">All notes</Link></Empty> : <ErrorBox error={doc.error} what={name} />;
    if (!doc.data) return <PageSkeleton rows={10} />;
    return <>
      {name.startsWith("external/") && <div className="note" style={{ marginBottom: 16 }}>A read-only copy of another project's file, shown as written.</div>}
      <Markdown text={doc.data} highlight={/^known-limitation/} />
    </>;
}

const TOOLS: Record<string, () => JSX.Element> = {
  accelerators: () => <><h1>Accelerators &amp; Roofline</h1><Compare /></>,
  "design-space": () => <><h1>Design Space</h1><DesignSpace /></>,
  rtl: () => <><h1>RTL Editor</h1><Suspense fallback={<PageSkeleton rows={12} />}><RtlEditor /></Suspense></>,
};
const tool = createRoute({
  getParentRoute: () => root, path: "/tools/$tool",
  beforeLoad: ({ params }) => { if (!(params.tool in TOOLS)) throw notFound(); },
  component: function T() { const View = TOOLS[tool.useParams().tool]; return <View />; },
});

const routeTree = root.addChildren([index, designs, design, studies, study, point, runs, newRun, run, runTab, compare, research, researchDoc, tool]);

export const router = createRouter({ routeTree, defaultPreload: "intent", scrollRestoration: true });

declare module "@tanstack/react-router" {
  interface Register { router: typeof router }
}
