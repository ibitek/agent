// Bundles three.js and the addons motion modules use into one ES module the sandboxed motion player receives.
// The page fetches it from its own origin and hands it to the iframe, so no CORS headers are needed.
// Addons are exposed on the same namespace: THREE.SVGLoader, THREE.RoomEnvironment, THREE.RoundedBoxGeometry, ...
import { build } from 'esbuild'
import { copyFileSync, mkdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const target = join(root, 'public', 'vendor', 'three')
mkdirSync(target, { recursive: true })
const entry = `export * from 'three'
export { SVGLoader } from 'three/addons/loaders/SVGLoader.js'
export { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
export { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
export * as BufferGeometryUtils from 'three/addons/utils/BufferGeometryUtils.js'
export { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js'
export { RenderPass } from 'three/addons/postprocessing/RenderPass.js'
export { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js'
export { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js'
export { OutputPass } from 'three/addons/postprocessing/OutputPass.js'
export { Reflector } from 'three/addons/objects/Reflector.js'
export { SimplexNoise } from 'three/addons/math/SimplexNoise.js'`
await build({ stdin: { contents: entry, resolveDir: root, loader: 'js' }, bundle: true, format: 'esm',
  minify: true, legalComments: 'eof', outfile: join(target, 'three.bundle.js'), logLevel: 'warning' })
copyFileSync(join(root, 'node_modules', 'three', 'LICENSE'), join(target, 'LICENSE'))
