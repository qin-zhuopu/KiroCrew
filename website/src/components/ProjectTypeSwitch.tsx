import { i18nT } from '../i18n/t'

/** The two project types the AI Studio offers (AI-DLC scopes, mapped server-side). */
export type ProjectType = 'prototype' | 'app'
export const PROJECT_TYPES: readonly ProjectType[] = ['prototype', 'app']

/** Display label for an AI-DLC scope read from a project, or '' when none. */
export function projectTypeLabel(scope: string | null | undefined): string {
  if (!scope) return ''
  if (scope === 'citizen-prototype') return i18nT('components.projectType.prototype')
  if (scope === 'citizen-full') return i18nT('components.projectType.app')
  return scope
}

/**
 * Full literal keys, indexed by project type.
 *
 * A key assembled at runtime is invisible to every static tool, so
 * `dynamicKeys.test.ts` forbids assembling one. `as const` on the literal map keeps
 * both keys greppable and extractable while the lookup stays a single expression.
 * Same shape as `UPDATE_ERROR_KEYS` in pages/settings/AboutPanel.tsx.
 */
const LABEL_KEY = {
  prototype: 'components.projectType.prototype',
  app: 'components.projectType.app',
} as const

const HINT_KEY = {
  prototype: 'components.projectType.prototype_hint',
  app: 'components.projectType.app_hint',
} as const

/** Two-option segmented switch; each option explains itself on hover. */
export default function ProjectTypeSwitch({ value, onChange, testId, disabled }: {
  value: ProjectType
  onChange: (v: ProjectType) => void
  testId: string
  disabled?: boolean
}) {
  return (
    <div role="radiogroup" aria-label={i18nT('components.projectType.label')} data-testid={testId}
      className="inline-flex rounded-md border border-border bg-bg-accent p-0.5">
      {PROJECT_TYPES.map(t => (
        <button
          key={t}
          type="button"
          role="radio"
          aria-checked={value === t}
          disabled={disabled}
          data-testid={`${testId}-${t}`}
          title={i18nT(HINT_KEY[t])}
          onClick={() => onChange(t)}
          className={`rounded px-2.5 py-0.5 text-[12px] font-medium cursor-pointer border-none ${value === t ? 'bg-accent text-accent-fg' : 'bg-transparent text-muted hover:text-text'}`}
        >
          {i18nT(LABEL_KEY[t])}
        </button>
      ))}
    </div>
  )
}
