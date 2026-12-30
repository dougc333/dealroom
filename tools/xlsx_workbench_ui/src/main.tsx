import React from 'react'
import ReactDOM from 'react-dom/client'
import { installStaticFetchFallback } from './staticApi'
import App from './App'
import './styles.css'

installStaticFetchFallback()

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
