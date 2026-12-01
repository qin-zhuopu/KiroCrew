/** Settings > Chat > Message translation: the English line under your own message.
 *
 *  Every control writes one `dashboard.bubble_translation.<field>` config path
 *  through the same config PATCH the other settings rows use, so the value is
 *  hot-applied: the very next message uses it, with no restart. Only the
 *  checkbox, the target language and the endpoint matter in practice; the rest
 *  are here so a slow or costly endpoint can be tamed without hand-editing
 *  config.json. */
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../../api/client'
import { Input, Toggle } from '../../components/ui'
import ErrorNotice from '../../components/ErrorNotice'
import { i18nT } from '../../i18n/t'
import { setConfigPathValue, useOptimisticConfigPaths } from './useOptimisticConfigPaths'

const PATH = {
  enabled: 'dashboard.bubble_translation.enabled',
  endpoint: 'dashboard.bubble_translation.endpoint',
  model: 'dashboard.bubble_translation.model',
  target_language: 'dashboard.bubble_translation.target_language',
  max_chars: 'dashboard.bubble_translation.max_chars',
  timeout_secs: 'dashboard.bubble_translation.timeout_secs',
} as const

type Field = keyof typeof PATH
type NumberField = 'max_chars' | 'timeout_secs'
type TextField = 'endpoint' | 'model' | 'target_language'

/** The fields whose control holds a typed draft; the checkbox does not. */
const TYPED_FIELDS: ReadonlySet<Field> = new Set<Field>([
  'endpoint',
  'model',
  'target_language',
  'max_chars',
  'timeout_secs',
])

const CONFIG_KEY = ['kirocrewConfig'] as const

/** The gateway's bounds (`TRANSLATION_*` in the config section) and defaults. */
const NUMBERS: Record<NumberField, { min: number; max: number; fallback: number }> = {
  max_chars: { min: 1, max: 8000, fallback: 4000 },
  timeout_secs: { min: 1, max: 120, fallback: 30 },
}

const TEXT_FALLBACK: Record<TextField, string> = {
  endpoint: '',
  model: '',
  target_language: 'English',
}

type Section = Partial<Record<Field, unknown>>

function sectionOf(config: unknown): Section {
  const dashboard = (config as { dashboard?: { bubble_translation?: unknown } } | null | undefined)
    ?.dashboard
  const section = dashboard?.bubble_translation
  return section && typeof section === 'object' ? (section as Section) : {}
}

function parseWhole(raw: string): number | null {
  return /^\d+$/.test(raw.trim()) ? Number(raw.trim()) : null
}

function Row({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 sm:gap-4 py-1.5 min-w-0">
      <div className="flex flex-col gap-0.5 min-w-0">
        <span className="text-[13px] text-text min-w-0">{label}</span>
        {hint && <span className="text-[12px] text-muted">{hint}</span>}
      </div>
      <div className="flex flex-wrap items-center gap-2 sm:justify-end">{children}</div>
    </div>
  )
}

