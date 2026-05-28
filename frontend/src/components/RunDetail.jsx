import { useEffect, useMemo, useRef, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { ScrollArea } from '@/components/ui/scroll-area'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts'
import { ArrowLeft, CheckCircle2, FileQuestion, RefreshCw, XCircle } from 'lucide-react'
import { getRun, listExamples } from '@/lib/api'

const STATUS_STYLE = {
  PASS: 'bg-green-500/10 text-green-600 border-green-500/20',
  EMPTY: 'bg-amber-500/10 text-amber-600 border-amber-500/20',
  FAIL: 'bg-red-500/10 text-red-600 border-red-500/20',
  NO_SQL: 'bg-slate-500/10 text-slate-600 border-slate-500/20',
}

const SOURCE_STYLE = {
  upload: 'bg-blue-500/10 text-blue-600 border-blue-500/20',
  import: 'bg-violet-500/10 text-violet-600 border-violet-500/20',
}

function fmtPct(v) { return v == null ? '—' : `${v.toFixed(1)}%` }

export function StatusBadge({ status }) {
  const map = {
    done: { cls: 'bg-green-500/10 text-green-600 border-green-500/20', icon: <CheckCircle2 className="h-3 w-3 mr-1" /> },
    running: { cls: 'bg-blue-500/10 text-blue-600 border-blue-500/20', icon: <RefreshCw className="h-3 w-3 mr-1 animate-spin" /> },
    pending: { cls: 'bg-slate-500/10 text-slate-600 border-slate-500/20', icon: null },
    failed: { cls: 'bg-red-500/10 text-red-600 border-red-500/20', icon: <XCircle className="h-3 w-3 mr-1" /> },
  }
  const m = map[status] || map.pending
  return (
    <Badge variant="outline" className={`inline-flex items-center ${m.cls}`}>
      {m.icon}{status}
    </Badge>
  )
}

export default function RunDetail({ id, onBack }) {
  const [run, setRun] = useState(null)
  const [examples, setExamples] = useState(null)
  const [filters, setFilters] = useState({ status: 'all', persona: 'all', difficulty: 'all' })
  const [err, setErr] = useState(null)
  const pollRef = useRef(null)

  const load = async () => {
    try {
      const r = await getRun(id)
      setRun(r)
      if (r.status === 'done' || r.status === 'failed') {
        const ex = await listExamples(id, { limit: 1000 })
        setExamples(ex.rows)
      }
      setErr(null)
    } catch (e) { setErr(e.message) }
  }

  useEffect(() => { load() /* eslint-disable-next-line */ }, [id])

  useEffect(() => {
    if (pollRef.current) clearInterval(pollRef.current)
    if (run && (run.status === 'pending' || run.status === 'running')) {
      pollRef.current = setInterval(load, 2000)
    }
    return () => { if (pollRef.current) clearInterval(pollRef.current) }
    // eslint-disable-next-line
  }, [run])

  const personas = useMemo(() => {
    if (!examples) return []
    return [...new Set(examples.map(e => e.persona).filter(Boolean))].sort()
  }, [examples])

  const filtered = useMemo(() => {
    if (!examples) return []
    return examples.filter(e =>
      (filters.status === 'all' || e.status === filters.status) &&
      (filters.persona === 'all' || e.persona === filters.persona) &&
      (filters.difficulty === 'all' || e.difficulty === filters.difficulty)
    )
  }, [examples, filters])

  if (!run) {
    return (
      <div className="max-w-7xl mx-auto">
        <Button variant="ghost" onClick={onBack}><ArrowLeft className="h-4 w-4 mr-1.5" />Back</Button>
        <p className="mt-6 text-muted-foreground">Loading run...</p>
        {err && <p className="text-red-600 mt-2">{err}</p>}
      </div>
    )
  }

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div className="flex items-center gap-3 flex-wrap">
          <Button variant="ghost" onClick={onBack}><ArrowLeft className="h-4 w-4 mr-1.5" />Back</Button>
          <h2 className="text-xl font-bold">{run.name}</h2>
          <StatusBadge status={run.status} />
          {run.dataset_ref && (
            <Badge variant="outline" className="bg-slate-500/5">dataset: {run.dataset_ref}</Badge>
          )}
        </div>
        <Badge variant="outline" className={SOURCE_STYLE[run.source]}>{run.source}</Badge>
      </div>

      <Card>
        <CardContent className="pt-6 grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
          <KV label="Model" value={run.model || '—'} />
          <KV label="Few-shot" value={run.few_shot ?? '—'} />
          <KV label="Precision" value={run.precision || '—'} />
          <KV label="Created" value={new Date(run.created_at).toLocaleString()} />
        </CardContent>
      </Card>

      {run.training_params && Object.keys(run.training_params).length > 0 && (
        <Card>
          <CardHeader><CardTitle className="text-lg">Training parameters</CardTitle></CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-sm">
              {Object.entries(run.training_params).map(([k, v]) => (
                <KV key={k} label={k} value={String(v)} />
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {run.error && (
        <Card className="border-red-500/30 bg-red-500/5">
          <CardContent className="pt-6 text-red-600 text-sm font-mono whitespace-pre-wrap">{run.error}</CardContent>
        </Card>
      )}

      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        <Metric label="Total" value={run.total ?? '—'} />
        <Metric label="Pass %" value={fmtPct(run.pass_pct)} tone="green" />
        <Metric label="Exec %" value={fmtPct(run.exec_pct)} tone="blue" />
        <Metric label="Fail" value={run.n_fail ?? '—'} tone="red" />
        <Metric label="No SQL" value={run.n_no_sql ?? '—'} />
      </div>

      {run.difficulty?.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <Card>
            <CardHeader><CardTitle className="text-lg">By Difficulty</CardTitle></CardHeader>
            <CardContent>
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={run.difficulty.map(d => ({ name: d.difficulty, 'Pass %': d.pass_pct, 'Exec %': d.exec_pct }))}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" />
                  <YAxis domain={[0, 100]} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="Pass %" fill="#10b981" />
                  <Bar dataKey="Exec %" fill="#3b82f6" />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle className="text-lg">By Persona</CardTitle></CardHeader>
            <CardContent>
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={run.persona?.map(p => ({ name: p.persona, 'Pass %': p.pass_pct, 'Exec %': p.exec_pct })) || []}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="name" angle={-30} textAnchor="end" height={70} />
                  <YAxis domain={[0, 100]} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="Pass %" fill="#10b981" />
                  <Bar dataKey="Exec %" fill="#3b82f6" />
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
        </div>
      )}

      {Object.keys(run.errors || {}).length > 0 && (
        <Card>
          <CardHeader><CardTitle className="text-lg">Error breakdown</CardTitle></CardHeader>
          <CardContent>
            <div className="flex flex-wrap gap-3">
              {Object.entries(run.errors).map(([type, count]) => (
                <Badge key={type} variant="outline" className="bg-red-500/5 text-red-600 border-red-500/20">
                  {type}: {count}
                </Badge>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {examples && (
        <Card>
          <CardHeader><CardTitle className="text-lg">Examples</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap gap-3">
              <Select value={filters.status} onValueChange={(v) => setFilters({ ...filters, status: v })}>
                <SelectTrigger className="w-36"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All statuses</SelectItem>
                  <SelectItem value="PASS">PASS</SelectItem>
                  <SelectItem value="EMPTY">EMPTY</SelectItem>
                  <SelectItem value="FAIL">FAIL</SelectItem>
                  <SelectItem value="NO_SQL">NO_SQL</SelectItem>
                </SelectContent>
              </Select>
              <Select value={filters.difficulty} onValueChange={(v) => setFilters({ ...filters, difficulty: v })}>
                <SelectTrigger className="w-36"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All difficulties</SelectItem>
                  <SelectItem value="easy">easy</SelectItem>
                  <SelectItem value="medium">medium</SelectItem>
                  <SelectItem value="hard">hard</SelectItem>
                </SelectContent>
              </Select>
              <Select value={filters.persona} onValueChange={(v) => setFilters({ ...filters, persona: v })}>
                <SelectTrigger className="w-48"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All personas</SelectItem>
                  {personas.map(p => <SelectItem key={p} value={p}>{p}</SelectItem>)}
                </SelectContent>
              </Select>
              <Badge variant="secondary" className="ml-auto">{filtered.length} / {examples.length}</Badge>
            </div>

            <ScrollArea className="h-[600px] border rounded-md">
              <div className="divide-y">
                {filtered.map(ex => <ExampleRow key={ex.id} ex={ex} />)}
                {filtered.length === 0 && (
                  <div className="p-8 text-center text-muted-foreground text-sm flex flex-col items-center gap-2">
                    <FileQuestion className="h-8 w-8" />
                    No examples for these filters.
                  </div>
                )}
              </div>
            </ScrollArea>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

function KV({ label, value }) {
  return (
    <div>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="font-medium">{value}</div>
    </div>
  )
}

function Metric({ label, value, tone }) {
  const toneCls = { green: 'text-green-600', red: 'text-red-600', blue: 'text-blue-600' }[tone] || ''
  return (
    <Card>
      <CardContent className="pt-6">
        <div className={`text-3xl font-bold ${toneCls}`}>{value}</div>
        <div className="text-sm text-muted-foreground">{label}</div>
      </CardContent>
    </Card>
  )
}

function ExampleRow({ ex }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="p-4 hover:bg-muted/30">
      <div className="flex items-start gap-3 cursor-pointer" onClick={() => setOpen(!open)}>
        <Badge variant="outline" className={STATUS_STYLE[ex.status] || ''}>{ex.status}</Badge>
        {ex.difficulty && <Badge variant="outline">{ex.difficulty}</Badge>}
        {ex.persona && <Badge variant="outline" className="bg-slate-500/5">{ex.persona}</Badge>}
        <p className="text-sm flex-1 line-clamp-2">{ex.question}</p>
      </div>
      {open && (
        <div className="mt-3 space-y-3 pl-2">
          {ex.generated_sql && (
            <div>
              <div className="text-xs font-medium text-muted-foreground mb-1">Generated SQL</div>
              <pre className="text-xs bg-muted p-3 rounded-md overflow-x-auto font-mono whitespace-pre-wrap">{ex.generated_sql}</pre>
            </div>
          )}
          {ex.expected_sql && (
            <div>
              <div className="text-xs font-medium text-muted-foreground mb-1">Expected SQL</div>
              <pre className="text-xs bg-muted p-3 rounded-md overflow-x-auto font-mono whitespace-pre-wrap">{ex.expected_sql}</pre>
            </div>
          )}
          {ex.error && (
            <div>
              <div className="text-xs font-medium text-red-600 mb-1">Error</div>
              <pre className="text-xs bg-red-500/5 text-red-600 p-3 rounded-md overflow-x-auto font-mono whitespace-pre-wrap">{ex.error}</pre>
            </div>
          )}
          <div className="flex gap-4 text-xs text-muted-foreground">
            <span>rows: {ex.row_count ?? '—'}</span>
            <span>exec: {ex.exec_time_ms != null ? `${ex.exec_time_ms} ms` : '—'}</span>
            <span>format: {ex.correct_format ? '✓' : '✗'}</span>
          </div>
        </div>
      )}
    </div>
  )
}
