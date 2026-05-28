import { useState } from 'react'
import { Database, Trophy } from 'lucide-react'
import Datasets from '@/components/Datasets'
import Leaderboard from '@/components/Leaderboard'

function App() {
  const [page, setPage] = useState('leaderboard')

  return (
    <div className="min-h-screen bg-background">
      <nav className="border-b bg-background/95 backdrop-blur sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-6 flex items-center h-14 gap-6">
          <span className="font-bold text-lg">Text-to-SQL</span>
          <button
            onClick={() => setPage('leaderboard')}
            className={`text-sm px-3 py-1.5 rounded-md transition-colors ${page === 'leaderboard' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}
          >
            <Trophy className="h-4 w-4 inline mr-1.5" />
            Leaderboard
          </button>
          <button
            onClick={() => setPage('datasets')}
            className={`text-sm px-3 py-1.5 rounded-md transition-colors ${page === 'datasets' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'}`}
          >
            <Database className="h-4 w-4 inline mr-1.5" />
            Datasets
          </button>
        </div>
      </nav>

      <div className="p-6">
        {page === 'leaderboard' && <Leaderboard />}
        {page === 'datasets' && <Datasets />}
      </div>
    </div>
  )
}

export default App
