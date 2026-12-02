import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import DuplicateReview from './pages/DuplicateReview.tsx'
import IrisEnrollment from './pages/IrisEnrollment.tsx'
import Register from './pages/Register.tsx'

const root = document.getElementById('root')!;
createRoot(root).render(
  <StrictMode>
    {window.location.pathname === "/register" ? <Register /> :
      window.location.pathname === "/iris-enrollment" ? <IrisEnrollment /> :
        window.location.pathname === "/duplicate-review" ? <DuplicateReview /> : <App />}
  </StrictMode>,
)
