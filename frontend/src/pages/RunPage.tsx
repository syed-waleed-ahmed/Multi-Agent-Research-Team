import { useParams } from "react-router";
import { JobView } from "../components/research/JobView";
import { Page } from "../components/ui/Page";
import { useMeta } from "../hooks/metaContext";

/** One run: live while it works, the report and its evidence once it is finished. */
export default function RunPage() {
  const { id = "" } = useParams();
  const { meta } = useMeta();
  return (
    <Page wide>
      <JobView key={id} jobId={id} meta={meta} />
    </Page>
  );
}
