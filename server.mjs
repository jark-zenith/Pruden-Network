// PRUDEN Network Core entry point. See core/app.mjs.
import { createCore, VERSION } from './core/app.mjs'

const PORT = Number(process.env.PORT || 8787)
const HOST = process.env.HOST || '0.0.0.0'
const core = createCore()

core.server.listen(PORT, HOST, () => {
  console.log(`PRUDEN Network Core ${VERSION} listening on ${HOST}:${PORT}`)
  console.log(`  storage:  ${core.config.dbPath}`)
  console.log(`  commerce: ${core.config.commerceUrl}`)
})

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, async () => {
    console.log(`\n${signal}: closing PRUDEN Network Core`)
    await core.close()
    process.exit(0)
  })
}
