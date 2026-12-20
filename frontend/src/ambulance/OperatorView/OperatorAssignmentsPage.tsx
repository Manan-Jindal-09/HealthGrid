import { AssignmentList } from '../../components/ambulance/AssignmentList'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { listOperatorAssignments } from '../../services/ambulance.service'
import { ASSIGNMENT_EVENTS } from '../../services/realtime/realtime.types'

export default function OperatorAssignmentsPage() {
  const { data, error, loading, reload } = useAsyncData(listOperatorAssignments, [])
  useLiveReload(reload, { types: ASSIGNMENT_EVENTS })
  return (
    <div>
      <PageHeader title="My assignments" description="Active first, then your most recent 30 trips." />
      {loading && !data ? (
        <LoadingBlock label="Loading assignments…" />
      ) : error && !data ? (
        <ErrorBlock error={error} onRetry={reload} />
      ) : data && data.length === 0 ? (
        <EmptyBlock title="No assignments yet">Assignments from your hospital appear here.</EmptyBlock>
      ) : (
        data && <AssignmentList items={data} linkTo={(id) => `/operator/assignments/${id}`} />
      )}
    </div>
  )
}
