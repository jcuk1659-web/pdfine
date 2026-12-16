import { Suspense } from "react";

import { EditorScreen } from "@/components/editor-screen";

export default function EditorPage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <Suspense fallback={<p className="bg-[#F8F9FA] p-10 text-center text-[#5E6A75]">Открываю редактор…</p>}>
      <EditorPageBody params={params} />
    </Suspense>
  );
}

async function EditorPageBody({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <EditorScreen documentId={id} />;
}
