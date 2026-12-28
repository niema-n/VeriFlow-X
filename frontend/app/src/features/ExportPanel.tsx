import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { z } from 'zod';
import { request, requestBlob } from '@/lib/api';
import { downloadBlob, formatDateTime } from '@/lib/utils';
import { useAuth } from '@/lib/auth';
import { Button } from '@/components/ui/button';
import { Input, Select } from '@/components/ui/form';
import { Card, CardHeader, CardTitle, CardContent } from '@/components/ui/card';
import { ErrorState } from '@/components/ui/feedback';
import { Table, THead, TBody, TR, TH, TD } from '@/components/ui/table';

const Page = z.object({total:z.number(), items:z.array(z.object({document_id:z.number(),filename:z.string().nullable(),supplier:z.string().nullable(),reference:z.string().nullable(),currency:z.string().nullable(),status:z.string()}))});
const History = z.object({total:z.number(),items:z.array(z.object({id:z.number(),actor:z.string(),created_at:z.string(),format:z.string(),count:z.number(),outcome:z.string(),error:z.string().nullable(),filters:z.record(z.string(),z.unknown())}))});

export function ExportPanel() {
  const { can } = useAuth();
  const [q,setQ]=useState(''), [status,setStatus]=useState(''), [currency,setCurrency]=useState(''), [sort,setSort]=useState('id');
  const [page,setPage]=useState(1), [hp,setHp]=useState(1), [selected,setSelected]=useState<number[]>([]), [busy,setBusy]=useState(false), [error,setError]=useState<unknown>(null);
  const params=new URLSearchParams({q,sort,page:String(page),size:'20'});
  if(status) params.set('status',status); if(currency) params.set('currency',currency);
  const docs=useQuery({queryKey:['export-documents',params.toString()],queryFn:()=>request('GET',`/exports/documents?${params}`,Page),enabled:can('exports:read')});
  const history=useQuery({queryKey:['export-history',hp],queryFn:()=>request('GET',`/exports/history?page=${hp}`,History),enabled:can('exports:read')});
  const reset=()=>{setPage(1);setSelected([]);};
  const download=async(format:string, ids?:number[])=>{
    setBusy(true); setError(null);
    const f=new URLSearchParams({q}); if(status)f.set('status',status);if(currency)f.set('currency',currency);if(ids?.length)f.set('ids',ids.join(','));
    try {const {blob}=await requestBlob('GET',`/exports/invoices.${format}?${f}`); downloadBlob(blob,`veriflow-factures.${format}`);}
    catch(e){setError(e);} finally{setBusy(false);void history.refetch();}
  };
  return <Card><CardHeader><CardTitle>Exporter les factures</CardTitle></CardHeader><CardContent className="flex flex-col gap-3">
    <p>Les décimaux sont exportés comme texte exact. Les formules sont neutralisées. La sélection est limitée à 1 000 documents ; les filtres exportent tous les résultats.</p>
    <div className="flex flex-wrap gap-2">
      <Input aria-label="Rechercher une facture" placeholder="Fichier, fournisseur, client, référence" value={q} onChange={e=>{setQ(e.target.value);reset();}} />
      <Select aria-label="Statut d’export" value={status} onChange={e=>{setStatus(e.target.value);reset();}}><option value="">Tous les statuts</option><option value="pending">En attente</option><option value="approved">Approuvées</option><option value="rejected">Rejetées</option></Select>
      <Input aria-label="Devise ISO" placeholder="Devise ISO (EUR…)" maxLength={3} value={currency} onChange={e=>{setCurrency(e.target.value.toUpperCase());reset();}} />
      <Select aria-label="Tri des factures" value={sort} onChange={e=>{setSort(e.target.value);reset();}}><option value="id">Identifiant</option><option value="supplier">Fournisseur</option><option value="date">Date</option></Select>
    </div>
    <p data-testid="export-counts">{docs.data?.total ?? '…'} facture(s) correspondant aux filtres · {selected.length} sélectionnée(s)</p>
    {docs.isError && <ErrorState error={docs.error} onRetry={()=>void docs.refetch()} />}{error != null && <ErrorState error={error} />}
    <div className="flex flex-wrap gap-2">{['json','csv','xlsx'].map(fmt=><Button key={fmt} data-testid={`export-${fmt}`} disabled={busy||!can('exports:read')} onClick={()=>void download(fmt)}>Télécharger {fmt.toUpperCase()} — tous les résultats</Button>)}</div>
    <div className="flex flex-wrap gap-2">{['json','csv','xlsx'].map(fmt=><Button variant="outline" key={fmt} disabled={busy||!selected.length||!can('exports:read')} onClick={()=>void download(fmt,selected)}>Sélection {fmt.toUpperCase()}</Button>)}</div>
    <Table tabIndex={0}><THead><TR><TH>Sélection</TH><TH>Document</TH><TH>Fournisseur</TH><TH>Devise</TH><TH>Statut</TH><TH>Export individuel</TH></TR></THead><TBody>{docs.data?.items.map(d=><TR key={d.document_id}><TD><input type="checkbox" aria-label={`Sélectionner #${d.document_id}`} checked={selected.includes(d.document_id)} disabled={!selected.includes(d.document_id)&&selected.length>=1000} onChange={e=>setSelected(s=>e.target.checked?[...s,d.document_id]:s.filter(id=>id!==d.document_id))}/></TD><TD>#{d.document_id} {d.filename}</TD><TD>{d.supplier??'Absent'}</TD><TD>{d.currency??'Absente'}</TD><TD>{d.status}</TD><TD>{['json','csv','xlsx'].map(fmt=><Button key={fmt} variant="ghost" size="sm" disabled={busy} onClick={()=>void download(fmt,[d.document_id])}>{fmt.toUpperCase()}</Button>)}</TD></TR>)}</TBody></Table>
    <div className="flex gap-2"><Button disabled={page===1} onClick={()=>setPage(p=>p-1)}>Précédent</Button><span>Page {page}</span><Button disabled={!docs.data||page*20>=docs.data.total} onClick={()=>setPage(p=>p+1)}>Suivant</Button></div>
    <h3 className="font-semibold">Historique des exports</h3><p>« Généré » confirme la création côté serveur. Une interruption du navigateur peut empêcher la sauvegarde locale. Relancer avec les mêmes filtres crée un nouvel export.</p>
    {history.isError&&<ErrorState error={history.error}/>}<Table tabIndex={0}><THead><TR><TH>Date</TH><TH>Utilisateur</TH><TH>Format / filtres</TH><TH>Documents</TH><TH>Résultat</TH></TR></THead><TBody>{history.data?.items.map(h=><TR key={h.id}><TD>{formatDateTime(h.created_at)}</TD><TD>{h.actor}</TD><TD>{h.format.toUpperCase()} {JSON.stringify(h.filters)}</TD><TD>{h.count}</TD><TD>{h.outcome==='generated'?'Généré':h.outcome==='failed'?'Échec':'En cours'} {h.error}</TD></TR>)}</TBody></Table>
    <div className="flex gap-2"><Button disabled={hp===1} onClick={()=>setHp(p=>p-1)}>Historique précédent</Button><Button disabled={!history.data||hp*20>=history.data.total} onClick={()=>setHp(p=>p+1)}>Historique suivant</Button></div>
  </CardContent></Card>;
}
