import { Navigate, Outlet, Route, Routes } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import { useAuth } from './context/useAuth'
import Home from './pages/Home'
import AdminLogin from './pages/AdminLogin'
import AdminDashboard from './pages/AdminDashboard'
import CreateEvent from './pages/CreateEvent'
import EventManagement from './pages/EventManagement'
import PublicEvent from './pages/PublicEvent'
import './App.css'

function ProtectedRoute() {
  const { admin, loading } = useAuth()
  if (loading) return <main className="route-loading">Loading your workspace…</main>
  return admin ? <Outlet /> : <Navigate to="/login" replace />
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/login" element={<AdminLogin />} />
      <Route path="/register" element={<AdminLogin mode="register" />} />
      <Route element={<ProtectedRoute />}>
        <Route path="/dashboard" element={<AdminDashboard />} />
        <Route path="/events/new" element={<CreateEvent />} />
        <Route path="/events/:eventId" element={<EventManagement />} />
      </Route>
      <Route path="/event/:accessToken" element={<PublicEvent />} />
      <Route path="*" element={<main className="route-loading">This page could not be found.</main>} />
    </Routes>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <AppRoutes />
    </AuthProvider>
  )
}
