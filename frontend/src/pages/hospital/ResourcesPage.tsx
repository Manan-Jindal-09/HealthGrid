import { Clock, Plus, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Checkbox } from '../../components/form/Checkbox'
import { SelectField } from '../../components/form/SelectField'
import { AddResourceDialog } from '../../components/hospital/AddResourceDialog'
import { AvailabilityDialog } from '../../components/hospital/AvailabilityDialog'
import { EditResourceDialog } from '../../components/hospital/EditResourceDialog'
import { ReasonDialog } from '../../components/hospital/ReasonDialog'
import { ResourceCard } from '../../components/hospital/ResourceCard'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload, useRealtimeEvents } from '../../hooks/useRealtime'
import { applyResourceEvent } from '../../services/realtime/realtime.events'
import { RESOURCE_EVENTS } from '../../services/realtime/realtime.types'
import { toApiError } from '../../services/api'
import { getMyHospital } from '../../services/hospitals.service'
import {
  getCatalogue,
  listMyResources,
  requestVerification,
  updateResourceDetails,
} from '../../services/resources.service'
import { CATEGORY_LABELS, type Resource, type ResourceCategory } from '../../types/resource'

type Dialog =
  | { kind: 'add' }
  | { kind: 'update'; resource: Resource }
  | { kind: 'edit'; resource: Resource }
  | { kind: 'toggle'; resource: Resource }
  | { kind: 'verify'; resource: Resource }

const CATEGORY_ORDER = Object.keys(CATEGORY_LABELS) as ResourceCategory[]

