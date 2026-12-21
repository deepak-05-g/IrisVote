import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import PrototypeNotice from './components/PrototypeNotice.tsx'
import { OfficerSessionProvider } from './components/OfficerAccess'

const root = document.getElementById('root')!;
createRoot(root).render(
  <StrictMode>
    <OfficerSessionProvider>
      <PrototypeNotice />
      <App />
    </OfficerSessionProvider>
  </StrictMode>,
)
