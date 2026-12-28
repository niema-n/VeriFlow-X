import { useState } from "react";
import { useSearchParams } from "react-router";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/status";
import { useAuth } from "@/lib/auth";
import { Batch } from "@/features/matching/Batch";
import { History } from "@/features/matching/History";
import { NewMatching } from "@/features/matching/NewMatching";

export function Matching() {
  const { can } = useAuth();
  const [params, setParams] = useSearchParams();
  const linked = Number(params.get("run")) || null;
  const [tab, setTab] = useState(linked ? "history" : "new");
  const openRun = (id: number | null) => {
    setParams(id === null ? {} : { run: String(id) }, { replace: true });
    setTab("history");
  };
  return (
    <>
      <PageHeader title="Smart Matching" description="Rapprochement des factures avec les bons de commande et de livraison : quantités, prix et montants comparés ligne à ligne. L'aperçu n'écrit rien ; aucune validation n'est automatique." />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList aria-label="Sections du rapprochement">
          <TabsTrigger value="new">Nouveau rapprochement</TabsTrigger>
          <TabsTrigger value="history">Historique</TabsTrigger>
          {can("matching:use") && <TabsTrigger value="batch">Traitement par lots</TabsTrigger>}
        </TabsList>
        {/* « new » reste monté : la sélection en cours survit à la consultation de l'historique. */}
        <TabsContent value="new" forceMount className="data-[state=inactive]:hidden"><NewMatching onOpenRun={openRun} /></TabsContent>
        <TabsContent value="history"><History selected={linked} onSelect={openRun} /></TabsContent>
        <TabsContent value="batch"><Batch onOpenRun={openRun} /></TabsContent>
      </Tabs>
    </>
  );
}
