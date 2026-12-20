import type { ComponentType } from 'react'
import { Navigate, type RouteObject } from 'react-router'
import { GuestOnlyRoute } from './components/auth/GuestOnlyRoute'
import { ProtectedRoute } from './components/auth/ProtectedRoute'
import { RoleGuard } from './components/auth/RoleGuard'
import { FullPageLoader } from './components/ui/FullPageLoader'
import AppLayout from './layouts/AppLayout'
import HospitalLayout from './layouts/HospitalLayout'
import OperatorLayout from './layouts/OperatorLayout'
import PatientLayout from './layouts/PatientLayout'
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
import NotFoundPage from './pages/NotFoundPage'
import RouteErrorPage from './pages/RouteErrorPage'

/**
 * Application route table. Exported separately from App.tsx so tests can
 * mount it in a memory router.
 *
 * Guards (UI only; the backend enforces the same rules on every request):
 *   /patient/*          patient (Patient Portal, Stage 4)
 *   /hospital/*         hospital_admin (Hospital Portal, Stage 3)
 *   /verification/*     verification_staff (limited review area, Stage 3)
 *   /hospital/verify    old Stage 2 address, redirects to /verification
 *   /operator/*         ambulance_operator
 *   /account            any signed-in user
 */
/**
 * Code splitting: the Hospital Portal and verification pages are loaded only
 * when one of their routes is opened, keeping the first download small.
 */
function lazyPage(load: () => Promise<{ default: ComponentType }>): RouteObject['lazy'] {
  return async () => ({ Component: (await load()).default })
}

export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppLayout />,
    errorElement: <RouteErrorPage />,
    // Shown while a lazily loaded page is fetched on the first visit.
    hydrateFallbackElement: <FullPageLoader label="Loading…" />,
    children: [
      { index: true, element: <HomePage /> },
      {
        element: <ProtectedRoute />,
        children: [
          {
            path: 'patient',
            element: <RoleGuard allow={['patient']} />,
            children: [
              {
                element: <PatientLayout />,
                children: [
                  { index: true, element: <Navigate to="dashboard" replace /> },
                  { path: 'dashboard', lazy: lazyPage(() => import('./pages/patient/PatientDashboardPage')) },
                  { path: 'profile', lazy: lazyPage(() => import('./pages/patient/PatientProfilePage')) },
                  { path: 'hospitals', lazy: lazyPage(() => import('./pages/patient/HospitalDiscoveryPage')) },
                  {
                    path: 'hospitals/:hospitalId',
                    lazy: lazyPage(() => import('./pages/patient/PatientHospitalDetailsPage')),
                  },
                  { path: 'map', lazy: lazyPage(() => import('./pages/patient/HospitalMapPage')) },
                  {
                    path: 'discovered-hospitals/:recordId',
                    lazy: lazyPage(() => import('./pages/patient/DiscoveredHospitalPage')),
                  },
                  {
                    path: 'emergency/new',
                    lazy: lazyPage(() => import('./pages/patient/EmergencyRequestNewPage')),
                  },
                  { path: 'requests', lazy: lazyPage(() => import('./pages/patient/MyRequestsPage')) },
                  {
                    path: 'matching/:requestId',
                    lazy: lazyPage(() => import('./pages/patient/MatchingPage')),
                  },
                  {
                    path: 'ambulance/:assignmentId',
                    lazy: lazyPage(() => import('./pages/patient/AmbulanceTrackingPage')),
                  },
                  {
                    path: 'requests/:requestId',
                    lazy: lazyPage(() => import('./pages/patient/RequestDetailsPage')),
                  },
                ],
              },
            ],
          },
          {
            path: 'hospital/verify/*',
            element: <RoleGuard allow={['verification_staff']} />,
            children: [{ path: '*', element: <Navigate to="/verification" replace /> }],
          },
          {
            path: 'hospital',
            element: <RoleGuard allow={['hospital_admin']} />,
            children: [
              {
                element: <HospitalLayout />,
                children: [
                  { index: true, element: <Navigate to="dashboard" replace /> },
                  { path: 'dashboard', lazy: lazyPage(() => import('./pages/hospital/HospitalDashboardPage')) },
                  { path: 'profile', lazy: lazyPage(() => import('./pages/hospital/HospitalProfilePage')) },
                  { path: 'requests', lazy: lazyPage(() => import('./pages/hospital/HospitalRequestsPage')) },
                  {
                    path: 'requests/:requestId',
                    lazy: lazyPage(() => import('./pages/hospital/HospitalRequestDetailsPage')),
                  },
                  { path: 'ambulances', lazy: lazyPage(() => import('./pages/hospital/AmbulanceFleetPage')) },
                  {
                    path: 'ambulances/assignments',
                    lazy: lazyPage(() => import('./pages/hospital/AmbulanceTripsPage')),
                  },
                  {
                    path: 'ambulances/assignments/:assignmentId',
                    lazy: lazyPage(() => import('./pages/hospital/AmbulanceTripPage')),
                  },
                  {
                    path: 'destination-requests',
                    lazy: lazyPage(() => import('./pages/hospital/DestinationRequestsPage')),
                  },
                  { path: 'activity', lazy: lazyPage(() => import('./pages/hospital/HospitalActivityPage')) },
                  { path: 'departments', lazy: lazyPage(() => import('./pages/hospital/DepartmentsPage')) },
                  { path: 'specialists', lazy: lazyPage(() => import('./pages/hospital/SpecialistsPage')) },
                  { path: 'resources', lazy: lazyPage(() => import('./pages/hospital/ResourcesPage')) },
                  {
                    path: 'resources/history',
                    lazy: lazyPage(() => import('./pages/hospital/ResourceHistoryPage')),
                  },
                  {
                    path: 'verification',
                    lazy: lazyPage(() => import('./pages/hospital/HospitalVerificationPage')),
                  },
                ],
              },
            ],
          },
          {
            path: 'verification',
            element: <RoleGuard allow={['verification_staff']} />,
            children: [
              { index: true, lazy: lazyPage(() => import('./pages/verification/VerificationQueuePage')) },
              { path: 'activity', lazy: lazyPage(() => import('./pages/verification/VerificationActivityPage')) },
              { path: 'duplicates', lazy: lazyPage(() => import('./pages/verification/DuplicateReviewPage')) },
              {
                path: 'hospitals/:hospitalId',
                lazy: lazyPage(() => import('./pages/verification/HospitalReviewPage')),
              },
              {
                path: 'resources/:resourceId',
                lazy: lazyPage(() => import('./pages/verification/ResourceReviewPage')),
              },
            ],
          },
          {
            path: 'operator',
            element: <RoleGuard allow={['ambulance_operator']} />,
            children: [
              {
                element: <OperatorLayout />,
                children: [
                  { index: true, element: <Navigate to="dashboard" replace /> },
                  {
                    path: 'dashboard',
                    lazy: lazyPage(() => import('./ambulance/OperatorView/OperatorDashboardPage')),
                  },
                  {
                    path: 'assignments',
                    lazy: lazyPage(() => import('./ambulance/OperatorView/OperatorAssignmentsPage')),
                  },
                  {
                    path: 'assignments/:assignmentId',
                    lazy: lazyPage(() => import('./ambulance/OperatorView/OperatorAssignmentPage')),
                  },
                  {
                    path: 'profile',
                    lazy: lazyPage(() => import('./ambulance/OperatorView/OperatorProfilePage')),
                  },
                ],
              },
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
