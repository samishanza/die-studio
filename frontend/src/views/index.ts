export const VIEWS = [
  { id: "dashboard", label: "Dashboard", phase: 2 },
  { id: "rtl", label: "RTL Editor", phase: 3 },
  { id: "schematic", label: "Schematic", phase: 3 },
  { id: "floorplan", label: "Floorplan", phase: 3 },
  { id: "layout2d", label: "Layout 2D", phase: 2 },
  { id: "layout3d", label: "Layout 3D", phase: 3 },
  { id: "timing", label: "Timing", phase: 3 },
  { id: "power", label: "Power", phase: 3 },
  { id: "waves", label: "Waves", phase: 3 },
  { id: "dse", label: "Design Space", phase: 6 },
  { id: "dataflow", label: "Dataflow", phase: 4 },
  { id: "compare", label: "Compare & Roofline", phase: 4 },
  { id: "engines", label: "Engines vs Tools", phase: 5 },
  { id: "stack3d", label: "Stacked 3D", phase: 7 },
] as const;

export type ViewId = (typeof VIEWS)[number]["id"];
