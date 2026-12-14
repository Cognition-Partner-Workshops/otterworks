import { COMPANY } from "@/lib/corporate";

export function ConceptBanner() {
  return (
    <div role="note"
      className="sticky top-0 z-40 flex min-h-11 flex-wrap items-center justify-center gap-y-1 bg-[#cc0000] px-4 py-2 text-center text-base font-semibold leading-snug text-white">
      <span className="mr-3 shrink-0 border-2 border-white px-2 py-0.5 text-xs font-bold uppercase tracking-widest">
        Concept demo
      </span>
      <span>{COMPANY.disclaimer.replace(/^Concept demo\.\s*/, "")}</span>
    </div>
  );
}
