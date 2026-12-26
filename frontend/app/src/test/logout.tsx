import { useAuth } from "@/lib/auth";

export function Logout() {
  const { session, logout } = useAuth();
  return <div><p>application connectée : {session.username}</p><button type="button" onClick={logout}>quitter</button></div>;
}
