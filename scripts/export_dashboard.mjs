// Node 20+, no packages. Run from the repository root.
import {createHash} from 'node:crypto'
import {copyFileSync, mkdirSync, readFileSync, readdirSync, writeFileSync} from 'node:fs'
import {join} from 'node:path'
import {project,merge} from '../dashboard/model.mjs'

const [reports='reports/weekends', out='dist'] = process.argv.slice(2)
const read = path => JSON.parse(readFileSync(path,'utf8'))
const calendar = read('dashboard/calendar.json')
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
writeFileSync(join(out,'desk.json'),JSON.stringify({calendar,saved})+'\n')
console.log('Exported', saved.length, 'saved race forecasts and', calendar.races.length,'weekends.')
