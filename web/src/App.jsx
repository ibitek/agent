import { lazy, Suspense } from 'react'
import { usePath } from './site/router.js'

const Workspace = lazy(() => import('./workspace.jsx'))
const Site = lazy(() => import('./site/Site.jsx'))

// Public pages live at the root; the workspace lives under /app.
export function isWorkspace(path) { return path === '/app' || path.startsWith('/app/') }

export default function App() {
  const path = usePath()
  return <Suspense fallback={<div className="boot" aria-busy="true"/>}>{isWorkspace(path) ? <Workspace/> : <Site path={path}/>}</Suspense>
}
