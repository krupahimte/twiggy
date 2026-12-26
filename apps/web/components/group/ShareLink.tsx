"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/primitives/Button";
import { Icon } from "@/components/primitives/Icon";
import { Modal } from "@/components/primitives/Modal";
import { ErrorNotice } from "@/components/primitives/Notice";
import { timeLeft } from "@/lib/format";
import { dropLink } from "@/lib/group/group";
import { useRevokeLink } from "@/lib/group/useGroupRoom";
import { t } from "@/lib/strings";

const s = t.group.link;

/** The current time, often enough for a countdown in minutes. Null until the page runs. */
export function useNow(): number | null {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

export function CopyLink({ url }: { url: string }) {
  const field = useRef<HTMLInputElement>(null);
  const [copied, setCopied] = useState<"yes" | "failed" | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
      setCopied("yes");
    } catch {
      field.current?.select();
      setCopied("failed");
    }
  };
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap gap-2">
        <input
          ref={field}
          readOnly
          aria-label={s.value}
          value={url}
          onFocus={(event) => event.currentTarget.select()}
          className="field h-11 min-w-0 flex-1 basis-52 font-mono text-mono sm:h-9"
        />
        <Button variant="primary" onClick={() => void copy()}>
          <Icon name={copied === "yes" ? "check" : "copy"} />
          {copied === "yes" ? s.copied : s.copy}
        </Button>
      </div>
      <p role="status" className="text-small text-danger empty:hidden">
        {copied === "failed" ? s.copyFailed : ""}
      </p>
    </div>
  );
}

/** The link to a group, who has used it, and the host's button to end it. */
export function ShareLink({
  groupId,
  url,
  expiresAt,
  joined,
  most,
}: {
  groupId: string;
  /** Null if this tab was never told. */
  url: string | null;
  expiresAt: string;
  /** Not counting the host. Null where nobody counts, as in the chat. */
  joined: number | null;
  most: number | null;
}) {
  const now = useNow();
  const revoke = useRevokeLink(groupId);
  const [asking, setAsking] = useState(false);
  const [gone, setGone] = useState(false);
  const left = now === null ? null : timeLeft(expiresAt, now);
  if (gone) {
    return (
      <p role="status" className="text-muted">
        {s.revoked}
      </p>
    );
  }
  return (
    <div className="grid gap-3">
      <div>
        <h2 className="text-h3 text-strong">{s.title}</h2>
        <p className="text-small text-muted">{s.hint}</p>
      </div>
      {url ? <CopyLink url={url} /> : <p className="text-small">{s.gone}</p>}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-small text-muted tabular-nums">
          {left &&
            (joined === null || most === null ? t.group.ends(left) : s.state(left, joined, most))}
        </p>
        <Button
          variant="ghost"
          size="sm"
          className="-mr-3 text-danger"
          onClick={() => setAsking(true)}
        >
          {s.revoke}
        </Button>
      </div>
      <Modal
        open={asking}
        onClose={() => setAsking(false)}
        title={s.revokeTitle}
        hint={s.revokeHint}
      >
        {revoke.error && <ErrorNotice>{revoke.error.message}</ErrorNotice>}
        <div className="flex justify-end gap-2">
          <Button onClick={() => setAsking(false)}>{t.cancel}</Button>
          <Button
            variant="danger"
            loading={revoke.isPending}
            onClick={() =>
              revoke.mutate(undefined, {
                onSuccess: () => {
                  dropLink(groupId);
                  setAsking(false);
                  setGone(true);
                },
              })
            }
          >
            {s.revoke}
          </Button>
        </div>
      </Modal>
    </div>
  );
}
