import { NextRequest, NextResponse } from "next/server";
import { requireUser } from "@/lib/require-user";
import { callWorker } from "@/lib/worker";

export async function GET(request: NextRequest) {
  const { user } = await requireUser();
  const code = request.nextUrl.searchParams.get("code");
  const appUrl = process.env.NEXT_PUBLIC_APP_URL ?? "http://localhost:3000";
  if (!code) {
    return NextResponse.redirect(`${appUrl}/onboarding?google=denied`);
  }

  const tokenRes = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      code,
      client_id: process.env.GOOGLE_CLIENT_ID ?? "",
      client_secret: process.env.GOOGLE_CLIENT_SECRET ?? "",
      redirect_uri: `${appUrl}/api/google/callback`,
      grant_type: "authorization_code",
    }),
  });
  const tokens = await tokenRes.json();
  if (!tokenRes.ok || !tokens.refresh_token) {
    return NextResponse.redirect(`${appUrl}/onboarding?google=error`);
  }

  const profileRes = await fetch("https://www.googleapis.com/oauth2/v2/userinfo", {
    headers: { Authorization: `Bearer ${tokens.access_token}` },
  });
  const profile = await profileRes.json();

  await callWorker("/google", {
    user_id: user.id,
    refresh_token: tokens.refresh_token,
    email: profile.email ?? "",
  });

  return NextResponse.redirect(`${appUrl}/onboarding?google=ok`);
}
