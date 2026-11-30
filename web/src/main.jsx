import './theme.js'
import '@fontsource-variable/nunito/wght.css'
import '@fontsource-variable/bricolage-grotesque/standard.css'
import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import './styles.css'
import './results.css'
import './chat.css'
import './studio.css'
import './builder.css'
import './workspace.css'
import './live.css'
import './kaelia-workspace.css'
import './search.css'
import './kaelia-identity.css'

createRoot(document.getElementById('root')).render(
  <React.StrictMode><App /></React.StrictMode>,
)
