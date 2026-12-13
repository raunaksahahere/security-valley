import { SignIn } from "@clerk/nextjs";
import AuthShell from "@/components/AuthShell";

export default function Page() {
  return (
    <AuthShell title="Sign in" lead="Your coding agent and this website use the same account. Coming from an agent? Sign in, approve, and go back to it.">
      <SignIn />
    </AuthShell>
  );
}
