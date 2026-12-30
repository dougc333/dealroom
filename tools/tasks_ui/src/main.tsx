import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { installStaticFetchFallback } from './staticApi'
import App from './App'
import './styles.css'

installStaticFetchFallback()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>
)
