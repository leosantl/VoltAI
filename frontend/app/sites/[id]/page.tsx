import { SiteDetail } from "../../../components/SiteDetail";

export default async function SiteDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <main>
      <SiteDetail siteId={id} />
    </main>
  );
}
