import { useEffect, useMemo, useRef, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { AlertTriangle, ChevronDown, ChevronUp, RefreshCw, Trash2, Upload } from 'lucide-react'
import { deleteRun, listDatasets, listRuns, uploadResults } from '@/lib/api'
import RunDetail, { StatusBadge } from '@/components/RunDetail'

const SOURCE_STYLE = {
  upload: 'bg-blue-500/10 text-blue-600 border-blue-500/20',
  import: 'bg-violet-500/10 text-violet-600 border-violet-500/20',
}

const fmtPct = v => v == null ? '—' : `${v.toFixed(1)}%`
const fmtDate = s => { try { return new Date(s).toLocaleString() } catch { return s } }

export default function Leaderboard() {
  const [selectedRunId, setSelectedRunId] = useState(null)
  if (selectedRunId != null) {
    return <RunDetail id={selectedRunId} onBack={() => setSelectedRunId(null)} />
  }
  return <List onOpen={setSelectedRunId} />
}

function List({ onOpen }) {
  const [runs, setRuns] = useState([])
  const [datasets, setDatasets] = useState([])
  const [datasetFilter, setDatasetFilter] = useState('all')
  const [sort, setSort] = useState({ key: 'pass_pct', dir: 'desc' })
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState(null)
  const [showUpload, setShowUpload] = useState(false)
  const pollRef = useRef(null)

  const refresh = async () => {
    setLoading(true)
    try {
      const [r, d] = await Promise.all([
        listRuns(datasetFilter === 'all' ? {} : { /* server-side filter could be added */ }),
        listDatasets(),
      ])
      setRuns(r)
      setDatasets(d)
      setErr(null)
    } catch (e) { setErr(e.message) } finally { setLoading(false) }
  }

  useEffect(() => { refresh() /* eslint-disable-next-line */ }, [])

  useEffect(() => {
    const anyRunning = runs.some(r => r.status === 'running' || r.status === 'pending')
    if (pollRef.current) clearInterval(pollRef.current)
    if (anyRunning) pollRef.current = setInterval(refresh, 2000)
    return () => { if (pollRef.current) clearInterval(pollRef.current) }
    // eslint-disable-next-line
  }, [runs])

  const visible = useMemo(() => {
    let rs = runs
    if (datasetFilter !== 'all') {
      rs = rs.filter(r => r.dataset_ref === datasetFilter)
    }
    const { key, dir } = sort
    const mul = dir === 'asc' ? 1 : -1
    return [...rs].sort((a, b) => {
      const av = a[key]; const bv = b[key]
      if (av == null && bv == null) return 0
      if (av == null) return 1
      if (bv == null) return -1
      if (typeof av === 'number' && typeof bv === 'number') return (av - bv) * mul
      return String(av).localeCompare(String(bv)) * mul
    })
  }, [runs, datasetFilter, sort])

  const handleDelete = async (id) => {
    if (!window.confirm('Delete this run?')) return
    await deleteRun(id); refresh()
  }

  const toggleSort = (key) => {
    setSort(s => s.key === key ? { key, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: 'desc' })
  }

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <h2 className="text-xl font-bold">Leaderboard</h2>
        <div className="flex gap-2">
          <Button variant="outline" onClick={refresh} disabled={loading}>
            <RefreshCw className={`h-4 w-4 mr-1.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
          <Button onClick={() => setShowUpload(true)} disabled={datasets.length === 0}>
            <Upload className="h-4 w-4 mr-1.5" />
            Upload run
          </Button>
        </div>
      </div>

      {datasets.length === 0 && (
        <Card className="border-amber-500/30 bg-amber-500/5">
          <CardContent className="pt-6 flex items-center gap-2 text-amber-700 text-sm">
            <AlertTriangle className="h-4 w-4" />
            No datasets yet. Create one from the <strong>Datasets</strong> tab to enable uploads.
          </CardContent>
        </Card>
      )}

      {err && (
        <Card className="border-red-500/30 bg-red-500/5">
          <CardContent className="pt-6 flex items-center gap-2 text-red-600">
            <AlertTriangle className="h-4 w-4" /> {err}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="pt-6 flex items-center gap-4 flex-wrap">
          <span className="text-sm text-muted-foreground">Dataset</span>
          <Select value={datasetFilter} onValueChange={setDatasetFilter}>
            <SelectTrigger className="min-w-64 w-auto"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All datasets</SelectItem>
              {datasets.map(d => (
                <SelectItem key={d.id} value={d.name}>{d.name} ({d.n_examples})</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Badge variant="secondary" className="ml-auto">{visible.length} runs</Badge>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <SortHead label="Name" k="name" sort={sort} onSort={toggleSort} />
                <SortHead label="Dataset" k="dataset_ref" sort={sort} onSort={toggleSort} />
                <SortHead label="Model" k="model" sort={sort} onSort={toggleSort} />
                <SortHead label="Few-shot" k="few_shot" sort={sort} onSort={toggleSort} align="right" />
                <SortHead label="Precision" k="precision" sort={sort} onSort={toggleSort} />
                <TableHead>Training</TableHead>
                <TableHead>Status</TableHead>
                <SortHead label="Pass %" k="pass_pct" sort={sort} onSort={toggleSort} align="right" />
                <SortHead label="Exec %" k="exec_pct" sort={sort} onSort={toggleSort} align="right" />
                <SortHead label="Format %" k="format_pct" sort={sort} onSort={toggleSort} align="right" />
                <SortHead label="Created" k="created_at" sort={sort} onSort={toggleSort} />
                <TableHead></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map(r => (
                <TableRow key={r.id} className="cursor-pointer hover:bg-muted/50" onClick={() => onOpen(r.id)}>
                  <TableCell className="font-medium">
                    <div className="flex items-center gap-2">
                      <span>{r.name}</span>
                      <Badge variant="outline" className={SOURCE_STYLE[r.source]}>{r.source}</Badge>
                    </div>
                  </TableCell>
                  <TableCell className="text-muted-foreground">{r.dataset_ref || '—'}</TableCell>
                  <TableCell className="text-muted-foreground">{r.model || '—'}</TableCell>
                  <TableCell className="text-right">{r.few_shot ?? '—'}</TableCell>
                  <TableCell className="text-muted-foreground">{r.precision || '—'}</TableCell>
                  <TableCell><TrainingParams params={r.training_params} /></TableCell>
                  <TableCell><StatusBadge status={r.status} /></TableCell>
                  <TableCell className="text-right font-medium">{fmtPct(r.pass_pct)}</TableCell>
                  <TableCell className="text-right">{fmtPct(r.exec_pct)}</TableCell>
                  <TableCell className="text-right">{fmtPct(r.format_pct)}</TableCell>
                  <TableCell className="text-sm text-muted-foreground">{fmtDate(r.created_at)}</TableCell>
                  <TableCell>
                    <Button variant="ghost" size="sm" onClick={(e) => { e.stopPropagation(); handleDelete(r.id) }}>
                      <Trash2 className="h-4 w-4 text-red-600" />
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
              {visible.length === 0 && !loading && (
                <TableRow>
                  <TableCell colSpan={12} className="text-center py-12 text-muted-foreground">
                    No runs yet.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {showUpload && (
        <UploadModal
          datasets={datasets}
          onClose={() => setShowUpload(false)}
          onDone={() => { setShowUpload(false); refresh() }}
        />
      )}
    </div>
  )
}

function SortHead({ label, k, sort, onSort, align }) {
  const active = sort.key === k
  const Icon = active && sort.dir === 'asc' ? ChevronUp : ChevronDown
  return (
    <TableHead className={align === 'right' ? 'text-right' : ''}>
      <button className="inline-flex items-center gap-1 hover:text-foreground" onClick={() => onSort(k)}>
        {label}
        <Icon className={`h-3 w-3 ${active ? 'opacity-100' : 'opacity-30'}`} />
      </button>
    </TableHead>
  )
}

function TrainingParams({ params }) {
  const [open, setOpen] = useState(false)
  if (!params || Object.keys(params).length === 0) return <span className="text-muted-foreground text-sm">—</span>
  const keys = Object.keys(params)
  const preview = keys.slice(0, 2).map(k => `${k}=${params[k]}`).join(', ')
  return (
    <div className="relative" onClick={(e) => e.stopPropagation()}>
      <button className="text-xs underline underline-offset-2 text-muted-foreground hover:text-foreground" onClick={() => setOpen(!open)}>
        {preview}{keys.length > 2 ? ` +${keys.length - 2}` : ''}
      </button>
      {open && (
        <div className="absolute z-10 mt-1 w-64 p-3 bg-popover border rounded-md shadow-lg text-xs">
          <div className="flex justify-between items-center mb-2">
            <span className="font-medium">Training params</span>
            <button onClick={() => setOpen(false)} className="text-muted-foreground">✕</button>
          </div>
          <pre className="whitespace-pre-wrap font-mono">{JSON.stringify(params, null, 2)}</pre>
        </div>
      )}
    </div>
  )
}

function UploadModal({ datasets, onClose, onDone }) {
  const [file, setFile] = useState(null)
  const [datasetName, setDatasetName] = useState(datasets[0]?.name || '')
  const [name, setName] = useState('')
  const [model, setModel] = useState('')
  const [fewShot, setFewShot] = useState('')
  const [precision, setPrecision] = useState('')
  const [trainingParams, setTrainingParams] = useState('')
  const [configFileName, setConfigFileName] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [err, setErr] = useState(null)

  const onConfigFile = async (e) => {
    const f = e.target.files?.[0]
    if (!f) return
    try {
      const text = await f.text()
      const cfg = JSON.parse(text)
      // Pre-fill fields from training_config.json (notebook v2 format)
      if (cfg.run_name && !name) setName(String(cfg.run_name))
      if (cfg.base_model) {
        // Strip common HF prefixes for the short model name
        setModel(String(cfg.base_model).replace(/^(unsloth|Qwen|meta-llama|google)\//, ''))
      }
      const ta = cfg.trainer_args || {}
      if (ta.bf16) setPrecision('bfloat16')
      else if (ta.fp16) setPrecision('float16')
      // Whole config dump in training_params (filtered to keep only useful keys)
      const filtered = { ...cfg }
      // Drop noisy fields not useful for reproducibility table
      delete filtered.trainer_args
      const compact = {
        ...filtered,
        ...Object.fromEntries(
          Object.entries(ta).filter(([_, v]) =>
            typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean'
          )
        ),
      }
      setTrainingParams(JSON.stringify(compact, null, 2))
      setConfigFileName(f.name)
      setErr(null)
    } catch (e) {
      setErr(`Could not parse JSON: ${e.message}`)
    }
  }

  const submit = async (e) => {
    e.preventDefault()
    if (!file) { setErr('Pick a file first'); return }
    const ds = datasets.find(d => d.name === datasetName)
    if (!ds) { setErr('Pick a dataset'); return }
    setSubmitting(true); setErr(null)
    try {
      await uploadResults({
        name: name || file.name.replace(/\.[^.]+$/, ''),
        file,
        datasetId: ds.id,
        model,
        fewShot,
        precision,
        trainingParams: trainingParams.trim() || undefined,
      })
      onDone()
    } catch (e) { setErr(e.message); setSubmitting(false) }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <Card className="w-full max-w-xl max-h-[90vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <CardHeader><CardTitle>Upload inference results</CardTitle></CardHeader>
        <CardContent>
          <form onSubmit={submit} className="space-y-4">
            <Field label="Inference file (.xlsx / .csv / .jsonl)">
              <input type="file" accept=".xlsx,.csv,.jsonl" onChange={(e) => setFile(e.target.files?.[0] || null)} className="block w-full text-sm" required />
              <p className="text-xs text-muted-foreground mt-1">Must contain columns <code>question</code> and <code>raw_output</code>.</p>
            </Field>

            <Field label="Dataset">
              <Select value={datasetName} onValueChange={setDatasetName}>
                <SelectTrigger className="w-full"><SelectValue placeholder="Pick a dataset" /></SelectTrigger>
                <SelectContent>
                  {datasets.map(d => (
                    <SelectItem key={d.id} value={d.name}>{d.name} ({d.n_examples} examples)</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>

            <div className="rounded-md border border-dashed p-3 bg-muted/30">
              <label className="text-sm font-medium mb-1 block">
                Load training_config.json
                <span className="text-xs text-muted-foreground font-normal ml-2">(optional — auto-fills the fields below)</span>
              </label>
              <input
                type="file"
                accept=".json"
                onChange={onConfigFile}
                className="block w-full text-sm"
              />
              {configFileName && (
                <p className="text-xs text-emerald-700 mt-1">
                  ✓ Loaded <code>{configFileName}</code> — fields below pre-filled. You can still edit them.
                </p>
              )}
            </div>

            <Field label="Run name"><TextInput value={name} onChange={setName} placeholder="defaults to filename" /></Field>

            <div className="grid grid-cols-3 gap-3">
              <Field label="Model"><TextInput value={model} onChange={setModel} placeholder="Qwen3-0.6B" /></Field>
              <Field label="Few-shot"><TextInput type="number" value={fewShot} onChange={setFewShot} /></Field>
              <Field label="Precision"><TextInput value={precision} onChange={setPrecision} placeholder="float16" /></Field>
            </div>

            <Field label="Training params (JSON, optional)">
              <textarea
                value={trainingParams}
                onChange={(e) => setTrainingParams(e.target.value)}
                rows={5}
                placeholder='{"base_model": "Qwen/Qwen3-0.6B", "learning_rate": 2e-4, "epochs": 3, "batch_size": 8, "lora_r": 16, "lora_alpha": 32}'
                className="w-full px-3 py-2 border rounded-md text-xs font-mono bg-background"
              />
              <p className="text-xs text-muted-foreground mt-1">Free-form JSON object. Stored alongside the run for reproducibility.</p>
            </Field>

            {err && <p className="text-sm text-red-600">{err}</p>}
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={onClose} disabled={submitting}>Cancel</Button>
              <Button type="submit" disabled={submitting}>{submitting ? 'Uploading...' : 'Start evaluation'}</Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}

function Field({ label, children }) {
  return (
    <div>
      <label className="text-sm font-medium mb-1 block">{label}</label>
      {children}
    </div>
  )
}

function TextInput({ value, onChange, ...rest }) {
  return (
    <input
      {...rest}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="w-full px-3 py-2 border rounded-md text-sm bg-background"
    />
  )
}
