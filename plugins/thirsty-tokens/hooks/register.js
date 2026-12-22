// Thirsty Tokens in the Claude app: today's numbers above the prompt, and the milestone scene.
// It only reads what the Stop hook writes to ~/.footprint, so it adds no tokens and no network calls.
// The Claude desktop app alone: the terminal has the status line, VS Code has the extension.

const FRESH_MS = 5 * 60 * 1000 // a milestone older than this is not played any more
const SHOW_MS = 12 * 1000 // the scene runs 5 s; the rest is for reading the line
const SCENES = ['papers', 'tree', 'lake', 'glacier', 'squirrel', 'bear']

let line = '' // the status line's text for today
let started = false // the app has drawn us once, so there is someone to show things to
let seen = null // time of the last milestone handled; null until the first look
let playing = null // { text, scene, face } while a scene is on screen

const pad = n => String(n).padStart(2, '0')

async function readText($, path) {
  try {
    return (await $.fs.read(path)).trim()
  } catch {
    return null // not written yet
  }
}

async function folder($) {
  const set = await $.env.get('FOOTPRINT_HOME')
  if (set) return set
  const user = (await $.env.get('USERPROFILE')) || (await $.env.get('HOME'))
  return user ? user + '/.footprint' : null
}

async function refresh($, afterTurn) {
  const home = await folder($)
  if (!home) return
  // Local date, as Python's date.today() names the file.
  const d = new Date(await $.clock.now())
  const day = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
  const text = await readText($, `${home}/statusline-${day}.txt`)
  const now = text && text.startsWith('Today:') ? text : '' // the other text says that Thirsty Tokens is muted
  // An empty file is one the hook is writing right now: keep the line until the next look.
  if (text !== '' && now !== line) {
    line = now
    $.ui.invalidate('ui.render')
  }
  // The minute look leaves milestones alone, so a scene plays in the chat whose reply reached it.
  if (seen !== null && !afterTurn) return
  let m = null
  try {
    m = JSON.parse(await readText($, `${home}/last-milestone.json`))
  } catch {
    // no milestone yet
  }
  const time = (m && m.time) || ''
  const isNew = seen !== null && time !== seen // what was there at start-up is old news
  seen = time
  if (isNew && time) await play($, m)
}

async function play($, m) {
  // "editor" asks the app to play the scene; every other style plays, or withholds, its own pop-up.
  if (m.popup || m.style !== 'editor' || !SCENES.includes(m.scene)) return
  const age = (await $.clock.now()) - new Date(m.time).getTime()
  if (!(age < FRESH_MS)) return
  // A chat that replies a little later sees the same milestone; only the first one plays it.
  if ((await $.store.get('played')) === m.time) return
  await $.store.set('played', m.time)
  const tier = [1, 2, 3].includes(m.tier) ? m.tier : 1
  const mode = m.mode === 'evil' ? 'evil' : 'gentle'
  const media = `${$.plugin.root}/media`
  const mine = {
    text: String(m.text || ''),
    scene: await readText($, `${media}/${m.scene}.svg`),
    face: await readText($, `${media}/face-${mode}-${tier}.svg`),
  }
  if (!mine.scene || !mine.face) return
  playing = mine
  $.ui.invalidate('ui.render')
  $.clock.after(SHOW_MS, () => {
    if (playing !== mine) return // a newer one took over
    playing = null
    $.ui.invalidate('ui.render')
  })
}

export function register(on) {
  on('turn.complete', async ($, e, next) => {
    // The Stop hook writes the files around now; look again until it has surely finished.
    if (started && e.agentId === undefined) {
      for (const ms of [1000, 4000, 12000]) $.clock.after(ms, () => refresh($, true))
    }
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.surface !== 'desktop') return next(e)
    // Started here, not at session.start, which in the app can come before there is anything to draw on.
    if (!started) {
      started = true
      await refresh($)
      // Other tools and other chats count too, and midnight starts a new day.
      $.clock.every(60 * 1000, () => refresh($))
    }
    if (e.props.hasSurvey || (!line && !playing)) return next(e)
    const { Box, Text, Svg } = $.ui.resolve(e)
    const rows = []
    if (playing) {
      rows.push(Box({
        key: 'scene', flexDirection: 'row', columnGap: 2, alignItems: 'flex-end',
        children: [
          // isInteractive: the app plays SVG animation only in its sandboxed frame.
          Svg({ source: playing.scene, alt: 'A pixel-art scene about today\'s footprint', width: 300, height: 150, isInteractive: true }),
          Svg({ source: playing.face, alt: 'The auditor', width: 48, height: 52 }),
          Box({ flexShrink: 1, children: [Text({ children: [playing.text] })] }),
        ],
      }))
    }
    if (line) rows.push(Text({ key: 'today', dimColor: true, children: [line] }))
    return Box({ flexDirection: 'column', children: rows })
  })
}
