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

// Remotion compositions: React, Remotion, the player, transitions, shapes, noise, paths, the in-browser
// renderer and the JSX compiler, as one module for the sandboxed composition player.
const remotionTarget = join(root, 'public', 'vendor', 'remotion')
mkdirSync(remotionTarget, { recursive: true })
const remotionEntry = `export * as React from 'react'
export { createRoot } from 'react-dom/client'
export * as remotion from 'remotion'
export { Player } from '@remotion/player'
export * as transitions from '@remotion/transitions'
export { fade } from '@remotion/transitions/fade'
export { slide } from '@remotion/transitions/slide'
export { wipe } from '@remotion/transitions/wipe'
export { flip } from '@remotion/transitions/flip'
export { clockWipe } from '@remotion/transitions/clock-wipe'
export { none } from '@remotion/transitions/none'
export * as shapes from '@remotion/shapes'
export * as noise from '@remotion/noise'
export * as paths from '@remotion/paths'
export { Video as MediaVideo, Audio as MediaAudio } from '@remotion/media'
export { renderMediaOnWeb, canRenderMediaOnWeb } from '@remotion/web-renderer'
export { transform } from 'sucrase'`
await build({ stdin: { contents: remotionEntry, resolveDir: root, loader: 'js' }, bundle: true, format: 'esm', platform: 'browser',
  define: { 'process.env.NODE_ENV': '"production"' }, minify: true, legalComments: 'eof',
  outfile: join(remotionTarget, 'remotion.bundle.js'), logLevel: 'warning' })
copyFileSync(join(root, 'node_modules', 'remotion', 'LICENSE.md'), join(remotionTarget, 'LICENSE.md'))
