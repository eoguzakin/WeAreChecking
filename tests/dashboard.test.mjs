// Synthetic fixtures only. No source feeds or replay outputs required.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {changes, label, merge, nextRace, project, stages, start} from '../dashboard/model.mjs'

const calendar = JSON.parse(readFileSync(new URL('../dashboard/calendar.json',import.meta.url)))
const [opening,second] = calendar.races
const archive = calendar.races.at(-1)
const now = Date.parse('2026-12-12T00:00Z')

function fixture() {
  return {schema_version:1, mode:'reconstructed', snapshot_id:'synthetic', circuit_id:'bahrain',
    cutoff_utc:'2024-02-29T10:00Z', created_at:'2026-12-01T01:00Z', source_observed_at:'2026-12-01T00:00Z',
    completed_sessions:[], private_field:'omit', forecasts:[{session:'Q'},{
      session:'R', start_utc:'2024-03-02T18:00:00+03:00', observations_used:[], practice_pace:{},
      ranking:['a','b'].map((id,i)=>({driver_id:id,driver:id,team:'Example',score:0.3,predicted_position:i+1}))
    }]}
}
test('calendar advances at lights out and excludes testing and the archive',()=>{
  assert.equal(calendar.races.length,25)
  assert.equal(nextRace(calendar,now),opening)
  assert.equal(nextRace(calendar,start(opening)),second)
  assert.equal(nextRace(calendar,Infinity),undefined)
  assert.equal(start(opening),Date.parse('2027-03-14T18:00:00+03:00'))
  for (const r of calendar.races) {
    const times = Object.values(r.sessions).map(Date.parse)
    assert.equal(times.length,5)
    assert.ok(times.every((t,i)=>Number.isFinite(t) && (!i || t>times[i-1])))
    new Intl.DateTimeFormat('en',{timeZone:r.zone}).format(start(r))
  }
})
test('selects only R, strips unused fields and isolates seasons',()=>{
  const record = project(fixture(),calendar)
  assert.equal(label(record),'Before practice')
  assert.equal(stages([record],archive,now).length,1)
  assert.equal(stages([record],opening,now).length,0)
  assert.equal(stages([record],archive,0).length,0)
  assert.doesNotMatch(JSON.stringify(record),/private_field|score/)
})
test('orders by cutoff, deduplicates and matches permanent identities',()=>{
  const first = project(fixture(),calendar)
  const doc = fixture()
  doc.cutoff_utc='2024-03-01T14:00Z'
  doc.completed_sessions=['FP1','FP2','FP3']
  const f = doc.forecasts[1]
  f.observations_used=['FP2']
  const p = {compound:'SOFT',first_tyre_lap:2,last_tyre_lap:4,lap_count:3,seconds_per_lap:94}
  f.practice_pace.FP2={a:p,b:{...p,seconds_per_lap:93}}
  f.ranking[0].predicted_position=2
  f.ranking[1].predicted_position=1
  const second = project(doc,calendar)
  assert.deepEqual(merge([second],[first,second]),[first,second])
  assert.equal(second.pace.FP2.times[0].id,'b')
  assert.equal(changes(second,first)[0].delta,1)
  assert.equal(changes(second,{ranking:[]})[0].delta,null)
  assert.throws(()=>merge([first],[{...first,used:['FP1']}]))
  p.compound='HARD'
  assert.throws(()=>project(doc,calendar))
})
test('rejects unknown races, late cutoffs, future evidence and duplicate identities',()=>{
  for (const invalid of [{mode:'live'},{circuit_id:'other'},{completed_sessions:['Q']},
    {cutoff_utc:'2024-03-02T15:00Z'},{forecasts:[]}]) {
    assert.throws(()=>project({...fixture(),...invalid},calendar))
  }
  const doc=fixture()
  doc.forecasts[1].ranking[1].driver_id='a'
  assert.throws(()=>project(doc,calendar))
})
