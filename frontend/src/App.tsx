import { Routes, Route } from 'react-router-dom'
import Layout from './components/Layout'
import ErrorBoundary from './components/ErrorBoundary'
import Dashboard from './pages/Dashboard'
import NodesPage from './pages/NodesPage'
import ModelsPage from './pages/ModelsPage'
import PlaygroundPage from './pages/PlaygroundPage'

export default function App() {
  return (
    <ErrorBoundary>
      <Layout>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/nodes" element={<NodesPage />} />
          <Route path="/models" element={<ModelsPage />} />
          <Route path="/playground" element={<PlaygroundPage />} />
        </Routes>
      </Layout>
    </ErrorBoundary>
  )
}
