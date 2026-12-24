
"use client";

import React from "react";

import { useQueryState } from "nuqs";

import { Thread } from "@/components/thread";
import { StreamProvider } from "@/providers/Stream";
import { ThreadProvider } from "@/providers/Thread";
import { ArtifactProvider } from "@/components/thread/artifact";
import { Toaster } from "@/components/ui/sonner";


function AgentSessionProviders() {

  const [assistantId] = useQueryState("assistantId");

  const resolvedAssistantId =
    assistantId ||
    process.env.NEXT_PUBLIC_ASSISTANT_ID ||
    "unconfigured";

  return (
    <ThreadProvider key={resolvedAssistantId}>
      <StreamProvider>
        <ArtifactProvider>
          <Thread />
        </ArtifactProvider>
      </StreamProvider>
    </ThreadProvider>
  );
}


export default function DemoPage(): React.ReactNode {

  return (
    <React.Suspense fallback={<div>Loading (layout)...</div>}>
      <Toaster />

      <AgentSessionProviders />

    </React.Suspense>
  );
}