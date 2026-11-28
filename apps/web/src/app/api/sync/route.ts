import { NextResponse } from "next/server";
import { requireUser } from "@/lib/require-user";
import { callWorker } from "@/lib/worker";

export async function POST() {
  const { user } = await requireUser();
  try {
    const data = await callWorker("/sync", { user_id: user.id });
    return NextResponse.json(data);
  } catch (error) {
    const message = error instanceof Error ? error.message : "Sync failed";
    return NextResponse.json({ error: message }, { status: 500 });
  }
}
