import { SiteDetail } from "../../../components/SiteDetail";

export default function SiteDetailPage({ params }: { params: { id: string } }) {
  return (
    <main>
      <SiteDetail siteId={params.id} />
    </main>
  );
}
