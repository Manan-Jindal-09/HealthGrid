import { Navigate, type RouteObject } from 'react-router'
import OperatorViewPage from './ambulance/OperatorView/OperatorViewPage'
import { GuestOnlyRoute } from './components/auth/GuestOnlyRoute'
import { ProtectedRoute } from './components/auth/ProtectedRoute'
import { RoleGuard } from './components/auth/RoleGuard'
import AppLayout from './layouts/AppLayout'
import AuthLayout from './layouts/AuthLayout'
import AccountPage from './pages/account/AccountPage'
import ForgotPasswordPage from './pages/auth/ForgotPassword'
import HospitalRegisterPage from './pages/auth/HospitalRegister'
import LoginPage from './pages/auth/Login'
import OperatorRegisterPage from './pages/auth/OperatorRegister'
import PatientRegisterPage from './pages/auth/PatientRegister'
import ResetPasswordPage from './pages/auth/ResetPassword'
import ForbiddenPage from './pages/ForbiddenPage'
import HomePage from './pages/HomePage'
import HospitalPortalPage from './pages/hospital/HospitalPortalPage'
import VerificationPortalPage from './pages/hospital/VerificationPortalPage'
import NotFoundPage from './pages/NotFoundPage'
import PatientPortalPage from './pages/patient/PatientPortalPage'
import RouteErrorPage from './pages/RouteErrorPage'

/**
 * Application route table. Exported separately from App.tsx so tests can
 * mount it in a memory router.
 *
 * Guards (UI only; the backend enforces the same rules on every request):
 *   /patient/*          patient
 *   /hospital/verify/*  verification_staff
 *   /hospital/*         hospital_admin
 *   /operator/*         ambulance_operator
 *   /account            any signed-in user
 */
export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppLayout />,
    errorElement: <RouteErrorPage />,
    children: [
      { index: true, element: <HomePage /> },
      {
        element: <ProtectedRoute />,
        children: [
          {
            path: 'patient',
            element: <RoleGuard allow={['patient']} />,
            children: [
              { index: true, element: <Navigate to="dashboard" replace /> },
              { path: 'dashboard', element: <PatientPortalPage /> },
            ],
          },
          {
            path: 'hospital/verify',
            element: <RoleGuard allow={['verification_staff']} />,
            children: [{ index: true, element: <VerificationPortalPage /> }],
          },
          {
            path: 'hospital',
            element: <RoleGuard allow={['hospital_admin']} />,
            children: [
              { index: true, element: <Navigate to="dashboard" replace /> },
              { path: 'dashboard', element: <HospitalPortalPage /> },
            ],
          },
          {
            path: 'operator',
            element: <RoleGuard allow={['ambulance_operator']} />,
            children: [
              { index: true, element: <Navigate to="dashboard" replace /> },
              { path: 'dashboard', element: <OperatorViewPage /> },
            ],
          },
          { path: 'account', element: <AccountPage /> },
        ],
      },
      { path: 'forbidden', element: <ForbiddenPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
  {
    element: <AuthLayout />,
    errorElement: <RouteErrorPage />,
    children: [
      {
        element: <GuestOnlyRoute />,
        children: [
          { path: 'login', element: <LoginPage /> },
          { path: 'register', element: <PatientRegisterPage /> },
          { path: 'register/hospital', element: <HospitalRegisterPage /> },
          { path: 'register/operator', element: <OperatorRegisterPage /> },
          { path: 'forgot-password', element: <ForgotPasswordPage /> },
        ],
      },
      // Not guest-only: a signed-in user may also open a reset link.
      { path: 'reset-password', element: <ResetPasswordPage /> },
    ],
  },
]
