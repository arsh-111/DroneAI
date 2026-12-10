import { useUi } from '../../stores/ui'

/** Wide overview: show the alert in the inline detail panel. Otherwise (narrow, other views): the sheet. */
export function openAlert(id: string, inline: boolean) {
  const ui = useUi.getState()
  if (inline && window.matchMedia?.('(min-width: 1280px)').matches) {
    ui.openDrawer(null)
    ui.setSelectedAlert(id)
  } else ui.openDrawer({ kind: 'alert', id })
}
