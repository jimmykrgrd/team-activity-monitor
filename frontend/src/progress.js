/** Generic status lines — elapsed-time rotation (server progress text is not shown). */

export function friendlyStatusByElapsed(elapsedMs) {
  if (elapsedMs < 2200) return 'Thinking'
  if (elapsedMs < 5000) return 'Processing your query'
  if (elapsedMs < 9000) return 'Working on it'
  if (elapsedMs < 14000) return 'Taking some time'
  if (elapsedMs < 20000) return 'Still working'
  if (elapsedMs < 28000) return 'Taking a bit longer'
  if (elapsedMs < 38000) return 'Almost there'
  if (elapsedMs < 52000) return 'Thanks for your patience'
  if (elapsedMs < 70000) return 'Hang tight — still working'
  return 'This is taking longer than usual'
}

export function startFriendlyProgress(onUpdate) {
  const t0 = Date.now()
  let last = null
  function tick() {
    const text = friendlyStatusByElapsed(Date.now() - t0)
    if (text === last) return
    last = text
    onUpdate(text)
  }
  tick()
  const id = setInterval(tick, 450)
  return () => clearInterval(id)
}
