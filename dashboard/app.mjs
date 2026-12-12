import {project, merge, stages, start, label, evaluation, nextRace} from './model.mjs'

const $ = id => document.getElementById(id)
const app = $('app')
const safe = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
const pad = n => String(n).padStart(2,'0')
const flag = race => race.country === 'BH' ? '<i class="bh" aria-hidden="true"></i>' :
  '<span class="flag">'+String.fromCodePoint(...[...race.country].map(x => x.charCodeAt(0)+127397))+'</span>'
const fmt = (t,zone,options) => new Date(t).toLocaleString('en-GB',{timeZone:zone,...options})
const day = (t,z) => fmt(t,z,{day:'numeric',month:'short'})
const hour = (t,z) => fmt(t,z,{hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
const stamp = t => day(t,'UTC')+' · '+hour(t,'UTC')+' UTC'
const year = r => r.sessions.Race.slice(0,4)
const id = r => year(r)+'-'+r.slug
const source = r => 'https://www.formula1.com/en/racing/'+year(r)+'/'+r.slug
const weekend = r => {
  const a = day(Object.values(r.sessions)[0],r.zone), b = day(start(r),r.zone)
  return (a.split(' ')[1] === b.split(' ')[1] ? a.split(' ')[0] : a)+'–'+b+' '+year(r)
}
const key = 'wearechecking.imports.v1'
let outcomes, calendar, bundled, saved, race, records, index, baseline, session, utc = false
let warning = ''
const eligible = r => stages(saved,r,Date.now())
const next = () => nextRace(calendar,Date.now())

function card(r) {
  const n = eligible(r).length
  return `<a class="racecard" href="#${id(r)}">
    <div class="line">${flag(r)}<small>R${pad(r.round)} · ${year(r)}</small></div>
    <strong>${r.name} GP</strong>
    <span>${day(start(r),r.zone)} · ${r.city}</span>
    ${n ? `<b>${n} saved · ${r.sessions.Sprint?"Sprint":"Standard"}</b>` : ''}
  </a>`
}
function archiveView() {
  const races = calendar.races.filter(r=>year(r)==='2026')
  const count = races.filter(r=>eligible(r).length).length
  const total = races.reduce((sum,r)=>sum+eligible(r).length,0)
  return `<section class="archiveIntro">
    <div class="eyebrow">Season archive</div><h1>2026 replays</h1>
    <strong>${count} of ${races.length} Grands Prix · ${total} saved forecasts</strong>
    <p>Reconstructed after the season. Compare the predicted order with the official finish at each cutoff. Sprint weekends include an extra update after the sprint.</p>
    <a href="https://www.formula1.com/en/results/2026/races">Official 2026 results</a>
  </section><div class="grid season">${races.map(card).join('')}</div>
    <h2>Earlier replays</h2><div class="grid">${calendar.races.filter(r=>year(r)==='2024').map(card).join('')}</div>`
}
function calendarView() {
  const seasons = [...new Set(calendar.races.map(year))].sort().reverse()
  return `<h1>Race calendar</h1><p>Dates in track time · <a href="https://www.formula1.com/en/racing/${seasons[0]}">Formula 1 calendar</a> checked ${calendar.checked}</p>`+
    seasons.map(y => `<h2>${y}</h2><div class="grid">${calendar.races.filter(r => year(r) === y).map(card).join('')}</div>`).join('')
}
function hero() {
  const t = start(race)
  const status = race === next() ? 'Next race' : t > Date.now() ? 'Upcoming' : year(race)+' replay'
  return `<section class="hero ${race.country === 'BH' ? 'sakhir' : ''}">
    <div class="eyebrow">${status} <span>/</span> Round ${pad(race.round)} ${race.sessions.Sprint ? '<em>Sprint</em>' : ''}</div>
    <h1>${flag(race)}${race.name} Grand Prix</h1>
    <div class="venue">${race.track} · ${race.city}</div>
    <div class="facts"><div><small>Weekend</small><strong>${weekend(race)}</strong></div>
    <div><small>Race · Track time</small><strong>${hour(t,race.zone)} <span>/ ${hour(t,'UTC')} UTC</span></strong></div></div>
    </section>`
}
function schedule() {
  const z = utc ? 'UTC' : race.zone
  return `<div class="line"><h2>Weekend schedule</h2>
    <div class="toggle"><button data-zone="track" aria-pressed="${!utc}">Track</button><button data-zone="utc" aria-pressed="${utc}">UTC</button></div></div>
    ${Object.entries(race.sessions).map(([name,t]) => `<div class="slot ${name === 'Race' ? 'race' : ''}">
    <span>${day(t,z)}</span><strong>${name}</strong><time>${hour(t,z)}</time></div>`).join('')}
    <div class="line meta"><a href="${source(race)}" rel="noreferrer">Formula 1 schedule</a><span>Checked ${calendar.checked}</span></div>`
}
function empty() {
  const archive = calendar.races.find(r => year(r)==='2024' && r.slug==='bahrain' && eligible(r).length)
  return `<section class="panel empty"><div class="line"><h2>Race forecast</h2><small>0 saved</small></div>
    <div class="blank">
    <svg width="52" height="44" viewBox="0 0 52 44" fill="none" stroke-width="3" aria-hidden="true">
    <path stroke="#606776" d="M5 39V26h8v13zm17 0V17h8v22zm17 0V9h8v30z"/>
    <path stroke="#ff524b" d="M1 19L20 7l9 2 13-7"/></svg>
    <h3>Forecast not generated</h3>
    <p>No eligible forecast for the ${year(race)} ${race.name} GP. Import a saved run to see rankings and practice pace.</p>
    <a class="primary" href="#replays">Browse 2026 replays</a>
    ${archive ? `<a class="older" href="#${id(archive)}">Bahrain 2024 replay</a>` : ''}
    </div></section>`
}
function options(selected, end) {
  return records.slice(0,end).map((f,i) =>
    `<option value="${i}" ${i===selected?'selected':''}>${label(f)} · ${stamp(f.cutoff)}${records.filter(s=>s.cutoff===f.cutoff).length>1?' · #'+(i+1):''}</option>`).join('')
}
function rankings(f) {
  const result = outcomes[race.sessions.Race]
  const {rows,mae,count,winner} = evaluation(f,records[baseline],result?.rows)
  const missing = f.completed.filter(c=>c.startsWith('FP') && !f.pace[c])
  const gaps = [
    missing.length ? 'No matched stint in '+missing.join(', ')+'.' : '',
    f.qualified && f.qualified < f.ranking.length ?
      'Qualifying positions available for '+f.qualified+' of '+f.ranking.length+' drivers. The others retain earlier evidence.' : ''
  ].filter(Boolean).join(' ')
  return `<section class="panel ranks">
    <div class="line"><h2>Race forecast</h2><span class="tag">Reconstructed</span></div>
    <p>Historical replay using a retrospective qualifying roster. These rankings were not issued at the time. No win probabilities or verified grid.</p>
    <div class="selectors">
      <label>Saved cutoff<select id="stage">${options(index,records.length)}</select></label>
      <label>Compare with<select id="baseline" ${index ? '' : 'disabled'}>${options(baseline,index)||'<option>No earlier snapshot</option>'}</select></label>
    </div>
    ${gaps ? '<p class="coverage">'+safe(gaps)+'</p>':''}
    <div class="stats">
      <div><small>Predicted P1</small><strong>${safe(rows[0].driver)}</strong></div>
      <div><small>Actual P1</small><strong>${safe(winner ?? '—')}</strong></div>
      <div><small>Mean error</small><strong>${mae===null?'—':mae.toFixed(2)}</strong></div>
    </div>
    ${result ? `<div class="line meta"><span>Absolute error in places · ${count} ranked matches</span>
      <a href="https://www.formula1.com${race.resultPath}" rel="noreferrer">Official result</a></div>` :
      '<p>Official result unavailable.</p>'}
    <table class="comparison"><thead><tr><th>Driver</th><th>Predicted</th><th>Actual</th><th>Missed</th><th>Move</th></tr></thead><tbody>
    ${rows.map(r => {
      const a = r.actual
      const finish = a ? [a.finish,a.status].filter(Boolean).join(' ') : 'No match'
      return `<tr><td><strong>${safe(r.driver)}</strong><span class="team">${safe(r.team)}</span></td>
        <td>${r.pos ?? '—'}</td><td>${safe(finish)}</td><td class="${r.missed===0?'up':''}">${r.missed ?? '—'}</td>
        <td class="${r.delta>0?'up':r.delta<0?'down':''}">${r.delta===null?'—':r.delta>0?'+'+r.delta:r.delta}</td></tr>`
    }).join('')}
    </tbody></table>
    <p>Missed is the distance between prediction and official finish. Move shows places gained (+) or lost (−) since the comparison cutoff.</p>
    <p>Only matched numeric finishes count toward mean error. DNF means retired, DNS did not start, NC unclassified and DSQ disqualified. A dash means no comparison.</p>
  </section>`
}
function pace(f) {
  const codes = Object.keys(f.pace).sort()
  const p = f.pace[session]
  const drivers = new Map(f.ranking.map(r=>[r.id,r.driver]))
  return `<div class="line"><h2>Matched-stint pace</h2><div class="toggle">${codes.map(c =>
    `<button data-session="${c}" aria-pressed="${session===c}">${c}</button>`).join('')}</div></div>`+
    (!p ? '<p>No comparable practice laps at this cutoff.</p>' :
    `<p>${p.times.length} of ${drivers.size} drivers · ${safe(p.compound)} · tyre laps ${p.first}–${p.last} (${p.laps} laps)</p>
    <table><thead><tr><th>Driver</th><th>Median (s)</th><th>Gap (s)</th></tr></thead><tbody>
    ${p.times.map(r => `<tr><td><strong>${safe(drivers.get(r.id))}</strong></td><td>${r.seconds.toFixed(3)}</td>
    <td>${r === p.times[0] ? 'Fastest' : '+'+(r.seconds-p.times[0].seconds).toFixed(3)}</td></tr>`).join('')}
    </tbody></table><p>Gap to the fastest median in this group. Starts within 15 minutes, with matching compound and tyre age. Fuel, traffic and run plans can differ.</p>
    <p>Pit feed ${p.pits?'available':'limited'} · Flag feed ${p.flags?'available':'limited'}</p>`)
}
function forecast() {
  const f = records[index]
  return `${rankings(f)}<aside><section id="pace" class="panel">${pace(f)}</section>
    <section class="panel"><h2>Source details</h2><p>History ${f.used.length?' + '+f.used.join(', '):'only'} · OpenF1 and Jolpica</p>
    <p>Source observed ${safe(f.observed)}<br>Saved ${safe(f.created)}<br>Snapshot ${safe(f.snapshot)}</p>
    <p>Replays use later records. Availability at the original cutoff is unverified. ${id(race)==='2024-bahrain'?'The Bahrain replay roster was reconstructed from later qualifying results.':'OpenF1 qualifying participants are matched to Jolpica identities. Missing practice matches receive no pace weight.'}</p></section>
    <section id="schedule" class="panel">${schedule()}</section></aside>`
}
function desk() {
  const upcoming = calendar.races.filter(r=>start(r)>Date.now() && r!==race).sort((a,b)=>start(a)-start(b)).slice(0,4)
  return `<div class="line controls"><div>${year(race)==='2026' ? '<a href="#replays">2026 replays</a>' : next() && next()!==race ? '<a href="#next">Next race</a>' : 'Race overview'}</div>
    <select aria-label="Choose race" id="choose">${calendar.races.map(r=>`<option value="${id(r)}" ${r===race?'selected':''}>${year(r)} · ${r.name} GP</option>`).join('')}</select></div>
    ${hero()}
    <div id="detail" class="detail">${records.length ? forecast() : empty()+'<section class="panel" id="schedule">'+schedule()+'</section>'}</div>
    ${upcoming.length ? `<div class="line upcoming"><h2>Coming up</h2><a href="#calendar">Full calendar</a></div><div class="grid">${upcoming.map(card).join('')}</div>` : ''}`
}
function pick(i) {
  index = i
  baseline = i-1
  const choices = Object.entries(records[i]?.pace ?? {})
  session = choices.sort((a,b)=>b[1].times.length-a[1].times.length)[0]?.[0]
}
function render() {
  const route = location.hash.slice(1)
  const isCalendar = route==='calendar'
  const isArchive = route==='replays'
  race = calendar.races.find(r=>id(r)===route) || next()
  $('desk').classList.toggle('active',!isCalendar && !isArchive)
  $('replays').classList.toggle('active',isArchive)
  $('calendar').classList.toggle('active',isCalendar)
  records = race ? eligible(race) : []
  pick(records.length-1)
  app.innerHTML = (warning ? '<p role="alert">'+safe(warning)+'</p>' : '')+
    (isArchive ? archiveView() : isCalendar ? calendarView() : race ? desk() : '<h1>No upcoming race on file</h1>'+calendarView())
  window.scrollTo(0,0)
}
app.onchange = e => {
  const {id,value} = e.target
  if (id==='choose') { location.hash=value; return }
  if (id==='stage') pick(Number(value))
  if (id==='baseline') baseline = Number(value)
  $('detail').innerHTML=forecast()
  $(id).focus({preventScroll:true})
}
app.onclick = e => {
  const {zone,session:code} = e.target.dataset
  if (zone) {
    utc = zone==='utc'
    $('schedule').innerHTML=schedule()
    app.querySelector('[data-zone="'+zone+'"]').focus({preventScroll:true})
  }
  if (code) {
    session=code
    $('pace').innerHTML=pace(records[index])
    app.querySelector('[data-session="'+code+'"]').focus({preventScroll:true})
  }
  if (e.target.hasAttribute('data-import')) $('import').click()
}

async function init() {
  const res = await fetch('./desk.json',{cache:'no-store'})
  if (!res.ok) throw new Error('Missing desk.json')
  const data = await res.json()
  calendar = data.calendar
  outcomes = data.official ?? {}
  saved = bundled = data.saved
  try {
    const imports = JSON.parse(localStorage.getItem(key)||'[]')
    saved = merge(bundled,imports.map(d=>project(d,calendar)))
  } catch { warning='Browser imports unavailable. Showing bundled forecasts.' }
  $('import').onclick = () => {
    $('feedback').textContent=''
    $('modal').showModal()
  }
  $('picker').onchange = async event => {
    try {
      const files = [...event.target.files]
      if (!files.length) return
      if (files.some(file=>file.size>2000000)) throw new Error('Choose JSON files under 2 MB each.')
      const docs = await Promise.all(files.map(async f=>JSON.parse(await f.text())))
      const incoming = docs.map(d=>project(d,calendar))
      const updated = merge(saved,incoming)
      if (incoming.some(d=>Date.parse(d.cutoff)>Date.now())) throw new Error('A cutoff is in the future.')
      const prior = JSON.parse(localStorage.getItem(key)||'[]')
      const unique = new Map([...prior,...docs].map(d=>[JSON.stringify(project(d,calendar)),d]))
      localStorage.setItem(key,JSON.stringify([...unique.values()]))
      saved = updated
      warning = ''
      $('modal').close()
      location.hash = id(calendar.races.find(r=>start(r)===Date.parse(incoming.at(-1).time)))
      render()
    } catch (err) { $('feedback').textContent='Import failed. '+err.message }
    finally { event.target.value='' }
  }
  window.addEventListener('hashchange',render)
  render()
  setInterval(()=>{
    if (['','#next'].includes(location.hash) && next()!==race) render()
  },30000)
}
init().catch(()=>{app.textContent='Race data unavailable. Check the dashboard export and reload.'})
