import { SignUp } from "@clerk/nextjs";
import AuthShell from "@/components/AuthShell";

export default function Page() {
  return (
    <AuthShell title="Create an account" lead="An email and a password. Your assets' memory is kept apart from everyone else's, and you can erase it at any time.">
      <SignUp />
    </AuthShell>
  );
}
