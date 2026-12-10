import { fireEvent, render, screen, within } from '@testing-library/react'
import { useUi } from '../../stores/ui'
import { parseAnswer } from './answer'
import { AnswerText } from './AnswerText'

// Shape of a real Groq answer (2026-12-10): bold line, pipe table, trailing note with inline code.
const TABLE_ANSWER = [
  '**High-priority alerts (severity = HIGH)**  ',
  '',
  '| Alert ID | Rule | Time (local) | Zone |',
  '|----------|------|--------------|------|',
  '| AL-1 | night_loitering | 00:02:40 | main_gate |',
  '| AL-2 | battery_low | 00:18:00 |',
  '',
  'Retrieve the frames with `get_alert_evidence` if needed.',
].join('\n')

test('a pipe table becomes a real table with aligned header and cells; short rows are padded', () => {
  render(<AnswerText text={TABLE_ANSWER} />)
  const table = screen.getByRole('table')
  expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Alert ID', 'Rule', 'Time (local)', 'Zone'])
  const rows = within(table).getAllByRole('row').slice(1)
  expect(rows.map((r) => within(r).getAllByRole('cell').map((c) => c.textContent))).toEqual([
    ['AL-1', 'night_loitering', '00:02:40', 'main_gate'],
    ['AL-2', 'battery_low', '00:18:00', ''],
  ])
  expect(screen.queryByText(/\|/)).not.toBeInTheDocument() // no raw pipes left on screen
  expect(screen.getByText('High-priority alerts (severity = HIGH)').tagName).toBe('STRONG')
  expect(screen.getByText('get_alert_evidence').textContent).toBe('get_alert_evidence') // backticks removed
})

test('lists, headings and plain paragraphs', () => {
  expect(parseAnswer('## Summary\nTwo visits.\n\n- First at 12:00\n- Second at 14:02\n\n1. Review\n2. Verify')).toEqual([
    { k: 'h', text: 'Summary' },
    { k: 'p', lines: ['Two visits.'] },
    { k: 'ul', items: ['First at 12:00', 'Second at 14:02'] },
    { k: 'ol', items: ['Review', 'Verify'] },
  ])
  expect(parseAnswer('A person was at the main gate from 00:01 to 00:02 (AL-1).')).toEqual([
    { k: 'p', lines: ['A person was at the main gate from 00:01 to 00:02 (AL-1).'] },
  ])
})

test('model text is never rendered as HTML', () => {
  const { container } = render(<AnswerText text={'<img src=x onerror="alert(1)"> **<b>bold</b>**\n| <script>x</script> | b |\n|---|---|\n| <i>c</i> | d |'} />)
  expect(container.querySelector('img, script, b, i')).toBeNull()
  expect(container.textContent).toContain('<img src=x onerror="alert(1)">')
})

test('verified alert and frame IDs open their records; unverified IDs stay plain text', () => {
  useUi.setState({ drawer: null })
  render(
    <AnswerText
      text={'Restricted entry at the warehouse (AL-c78a158f54ac2a91), backed by **D9-1210-000830**.\n- Frame D9-1210-000800\n- Frame D9-1210-009999'}
      links={{ 'AL-c78a158f54ac2a91': 'alert', 'D9-1210-000800': 'frame', 'D9-1210-000830': 'frame' }}
    />,
  )
  fireEvent.click(screen.getByRole('button', { name: 'Open alert AL-c78a158f54ac2a91' }))
  expect(useUi.getState().drawer).toEqual({ kind: 'alert', id: 'AL-c78a158f54ac2a91' })
  fireEvent.click(screen.getByRole('button', { name: 'Open frame D9-1210-000800' }))
  expect(useUi.getState().drawer).toEqual({ kind: 'frame', id: 'D9-1210-000800' })
  expect(screen.getByRole('button', { name: 'Open frame D9-1210-000830' }).closest('strong')).not.toBeNull() // inside bold
  expect(screen.queryByRole('button', { name: /D9-1210-009999/ })).toBeNull() // not in verified evidence
  expect(screen.getByText(/D9-1210-009999/)).toBeInTheDocument()
})
