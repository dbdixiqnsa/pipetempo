import { useQuery } from '@tanstack/react-query'
import RunsList from '@/components/RunsList'
import { listRuns } from '@/repository'

const RunsPage: React.FC = () => {
  const runsQuery = useQuery(listRuns())
  return <RunsList query={runsQuery} />
}
export default RunsPage
