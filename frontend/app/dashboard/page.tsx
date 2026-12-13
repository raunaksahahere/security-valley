import { auth } from "@clerk/nextjs/server";
import type { Metadata } from "next";
import Dashboard from "@/components/Dashboard";
import Nav from "@/components/Nav";

export const metadata: Metadata = { title: "Your assets · Security Valley" };

export default async function Page() {
  // Anyone not signed in is sent to /sign-in and brought back here afterwards
  await auth.protect();
  return (
    <>
      <Nav />
      <main className="dashboard"><Dashboard /></main>
    </>
  );
}
