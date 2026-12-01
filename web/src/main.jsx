import './theme.js'
import '@fontsource-variable/nunito/wght.css'
import '@fontsource-variable/bricolage-grotesque/standard.css'
import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'

createRoot(document.getElementById('root')).render(
  <React.StrictMode><App /></React.StrictMode>,
)
