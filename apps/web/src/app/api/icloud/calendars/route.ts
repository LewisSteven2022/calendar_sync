import { NextRequest, NextResponse } from "next/server";
import { requireUser } from "@/lib/require-user";
import { callWorker } from "@/lib/worker";

export async function POST(request: NextRequest) {
  const { user } = await requireUser();
  const body = await request.json();
  try {
    const data = await callWorker("/icloud/calendars", {
      user_id: user.id,
      calendars: body.calendars,
      default_href: body.default_href,
    });
    return NextResponse.json(data);
  } catch (error) {
    const message = error instanceof Error ? error.message : "Could not save calendars";
    return NextResponse.json({ error: message }, { status: 400 });
  }
}
