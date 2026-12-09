import { apiClient } from "@/lib/api-client";

export type Product = "auto" | "mortgage";
export type LoanStatus =
  | "application"
  | "documents_pending"
  | "in_review"
  | "conditionally_approved"
  | "clear_to_close"
  | "funded"
  | "declined"
  | "withdrawn";
export type DocumentStatus = "requested" | "received" | "verified" | "rejected" | "waived";

export interface Loan {
  id: string;
  loanNumber: string;
  product: Product;
  status: LoanStatus;
  applicantName: string;
  applicantEmail: string;
  applicantSsn: string;
  coApplicantName: string | null;
  selfEmployed: boolean;
  annualIncome: string;
  creditScore: number | null;
  amount: string;
  termMonths: number;
  interestRate: string | null;
  vehicleVin: string | null;
  vehicleDescription: string | null;
  hasTradeIn: boolean;
  dealerName: string | null;
  propertyAddress: string | null;
  propertyValue: string | null;
  closingDate: string | null;
  disclosureDeliveredOn: string | null;
  createdAt: string;
  updatedAt: string;
  decidedAt: string | null;
}

export interface LoanDocument {
  id: string;
  purpose: string;
  status: DocumentStatus;
  filename: string | null;
  documentDate: string | null;
  receivedAt: string | null;
  reviewedAt: string | null;
  note: string | null;
}

export interface ChecklistItem {
  purpose: string;
  label: string;
  status: DocumentStatus;
  current: boolean;
  satisfied: boolean;
}

export interface LoanDetail extends Loan {
  documents: LoanDocument[];
  checklist: ChecklistItem[];
  nextStages: LoanStatus[];
  blockers: Record<string, string[]>;
}

export interface LoanEvent {
  id: string;
  kind: string;
  fromStatus: string | null;
  toStatus: string;
  purpose: string | null;
  note: string | null;
  createdAt: string;
}

export interface PipelineStage {
  product: Product;
  status: LoanStatus;
  count: number;
  blocked: number;
  amount: string;
}

export interface Pipeline {
  stages: PipelineStage[];
  openLoans: number;
  blockedLoans: number;
}

export const STAGES: LoanStatus[] = [
  "application",
  "documents_pending",
  "in_review",
  "conditionally_approved",
  "clear_to_close",
  "funded",
];

export const STAGE_LABEL: Record<LoanStatus, string> = {
  application: "Application",
  documents_pending: "Documents pending",
  in_review: "In review",
  conditionally_approved: "Conditionally approved",
  clear_to_close: "Clear to close",
  funded: "Funded",
  declined: "Declined",
  withdrawn: "Withdrawn",
};

// Responses arrive camelCased, so stage names used as object keys do too.
export function blockersFor(loan: LoanDetail, stage: LoanStatus): string[] {
  const key = stage.replace(/_([a-z])/g, (_, c: string) => c.toUpperCase());
  return loan.blockers[key] ?? loan.blockers[stage] ?? [];
}

export const loansApi = {
  pipeline: async () => (await apiClient.get<Pipeline>("/loans/pipeline")).data,
  list: async (params: { product?: Product; status?: LoanStatus; limit?: number; offset?: number }) =>
    (await apiClient.get<{ items: Loan[]; total: number }>("/loans/", { params })).data,
  get: async (id: string) => (await apiClient.get<LoanDetail>(`/loans/${id}`)).data,
  events: async (id: string) => (await apiClient.get<LoanEvent[]>(`/loans/${id}/events`)).data,
  receive: async (id: string, purpose: string, filename: string, documentDate: string) =>
    (
      await apiClient.post<LoanDocument>(`/loans/${id}/documents`, {
        purpose,
        filename,
        document_date: documentDate,
      })
    ).data,
  review: async (id: string, slotId: string, decision: DocumentStatus, note?: string) =>
    (await apiClient.post<LoanDocument>(`/loans/${id}/documents/${slotId}/review`, { decision, note }))
      .data,
  transition: async (id: string, toStatus: LoanStatus, note?: string) =>
    (await apiClient.post<Loan>(`/loans/${id}/transition`, { to_status: toStatus, note })).data,
};

export function money(value: string | number): string {
  return Number(value).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  });
}
