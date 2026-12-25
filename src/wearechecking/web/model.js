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

  // Exact chance of first, and of any podium place, over every ordered top three.
  function chances(score, sharpness) {
    const [first, second, third] = sharpness.map(k => {
      const top = Math.max(...score.map(s => k * s))
      return score.map(s => Math.exp(k * s - top))
    })
    const [allFirst, allSecond, allThird] = [first, second, third].map(sum)
    const win = first.map(value => value / allFirst), podium = [...win], left = score.map(() => 0)
    let total = 0
    win.forEach((chance, i) => second.forEach((value, j) => {
      if (i === j) return
      const pair = chance * value / (allSecond - second[i])
      const rest = pair / (allThird - third[i] - third[j])
      podium[j] += pair
      total += rest
      left[i] += rest
      left[j] += rest
    }))
    return {win, podium: podium.map((chance, i) => chance + third[i] * (total - left[i]))}
  }

  // The field with its chances, and how each group of inputs moves a driver away from the average one.
  function predict(model, field, groups) {
    const split = parts(model, field)
    const {win, podium} = chances(split.map(sum), model.sharpness)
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

  globalThis.F1_MODEL = {chances, parts, predict, readGrid}
}
