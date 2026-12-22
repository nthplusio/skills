// A second reporter beside Node's console output. Keep test names scoped to files.
import { relative } from 'node:path'

export default async function * results(events) {
  for await (const { type, data } of events) {
    if (type !== 'test:pass' && type !== 'test:fail') continue
    const outcome = data.skip ? 'skip' : data.todo ? 'todo' : type.slice(5)
    const id = `${relative(process.cwd(), data.file)}::${data.name}`
    yield JSON.stringify({ id, outcome, durationMs: data.details.duration_ms }) + '\n'
  }
}
