import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import toast from "react-hot-toast";
import { ArrowLeft, CheckCircle2, Circle, XCircle, Clock } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { PageLoader } from "@/components/ui/loading-spinner";
import { ErrorBoundary } from "@/components/ui/error-boundary";
import { cn } from "@/lib/utils";
import {
  blockersFor,
  loansApi,
  money,
  STAGE_LABEL,
  type DocumentStatus,
  type LoanDetail,
  type LoanStatus,
} from "./api";

export default function LoanPage() {
  return (
    <AppShell>
      <ErrorBoundary>
        <LoanContent />
      </ErrorBoundary>
    </AppShell>
  );
}

function errorText(err: unknown): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } }).response?.data?.detail;
  return typeof detail === "string" ? detail : "Request failed";
}

function LoanContent() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const loan = useQuery({ queryKey: ["loans", id], queryFn: () => loansApi.get(id) });
  const events = useQuery({ queryKey: ["loans", id, "events"], queryFn: () => loansApi.events(id) });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["loans"] });
  };

  const review = useMutation({
    mutationFn: (v: { slotId: string; decision: DocumentStatus; note?: string }) =>
      loansApi.review(id, v.slotId, v.decision, v.note),
    onSuccess: refresh,
    onError: (e) => toast.error(errorText(e)),
  });
  const receive = useMutation({
    mutationFn: (purpose: string) =>
      loansApi.receive(id, purpose, `${purpose}.pdf`, new Date().toISOString().slice(0, 10)),
    onSuccess: refresh,
    onError: (e) => toast.error(errorText(e)),
  });
  const move = useMutation({
    mutationFn: (to: LoanStatus) => loansApi.transition(id, to),
    onSuccess: (_, to) => {
      toast.success(`Moved to ${STAGE_LABEL[to]}`);
      refresh();
    },
    onError: (e) => toast.error(errorText(e)),
  });

  if (loan.isLoading || !loan.data) return <PageLoader />;
  const l = loan.data;
  const slots = new Map(l.documents.map((d) => [d.purpose, d]));

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <Link to="/loans" className="inline-flex items-center gap-1 text-sm text-otter-600 hover:underline">
        <ArrowLeft size={14} /> Pipeline
      </Link>
      <div className="flex items-start justify-between flex-wrap gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">
            <span className="font-mono">{l.loanNumber}</span> · {l.applicantName}
          </h1>
          <p className="text-sm text-gray-500">
            {l.product === "auto" ? "Auto loan" : "Mortgage"} · {money(l.amount)} over {l.termMonths} months
            {l.interestRate ? ` at ${l.interestRate}%` : ""} · stage{" "}
            <strong className="text-gray-800">{STAGE_LABEL[l.status]}</strong>
          </p>
        </div>
        <Facts loan={l} />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <section className="lg:col-span-2 rounded-lg border border-gray-200 bg-white">
          <h2 className="px-4 py-3 border-b border-gray-100 font-semibold">Document checklist</h2>
          <ul>
            {l.checklist.map((item) => {
              const slot = slots.get(item.purpose);
              return (
                <li key={item.purpose} className="flex items-center gap-3 px-4 py-2.5 border-t border-gray-50">
                  <StatusIcon status={item.status} />
                  <div className="flex-1">
                    <div className="text-sm font-medium text-gray-900">{item.label}</div>
                    <div className="text-xs text-gray-500">
                      {item.status}
                      {slot?.documentDate ? ` · dated ${slot.documentDate}` : ""}
                      {!item.current && item.status !== "requested" ? " · out of date" : ""}
                      {slot?.note ? ` · ${slot.note}` : ""}
                    </div>
                  </div>
                  {(item.status === "requested" || item.status === "rejected" || !item.current) && (
                    <button
                      onClick={() => receive.mutate(item.purpose)}
                      className="text-xs px-2 py-1 rounded border border-gray-300 hover:bg-gray-50"
                    >
                      Mark received
                    </button>
                  )}
                  {item.status === "received" && slot && (
                    <>
                      <button
                        onClick={() => review.mutate({ slotId: slot.id, decision: "verified" })}
                        className="text-xs px-2 py-1 rounded bg-emerald-600 text-white hover:bg-emerald-700"
                      >
                        Verify
                      </button>
                      <button
                        onClick={() => {
                          const note = window.prompt("Reason for rejection");
                          if (note) review.mutate({ slotId: slot.id, decision: "rejected", note });
                        }}
                        className="text-xs px-2 py-1 rounded border border-red-300 text-red-700 hover:bg-red-50"
                      >
                        Reject
                      </button>
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        </section>

        <section className="space-y-4">
          <div className="rounded-lg border border-gray-200 bg-white p-4 space-y-3">
            <h2 className="font-semibold">Next stage</h2>
            {l.nextStages.length === 0 && <p className="text-sm text-gray-500">This file is closed.</p>}
            {l.nextStages.map((stage) => {
              const blockers = blockersFor(l, stage);
              return (
                <div key={stage} className="space-y-1">
                  <button
                    onClick={() => move.mutate(stage)}
                    className={cn(
                      "w-full rounded-md px-3 py-2 text-sm text-left font-medium",
                      blockers.length
                        ? "border border-amber-300 bg-amber-50 text-amber-900"
                        : "bg-otter-600 text-white hover:bg-otter-700"
                    )}
                  >
                    {STAGE_LABEL[stage]}
                  </button>
                  {blockers.map((b) => (
                    <p key={b} className="text-xs text-amber-800 pl-1">• {b}</p>
                  ))}
                </div>
              );
            })}
          </div>
          <div className="rounded-lg border border-gray-200 bg-white p-4">
            <h2 className="font-semibold mb-2">History</h2>
            <ol className="space-y-2 text-xs text-gray-600 max-h-96 overflow-y-auto">
              {(events.data ?? []).map((e) => (
                <li key={e.id}>
                  <span className="text-gray-400">{new Date(e.createdAt).toLocaleString()}</span>
                  <br />
                  {e.purpose ? `${e.purpose}: ` : ""}
                  {e.fromStatus ? `${e.fromStatus} → ` : ""}
                  {e.toStatus}
                  {e.note ? ` (${e.note})` : ""}
                </li>
              ))}
            </ol>
          </div>
        </section>
      </div>
    </div>
  );
}

function Facts({ loan: l }: { loan: LoanDetail }) {
  const rows: [string, string | null][] = [
    ["SSN", `***-**-${l.applicantSsn.slice(-4)}`],
    ["Income", money(l.annualIncome)],
    ["Credit score", l.creditScore ? String(l.creditScore) : null],
    ["Self-employed", l.selfEmployed ? "Yes" : null],
  ];
  if (l.product === "auto") {
    rows.push(["Vehicle", l.vehicleDescription], ["VIN", l.vehicleVin], ["Dealer", l.dealerName]);
    if (l.hasTradeIn) rows.push(["Trade-in", "Yes"]);
  } else {
    rows.push(
      ["Property", l.propertyAddress],
      ["Value", l.propertyValue ? money(l.propertyValue) : null],
      ["Closing", l.closingDate],
      ["Disclosure sent", l.disclosureDeliveredOn]
    );
  }
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm">
      {rows
        .filter(([, v]) => v)
        .map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-gray-500">{k}</dt>
            <dd className="text-gray-900">{v}</dd>
          </div>
        ))}
    </dl>
  );
}

function StatusIcon({ status }: { status: DocumentStatus }) {
  if (status === "verified" || status === "waived") return <CheckCircle2 size={18} className="text-emerald-600" />;
  if (status === "rejected") return <XCircle size={18} className="text-red-600" />;
  if (status === "received") return <Clock size={18} className="text-sky-600" />;
  return <Circle size={18} className="text-gray-300" />;
}
