import { NextRequest, NextResponse } from "next/server";
import { requireUser } from "@/lib/require-user";
import { callWorker } from "@/lib/worker";

export async function POST(request: NextRequest) {
  const { user } = await requireUser();
  const body = await request.json();
  try {
    const data = await callWorker("/icloud/discover", {
      user_id: user.id,
      apple_id: body.apple_id,
      app_password: body.app_password,
    });
    return NextResponse.json(data);
  } catch (error) {
    const message = error instanceof Error ? error.message : "Could not connect to iCloud";
    return NextResponse.json({ error: message }, { status: 400 });
  }
}
