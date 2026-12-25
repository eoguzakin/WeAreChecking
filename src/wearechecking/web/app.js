// The page around the model: race choice, the grid you can change, the chances and the reasons.
{
  const D = globalThis.F1_DATA, M = globalThis.F1_MODEL, STEP = 37
  const $ = id => document.getElementById(id)
  const make = (tag, className, text) => {
    const element = document.createElement(tag)
    if (className) element.className = className
    if (text !== undefined) element.textContent = text
    return element
  }
  const COLOURS = {
    'alfa-romeo': '#b0202f', alphatauri: '#c9d3df', alpine: '#ff87bc', 'aston-martin': '#1f9f78', audi: '#b9bdc4',
    cadillac: '#d3ad5a', ferrari: '#ee2233', 'force-india': '#ff9ccb', haas: '#f0f0f0', 'kick-sauber': '#52e252',
    mclaren: '#ff8a1c', mercedes: '#25e0cb', 'racing-bulls': '#7d9dff', 'racing-point': '#ff9ccb', rb: '#7d9dff',
    'red-bull': '#4168e0', renault: '#ffe11f', sauber: '#dfe3e8', 'toro-rosso': '#5b7df0', williams: '#36a9f5'}

  const short = name => name.replace(/ Jr\.$/, '')
  const full = id => short(D.drivers[id][0]), surname = id => short(D.drivers[id][1])
  const title = race => `${race.name} ${race.season}`
  const percent = value => value < 0.001 ? '<0.1%' : `${(100 * value).toFixed(1)}%`
  const day = text => new Date(`${text}T00:00:00Z`).toLocaleDateString('en-GB', {day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC'})
  const place = n => n === null ? 'Out' : n + (n % 100 > 10 && n % 100 < 14 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] ?? 'th')
  const times = f => `×${f >= 10 ? f.toFixed(0) : f >= 1 ? f.toFixed(1) : f.toFixed(2)}`
  const winner = race => race.entries.find(entry => entry.finish === 1)
  const last = D.races.filter(race => !race.upcoming).at(-1)

  // Your grids stay in this browser. Without storage the page works the same, it only forgets.
  const KEY = 'f1-predictor'
  let saved = {}
  try { saved = JSON.parse(localStorage.getItem(KEY)) ?? {} } catch {}
  saved.grids ??= {}
  const remember = () => { try { localStorage.setItem(KEY, JSON.stringify(saved)) } catch {} }

  const press = matchMedia('(pointer: coarse)').matches ? 'tap' : 'click'
  let race, mode, order, out, picked = null, open = null, dragged = false

  // Chances for one version of the model and one order of cars.
  function chancesFor(version, cars) {
    const byDriver = new Map(race.entries.map(entry => [entry.driver, entry]))
    const field = cars.map((driver, i) => {
      const entry = byDriver.get(driver)
      return {driver, team: entry.team, finish: entry.finish, slot: i + 1,
        values: Object.fromEntries(entry.inputs.map((value, k) => [(race.inputs ?? D.inputs)[k], value]))}
    })
    return M.predict(D.models[race.season][version], field, D.groups, D.race).sort((a, b) => b.win - a.win)
  }
  const everyone = () => race.entries.map(entry => entry.driver)
  // The next race has a forecast after practice as soon as there was any.
  const beforeWeekend = () => chancesFor(race.practice ? 'qualifying' : 'weekend', everyone())
  const early = () => race.practice ? 'after practice' : 'before the weekend'
  const withGrid = cars => chancesFor(race.upcoming ? 'grid_only' : 'race', cars)
  const startOrder = () => race.upcoming ? beforeWeekend().map(row => row.driver) : everyone()
  const changed = () => out.length > 0 || order.join() !== startOrder().join()

  function choose(id) {
    race = D.races.find(item => item.id === id) ?? D.races.at(-1)
    const mine = saved.grids[race.id]
    const valid = mine && [...mine.order, ...mine.out].sort().join() === everyone().sort().join() && mine.order.length > 2
    order = valid ? mine.order : startOrder()
    out = valid ? mine.out : []
    mode = race.upcoming && !valid ? 'weekend' : 'grid'
    picked = open = null
    $('race').value = race.id
    $('paste').hidden = true
    $('open-paste').setAttribute('aria-expanded', 'false')
    if (location.hash.slice(1) !== `race-${race.id}`) history.replaceState(null, '', `#race-${race.id}`)
    $('field').replaceChildren()
    draw()
  }
  function keep() {
    if (changed()) saved.grids[race.id] = {order, out}
    else delete saved.grids[race.id]
    remember()
  }
  function move(driver, slot) {
    order = order.filter(other => other !== driver)
    order.splice(slot, 0, driver)
    mode = 'grid'
  }

  function draw() {
    const rows = mode === 'grid' ? withGrid(order) : beforeWeekend()
    const yours = changed()
    const compare = mode === 'weekend' ? null : yours && !race.upcoming ? withGrid(startOrder()) : beforeWeekend()
    drawText(rows, yours)
    drawGrid(rows, yours)
    drawList(rows, compare, yours)
  }

  function drawText(rows, yours) {
    const [first, second] = rows, won = winner(race)
    const own = won && rows.find(row => row.driver === won.driver)
    const favourite = `${full(first.driver)}`, chance = percent(first.win)
    let text
    if (race.upcoming) text = mode === 'weekend'
      ? `${favourite} is the favourite with ${chance}. ${full(second.driver)} is next with ${percent(second.win)}.`
      : `From this grid, ${favourite} would be the favourite with ${chance}. ${full(second.driver)} is next with ${percent(second.win)}.`
    else if (mode === 'grid' && yours) text = `From your grid, ${favourite} would be the favourite with ${chance}.`
    else {
      const start = mode === 'weekend' ? 'Before the weekend, ' : ''
      text = own === first ? `${start}${favourite} was the favourite with ${chance}, and won.`
        : `${start}${favourite} was the favourite with ${chance}. The winner, ${full(won.driver)}, had ${percent(own.win)}.`
    }
    $('headline').textContent = text
    $('detail').textContent = race.upcoming
      ? `${day(race.date)}. Forecast from races up to the ${title(last)}${race.practice ? ` and practice this weekend (${race.practice.join(', ')})` : ''}.${mode === 'grid' && !yours ? ' The cars stand in forecast order until you move them.' : ''}`
      : `${day(race.date)}. Worked out afterwards from what was known before the race.${mode === 'grid' && yours ? ` Only the grid is changed, not the practice and qualifying times. In the real race ${full(won.driver)} won.` : ''}`
    $('weekend').textContent = race.practice ? 'After practice' : 'Before the weekend'
    $('weekend').setAttribute('aria-pressed', mode === 'weekend')
    $('grid').setAttribute('aria-pressed', mode === 'grid')
    const at = D.races.indexOf(race)
    $('earlier').disabled = at === 0
    $('later').disabled = at === D.races.length - 1
  }

  function drawGrid(rows, yours) {
    const field = $('field'), chance = new Map(rows.map(row => [row.driver, row.win])), won = winner(race)
    field.style.setProperty('--cars', order.length)
    field.classList.toggle('unused', mode === 'weekend')
    const slots = [...field.querySelectorAll('.slot')]
    order.forEach((_, i) => {
      if (slots[i]) return
      const slot = make('div', `slot${i % 2 ? ' right' : ''}`, i + 1)
      slot.style.setProperty('--i', i)
      slot.dataset.slot = i
      field.prepend(slot)
    })
    for (const slot of slots) if (Number(slot.dataset.slot) >= order.length) slot.remove()
    const cars = new Map([...field.querySelectorAll('.car')].map(car => [car.dataset.driver, car]))
    for (const [driver, car] of cars) if (!order.includes(driver)) car.remove()
    order.forEach((driver, i) => {
      let car = cars.get(driver)
      if (!car) {
        car = make('button', 'car')
        car.type = 'button'
        car.dataset.driver = driver
        car.innerHTML = '<svg aria-hidden="true"><use href="#car"/></svg><span></span>'
        car.firstChild.style.color = COLOURS[race.entries.find(entry => entry.driver === driver).team] ?? '#cfd3d8'
        car.lastChild.append(document.createTextNode(surname(driver)), make('b'))
        field.append(car)
      }
      car.style.setProperty('--i', i)
      car.classList.toggle('right', i % 2 === 1)
      car.classList.toggle('picked', driver === picked)
      const value = percent(chance.get(driver)), real = won?.driver === driver
      car.querySelector('b').textContent = real ? `${value}, won` : value
      car.setAttribute('aria-pressed', driver === picked)
      car.setAttribute('aria-label', `${full(driver)}, slot ${i + 1}, ${value} to win${real ? ', won the race' : ''}`)
    })
    $('hint').textContent = picked ? `Now ${press} the slot for ${surname(picked)}${press === 'click' ? ', or use the up and down arrow keys' : ''}.`
      : mode === 'weekend' ? (yours ? `Not used ${early()}. Your grid is kept.`
        : race.upcoming ? 'The grid is not known yet. Move a car or paste a grid to try one.' : 'Not used before the weekend. Move a car to use it.')
      : `Drag a car to a new slot. Or ${press} it, then ${press} the slot.`
    $('reset').disabled = !yours
    $('reset').textContent = race.upcoming ? 'Reset' : 'Back to the real grid'
    $('remove').hidden = !picked || order.length < 4
    if (picked) $('remove').textContent = `Take ${surname(picked)} out`
    $('outs').hidden = !out.length
    $('outs').replaceChildren('Not racing:', ...out.map(driver => {
      const back = make('button', '', `Put ${surname(driver)} back`)
      back.type = 'button'
      back.dataset.driver = driver
      return back
    }))
  }

  function drawList(rows, compare, yours) {
    const before = compare && new Map(compare.map(row => [row.driver, row.win]))
    const top = Math.max(1, ...rows.flatMap(row => row.reasons.map(reason => Math.abs(Math.log2(reason.factor)))))
    open ??= rows[0].driver
    $('chances').classList.toggle('past', !race.upcoming)
    $('result-title').hidden = race.upcoming
    $('tick-key').hidden = !before
    $('tick-text').textContent = yours && !race.upcoming ? 'Win chance from the real grid' : `Win chance ${early()}`
    $('list').replaceChildren(...rows.map(row => {
      const item = make('li'), button = make('button', 'row'), who = make('span', 'who'), bar = make('span', 'bar')
      const dot = make('i'), name = make('span'), podium = make('i', 'p'), win = make('i', 'w')
      dot.style.background = COLOURS[row.team] ?? '#cfd3d8'
      name.append(make('span', 'first', full(row.driver).slice(0, -surname(row.driver).length)), surname(row.driver))
      who.append(dot, name)
      podium.style.width = `${100 * row.podium}%`
      win.style.width = `${100 * row.win}%`
      bar.append(podium, win)
      if (before?.has(row.driver) && Math.max(row.win, before.get(row.driver)) >= 0.005) {
        const tick = make('i', 'tick')
        tick.style.left = `${100 * before.get(row.driver)}%`
        bar.append(tick)
      }
      button.type = 'button'
      button.dataset.driver = row.driver
      button.append(who, bar, make('span', '', percent(row.win)), make('span', 'other', percent(row.podium)))
      if (!race.upcoming) button.append(make('span', 'other', place(row.finish)))
      const shown = row.driver === open
      button.setAttribute('aria-expanded', shown)
      button.setAttribute('aria-label', `${full(row.driver)}, ${D.teams[row.team]}. Win ${percent(row.win)}, podium ${percent(row.podium)}.${race.upcoming ? '' : ` Result: ${place(row.finish)}.`}`)
      item.append(button)
      if (shown) item.append(reasons(row, top))
      return item
    }))
  }

  function reasons(row, top) {
    const box = make('div', 'why')
    box.append(make('p', '', `${D.teams[row.team]}. Compared with an average driver in this race:`))
    for (const {name, factor} of row.reasons) {
      const line = make('div'), beam = make('span', 'beam'), bar = make('i', factor < 1 ? 'less' : '')
      bar.style.width = `${50 * Math.abs(Math.log2(factor)) / top}%`
      bar.style[factor < 1 ? 'right' : 'left'] = '50%'
      beam.append(bar)
      line.append(make('span', '', name), beam, make('b', '', times(factor)))
      box.append(line)
    }
    return box
  }

  $('field').addEventListener('click', event => {
    if (dragged) return
    const car = event.target.closest('.car'), slot = event.target.closest('.slot')
    const target = car ? order.indexOf(car.dataset.driver) : slot ? Number(slot.dataset.slot) : -1
    if (target < 0) return
    if (!picked) picked = car?.dataset.driver ?? null
    else {
      if (order[target] !== picked) {
        move(picked, target)
        $('status').textContent = `${full(picked)} is now in slot ${target + 1}.`
        keep()
      }
      picked = null
    }
    draw()
  })
  $('field').addEventListener('keydown', event => {
    if (!picked) return
    const step = {ArrowUp: -1, ArrowDown: 1}[event.key], at = order.indexOf(picked)
    if (event.key === 'Escape') picked = null
    else if (step && order[at + step]) {
      move(picked, at + step)
      $('status').textContent = `Slot ${at + step + 1}.`
      keep()
    } else return
    event.preventDefault()
    draw()
  })
  $('field').addEventListener('pointerdown', event => {
    const car = event.target.closest('.car')
    dragged = false
    // A finger drags only by the car itself, so that the page still scrolls.
    if (!car || event.button || event.pointerType === 'touch' && !event.target.closest('svg')) return
    const field = $('field').getBoundingClientRect(), box = car.getBoundingClientRect(), driver = car.dataset.driver
    const grab = {x: event.clientX - box.left, y: event.clientY - box.top}
    const follow = now => {
      if (!dragged && Math.hypot(now.clientX - event.clientX, now.clientY - event.clientY) < 6) return
      if (!dragged) {
        dragged = true
        picked = null
        car.setPointerCapture(event.pointerId)
        car.classList.add('drag')
      }
      const shift = $('field').getBoundingClientRect()
      const x = now.clientX - shift.left - grab.x, y = now.clientY - shift.top - grab.y
      const right = x + field.width / 4 > field.width / 2 ? 1 : 0
      const slot = Math.min(order.length - 1, Math.max(0, 2 * Math.round((y / STEP - right) / 2) + right))
      if (order[slot] !== driver) {
        move(driver, slot)
        draw()
      }
      const at = order.indexOf(driver)
      car.style.transform = `translate(${x - at % 2 * field.width / 2}px,${y - at * STEP}px)`
    }
    const drop = () => {
      removeEventListener('pointermove', follow)
      removeEventListener('pointerup', drop)
      removeEventListener('pointercancel', drop)
      if (!dragged) return
      car.classList.remove('drag')
      car.style.transform = ''
      keep()
      draw()
      setTimeout(() => { dragged = false })
    }
    addEventListener('pointermove', follow)
    addEventListener('pointerup', drop)
    addEventListener('pointercancel', drop)
  })

  $('list').addEventListener('click', event => {
    const row = event.target.closest('.row')
    if (!row) return
    open = open === row.dataset.driver ? '' : row.dataset.driver
    draw()
    $('list').querySelector(`[data-driver="${row.dataset.driver}"]`).focus()
  })
  $('weekend').addEventListener('click', () => { mode = 'weekend'; picked = null; draw() })
  $('grid').addEventListener('click', () => { mode = 'grid'; draw() })
  $('reset').addEventListener('click', () => { out = []; order = startOrder(); picked = null; keep(); draw() })
  $('remove').addEventListener('click', () => {
    out.push(picked)
    order = order.filter(driver => driver !== picked)
    picked = null
    mode = 'grid'
    keep()
    draw()
  })
  $('outs').addEventListener('click', event => {
    const driver = event.target.dataset.driver
    if (!driver) return
    out = out.filter(other => other !== driver)
    order.push(driver)
    mode = 'grid'
    keep()
    draw()
  })
  const showPaste = shown => {
    $('paste').hidden = !shown
    $('open-paste').setAttribute('aria-expanded', shown)
    if (shown) $('paste-text').focus()
  }
  $('open-paste').addEventListener('click', () => showPaste($('paste').hidden))
  $('close-paste').addEventListener('click', () => showPaste(false))
  $('paste').addEventListener('submit', event => {
    event.preventDefault()
    const names = everyone().map(driver => ({driver, surname: surname(driver), code: D.drivers[driver][2]}))
    const found = M.readGrid($('paste-text').value, names), missing = order.filter(driver => !found.includes(driver))
    if (!found.length) {
      draw()
      $('hint').textContent = 'No driver of this race was found in the text.'
      return
    }
    order = [...found, ...missing]
    out = out.filter(driver => !found.includes(driver))
    mode = 'grid'
    picked = null
    keep()
    showPaste(false)
    draw()
    const behind = missing.slice(0, 4).map(surname).join(', ') + (missing.length > 4 ? ` and ${missing.length - 4} more` : '')
    $('hint').textContent = missing.length ? `Placed from the text: ${found.length}. Not in it, so at the back: ${behind}.` : `All ${found.length} drivers placed.`
  })

  const seasons = [...new Set(D.races.map(item => item.season))].reverse()
  $('race').append(...seasons.map(season => {
    const group = make('optgroup')
    group.label = season
    group.append(...D.races.filter(item => item.season === season).map(item => {
      const option = make('option', '', title(item) + (item.upcoming ? ' (next)' : ''))
      option.value = item.id
      return option
    }))
    return group
  }))
  $('race').addEventListener('change', event => choose(event.target.value))
  const step = by => choose(D.races[D.races.indexOf(race) + by].id)
  $('earlier').addEventListener('click', () => step(-1))
  $('later').addEventListener('click', () => step(1))
  addEventListener('hashchange', () => { if (location.hash.slice(6) !== race.id) choose(location.hash.slice(6)) })

  const check = D.check
  $('record').textContent = check ? `From ${check.first_season} to ${check.last_season} the favourite won ${check.race.favourite_won} of ${check.races} races. `
    + `With only the grid order, as for the next race here, it was ${check.grid_only.favourite_won}. The model was designed on these races, so expect a little less.` : ''
  $('built').textContent = `Built ${day(D.created_at.slice(0, 10))} from F1DB ${D.sources[0].version}. The data ends with the ${title(last)}.`
  choose(location.hash.slice(6))
}
