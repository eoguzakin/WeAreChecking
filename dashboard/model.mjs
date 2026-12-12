// Shared by the offline exporter and the file picker. Project only display fields.
const check = (ok, msg = 'Invalid weekend forecast') => {
  if (!ok) throw new Error(msg)
}
const string = value => {
  check(typeof value === 'string' && value.trim() && value.length <= 150)
  return value
}
const positive = n => Number.isSafeInteger(n) && n > 0
const stamp = value => {
  check(/(Z|[+-]\d\d:\d\d)$/.test(string(value)) && Number.isFinite(Date.parse(value)), 'Invalid timestamp')
  return new Date(value).toISOString()
}
export const start = race => Date.parse(race.sessions.Race)
export const nextRace = (calendar, now) => calendar.races.filter(r => start(r) > now)
  .sort((a,b) => start(a)-start(b))[0]

export function project(doc, calendar) {
  check(doc?.schema_version === 1 && doc.mode === 'reconstructed' && Array.isArray(doc.forecasts),
    'Expected a reconstructed weekend forecast.json (schema 1)')
  const targets = doc.forecasts.filter(f => f.session === 'R')
  check(targets.length === 1, 'Expected one Grand Prix forecast')
  const [f] = targets
  const time = stamp(f.start_utc)
  const race = calendar.races.find(r => r.circuit === doc.circuit_id && start(r) === Date.parse(time))
  check(race, 'Circuit and Grand Prix start do not match the saved calendar')
  const cutoff = stamp(doc.cutoff_utc)
  check(cutoff < time, 'Cutoff must precede the Grand Prix')
  const codes = {'Practice 1':'FP1','Practice 2':'FP2','Practice 3':'FP3',Qualifying:'Q',Sprint:'S','Sprint Qualifying':'SQ'}
  const possible = Object.entries(race.sessions).filter(([,t]) => Date.parse(t)<Date.parse(cutoff))
    .map(([s]) => codes[s])
  const completed = doc.completed_sessions
  check(Array.isArray(completed) && completed.every(c => possible.includes(c)), 'Invalid completed sessions')
  check(Array.isArray(f.observations_used) && f.observations_used.every(c => completed.includes(c)),
    'Observation outside completed sessions')
  check(Array.isArray(f.ranking) && f.ranking.length && f.ranking.length <= 100)
  const ids = new Set()
  const ranking = f.ranking.map(row => {
    const id = string(row.driver_id)
    check(!ids.has(id) && positive(row.predicted_position), 'Duplicate identity or invalid position')
    ids.add(id)
    return {id, pos:row.predicted_position, driver:string(row.driver), team:string(row.team)}
  }).sort((a,b) => a.pos-b.pos)
  check(ranking.every((r,i) => r.pos === i+1), 'Nonconsecutive ranks')
  const pace = {}
  for (const [code, cohort] of Object.entries(f.practice_pace ?? {})) {
    check(/^FP[123]$/.test(code) && f.observations_used.includes(code))
    const rows = Object.entries(cohort)
    check(rows.length >= 2)
    const {compound, first_tyre_lap:first, last_tyre_lap:last, lap_count:laps} = rows[0][1]
    check(positive(first) && positive(laps) && laps >= 3 && last === first+laps-1)
    const times = rows.map(([id,p]) => {
      check(ids.has(id) && Number.isFinite(p.seconds_per_lap) && p.seconds_per_lap>0)
      check(p.compound === compound && p.first_tyre_lap === first && p.last_tyre_lap === last &&
        p.lap_count === laps, 'Mismatched practice cohort')
      return {id,seconds:p.seconds_per_lap}
    }).sort((a,b) => a.seconds-b.seconds)
    pace[code] = {compound:string(compound),first,last,laps,times,
      flags:rows.every(([,p]) => p.flag_feed_available === true),
      pits:rows.every(([,p]) => p.pit_feed_available === true)}
  }
  return {time, cutoff, created:stamp(doc.created_at), observed:stamp(doc.source_observed_at),
    qualified:positive(doc.qualifying_count) ? doc.qualifying_count : null,
    mode:doc.mode, snapshot:string(doc.snapshot_id), used:f.observations_used, completed, ranking, pace}
}

export const key = f => [f.time,f.cutoff,f.created,f.snapshot].join('/')
export function merge(saved, additions) {
  const all = new Map(saved.map(f => [key(f),f]))
  for (const f of additions) {
    const prior = all.get(key(f))
    check(!prior || JSON.stringify(prior) === JSON.stringify(f), 'Conflicting revision of a saved forecast')
    all.set(key(f), f)
  }
  return [...all.values()].sort((a,b) => key(a).localeCompare(key(b)))
}
export function stages(saved, race, now) {
  return saved.filter(f => Date.parse(f.time) === start(race) && Date.parse(f.cutoff) <= now)
}
export function changes(current, baseline) {
  const before = new Map(baseline?.ranking.map(r => [r.id,r.pos]))
  return current.ranking.map(r => ({...r, old:before.get(r.id),
    delta:before.has(r.id) ? before.get(r.id)-r.pos : null}))
}
export function label(f) {
  if (f.completed.includes('Q')) return 'After qualifying'
  if (f.completed.includes('S')) return 'After sprint'
  if (f.completed.includes('SQ')) return 'After sprint qualifying'
  if (f.completed.includes('FP3')) return 'After practice'
  return f.completed.length ? 'After '+f.completed.at(-1) : 'Before practice'
}

// Attach the fixed official result only after selecting a forecast. No row-order matching.
export function evaluation(f, baseline, official = []) {
  const results = new Map(official.map(r => [r.id,r]))
  check(results.size === official.length, 'Duplicate official driver')
  const rows = changes(f,baseline).map(r => {
    const actual = results.get(r.id)
    results.delete(r.id)
    const missed = positive(actual?.finish) ? Math.abs(r.pos-actual.finish) : null
    return {...r, actual, missed}
  })
  for (const actual of results.values()) {
    rows.push({id:actual.id, driver:actual.driver, team:actual.team, pos:null, delta:null, actual, missed:null})
  }
  const scored = rows.filter(r=>r.missed !== null)
  const mae = scored.length ? scored.reduce((sum,r)=>sum+r.missed,0)/scored.length : null
  return {rows,mae,count:scored.length,winner:official.find(r=>r.finish===1)?.driver}
}
