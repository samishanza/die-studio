import { Fragment, type ReactNode } from "react";

/** A small Markdown renderer for the research notes: headings, paragraphs, nested lists, tables, fenced code,
 *  blockquotes, rules, and inline code / bold / italics / links. It builds React elements, never raw HTML, so a
 *  note's text can't inject markup. Sections whose heading matches `highlight` are boxed. */

export const slug = (s: string) => s.toLowerCase().replace(/[`*_]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

function inline(text: string, key = 0): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\([^)\s]+\))|(\*[^*\s][^*]*\*)|(\b_[^_]+_\b)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let k = key;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (m[1]) out.push(<code key={k++}>{t.slice(1, -1)}</code>);
    else if (m[2]) out.push(<strong key={k++}>{inline(t.slice(2, -2), k * 100)}</strong>);
    else if (m[3]) {
      const [, label, href] = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(t)!;
      const safe = /^(https?:|#|\/)/.test(href) ? href : undefined;
      out.push(safe ? <a key={k++} href={safe} target={safe.startsWith("http") ? "_blank" : undefined} rel="noreferrer">{inline(label, k * 100)}</a>
                    : <span key={k++}>{inline(label, k * 100)}</span>);
    } else out.push(<em key={k++}>{inline(t.slice(1, -1), k * 100)}</em>);
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

type Item = { text: string; children: Item[]; ordered: boolean };

function parseList(lines: string[]): { items: Item[]; ordered: boolean } {
  const root: Item = { text: "", children: [], ordered: false };
  const stack: { indent: number; item: Item }[] = [{ indent: -1, item: root }];
  for (const line of lines) {
    const m = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(line);
    if (!m) { // continuation of the previous item
      const top = stack[stack.length - 1].item;
      const last = top.children.length ? top.children[top.children.length - 1] : top;
      last.text += " " + line.trim();
      continue;
    }
    const indent = m[1].replace(/\t/g, "    ").length;
    while (stack.length > 1 && stack[stack.length - 1].indent >= indent) stack.pop();
    const parent = stack[stack.length - 1].item;
    const host = parent === root ? root : parent;
    const it: Item = { text: m[3], children: [], ordered: /\d/.test(m[2]) };
    host.children.push(it);
    stack.push({ indent, item: it });
  }
  return { items: root.children, ordered: root.children[0]?.ordered ?? false };
}

function List({ items, ordered }: { items: Item[]; ordered: boolean }) {
  const Tag = ordered ? "ol" : "ul";
  return <Tag>{items.map((it, i) => (
    <li key={i}>{inline(it.text)}{it.children.length > 0 && <List items={it.children} ordered={it.children[0].ordered} />}</li>
  ))}</Tag>;
}

const cells = (row: string) => row.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

export function Markdown({ text, highlight }: { text: string; highlight?: RegExp }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  let k = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const fence = /^```/.exec(line);
    if (fence) {
      const body: string[] = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i])) body.push(lines[i++]);
      i++;
      blocks.push(<pre key={k++}><code>{body.join("\n")}</code></pre>);
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    if (h) {
      const level = h[1].length;
      const Tag = `h${level}` as "h1";
      blocks.push(<Tag key={k++} id={slug(h[2])}>{inline(h[2])}</Tag>);
      i++;
      continue;
    }
    if (/^(-{3,}|\*{3,})\s*$/.test(line)) { blocks.push(<hr key={k++} />); i++; continue; }
    if (/^\s*\|/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const head = cells(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(cells(lines[i++]));
      blocks.push(<table key={k++}><thead><tr>{head.map((c, j) => <th key={j}>{inline(c)}</th>)}</tr></thead>
        <tbody>{rows.map((r, j) => <tr key={j}>{r.map((c, n) => <td key={n}>{inline(c)}</td>)}</tr>)}</tbody></table>);
      continue;
    }
    if (/^>\s?/.test(line)) {
      const body: string[] = [];
      while (i < lines.length && /^>\s?/.test(lines[i])) body.push(lines[i++].replace(/^>\s?/, ""));
      blocks.push(<blockquote key={k++}>{inline(body.join(" "))}</blockquote>);
      continue;
    }
    if (/^\s*([-*+]|\d+[.)])\s+/.test(line)) {
      const body: string[] = [];
      while (i < lines.length && lines[i].trim() && (/^\s*([-*+]|\d+[.)])\s+/.test(lines[i]) || /^\s+\S/.test(lines[i]))) body.push(lines[i++]);
      const { items, ordered } = parseList(body);
      blocks.push(<List key={k++} items={items} ordered={ordered} />);
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,4}\s|```|\s*\||>|\s*([-*+]|\d+[.)])\s+)/.test(lines[i])) para.push(lines[i++].trim());
    if (para.length === 0) { para.push(lines[i++].trim()); }
    blocks.push(<p key={k++}>{inline(para.join(" "))}</p>);
  }
  if (!highlight) return <div className="md">{blocks}</div>;
  // Box each section (heading to the next heading of the same or higher level) whose heading matches `highlight`.
  const out: ReactNode[] = [];
  let box: ReactNode[] | null = null;
  let boxLevel = 0;
  for (const b of blocks) {
    const el = b as { type?: unknown; props?: { id?: string; children?: ReactNode } };
    const level = typeof el.type === "string" && /^h[1-4]$/.test(el.type) ? Number(el.type[1]) : 0;
    if (level && box && level <= boxLevel) { out.push(<section className="highlight" key={`hl${out.length}`}>{box}</section>); box = null; }
    if (level && !box && highlight.test(el.props?.id ?? "")) { box = [b]; boxLevel = level; continue; }
    (box ?? out).push(b);
  }
  if (box) out.push(<section className="highlight" key="hl-end">{box}</section>);
  return <div className="md">{out.map((x, j) => <Fragment key={j}>{x}</Fragment>)}</div>;
}
