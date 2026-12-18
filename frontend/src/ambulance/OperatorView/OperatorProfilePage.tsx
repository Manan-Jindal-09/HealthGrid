import { useState, type FormEvent } from 'react'
import { OperatorStatusBadge } from '../../components/ambulance/AmbulanceBadges'
import { TextField } from '../../components/form/TextField'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { toApiError } from '../../services/api'
import { getOperatorProfile, updateOperatorProfile } from '../../services/ambulance.service'
import type { OperatorProfile } from '../../types/ambulance'

function ProfileForm({ profile, onSaved }: { profile: OperatorProfile; onSaved: (p: OperatorProfile) => void }) {
  const [phone, setPhone] = useState(profile.phone ?? '')
  const [licence, setLicence] = useState(profile.license_number ?? '')
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSaving(true)
    setSaved(false)
    setFormError(null)
    try {
      onSaved(await updateOperatorProfile({ phone: phone.trim() || null, license_number: licence.trim() || null }))
      setSaved(true)
    } catch (caught) {
      setFormError(toApiError(caught).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {formError && <Alert tone="error">{formError}</Alert>}
      {saved && <Alert tone="success">Profile saved.</Alert>}
      <TextField label="Phone" value={phone} onChange={(e) => setPhone(e.target.value)} autoComplete="tel" />
      <TextField
        label="Driving licence number (optional)"
        value={licence}
        onChange={(e) => setLicence(e.target.value)}
      />
      <Button type="submit" loading={saving} loadingText="Saving…">
        Save
      </Button>
    </form>
  )
}

export default function OperatorProfilePage() {
  const { data, error, loading, reload, setData } = useAsyncData(getOperatorProfile, [])
  if (loading && !data) return <LoadingBlock label="Loading profile…" />
  if (error && !data) return <ErrorBlock error={error} onRetry={reload} />
  if (!data) return null
  return (
    <div className="space-y-5">
      <PageHeader title="My profile" badges={<OperatorStatusBadge status={data.status} />} />
      <Card className="space-y-4 p-5">
        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-slate-500">Name</dt>
            <dd>{data.full_name}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Email</dt>
            <dd>{data.email}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Hospital fleet</dt>
            <dd>{data.hospital?.name ?? 'Not attached yet'}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Ambulance</dt>
            <dd>{data.ambulance?.ambulance_number ?? 'None'}</dd>
          </div>
        </dl>
        <p className="text-xs text-slate-500">
          Your role, fleet and ambulance are set by your hospital. HealthGrid does not verify medical qualifications.
        </p>
        <ProfileForm key={data.id} profile={data} onSaved={setData} />
      </Card>
    </div>
  )
}
