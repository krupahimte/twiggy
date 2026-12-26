import type { ReactNode } from "react";
import { ExampleChat } from "@/components/chat/ExampleChat";
import { Brand } from "../Brand";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-2">
      <div className="flex flex-col px-4 pb-12 sm:px-8">
        <header className="flex h-16 items-center">
          <Brand />
        </header>
        <main id="content" className="mx-auto w-full max-w-[360px] pt-8 sm:my-auto sm:pt-0">
          {children}
        </main>
      </div>
      <aside className="hidden items-center justify-center border-l border-subtle bg-surface-1 p-12 lg:flex">
        <div className="w-full max-w-md">
          <ExampleChat />
        </div>
      </aside>
    </div>
  );
}
