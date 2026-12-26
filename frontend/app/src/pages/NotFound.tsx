import { Link } from "react-router";
import { EmptyState } from "@/components/ui/feedback";
import { Button } from "@/components/ui/button";

export function NotFound() {
  return (
    <EmptyState title="Page introuvable" action={<Button asChild><Link to="/">Retour au tableau de bord</Link></Button>}>
      Cette adresse ne correspond à aucun écran de VeriFlow X.
    </EmptyState>
  );
}
