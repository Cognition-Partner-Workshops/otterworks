import { cn } from "@/lib/utils";
import brandLogo from "@/assets/brand-logo.svg";

interface BrandLockupProps {
  className?: string;
}

export function BrandLockup({ className }: BrandLockupProps) {
  return (
    <div className={cn("flex min-w-0 items-center gap-2 sm:gap-3", className)}>
      <img
        src={brandLogo}
        alt="CDW"
        className="h-7 w-auto shrink-0 select-none sm:h-9"
        draggable={false}
      />
      <span aria-hidden="true" className="h-5 w-px shrink-0 bg-[#ddd]" />
      <span className="whitespace-nowrap text-xs font-normal text-[#666] sm:text-sm">
        Document Center
      </span>
    </div>
  );
}
