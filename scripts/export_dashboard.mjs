// Node 20+, no packages. Run from the repository root.
import {createHash} from 'node:crypto'
import {copyFileSync, mkdirSync, readFileSync, readdirSync, writeFileSync} from 'node:fs'
import {join} from 'node:path'
import {project,merge} from '../dashboard/model.mjs'

const [reports='reports/weekends', out='dist', results] = process.argv.slice(2)
const read = path => JSON.parse(readFileSync(path,'utf8'))
const calendar = read('dashboard/calendar.json')
const official = {}
if (results) {
  const source = read(results)
  for (const race of calendar.races.filter(r=>r.resultPath)) {
    const time = race.sessions.Race
    const {rows, observed} = source[time] ?? {}
    if (!Array.isArray(rows) || !rows.length || new Set(rows.map(x=>x.id)).size !== rows.length ||
        rows.filter(x=>x.finish===1).length !== 1 || !Number.isFinite(Date.parse(observed))) {
      throw new Error('Invalid or missing official results for '+time)
    }
    official[time] = {observed, rows:rows.map(({id,driver,team,finish,status})=>{
      if (![id,driver,team].every(x=>typeof x==='string' && x.length>0) ||
          !(finish===null || (Number.isInteger(finish) && finish>0)) ||
          (finish===null && !status) || (finish && ['DNS','DSQ','DQ','DNC','DNQ'].includes(status))) {
        throw new Error('Invalid official driver at '+time)
      }
      return {id,driver,team,finish,status}
    })}
  }
}
const records = []
for (const folder of readdirSync(reports,{withFileTypes:true})) {
  if (!folder.isDirectory()) continue
  const path = join(reports,folder.name)
  const raw = readFileSync(join(path,'forecast.json'))
  const digest = createHash('sha256').update(raw).digest('hex')
  if (digest !== read(join(path,'checksums.json'))['forecast.json']) {
    throw new Error('Forecast checksum mismatch in '+folder.name)
  }
  try {
    records.push(project(JSON.parse(raw),calendar))
  } catch (error) {
    throw new Error(folder.name+': '+error.message)
  }
}
const saved = merge([],records)
mkdirSync(out,{recursive:true})
for (const file of ['index.html','desk.css','app.mjs','model.mjs','circuit.svg']) {
  copyFileSync(join('dashboard',file),join(out,file))
}
writeFileSync(join(out,'desk.json'),JSON.stringify({calendar,saved,official})+'\n')
console.log('Exported', saved.length, 'saved race forecasts and', calendar.races.length,'weekends.')
