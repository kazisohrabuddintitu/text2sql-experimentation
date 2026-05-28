import { useEffect, useMemo, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { AlertTriangle, ArrowLeft, ChevronDown, ChevronRight, CornerDownRight, Download, FileJson, RefreshCw, Scissors, Trash2, Upload } from 'lucide-react'
import { createDataset, datasetJsonlUrl, deleteDataset, getDataset, listDatasetExamples, listDatasets, splitDataset } from '@/lib/api'

const SPLIT_KIND_STYLE = {
  train: 'bg-emerald-500/10 text-emerald-700 border-emerald-500/20',
  eval:  'bg-amber-500/10 text-amber-700 border-amber-500/20',
  test:  'bg-purple-500/10 text-purple-700 border-purple-500/20',
  val:   'bg-amber-500/10 text-amber-700 border-amber-500/20',
}

function inferSplitKind(name) {
  const lower = name.toLowerCase()
  if (/(_|-)train(_|$)/.test(lower)) return 'train'
  if (/(_|-)eval(_|$)/.test(lower)) return 'eval'
  if (/(_|-)val(_|$)/.test(lower) || /(_|-)valid(_|$)/.test(lower)) return 'val'
  if (/(_|-)test(_|$)/.test(lower)) return 'test'
  return null
}

export default function Datasets() {
  const [selectedId, setSelectedId] = useState(null)
  if (selectedId != null) {
    return <DatasetDetail id={selectedId} onBack={() => setSelectedId(null)} />
  }
  return <DatasetList onOpen={setSelectedId} />
}

function DatasetList({ onOpen }) {
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState(null)
  const [showUpload, setShowUpload] = useState(false)
  const [splitTarget, setSplitTarget] = useState(null)
  const [collapsed, setCollapsed] = useState({})  // {parentId: bool}

  const refresh = async () => {
    setLoading(true)
    try { setItems(await listDatasets()); setErr(null) } catch (e) { setErr(e.message) } finally { setLoading(false) }
  }
  useEffect(() => { refresh() }, [])

  const handleDelete = async (id) => {
    if (!window.confirm('Delete this dataset? Linked runs will keep their per-example data but lose the dataset reference.')) return
    await deleteDataset(id); refresh()
  }

  // Build hierarchy: roots first (no parent), each followed by its children sorted by name.
  const tree = useMemo(() => {
    const byParent = new Map()
    const byId = new Map()
    for (const d of items) {
      byId.set(d.id, d)
      const key = d.parent_dataset_id ?? null
      if (!byParent.has(key)) byParent.set(key, [])
      byParent.get(key).push(d)
    }
    for (const arr of byParent.values()) arr.sort((a, b) => a.name.localeCompare(b.name))
    const roots = byParent.get(null) || []
    // sort roots by created_at desc
    roots.sort((a, b) => new Date(b.created_at) - new Date(a.created_at))

    // Output as flat list with depth + parent ref
    const out = []
    function walk(d, depth) {
      const parent = d.parent_dataset_id != null ? byId.get(d.parent_dataset_id) : null
      out.push({ ...d, _depth: depth, _parent: parent })
      if (collapsed[d.id]) return
      const children = byParent.get(d.id) || []
      for (const c of children) walk(c, depth + 1)
    }
    for (const r of roots) walk(r, 0)
    return out
  }, [items, collapsed])

  const childrenCount = (id) => items.filter(d => d.parent_dataset_id === id).length

  const toggleCollapse = (id) =>
    setCollapsed(s => ({ ...s, [id]: !s[id] }))

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-bold">Datasets</h2>
        <div className="flex gap-2">
          <Button variant="outline" onClick={refresh} disabled={loading}>
            <RefreshCw className={`h-4 w-4 mr-1.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </Button>
          <Button onClick={() => setShowUpload(true)}>
            <Upload className="h-4 w-4 mr-1.5" /> New dataset
          </Button>
        </div>
      </div>

      {err && (
        <Card className="border-red-500/30 bg-red-500/5">
          <CardContent className="pt-6 flex items-center gap-2 text-red-600">
            <AlertTriangle className="h-4 w-4" /> {err}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent className="p-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Description</TableHead>
                <TableHead className="text-right">Examples</TableHead>
                <TableHead className="text-right">Runs</TableHead>
                <TableHead>Created</TableHead>
                <TableHead></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {tree.map(d => {
                const nChildren = childrenCount(d.id)
                const isChild = d._depth > 0
                const ratio = isChild && d._parent?.n_examples
                  ? d.n_examples / d._parent.n_examples
                  : null
                const splitKind = isChild ? inferSplitKind(d.name) : null
                return (
                  <TableRow
                    key={d.id}
                    className={`cursor-pointer hover:bg-muted/50 ${isChild ? 'bg-muted/20' : ''}`}
                    onClick={() => onOpen(d.id)}
                  >
                    <TableCell className="font-medium">
                      <div className="flex items-center gap-1.5" style={{ paddingLeft: `${d._depth * 24}px` }}>
                        {nChildren > 0 ? (
                          <button
                            onClick={(e) => { e.stopPropagation(); toggleCollapse(d.id) }}
                            className="p-0.5 -ml-1 hover:bg-muted rounded"
                            title={collapsed[d.id] ? 'Expand' : 'Collapse'}
                          >
                            {collapsed[d.id]
                              ? <ChevronRight className="h-4 w-4" />
                              : <ChevronDown className="h-4 w-4" />}
                          </button>
                        ) : isChild ? (
                          <CornerDownRight className="h-3.5 w-3.5 text-muted-foreground -ml-0.5" />
                        ) : (
                          <span className="w-4" />
                        )}
                        <span className={isChild ? 'font-normal' : 'font-semibold'}>{d.name}</span>
                        {splitKind && (
                          <Badge variant="outline" className={SPLIT_KIND_STYLE[splitKind] || 'bg-slate-500/5'}>
                            {splitKind}
                          </Badge>
                        )}
                        {ratio != null && (
                          <span className="text-xs text-muted-foreground">
                            ({(ratio * 100).toFixed(0)}%)
                          </span>
                        )}
                        {nChildren > 0 && !isChild && (
                          <Badge variant="outline" className="bg-blue-500/5 text-blue-600 border-blue-500/20">
                            {nChildren} split{nChildren > 1 ? 's' : ''}
                          </Badge>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="text-muted-foreground text-sm max-w-md truncate">
                      {d.description || '—'}
                    </TableCell>
                    <TableCell className="text-right">{d.n_examples ?? '—'}</TableCell>
                    <TableCell className="text-right">{d.n_runs ?? 0}</TableCell>
                    <TableCell className="text-sm text-muted-foreground">
                      {d.created_at ? new Date(d.created_at).toLocaleString() : '—'}
                    </TableCell>
                    <TableCell>
                      <div className="flex gap-1">
                        <a
                          href={datasetJsonlUrl(d.id)}
                          onClick={(e) => e.stopPropagation()}
                          className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded hover:bg-muted"
                          title="Download JSONL"
                        >
                          <Download className="h-3 w-3" /> jsonl
                        </a>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={(e) => { e.stopPropagation(); setSplitTarget(d) }}
                          title="Split into train/eval"
                        >
                          <Scissors className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" size="sm" onClick={(e) => { e.stopPropagation(); handleDelete(d.id) }}>
                          <Trash2 className="h-4 w-4 text-red-600" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                )
              })}
              {items.length === 0 && !loading && (
                <TableRow>
                  <TableCell colSpan={6} className="text-center py-12 text-muted-foreground">
                    <FileJson className="h-8 w-8 mx-auto mb-2" />
                    No datasets yet. Upload an <code>eval.jsonl</code> to get started.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {showUpload && <UploadModal onClose={() => setShowUpload(false)} onDone={() => { setShowUpload(false); refresh() }} />}
      {splitTarget && (
        <SplitModal
          parent={splitTarget}
          onClose={() => setSplitTarget(null)}
          onDone={() => { setSplitTarget(null); refresh() }}
        />
      )}
    </div>
  )
}

function SplitModal({ parent, onClose, onDone }) {
  const baseName = parent.name
  const [trainName, setTrainName] = useState(`${baseName}_train`)
  const [evalName, setEvalName] = useState(`${baseName}_eval`)
  const [evalRatio, setEvalRatio] = useState(0.15)
  const [mode, setMode] = useState('stratified')
  const [seed, setSeed] = useState(42)
  const [submitting, setSubmitting] = useState(false)
  const [err, setErr] = useState(null)
  const [result, setResult] = useState(null)

  const submit = async (e) => {
    e.preventDefault()
    setSubmitting(true); setErr(null)
    try {
      const r = await splitDataset(parent.id, { trainName, evalName, evalRatio: Number(evalRatio), mode, seed: Number(seed) })
      setResult(r)
    } catch (e) { setErr(e.message); setSubmitting(false) }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <Card className="w-full max-w-lg" onClick={(e) => e.stopPropagation()}>
        <CardHeader>
          <CardTitle>Split <span className="text-muted-foreground font-normal">"{parent.name}"</span></CardTitle>
        </CardHeader>
        <CardContent>
          {result ? (
            <div className="space-y-3 text-sm">
              <p className="text-green-700">Created two children:</p>
              <ul className="list-disc list-inside">
                <li><code>{result.train.name}</code> ({result.train.n_examples} examples)</li>
                <li><code>{result.eval.name}</code> ({result.eval.n_examples} examples)</li>
              </ul>
              <div className="flex justify-end pt-2">
                <Button onClick={onDone}>Done</Button>
              </div>
            </div>
          ) : (
            <form onSubmit={submit} className="space-y-4">
              <p className="text-sm text-muted-foreground">
                Source: <strong>{parent.n_examples}</strong> examples. The original is kept intact;
                children get <code>parent_dataset_id</code> set.
              </p>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-sm font-medium mb-1 block">Train name</label>
                  <input type="text" required value={trainName} onChange={(e) => setTrainName(e.target.value)}
                    className="w-full px-3 py-2 border rounded-md text-sm bg-background" />
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Eval name</label>
                  <input type="text" required value={evalName} onChange={(e) => setEvalName(e.target.value)}
                    className="w-full px-3 py-2 border rounded-md text-sm bg-background" />
                </div>
              </div>
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="text-sm font-medium mb-1 block">Eval ratio</label>
                  <input type="number" step="0.01" min="0.01" max="0.99" value={evalRatio}
                    onChange={(e) => setEvalRatio(e.target.value)}
                    className="w-full px-3 py-2 border rounded-md text-sm bg-background" />
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Mode</label>
                  <select value={mode} onChange={(e) => setMode(e.target.value)}
                    className="w-full px-3 py-2 border rounded-md text-sm bg-background">
                    <option value="stratified">stratified</option>
                    <option value="random">random</option>
                  </select>
                </div>
                <div>
                  <label className="text-sm font-medium mb-1 block">Seed</label>
                  <input type="number" value={seed} onChange={(e) => setSeed(e.target.value)}
                    className="w-full px-3 py-2 border rounded-md text-sm bg-background" />
                </div>
              </div>
              <p className="text-xs text-muted-foreground">
                <strong>stratified</strong> ensures at least 1 example per (persona × difficulty) bucket goes to eval.
              </p>
              {err && <p className="text-sm text-red-600">{err}</p>}
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={onClose} disabled={submitting}>Cancel</Button>
                <Button type="submit" disabled={submitting}>{submitting ? 'Splitting...' : 'Split'}</Button>
              </div>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function UploadModal({ onClose, onDone }) {
  const [file, setFile] = useState(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [err, setErr] = useState(null)

  const submit = async (e) => {
    e.preventDefault()
    if (!file || !name) { setErr('Name and file required'); return }
    setSubmitting(true); setErr(null)
    try {
      await createDataset({ file, name, description })
      onDone()
    } catch (e) { setErr(e.message); setSubmitting(false) }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <Card className="w-full max-w-lg" onClick={(e) => e.stopPropagation()}>
        <CardHeader><CardTitle>New dataset</CardTitle></CardHeader>
        <CardContent>
          <form onSubmit={submit} className="space-y-4">
            <div>
              <label className="text-sm font-medium mb-1 block">Name</label>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. eval_v3_2026-04-23"
                className="w-full px-3 py-2 border rounded-md text-sm bg-background"
              />
            </div>
            <div>
              <label className="text-sm font-medium mb-1 block">Description (optional)</label>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                rows={3}
                className="w-full px-3 py-2 border rounded-md text-sm bg-background"
              />
            </div>
            <div>
              <label className="text-sm font-medium mb-1 block">JSONL file</label>
              <input
                type="file"
                accept=".jsonl"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                className="block w-full text-sm"
                required
              />
              <p className="text-xs text-muted-foreground mt-1">
                Accepts ChatML (<code>messages</code>) or flat (<code>question</code>, <code>expected_sql</code>) records.
              </p>
            </div>
            {err && <p className="text-sm text-red-600">{err}</p>}
            <div className="flex justify-end gap-2 pt-2">
              <Button type="button" variant="outline" onClick={onClose} disabled={submitting}>Cancel</Button>
              <Button type="submit" disabled={submitting}>{submitting ? 'Uploading...' : 'Create dataset'}</Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}

function DatasetDetail({ id, onBack }) {
  const [ds, setDs] = useState(null)
  const [examples, setExamples] = useState(null)
  const [filters, setFilters] = useState({ difficulty: 'all', persona: 'all' })
  const [err, setErr] = useState(null)

  useEffect(() => {
    (async () => {
      try {
        const d = await getDataset(id)
        setDs(d)
        const ex = await listDatasetExamples(id, { limit: 2000 })
        setExamples(ex.rows)
      } catch (e) { setErr(e.message) }
    })()
  }, [id])

  const personas = useMemo(() =>
    examples ? [...new Set(examples.map(e => e.persona).filter(Boolean))].sort() : []
  , [examples])

  const filtered = useMemo(() =>
    !examples ? [] : examples.filter(e =>
      (filters.difficulty === 'all' || e.difficulty === filters.difficulty) &&
      (filters.persona === 'all' || e.persona === filters.persona)
    )
  , [examples, filters])

  if (err) {
    return (
      <div className="max-w-7xl mx-auto">
        <Button variant="ghost" onClick={onBack}><ArrowLeft className="h-4 w-4 mr-1.5" />Back</Button>
        <p className="text-red-600 mt-4">{err}</p>
      </div>
    )
  }
  if (!ds) return <div className="max-w-7xl mx-auto"><Button variant="ghost" onClick={onBack}><ArrowLeft className="h-4 w-4 mr-1.5" />Back</Button><p className="mt-4 text-muted-foreground">Loading…</p></div>

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <div className="flex items-center gap-3 flex-wrap">
          <Button variant="ghost" onClick={onBack}><ArrowLeft className="h-4 w-4 mr-1.5" />Back</Button>
          <h2 className="text-xl font-bold">{ds.name}</h2>
          <Badge variant="outline">{ds.n_examples} examples</Badge>
          <Badge variant="outline">{ds.n_runs} runs</Badge>
          {ds.parent_name && (
            <Badge variant="outline" className="bg-slate-500/5">parent: {ds.parent_name}</Badge>
          )}
          {ds.children?.length > 0 && (
            <Badge variant="outline" className="bg-blue-500/5 text-blue-600 border-blue-500/20">
              splits: {ds.children.map(c => c.name).join(', ')}
            </Badge>
          )}
        </div>
        <a
          href={datasetJsonlUrl(id)}
          className="inline-flex items-center gap-1.5 text-sm px-3 py-1.5 border rounded-md hover:bg-muted"
        >
          <Download className="h-4 w-4" /> Download JSONL
        </a>
      </div>

      {ds.description && (
        <Card><CardContent className="pt-6 text-sm text-muted-foreground">{ds.description}</CardContent></Card>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <Card>
          <CardHeader><CardTitle className="text-lg">By Difficulty</CardTitle></CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {Object.entries(ds.by_difficulty || {}).map(([k, v]) => (
              <Badge key={k} variant="outline" className="text-sm">{k}: {v}</Badge>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-lg">By Persona</CardTitle></CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {Object.entries(ds.by_persona || {}).map(([k, v]) => (
              <Badge key={k} variant="outline" className="text-sm bg-slate-500/5">{k}: {v}</Badge>
            ))}
          </CardContent>
        </Card>
      </div>

      {examples && (
        <Card>
          <CardHeader><CardTitle className="text-lg">Examples</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap gap-3 items-center">
              <Select value={filters.difficulty} onValueChange={(v) => setFilters({ ...filters, difficulty: v })}>
                <SelectTrigger className="w-40"><SelectValue /></SelectTrigger>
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
                {filtered.map(ex => <DatasetExampleRow key={ex.id} ex={ex} />)}
              </div>
            </ScrollArea>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

function DatasetExampleRow({ ex }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="p-4 hover:bg-muted/30">
      <div className="flex items-start gap-2 cursor-pointer" onClick={() => setOpen(!open)}>
        {ex.difficulty && <Badge variant="outline">{ex.difficulty}</Badge>}
        {ex.persona && <Badge variant="outline" className="bg-slate-500/5">{ex.persona}</Badge>}
        {ex.is_negative && <Badge variant="outline" className="bg-violet-500/10 text-violet-600 border-violet-500/20">negative</Badge>}
        <p className="text-sm flex-1 line-clamp-2">{ex.question}</p>
      </div>
      {open && ex.expected_sql && (
        <div className="mt-3 pl-2">
          <div className="text-xs font-medium text-muted-foreground mb-1">Expected SQL</div>
          <pre className="text-xs bg-muted p-3 rounded-md overflow-x-auto font-mono whitespace-pre-wrap">{ex.expected_sql}</pre>
        </div>
      )}
    </div>
  )
}
