// The analyst's answer as readable text. Models still sometimes emit a small Markdown subset (pipe
// tables, bullet/numbered lists, headings, **bold**, `code`); those become real elements so tables line
// up. Only React elements are created from the text: no HTML is ever injected.
import type { ReactNode } from 'react'
import { parseAnswer } from './answer'

/** **bold** and `code` only; everything else stays literal text. */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) return <strong key={i}>{part.slice(2, -2)}</strong>
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2)
      return (
        <span key={i} className="font-mono text-[12px]">
          {part.slice(1, -1)}
        </span>
      )
    return part
  })
}

export function AnswerText({ text }: { text: string }) {
  return (
    <div className="flex flex-col gap-2 text-[13px] leading-relaxed">
      {parseAnswer(text).map((b, i) => {
        if (b.k === 'h') return <p key={i} className="font-semibold">{inline(b.text)}</p>
        if (b.k === 'p')
          return (
            <p key={i}>
              {b.lines.map((l, j) => (
                <span key={j}>
                  {j > 0 && <br />}
                  {inline(l)}
                </span>
              ))}
            </p>
          )
        if (b.k !== 'table') {
          const List = b.k
          return (
            <List key={i} className={b.k === 'ul' ? 'list-disc pl-5' : 'list-decimal pl-5'}>
              {b.items.map((it, j) => (
                <li key={j}>{inline(it)}</li>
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
                      {inline(h)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((r, j) => (
                  <tr key={j} className="border-b border-line last:border-0">
                    {r.map((c, k) => (
                      <td key={k} className="px-2 py-1.5 align-top">
                        {inline(c)}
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
