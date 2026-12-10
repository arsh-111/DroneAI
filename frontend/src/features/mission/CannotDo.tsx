/** Always visible on the overview: the limits of this prototype, in plain words. */
export function CannotDo() {
  return (
    <aside aria-labelledby="cannot-do" className="border-t border-line pt-3 text-xs text-muted">
      <h2 id="cannot-do" className="text-sm font-semibold text-text">
        What this system cannot do
      </h2>
      <p className="mt-1 max-w-[72ch]">
        It does not watch camera footage: each frame is a text description of a simulated patrol, drawn as a schematic. It cannot identify
        people or confirm intent, control the drone, or contact anyone. Alerts are configured risk signals for a person to review.
      </p>
    </aside>
  )
}
