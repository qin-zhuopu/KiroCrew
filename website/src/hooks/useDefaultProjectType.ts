import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import type { ProjectType } from '../components/ProjectTypeSwitch'

const PATH = 'dashboard.default_project_type'

/** The person's default project type (`dashboard.default_project_type`), read
 *  from the shared `['kirocrewConfig']` query and saved through the config PATCH. */
export function useDefaultProjectType() {
  const queryClient = useQueryClient()
  const { data } = useQuery<{ dashboard?: { default_project_type?: string } }, Error, ProjectType>({
    queryKey: ['kirocrewConfig'],
    queryFn: () => api.kirocrewConfig(),
    select: c => (c?.dashboard?.default_project_type === 'app' ? 'app' : 'prototype'),
  })
  const mutation = useMutation({
    mutationFn: (v: ProjectType) => api.patchConfig(PATH, v),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['kirocrewConfig'] }),
  })
  const pending = mutation.isPending ? mutation.variables : undefined
  return { defaultType: (pending ?? data ?? 'prototype') as ProjectType, setDefaultType: (v: ProjectType) => mutation.mutate(v) }
}
