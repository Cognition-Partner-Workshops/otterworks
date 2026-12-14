import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Car, Home } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageLoader } from "@/components/ui/loading-spinner";
import { ErrorBoundary } from "@/components/ui/error-boundary";
import { cn } from "@/lib/utils";
import { loansApi, money, STAGES, STAGE_LABEL, type LoanStatus, type Product } from "./api";

export default function LoanPipelinePage() {
  return (
    <AppShell>
      <ErrorBoundary>
        <PipelineContent />
      </ErrorBoundary>
    </AppShell>
  );
}

function PipelineContent() {
  const [product, setProduct] = useState<Product | undefined>();
  const [status, setStatus] = useState<LoanStatus | undefined>("documents_pending");
  const [page, setPage] = useState(0);
  const pipeline = useQuery({ queryKey: ["loans", "pipeline"], queryFn: loansApi.pipeline });
  const loans = useQuery({
    queryKey: ["loans", "list", product, status, page],
    queryFn: () => loansApi.list({ product, status, limit: 25, offset: page * 25 }),
  });

  if (pipeline.isLoading) return <PageLoader />;
  const stages = pipeline.data?.stages ?? [];
  const cell = (p: Product, s: LoanStatus) => stages.find((x) => x.product === p && x.status === s);

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      <div className="flex items-end justify-between flex-wrap gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Loan pipeline</h1>
          <p className="text-sm text-gray-500">
            Auto and mortgage files by stage. A file is blocked when a document is missing,
            unverified or out of date for its next stage.
          </p>
        </div>
        <div className="flex gap-6 text-sm">
          <Kpi label="Open files" value={pipeline.data?.openLoans ?? 0} />
          <Kpi label="Blocked" value={pipeline.data?.blockedLoans ?? 0} tone="warn" />
        </div>
      </div>

      <div className="overflow-x-auto rounded-lg border border-gray-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 text-gray-600">
            <tr>
              <th className="px-3 py-2 text-left">Product</th>
              {STAGES.map((s) => (
                <th key={s} className="px-3 py-2 text-left">{STAGE_LABEL[s]}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(["auto", "mortgage"] as Product[]).map((p) => (
              <tr key={p} className="border-t border-gray-100">
                <td className="px-3 py-3 font-medium capitalize">
                  <span className="inline-flex items-center gap-2">
                    {p === "auto" ? <Car size={16} /> : <Home size={16} />} {p}
                  </span>
                </td>
                {STAGES.map((s) => {
                  const c = cell(p, s);
                  const active = product === p && status === s;
                  return (
                    <td key={s} className="px-2 py-2">
                      <button
                        onClick={() => {
                          setProduct(p);
                          setStatus(s);
                          setPage(0);
                        }}
                        className={cn(
                          "w-full rounded-md px-2 py-1.5 text-left hover:bg-otter-50",
                          active && "ring-2 ring-otter-500"
                        )}
                      >
                        <div className="text-lg font-semibold text-gray-900">{c?.count ?? 0}</div>
                        <div className="text-xs text-gray-500">{money(c?.amount ?? 0)}</div>
                        {!!c?.blocked && (
                          <div className="mt-1 inline-flex items-center gap-1 text-xs text-amber-700">
                            <AlertTriangle size={12} /> {c.blocked} blocked
                          </div>
                        )}
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="rounded-lg border border-gray-200 bg-white">
        <div className="flex items-center justify-between px-4 py-3 border-b border-gray-100">
          <h2 className="font-semibold text-gray-900">
            {product ? `${product[0].toUpperCase()}${product.slice(1)} · ` : ""}
            {status ? STAGE_LABEL[status] : "All files"}
            <span className="ml-2 text-sm font-normal text-gray-500">{loans.data?.total ?? 0}</span>
          </h2>
          <button
            onClick={() => {
              setProduct(undefined);
              setStatus(undefined);
              setPage(0);
            }}
            className="text-sm text-otter-600 hover:underline"
          >
            Show all
          </button>
        </div>
        <table className="w-full text-sm">
          <thead className="text-gray-500">
            <tr>
              <th className="px-4 py-2 text-left">Loan</th>
              <th className="px-4 py-2 text-left">Applicant</th>
              <th className="px-4 py-2 text-left">Collateral</th>
              <th className="px-4 py-2 text-right">Amount</th>
              <th className="px-4 py-2 text-left">Stage</th>
            </tr>
          </thead>
          <tbody>
            {(loans.data?.items ?? []).map((l) => (
              <tr key={l.id} className="border-t border-gray-100 hover:bg-gray-50">
                <td className="px-4 py-2">
                  <Link to={`/loans/${l.id}`} className="font-mono text-otter-700 hover:underline">
                    {l.loanNumber}
                  </Link>
                </td>
                <td className="px-4 py-2">{l.applicantName}</td>
                <td className="px-4 py-2 text-gray-600">
                  {l.product === "auto" ? l.vehicleDescription : l.propertyAddress}
                </td>
                <td className="px-4 py-2 text-right">{money(l.amount)}</td>
                <td className="px-4 py-2">{STAGE_LABEL[l.status]}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="flex justify-end gap-2 px-4 py-3 text-sm">
          <button disabled={page === 0} onClick={() => setPage(page - 1)} className="px-2 disabled:opacity-40">
            Previous
          </button>
          <button
            disabled={(page + 1) * 25 >= (loans.data?.total ?? 0)}
            onClick={() => setPage(page + 1)}
            className="px-2 disabled:opacity-40"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}

function Kpi({ label, value, tone }: { label: string; value: number; tone?: "warn" }) {
  return (
    <div className="text-right">
      <div className={cn("text-2xl font-bold", tone === "warn" ? "text-amber-600" : "text-gray-900")}>
        {value.toLocaleString()}
      </div>
      <div className="text-gray-500">{label}</div>
    </div>
  );
}