export default function ResourcesPage() {
  const resources = useAsyncData(listMyResources, [])
  const catalogue = useAsyncData(getCatalogue, [])
  const hospital = useAsyncData(getMyHospital, [])
  const [category, setCategory] = useState<ResourceCategory | ''>('')
  const [showInactive, setShowInactive] = useState(false)
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  // Live: patch the changed row at once (server-calculated values, newer versions
  // only), then re-read the list shortly after for fields events do not carry.
  const { data: rows, setData: setRows, reload: reloadRows } = resources
  useRealtimeEvents(RESOURCE_EVENTS, (event) => {
    if (!rows) return
    const result = applyResourceEvent(rows, event)
    if (result.outcome === 'patched') setRows(result.rows)
  })
  useLiveReload(reloadRows, { types: RESOURCE_EVENTS, debounceMs: 1500 })

  const labels = new Map((catalogue.data ?? []).map((entry) => [entry.resource_type, entry.label]))
  const approved = hospital.data?.verification_status === 'approved'
  const visible = (resources.data ?? []).filter(
    (r) => (showInactive || r.is_active) && (!category || r.category === category),
  )
  const grouped = CATEGORY_ORDER.map((cat) => ({
    category: cat,
    items: visible.filter((r) => r.category === cat),
  })).filter((group) => group.items.length > 0)

  function saved(message: string) {
    setDialog(null)
    setNotice(message)
    resources.reload()
  }

  return (
    <div>
      <PageHeader
        title="Healthcare resources"
        description="Keep availability current. Patients see the available count with two separate labels: how fresh the data is, and whether HealthGrid staff verified the capacity."
        actions={
          <Button onClick={() => setDialog({ kind: 'add' })} disabled={!catalogue.data}>
            <Plus className="size-4" aria-hidden="true" />
            Add resource
          </Button>
        }
      />

      <div className="mb-5 grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 text-sm text-slate-600 sm:grid-cols-2">
        <p className="flex gap-2">
          <Clock className="mt-0.5 size-4 shrink-0 text-brand-700" aria-hidden="true" />
          <span>
            <strong className="text-slate-900">Freshness</strong> shows how recently availability was
            reported (fresh, aging, stale). Updating, even with unchanged numbers, makes it fresh.
          </span>
        </p>
        <p className="flex gap-2">
          <ShieldCheck className="mt-0.5 size-4 shrink-0 text-brand-700" aria-hidden="true" />
          <span>
            <strong className="text-slate-900">Verification</strong> shows whether staff checked the
            capacity. Fresh data is not automatically verified.
          </span>
        </p>
      </div>

      <div className="mb-5 flex flex-wrap items-end gap-4">
        <SelectField
          label="Category"
          value={category}
          onChange={(event) => setCategory(event.target.value as ResourceCategory | '')}
          className="w-56"
        >
          <option value="">All categories</option>
          {CATEGORY_ORDER.map((cat) => (
            <option key={cat} value={cat}>
              {CATEGORY_LABELS[cat]}
            </option>
          ))}
        </SelectField>
        <Checkbox label="Show inactive resources" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} />
      </div>

      {notice && (
        <Alert tone="success" className="mb-4">
          {notice}
        </Alert>
      )}
      {hospital.data && !approved && (
        <Alert tone="info" className="mb-4">
          Resource verification can be requested after your hospital is approved.
        </Alert>
      )}

      {resources.loading && !resources.data ? (
        <LoadingBlock label="Loading resources…" />
      ) : resources.error ? (
        <ErrorBlock error={resources.error} onRetry={resources.reload} />
      ) : grouped.length === 0 ? (
        <EmptyBlock
          title={resources.data && resources.data.length > 0 ? 'No resources match these filters' : 'No resources yet'}
          action={
            resources.data?.length === 0 && (
              <Button onClick={() => setDialog({ kind: 'add' })} disabled={!catalogue.data}>
                Add your first resource
              </Button>
            )
          }
        >
          {resources.data?.length === 0 && 'Add general beds, ICU beds, ventilators, oxygen support, diagnostic equipment and emergency facilities.'}
        </EmptyBlock>
      ) : (
        <div className="space-y-8">
          {grouped.map((group) => (
            <section key={group.category} aria-labelledby={`cat-${group.category}`}>
              <h2 id={`cat-${group.category}`} className="mb-3 text-lg font-semibold text-slate-900">
                {CATEGORY_LABELS[group.category]}
              </h2>
              <div className="grid gap-4 md:grid-cols-2">
                {group.items.map((resource) => (
                  <ResourceCard
                    key={resource.id}
                    resource={resource}
                    typeLabel={labels.get(resource.resource_type) ?? resource.resource_type}
                    canRequestVerification={
                      approved &&
                      resource.is_active &&
                      (resource.verification_status === 'hospital_reported' || resource.verification_status === 'disputed')
                    }
                    onUpdate={() => setDialog({ kind: 'update', resource })}
                    onEdit={() => setDialog({ kind: 'edit', resource })}
                    onToggleActive={() => setDialog({ kind: 'toggle', resource })}
                    onRequestVerification={() => setDialog({ kind: 'verify', resource })}
                  />
                ))}
              </div>
            </section>
          ))}
        </div>
      )}

      {dialog?.kind === 'add' && catalogue.data && (
        <AddResourceDialog
          catalogue={catalogue.data}
          onCancel={() => setDialog(null)}
          onSaved={(resource) => saved(`${resource.resource_name} was added.`)}
        />
      )}
      {dialog?.kind === 'update' && (
        <AvailabilityDialog
          resource={dialog.resource}
          onCancel={() => setDialog(null)}
          onConflict={() => {
            setDialog(null)
            setNotice('The latest values were loaded. Apply your change again.')
            resources.reload()
          }}
          onSaved={(resource) => saved(`${resource.resource_name} updated: ${resource.available_quantity} available.`)}
        />
      )}
      {dialog?.kind === 'edit' && (
        <EditResourceDialog
          resource={dialog.resource}
          onCancel={() => setDialog(null)}
          onSaved={(resource) => saved(`${resource.resource_name} was saved.`)}
        />
      )}
      {dialog?.kind === 'toggle' && (
        <ReasonDialog
          title={`${dialog.resource.is_active ? 'Deactivate' : 'Reactivate'} ${dialog.resource.resource_name}?`}
          label="Reason"
          confirmLabel={dialog.resource.is_active ? 'Deactivate' : 'Reactivate'}
          tone={dialog.resource.is_active ? 'danger' : 'primary'}
          onCancel={() => setDialog(null)}
          onSubmit={async (reason) => {
            try {
              const updated = await updateResourceDetails(dialog.resource.id, {
                version: dialog.resource.version,
                change_reason: reason,
                is_active: !dialog.resource.is_active,
              })
              saved(`${updated.resource_name} is now ${updated.is_active ? 'active' : 'inactive'}.`)
            } catch (caught) {
              throw toApiError(caught)
            }
          }}
        >
          {dialog.resource.is_active
            ? 'Inactive resources are hidden from patients. The history is kept.'
            : 'The resource becomes visible again with its last reported values.'}
        </ReasonDialog>
      )}
      {dialog?.kind === 'verify' && (
        <ReasonDialog
          title={`Request verification of ${dialog.resource.resource_name}?`}
          label="Note for the reviewer (optional)"
          confirmLabel="Request verification"
          minLength={0}
          onCancel={() => setDialog(null)}
          onSubmit={async (note) => {
            try {
              await requestVerification(dialog.resource.id, dialog.resource.version, note || undefined)
              saved(`Verification requested for ${dialog.resource.resource_name}.`)
            } catch (caught) {
              throw toApiError(caught)
            }
          }}
        >
          HealthGrid staff will check the capacity ({dialog.resource.total_quantity} {dialog.resource.unit}). Until
          then it stays labelled as pending verification.
        </ReasonDialog>
      )}
    </div>
  )
}
