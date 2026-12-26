import type { Metadata } from "next";
import { t } from "@/lib/strings";
import { GroupRoom } from "./GroupRoom";

export const metadata: Metadata = { title: t.group.title, robots: { index: false } };

/** Not among the pages for signed-in users, because guests come here too. */
export default async function GroupPage({ params }: { params: Promise<{ groupId: string }> }) {
  const { groupId } = await params;
  return <GroupRoom groupId={groupId} />;
}
