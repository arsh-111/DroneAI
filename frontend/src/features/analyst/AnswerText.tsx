// The analyst's answer as readable text. Models still sometimes emit a small Markdown subset (pipe
// tables, bullet/numbered lists, headings, **bold**, `code`); those become real elements so tables line
// up. Only React elements are created from the text: no HTML is ever injected.
import type { ReactNode } from 'react'
import { useUi } from '../../stores/ui'
import { parseAnswer } from './answer'

/** Verified record IDs in the answer that can be opened: only IDs from the server's checked evidence. */
export type RecordLinks = Record<string, 'frame' | 'alert'>
type Open = (kind: 'frame' | 'alert', id: string) => void
const ID = /\b(?:AL-[0-9a-f]{16}|[A-Z]\d{1,2}-\d{4}-\d{6})\b/g

/** Linked IDs become buttons that open the record; unlinked (unverified or non-openable) IDs stay text. */
function linkify(text: string, links: RecordLinks, open: Open): ReactNode[] {
  const out: ReactNode[] = []
  let last = 0
  for (const m of text.matchAll(ID)) {
    const kind = links[m[0]]
    if (!kind || m.index === undefined) continue
    if (m.index > last) out.push(text.slice(last, m.index))
    out.push(
      <button
        key={`${m.index}:${m[0]}`}
        type="button"
        aria-label={`Open ${kind} ${m[0]}`}
        onClick={() => open(kind, m[0])}
        className="rounded-sm text-primary underline decoration-primary/50 underline-offset-2 hover:decoration-primary"
      >
        {m[0]}
      </button>,
    )
    last = m.index + m[0].length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

/** **bold**, `code` and linked record IDs; everything else stays literal text. */
function inline(text: string, links: RecordLinks, open: Open): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4)
      return <strong key={i}>{linkify(part.slice(2, -2), links, open)}</strong>
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2)
      return (
        <span key={i} className="font-mono text-[12px]">
          {linkify(part.slice(1, -1), links, open)}
        </span>
      )
    return <span key={i}>{linkify(part, links, open)}</span>
  })
}

export function AnswerText({ text, links = {} }: { text: string; links?: RecordLinks }) {
  const openDrawer = useUi((st) => st.openDrawer)
  const fmt = (t: string) => inline(t, links, (kind, id) => openDrawer({ kind, id }))
  return (
    <div className="flex flex-col gap-2 text-[13px] leading-relaxed">
      {parseAnswer(text).map((b, i) => {
        if (b.k === 'h') return <p key={i} className="font-semibold">{fmt(b.text)}</p>
        if (b.k === 'p')
          return (
            <p key={i}>
              {b.lines.map((l, j) => (
                <span key={j}>
                  {j > 0 && <br />}
                  {fmt(l)}
                </span>
              ))}
            </p>
          )
        if (b.k !== 'table') {
          const List = b.k
          return (
            <List key={i} className={b.k === 'ul' ? 'list-disc pl-5' : 'list-decimal pl-5'}>
              {b.items.map((it, j) => (
                <li key={j}>{fmt(it)}</li>
              ))}
            </List>
          )
        }
        return (
          <div key={i} className="overflow-x-auto rounded border border-line">
            <table className="w-full border-collapse text-left text-xs tabular-nums">
              <thead className="bg-panel-2">
                <tr>
                  {b.head.map((h, j) => (
                    <th key={j} scope="col" className="border-b border-line px-2 py-1.5 align-bottom font-semibold whitespace-nowrap">
                      {fmt(h)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((r, j) => (
                  <tr key={j} className="border-b border-line last:border-0">
                    {r.map((c, k) => (
                      <td key={k} className="px-2 py-1.5 align-top">
                        {fmt(c)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      })}
    </div>
  )
}
