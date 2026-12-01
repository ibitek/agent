// Bundles three.js into one ES module the sandboxed motion player receives from the page.
// The page fetches it from its own origin and hands it to the iframe, so no CORS headers are needed.
import { build } from 'esbuild'
import { copyFileSync, mkdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const target = join(root, 'public', 'vendor', 'three')
mkdirSync(target, { recursive: true })
await build({ entryPoints: [join(root, 'node_modules', 'three', 'build', 'three.module.js')], bundle: true, format: 'esm',
  minify: true, legalComments: 'eof', outfile: join(target, 'three.bundle.js'), logLevel: 'warning' })
copyFileSync(join(root, 'node_modules', 'three', 'LICENSE'), join(target, 'LICENSE'))
