import Link from "next/link";
import { t } from "@/lib/strings";

export function Brand({ href = "/" }: { href?: string }) {
  return (
    <Link href={href} className="w-fit rounded-sm text-h2 text-strong">
      {t.brand}
    </Link>
  );
}
