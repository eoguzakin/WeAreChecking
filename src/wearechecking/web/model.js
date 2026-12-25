// The win model in the browser. The arithmetic is the same as in winner.py, and a test compares the two.
{
  const FROM_GRID = {log_grid: slot => Math.log(slot), grid: slot => slot, pole: slot => Number(slot === 1)}
  const sum = values => values.reduce((total, value) => total + value, 0)

  // What each input adds to each driver's score. `field` holds {values: {input: number}, slot}.
  function parts(model, field) {
    return field.map(({values, slot}) => model.inputs.map((name, i) => {
      const value = name in FROM_GRID ? FROM_GRID[name](slot) : values[name]
      return (value - model.mean[i]) / model.scale[i] * model.weights[i]
    }))
  }

  // Chance of first place: the exponential of each score, divided by the total.
  function winChances(score, sharpness) {
    const top = Math.max(...score), values = score.map(s => Math.exp(sharpness * (s - top))), total = sum(values)
    return values.map(value => value / total)
  }

  // Chance of a podium in a race where cars can retire and team-mates share good and bad days. See race.py.
  function podiumChances(score, teams, retirement, {team_day, days, day_weights, step}) {
    const cars = score.map((_, i) => i), names = [...new Set(teams)], kinds = days.map((_, d) => d)
    const from = -Math.max(...score) - 4 * team_day - 11, to = -Math.min(...score) + 4 * team_day + 4
    const rates = score.map(s => days.map(day => Math.exp(s + team_day * day))), podium = score.map(() => 0)
    // Chances that zero, one or two cars are ahead, for two groups together.
    const join = (a, b) => [a[0] * b[0], a[1] * b[0] + a[0] * b[1], a[2] * b[0] + a[1] * b[1] + a[0] * b[2]]
    const groups = names.map(name => cars.filter(i => teams[i] === name))
    for (let k = 0; from + k * step < to; k++) {
      const clock = Math.exp(from + k * step)
      const running = rates.map(row => row.map(rate => Math.exp(-rate * clock)))
      const count = (group, d) => group.reduce((all, i) => {
        const done = (1 - retirement) * (1 - running[i][d])
        return join(all, [1 - done, done, 0])
      }, [1, 0, 0])
      const counts = groups.map(group => [0, 1, 2].map(n => sum(kinds.map(d => day_weights[d] * count(group, d)[n]))))
      groups.forEach((group, g) => {
        const others = counts.reduce((all, item, other) => other === g ? all : join(all, item), [1, 0, 0])
        for (const i of group) for (const d of kinds) {
          const arriving = (1 - retirement) * rates[i][d] * clock * running[i][d] * step
          podium[i] += day_weights[d] * arriving * sum(join(count(group.filter(j => j !== i), d), others))
        }
      })
    }
    return podium
  }

  // The field with its chances, and how each group of inputs moves a driver away from the average one.
  function predict(model, field, groups, race) {
    const split = parts(model, field)
    const score = split.map(sum), win = winChances(score, model.sharpness[0])
    const podium = podiumChances(score.map(s => model.race.sharpness * s), field.map(entry => entry.team), model.race.retirement, race)
      .map((chance, i) => Math.max(chance, win[i]))
    const used = groups.map(group => ({...group, at: group.inputs.map(name => model.inputs.indexOf(name))}))
      .filter(group => group.at.every(i => i >= 0))
    const byGroup = used.map(group => {
      const added = split.map(row => model.sharpness[0] * sum(group.at.map(i => row[i])))
      const average = sum(added) / added.length
      return added.map(value => Math.exp(value - average))
    })
    return field.map((entry, i) => ({
      ...entry, win: win[i], podium: podium[i],
      reasons: used.map((group, g) => ({name: group.name, factor: byGroup[g][i]}))
    }))
  }

  // The drivers in the order in which pasted text names them. A code such as VER counts where no surname is found.
  function readGrid(text, drivers) {
    const plain = value => ` ${value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^A-Za-z0-9]+/g, ' ')} `
    const words = plain(text), lower = words.toLowerCase(), found = new Map()
    const search = (inside, word) => {
      for (const entry of drivers) {
        const at = found.has(entry.driver) ? -1 : inside.indexOf(word(entry))
        if (at >= 0) found.set(entry.driver, at)
      }
    }
    search(lower, entry => plain(entry.surname).toLowerCase())
    search(words, entry => ` ${entry.code} `)
    if (!found.size) search(lower, entry => ` ${entry.code.toLowerCase()} `)
    return [...found].sort((a, b) => a[1] - b[1]).map(([driver]) => driver)
  }

  globalThis.F1_MODEL = {parts, podiumChances, winChances, predict, readGrid}
}
