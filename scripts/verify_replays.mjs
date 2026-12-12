// Integration audit for a complete private archive, after export.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {evaluation, stages, start} from '../dashboard/model.mjs'

const {calendar, saved, official} = JSON.parse(readFileSync(process.argv[2] || 'dist/desk.json','utf8'))
const archive = calendar.races.filter(r=>r.resultPath)
assert.equal(archive.length,24)
let snapshots = 0
let matching = 0
for (const race of calendar.races) {
  const forecasts = stages(saved,race,Infinity)
  if (!race.resultPath) {
    assert.equal(forecasts.length,0)
    continue
  }
  const expected = race.sessions.Sprint ? [0,1,3,4] : [0,3,4]
  assert.deepEqual(forecasts.map(f=>f.completed.length),expected)
  const result = official[race.sessions.Race].rows
  const byId = new Map(result.map(row=>[row.id,row]))
  assert.equal(byId.size,race.sessions.Race.startsWith('2026')?22:20)
  const winner = result.find(r=>r.finish===1)
  for (const [i,f] of forecasts.entries()) {
    assert.equal(f.mode,'reconstructed')
    assert.ok(Date.parse(f.cutoff)<start(race))
    assert.equal(f.used.includes('Q'),i===expected.length-1)
    assert.ok(f.used.every(code=>f.completed.includes(code) && code!=='R'))
    const stats = evaluation(f,forecasts[i-1],result)
    assert.equal(stats.winner,winner.driver)
    assert.equal(stats.rows.length,byId.size)
    assert.equal(stats.count,result.filter(r=>Number.isInteger(r.finish)).length)
    for (const row of stats.rows) {
      assert.ok(row.pos && row.actual)
      assert.deepEqual(row.actual,byId.get(row.id))
      assert.equal(row.missed,row.actual.finish ? Math.abs(row.pos-row.actual.finish) : null)
    }
    matching += stats.count
    snapshots++
  }
}
assert.equal(snapshots,78)
console.log('Verified',archive.length,'race classifications and',snapshots,'cutoffs with',matching,'scored driver comparisons.')
