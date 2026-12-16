import type { RouteObject } from 'react-router'
import OperatorViewPage from './ambulance/OperatorView/OperatorViewPage'
import AppLayout from './layouts/AppLayout'
import HomePage from './pages/HomePage'
import HospitalPortalPage from './pages/hospital/HospitalPortalPage'
import NotFoundPage from './pages/NotFoundPage'
import PatientPortalPage from './pages/patient/PatientPortalPage'
import RouteErrorPage from './pages/RouteErrorPage'

/**
 * Application route table. Exported separately from App.tsx so tests can
 * mount it in a memory router. Role guards are added in Stage 2.
 */
export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppLayout />,
    errorElement: <RouteErrorPage />,
    children: [
      { index: true, element: <HomePage /> },
      { path: 'patient', element: <PatientPortalPage /> },
      { path: 'hospital', element: <HospitalPortalPage /> },
      { path: 'operator', element: <OperatorViewPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
]
