import { useState } from "react";
import { Link, useParams } from "react-router";
import { ArrowLeft, Download } from "lucide-react";
import { Alert, EmptyState, ErrorState, Skeleton } from "@/components/ui/feedback";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useToast } from "@/components/ui/toast";
import { PageHeader, ValidationBadge } from "@/components/status";
import { DocumentAnomalies } from "@/features/anomalies/DocumentAnomalies";
import { CaptureOrigin } from "@/features/CaptureOrigin";
import { DocumentViewer } from "@/features/DocumentViewer";
import { FieldsPanel, type Highlight } from "@/features/FieldsPanel";
import { LineReview } from "@/features/LineReview";
import { LinesPanel } from "@/features/LinesPanel";
import { ReviewPanel } from "@/features/ReviewPanel";
import { SupplierResolution } from "@/features/SupplierResolution";
import { TextPanel } from "@/features/TextPanel";
import { isUnconfirmed } from "@/lib/supplier";
import { documentTypeLabel } from "@/lib/labels";
import { downloadDocument, useDocument, useExport, useLineItems, useProcurement, useProvenance } from "@/lib/queries";
import { downloadBlob } from "@/lib/utils";

export function DocumentDetail() {
  const params = useParams();
  const id = /^[1-9][0-9]{0,15}$/.test(params.id ?? "") ? Number(params.id) : 0;
  const doc = useDocument(id);
  const exp = useExport();
  const { notify } = useToast();
  const [detailRequested, setDetailRequested] = useState(false);
  const [tab, setTab] = useState("fields");
  const invoice = exp.data?.invoices.find((i) => i.document_id === id);
  const isInvoice = doc.data?.document_type === "invoice";
  // Champs et texte sont relus en base. Seules les lignes sont encore recalculées : sur demande pour un document scanné.
  const detailAuto = invoice?.provenance.text_source === "native";
  const detailEnabled = isInvoice && !!invoice && (detailAuto || detailRequested);
  const provenance = useProvenance(id, null, isInvoice);
  const [highlight, setHighlight] = useState<Highlight | null>(null);
  const lines = useLineItems(id, detailEnabled);
  const procurement = useProcurement(id, !!doc.data && !isInvoice);

  if (!id) return <EmptyState title="Identifiant de document invalide" action={<Button asChild><Link to="/documents">Retour aux documents</Link></Button>} />;
  if (doc.isLoading) return <div className="flex flex-col gap-3"><Skeleton className="h-10 w-1/2" /><Skeleton className="h-96" /></div>;
  if (doc.isError) return <ErrorState error={doc.error} onRetry={() => void doc.refetch()} title={`Document #${id} introuvable`} />;
  const d = doc.data!;

  const download = async () => {
    try {
      const { blob } = await downloadDocument(id);
      downloadBlob(blob, `document-${id}.${blob.type === "application/pdf" ? "pdf" : blob.type === "image/png" ? "png" : "jpg"}`);
    } catch (e) {
      notify({ tone: "danger", title: "Téléchargement impossible", description: e instanceof Error ? e.message : "Erreur" });
    }
  };

  return (
    <>
      <div className="mb-3"><Button asChild variant="ghost" size="sm"><Link to="/documents"><ArrowLeft className="h-4 w-4" /> Documents</Link></Button></div>
      <PageHeader
        title={`Document #${d.id}`}
        description={`${documentTypeLabel(d.document_type)} · ${isUnconfirmed(d.supplier) ? "fournisseur à confirmer" : d.supplier}`}
        actions={<>
          {invoice && <ValidationBadge status={invoice.validation.status} />}
          {invoice?.validation.requires_review && <Badge tone="warning">À revoir</Badge>}
          <Button variant="outline" onClick={() => void download()}><Download className="h-4 w-4" /> Télécharger l'original</Button>
        </>}
      />
      {invoice && <SupplierResolution invoice={invoice} entered={d.supplier} read={provenance.data?.fields.find((f) => f.name === "supplier")?.read_value ?? invoice.fields.supplier} />}
      <CaptureOrigin documentId={id} />
      <DocumentAnomalies documentId={id} />
      {/* le tableau des lignes a besoin de toute la largeur */}
      <div className={tab === "lines" ? "grid gap-6" : "grid gap-6 xl:grid-cols-2"}>
        <section aria-label="Document original"><DocumentViewer documentId={id} lineItems={lines.data ?? null} highlight={highlight} onClearHighlight={() => setHighlight(null)} /></section>
        <section aria-label="Analyse du document" className={tab === "lines" ? "order-first min-w-0" : "min-w-0"}>
          {isInvoice ? (
            exp.isLoading ? <Skeleton className="h-64" /> : exp.isError ? <ErrorState error={exp.error} onRetry={() => void exp.refetch()} /> : !invoice ? (
              <div className="flex flex-col gap-3">
                <Alert tone="info" title="Aucune donnée structurée enregistrée">Cette facture n'a pas (encore) de champs enregistrés. L'état du traitement et le texte éventuel figurent ci-dessous.</Alert>
                <TextPanel doc={d} onShow={setHighlight} />
              </div>
            ) : (
              <Tabs value={tab} onValueChange={setTab}>
                <TabsList aria-label="Analyse">
                  <TabsTrigger value="fields">Champs extraits</TabsTrigger><TabsTrigger value="text">Texte et provenance</TabsTrigger><TabsTrigger value="review">Revue humaine</TabsTrigger><TabsTrigger value="lines">Lignes</TabsTrigger>
                </TabsList>
                <TabsContent value="fields">
                  {provenance.isError && <ErrorState error={provenance.error} onRetry={() => void provenance.refetch()} title="Preuves indisponibles" />}
                  <FieldsPanel invoice={invoice} provenance={provenance.data} enteredSupplier={d.supplier} onShow={setHighlight} />
                </TabsContent>
                <TabsContent value="text"><TextPanel doc={d} onShow={setHighlight} /></TabsContent>
                <TabsContent value="review"><ReviewPanel invoice={invoice} /></TabsContent>
                <TabsContent value="lines">
                  <div className="mb-4"><LineReview documentId={id} onShow={setHighlight} /></div>
                  {!detailEnabled ? (
                    <Alert tone="info" title="Lignes non chargées"><p>Les lignes d'un document scanné sont recalculées à la demande, ce qui peut être long.</p>
                      <Button className="mt-2" size="sm" variant="outline" onClick={() => setDetailRequested(true)}>Charger les lignes</Button></Alert>
                  ) : lines.data ? <LinesPanel extraction={lines.data.extraction} currency={invoice.fields.currency} /> : lines.isLoading ? <Skeleton className="h-40" /> : lines.isError ? <ErrorState error={lines.error} title="Lignes indisponibles" /> : null}
                </TabsContent>
              </Tabs>
            )
          ) : (
            procurement.isLoading ? <Skeleton className="h-48" /> : procurement.isError ? <ErrorState error={procurement.error} onRetry={() => void procurement.refetch()} title="Extraction du document indisponible" /> : procurement.data ? <LinesPanel extraction={procurement.data.extraction} /> : null
          )}
        </section>
      </div>
    </>
  );
}
