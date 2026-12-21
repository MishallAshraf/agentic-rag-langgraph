import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import { REPLAY } from './api'

const ReplayBanner = REPLAY ? lazy(() => import('./demo/ReplayBanner.tsx')) : null

// The replay demo lives on the portfolio site, which is dark first; a visitor who picked
// light there gets light here (the site stores the choice as "theme"). index.css: [data-demo].
if (REPLAY) {
  document.documentElement.dataset.demo = ''
  try {
    const theme = localStorage.getItem('theme')
    if (theme) document.documentElement.dataset.theme = theme
  } catch { /* storage unavailable: dark */ }
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {ReplayBanner && <Suspense><ReplayBanner /></Suspense>}
    <App />
  </StrictMode>,
)
