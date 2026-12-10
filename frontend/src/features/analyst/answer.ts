// Splits an analyst answer into blocks: paragraphs, headings, lists and pipe tables (the Markdown
// subset models emit). Text only; rendering is AnswerText.tsx.
export type Block =
  | { k: 'p'; lines: string[] }
  | { k: 'h'; text: string }
  | { k: 'ul' | 'ol'; items: string[] }
  | { k: 'table'; head: string[]; rows: string[][] }

const SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/
const BULLET = /^\s*[-*•]\s+(.*)$/
const NUMBER = /^\s*\d+[.)]\s+(.*)$/
const HEADING = /^\s*#{1,6}\s+(.*)$/
const isRow = (l: string) => l.trim().startsWith('|')
const cells = (l: string) => l.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim())

export function parseAnswer(text: string): Block[] {
  const lines = text.split(/\r?\n/).map((l) => l.trimEnd())
  const out: Block[] = []
  const last = () => out.at(-1)
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i]
    if (isRow(l) && i + 1 < lines.length && SEP.test(lines[i + 1])) {
      const head = cells(l)
      const rows: string[][] = []
      i += 2
      while (i < lines.length && isRow(lines[i])) {
        const r = cells(lines[i])
        rows.push(head.map((_, j) => r[j] ?? ''))
        i++
      }
      i--
      out.push({ k: 'table', head, rows })
      continue
    }
    if (!l.trim()) {
      out.push({ k: 'p', lines: [] }) // paragraph break; empty paragraphs are dropped below
      continue
    }
    const h = l.match(HEADING)
    if (h) {
      out.push({ k: 'h', text: h[1] })
      continue
    }
    const b = l.match(BULLET)
    const m = b ?? l.match(NUMBER)
    if (m) {
      const k = b ? 'ul' : 'ol'
      const prev = last()
      const item = m[1]
      if (prev && prev.k === k) prev.items.push(item)
      else out.push({ k, items: [item] })
      continue
    }
    const prev = last()
    if (prev && prev.k === 'p') prev.lines.push(l.trim())
    else out.push({ k: 'p', lines: [l.trim()] })
  }
  return out.filter((b) => b.k !== 'p' || b.lines.length > 0)
}
