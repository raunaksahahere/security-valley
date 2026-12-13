import Link from "next/link";
import { Mark } from "./icons";

/** A plain page around Clerk's sign-in and sign-up forms. */
export default function AuthShell({ title, lead, children }: { title: string; lead: string; children: React.ReactNode }) {
  return (
    <main className="auth">
      <Link href="/" className="brand"><Mark /><span className="wordmark">Security <b>Valley</b></span></Link>
      <div className="auth-grid">
        <div>
          <h1>{title}</h1>
          <p className="lead">{lead}</p>
        </div>
        <div className="auth-form">{children}</div>
      </div>
    </main>
  );
}
