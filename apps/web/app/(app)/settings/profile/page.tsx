import type { Metadata } from "next";
import { t } from "@/lib/strings";
import { ProfileSettings } from "./ProfileSettings";

export const metadata: Metadata = { title: t.profile.title };

export default function ProfilePage() {
  return <ProfileSettings />;
}