export function BubbleTranslationSettings() {
  const qc = useQueryClient()
  const config = useQuery({ queryKey: CONFIG_KEY, queryFn: () => api.kirocrewConfig(), retry: false })
  const overlay = useOptimisticConfigPaths(qc)
  const saveOpts = overlay.mutationOpts<{ field: Field; value: boolean | number | string }>({
    queryKey: CONFIG_KEY,
    mutationFn: ({ field, value }) => api.patchConfig(PATH[field], value),
    path: ({ field }) => PATH[field],
    displayValue: ({ value }) => value,
    applyToCache: (cached, { field, value }) => setConfigPathValue(cached, PATH[field], value),
  })
  // A typed endpoint, model or language is a DRAFT until its save lands, so a
  // refused write leaves what the person typed beside the failure, ready to
  // retry, rather than snapping back to the stored value.
  const [drafts, setDrafts] = useState<Partial<Record<TextField | NumberField, string>>>({})
  const save = useMutation({
    ...saveOpts,
    onSuccess: (data, vars, token) => {
      setDrafts(d => {
        // Only the typed fields carry drafts; the checkbox never does.
        if (!TYPED_FIELDS.has(vars.field)) return d
        const field = vars.field as NumberField | TextField
        const draft = d[field]
        if (draft === undefined) return d
        const sent = String(vars.value)
        if (draft.trim() === sent) {
          const next = { ...d }
          delete next[field]
          return next
        }
        return d
      })
      return saveOpts.onSuccess(data, vars, token)
    },
  })
  const section = sectionOf(config.data)
  // Controls hold while a save is in flight, so its failure stays the one shown.
  const locked = config.isPending || config.isError || save.isPending

  const shownBool = (field: Field, fallback: boolean): boolean => {
    const v = overlay.shown(PATH[field], section[field] ?? fallback)
    return v === true
  }
  const shownNumber = (field: NumberField): number => {
    const stored = section[field]
    const v = overlay.shown(PATH[field], typeof stored === 'number' ? stored : NUMBERS[field].fallback)
    return typeof v === 'number' ? v : NUMBERS[field].fallback
  }
  const shownText = (field: TextField): string => {
    const stored = section[field]
    const v = overlay.shown(PATH[field], typeof stored === 'string' ? stored : TEXT_FALLBACK[field])
    return typeof v === 'string' ? v : TEXT_FALLBACK[field]
  }

  const commitText = (field: TextField) => {
    const raw = drafts[field]
    if (raw === undefined || save.isPending) return
    const value = field === 'target_language' ? raw.trim() || 'English' : raw.trim()
    if (value === shownText(field)) {
      setDrafts(d => { const next = { ...d }; delete next[field]; return next })
      return
    }
    save.mutate({ field, value })
  }
  const commitNumber = (field: NumberField) => {
    const raw = drafts[field]
    if (raw === undefined || save.isPending) return
    const value = parseWhole(raw)
    const { min, max } = NUMBERS[field]
    if (value === null || value < min || value > max || value === shownNumber(field)) {
      // Nothing to send: the field shows the stored value again.
      setDrafts(d => { const next = { ...d }; delete next[field]; return next })
      return
    }
    save.mutate({ field, value })
  }

  const textRow = (field: TextField, label: string, hint: string, width: string) => {
    const shown = shownText(field)
    const draft = drafts[field] ?? shown
    const endpointInvalid = field === 'endpoint' && draft.trim() !== ''
      && !/^https?:\/\//i.test(draft.trim())
    return (
      <Row label={label} hint={hint}>
        <div className="flex flex-col items-end gap-1">
          <Input
            className={width}
            aria-label={label}
            aria-invalid={endpointInvalid || undefined}
            value={draft}
            disabled={locked}
            onChange={e => setDrafts(d => ({ ...d, [field]: e.target.value }))}
            onBlur={() => commitText(field)}
            onKeyDown={e => { if (e.key === 'Enter') commitText(field) }}
            data-testid={`bubble-translation-${field}`}
          />
        </div>
      </Row>
    )
  }

  const numberRow = (field: NumberField, label: string, hint: string) => {
    const { min, max, fallback } = NUMBERS[field]
    const shown = shownNumber(field)
    const draft = drafts[field]
    const parsed = draft === undefined ? shown : parseWhole(draft)
    const invalid = parsed === null || parsed < min || parsed > max
    return (
      <Row label={label} hint={hint}>
        <Input
          type="number"
          inputMode="numeric"
          min={min}
          max={max}
          step={1}
          className="w-24 flex-none text-right"
          aria-label={label}
          aria-invalid={invalid || undefined}
          value={draft ?? String(shown)}
          placeholder={String(fallback)}
          disabled={locked}
          onChange={e => setDrafts(d => ({ ...d, [field]: e.target.value }))}
          onBlur={() => commitNumber(field)}
          onKeyDown={e => { if (e.key === 'Enter') commitNumber(field) }}
          data-testid={`bubble-translation-${field}`}
        />
      </Row>
    )
  }

  return (
    <div className="flex flex-col divide-y divide-border" data-testid="bubble-translation-settings">
      {config.isError && (
        <div className="py-2">
          {/* No hand-off: this pane holds typed drafts in its own fields. */}
          <ErrorNotice variant="inline" message={i18nT('pages.settings.bubbleTranslation.load_failed')} />
        </div>
      )}
      <Row
        label={i18nT('pages.settings.bubbleTranslation.enabled')}
        hint={i18nT('pages.settings.bubbleTranslation.enabled_hint')}
      >
        <Toggle
          checked={shownBool('enabled', false)}
          onChange={v => save.mutate({ field: 'enabled', value: v })}
          disabled={locked}
          label={i18nT('pages.settings.bubbleTranslation.enabled')}
        />
      </Row>
      {shownBool('enabled', false) && (
        <>
          {textRow(
            'target_language',
            i18nT('pages.settings.bubbleTranslation.target_language'),
            i18nT('pages.settings.bubbleTranslation.target_language_hint'),
            'w-40 flex-none',
          )}
          {textRow(
            'endpoint',
            i18nT('pages.settings.bubbleTranslation.endpoint'),
            i18nT('pages.settings.bubbleTranslation.endpoint_hint'),
            'w-72 flex-none',
          )}
          {textRow(
            'model',
            i18nT('pages.settings.bubbleTranslation.model'),
            i18nT('pages.settings.bubbleTranslation.model_hint'),
            'w-56 flex-none',
          )}
          {numberRow(
            'max_chars',
            i18nT('pages.settings.bubbleTranslation.max_chars'),
            i18nT('pages.settings.bubbleTranslation.max_chars_hint'),
          )}
          {numberRow(
            'timeout_secs',
            i18nT('pages.settings.bubbleTranslation.timeout_secs'),
            i18nT('pages.settings.bubbleTranslation.timeout_secs_hint'),
          )}
        </>
      )}
      {save.isError && (
        <div className="py-2">
          {/* No hand-off: this pane holds typed drafts in its own fields. */}
          <ErrorNotice variant="inline" message={i18nT('pages.settings.bubbleTranslation.save_failed')} />
        </div>
      )}
    </div>
  )
}

export default BubbleTranslationSettings